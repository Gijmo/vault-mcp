# SPDX-FileCopyrightText: 2026 Rob Fischer
#
# SPDX-License-Identifier: Apache-2.0

"""The REST-backed verb surface — 16 verbs over the Obsidian Local REST API."""

from __future__ import annotations

from typing import Any

from vault_mcp import server
from vault_mcp.patch_confirm import bad_scope, patch_answer, patch_headers
from vault_mcp.rest_client import frontmatter_json, vault_url
from vault_mcp.server import mcp


def _resolve_stem_or_path(stem_or_path: str) -> dict[str, Any]:
    """Resolve a stem or vault path to {"path": rel} using read_note's rules."""
    index = server._get_index()
    if "/" in stem_or_path or stem_or_path.endswith(".md"):
        candidate = index.vault / stem_or_path
        if candidate.exists():
            return {"path": str(candidate.relative_to(index.vault)).replace("\\", "/")}
    stem = stem_or_path.removesuffix(".md")
    matches = index.by_name.get(stem, [])
    if len(matches) == 1:
        return {"path": str(matches[0].relative_to(index.vault)).replace("\\", "/")}
    if len(matches) > 1:
        return {
            "error": "ambiguous",
            "stem": stem,
            "candidates": [str(p.relative_to(index.vault)).replace("\\", "/") for p in matches],
        }
    return {"error": "not_found", "query": stem_or_path}


def _object_or_error(data: object, *, stamp_as_of: bool = False) -> dict[str, Any]:
    """Narrow a REST payload to a JSON OBJECT, or return an error envelope."""
    if not isinstance(data, dict):
        return {
            "error": "rest_unexpected_shape",
            "detail": (f"expected a JSON object from the REST API, got {type(data).__name__}"),
        }
    out: dict[str, Any] = data
    if stamp_as_of:
        out["as_of"] = "rest"
    return out


if not server.REST_DISABLE:

    @mcp.tool(
        description="[REST-backed] Cheap probe of the Obsidian Local REST API: reachable, plugin version, last error. Returns no vault data."
    )
    def rest_health() -> dict[str, Any]:
        """[REST-backed] Check Obsidian Local REST API reachability."""
        return server._get_rest_client().probe()

    @mcp.tool(
        description="[REST-backed] Read the note open in Obsidian's active pane, live editor buffer included. Code-only; errors when Obsidian is not running."
    )
    def active_note() -> dict[str, Any]:
        """[REST-backed] Get the currently active note in Obsidian's editor."""
        client = server._get_rest_client()
        result = client.get("/active/", accept="application/vnd.olrapi.note+json")
        if not result["ok"]:
            return {"error": result["error"], "detail": result.get("detail")}
        return _object_or_error(result["data"], stamp_as_of=True)

    @mcp.tool(
        description="[REST-backed] Read a periodic note - daily, weekly, monthly, quarterly or yearly - for a given date, defaulting to today."
    )
    def periodic_note(
        level: str,
        date: str | None = None,
    ) -> dict[str, Any]:
        """[REST-backed] Get a periodic note (daily, weekly, monthly, quarterly, yearly)."""
        valid = {"daily", "weekly", "monthly", "quarterly", "yearly"}
        if level not in valid:
            return {
                "error": "rest_invalid_request",
                "detail": f"level must be one of {valid}",
            }
        path = f"/periodic/{level}/"
        if date:
            path = f"/periodic/{level}/{date}"
        client = server._get_rest_client()
        result = client.get(
            path,
            accept="application/vnd.olrapi.note+json",
            extra_headers={"Target-Type": "note"},
        )
        if not result["ok"]:
            return {"error": result["error"], "detail": result.get("detail")}
        return _object_or_error(result["data"], stamp_as_of=True)

    @mcp.tool(
        description="[REST-backed] Read a note's current editor buffer, unsaved edits included. Use read_note instead for disk state, which works without Obsidian."
    )
    def unsaved_buffer(path: str) -> dict[str, Any]:
        """[REST-backed] Read a note's current editor buffer from Obsidian."""
        client = server._get_rest_client()
        result = client.get(
            vault_url(path),
            accept="application/vnd.olrapi.note+json",
        )
        if not result["ok"]:
            return {"error": result["error"], "detail": result.get("detail")}
        return _object_or_error(result["data"], stamp_as_of=True)

    @mcp.tool(
        description="[REST-backed] Edit one heading, block or frontmatter field in place; ok only after a REST read-back. Appends start new blocks (table: within=-1); '#' levels are relative to the target."
    )
    def patch_note(
        path: str,
        content: str,
        target_type: str = "heading",
        target: str | None = None,
        operation: str = "replace",
        create_if_missing: bool = False,
        within: int | None = None,
        scope: str | None = None,
        reject_if_content_preexists: bool = False,
    ) -> dict[str, Any]:
        """[REST-backed] Patch a section of a note without rewriting the whole file."""
        if bad := bad_scope(scope):
            return bad
        client = server._get_rest_client()
        headers = patch_headers(
            target_type,
            operation,
            target,
            create_if_missing=create_if_missing,
            within=within,
            scope=scope,
            reject_if_content_preexists=reject_if_content_preexists,
        )
        if target_type == "frontmatter":
            result = client.patch(
                vault_url(path),
                content=frontmatter_json(content),
                content_type="application/json",
                extra_headers=headers,
            )
        else:
            result = client.patch(vault_url(path), content=content, extra_headers=headers)
        if not result["ok"]:
            return {"error": result["error"], "detail": result.get("detail")}
        return patch_answer(client, path, result.get("data"))

    @mcp.tool(description="[REST-backed] Append markdown to the end of a note's existing body.")
    def append_note(path: str, content: str) -> dict[str, Any]:
        """[REST-backed] Append content to the end of a note."""
        client = server._get_rest_client()
        result = client.post(
            vault_url(path),
            content=content,
            content_type="text/markdown",
        )
        if not result["ok"]:
            return {"error": result["error"], "detail": result.get("detail")}
        return {"ok": True, "appended": path}

    @mcp.tool(
        description="[REST-backed] Set one frontmatter field on a note, creating it when absent. The value is YAML-parsed, so 'true' lands as a boolean."
    )
    def set_field(path: str, key: str, value: str) -> dict[str, Any]:
        """[REST-backed] Set a single frontmatter field on a note."""
        client = server._get_rest_client()
        headers: dict[str, str] = {
            "Target-Type": "frontmatter",
            "Target": key,
            "Operation": "replace",
            "Create-Target-If-Missing": "true",
        }
        result = client.patch(
            vault_url(path),
            content=frontmatter_json(value),
            content_type="application/json",
            extra_headers=headers,
        )
        if not result["ok"]:
            return {"error": result["error"], "detail": result.get("detail")}
        return {"ok": True, "field": key, "path": path}

    @mcp.tool(
        description="[REST-backed] Append markdown to a periodic note (daily, weekly, ...), creating it if it does not exist. The Journal capture path."
    )
    def periodic_append(
        level: str,
        content: str,
        date: str | None = None,
    ) -> dict[str, Any]:
        """[REST-backed] Append content to a periodic note (daily, weekly, etc.)."""
        valid = {"daily", "weekly", "monthly", "quarterly", "yearly"}
        if level not in valid:
            return {
                "error": "rest_invalid_request",
                "detail": f"level must be one of {valid}",
            }
        path = f"/periodic/{level}/"
        if date:
            path = f"/periodic/{level}/{date}"
        client = server._get_rest_client()
        result = client.post(path, content=content, content_type="text/markdown")
        if not result["ok"]:
            return {"error": result["error"], "detail": result.get("detail")}
        return {"ok": True, "appended": level, "date": date}

    @mcp.tool(
        description="[REST-backed] Search the vault with Obsidian's own engine, query passed verbatim - every operator works (tag:, path:, file:, section:), ranked by its relevance scoring."
    )
    def obsidian_search(query: str) -> dict[str, Any]:
        """[REST-backed] Search the vault using Obsidian's built-in search engine."""
        client = server._get_rest_client()
        result = client.post(
            "/search/simple/",
            params={"query": query},
        )
        if not result["ok"]:
            return {"error": result["error"], "detail": result.get("detail")}
        data = result["data"]
        if isinstance(data, list):
            return {"count": len(data), "results": data}
        return {"count": 0, "results": [], "raw": data}

    REST_COMMAND_ALLOWLIST = {
        "workspace:open-in-new-leaf",
        "app:reveal-active-file",
        "editor:focus",
        "app:open-settings",
        "obsidian-linter:lint-file",
        "obsidian-linter:lint-all-files",
        "templater-obsidian:replace-in-file-templater",
        "update-time-on-edit:update-current",
    }

    @mcp.tool(
        description="[REST-backed] Run an allowlisted Obsidian command by ID over loopback HTTP, so it works headless where the CLI cannot."
    )
    def execute_command(command_id: str) -> dict[str, Any]:
        """[REST-backed] Execute an Obsidian command by ID (allowlisted only)."""
        if command_id not in REST_COMMAND_ALLOWLIST:
            return {
                "error": "rest_invalid_request",
                "detail": f"command not in allowlist: {command_id}. "
                f"Allowed: {sorted(REST_COMMAND_ALLOWLIST)}",
            }
        client = server._get_rest_client()
        result = client.post(f"/commands/{command_id}/")
        if not result["ok"]:
            return {"error": result["error"], "detail": result.get("detail")}
        return {"executed": command_id}

    @mcp.tool(
        description="[REST-backed] Query every vault file with a JsonLogic expression over path, frontmatter, tags, stat and content; adds glob and regexp operators."
    )
    def jsonlogic_search(query: dict[str, Any]) -> dict[str, Any]:
        """[REST-backed] Search vault files using a JsonLogic query."""
        client = server._get_rest_client()
        result = client.post(
            "/search/",
            json_body=query,
            content_type="application/vnd.olrapi.jsonlogic+json",
        )
        if not result["ok"]:
            return {"error": result["error"], "detail": result.get("detail")}
        data = result["data"]
        if isinstance(data, list):
            return {"count": len(data), "results": data}
        return {"count": 0, "results": [], "raw": data}

    @mcp.tool(
        description="[REST-backed] Every tag with counts from Obsidian's live index, hierarchical parents included. Needs Obsidian running; all_tags is the headless equivalent."
    )
    def vault_tags() -> dict[str, Any]:
        """[REST-backed] Get all tags in the vault with counts from Obsidian's live index."""
        client = server._get_rest_client()
        result = client.get("/tags/")
        if not result["ok"]:
            return {"error": result["error"], "detail": result.get("detail")}
        data = result["data"]
        tags = data.get("tags", []) if isinstance(data, dict) else []
        return {"count": len(tags), "tags": tags}

    @mcp.tool(
        description="[REST-backed] List a vault directory's filenames and subdirectory names (directories end with '/'). An empty path lists the vault root."
    )
    def list_directory(path: str = "") -> dict[str, Any]:
        """[REST-backed] List files in a vault directory via Obsidian's file index."""
        client = server._get_rest_client()
        endpoint = vault_url(path) if path else "/vault/"
        if not endpoint.endswith("/"):
            endpoint += "/"
        result = client.get(endpoint)
        if not result["ok"]:
            return {"error": result["error"], "detail": result.get("detail")}
        return _object_or_error(result["data"])

    @mcp.tool(
        description="[REST-backed] Open a file in Obsidian's editor UI, optionally in a new pane. WARNING: a path that does not exist is CREATED, empty."
    )
    def open_in_obsidian(path: str, new_leaf: bool = False) -> dict[str, Any]:
        """[REST-backed] Open a file in Obsidian's editor UI."""
        client = server._get_rest_client()
        params = {"newLeaf": "true"} if new_leaf else None
        result = client.post(vault_url(path, "/open/"), params=params)
        if not result["ok"]:
            return {"error": result["error"], "detail": result.get("detail")}
        return {"opened": path}

    @mcp.tool(
        description="[REST-backed] Get a note's PATCH-targetable structure (headings, block IDs, frontmatter fields): the lookup before patch_note. Name the note; active=True for the open one."
    )
    def document_map(
        path: str | None = None,
        stem_or_path: str | None = None,
        active: bool = False,
    ) -> dict[str, Any]:
        """[REST-backed] Get the structural map of a note (headings, blocks, frontmatter fields)."""
        target = path
        if stem_or_path:
            resolved = _resolve_stem_or_path(stem_or_path)
            if "error" in resolved:
                return resolved
            if path and path != resolved["path"] and path != stem_or_path:
                return {
                    "error": "conflicting_targets",
                    "path": path,
                    "stem_or_path": stem_or_path,
                    "resolved": resolved["path"],
                }
            target = resolved["path"]
        if target and active:
            return {
                "error": "conflicting_targets",
                "detail": "active=True cannot be combined with path or stem_or_path",
            }
        if not target and not active:
            return {
                "error": "no_target",
                "detail": "name the note with stem_or_path (or path), or pass active=True "
                "to map the note open in Obsidian",
            }
        client = server._get_rest_client()
        endpoint = vault_url(target) if target else "/active/"
        result = client.get(
            endpoint,
            accept="application/vnd.olrapi.document-map+json",
        )
        if not result["ok"]:
            return {"error": result["error"], "detail": result.get("detail")}
        return _object_or_error(result["data"])
