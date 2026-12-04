# SPDX-FileCopyrightText: 2026 Rob Fischer
#
# SPDX-License-Identifier: Apache-2.0

"""The Convention Gate write surface — write_note, delete, move, lint, query, audit."""

from __future__ import annotations

import logging
from typing import Any

from vault_mcp import server
from vault_mcp.server import mcp

log = logging.getLogger(__name__)


@mcp.tool(
    description="Create or update a vault note through the Convention Gate - the write surface. Routes by title/note_type/pillar, generates frontmatter, enforces the tag glossary and write-protection."
)
def write_note(
    title: str,
    note_type: str | None = None,
    pillar: str | None = None,
    body: str | None = None,
    tags: list[str] | None = None,
    fields: dict[str, Any] | None = None,
    actor: str = "agent",
    mode: str = "upsert",
    commit_message: str | None = None,
) -> dict[str, Any]:
    """Create-or-update a vault note through the Convention Gate — the write surface."""
    from vault_mcp.provenance import Actor

    try:
        gate = server._get_gate()
        result = gate.write_note(
            title=title,
            note_type=note_type,
            pillar=pillar,
            body=body,
            tags=tags,
            fields=fields,
            actor=Actor.HUMAN if actor == "human" else Actor.AGENT,
            mode=mode,
        )
        return server._commit_write(
            result.to_dict(),
            "create" if result.created else "update",
            commit_message,
        )
    except Exception as exc:
        log.exception("write_note failed")
        return server._gate_error_envelope(exc)


@mcp.tool(
    description="Move a vault note to Obsidian's .trash/ through the Gate (reversible). Write-protection applies: an agent cannot trash a voice-only or immutable note."
)
def delete(path: str, actor: str = "agent", commit_message: str | None = None) -> dict[str, Any]:
    """Move a vault note to Obsidian's .trash/ (reversible) through the Gate."""
    from vault_mcp.provenance import Actor

    try:
        gate = server._get_gate()
        result = gate.delete(path, actor=Actor.HUMAN if actor == "human" else Actor.AGENT)
        committed = server._commit_write(result, "delete", commit_message, is_delete=True)
        if committed.get("ok"):
            abs_path = (server.VAULT_PATH / path).resolve()
            committed["dirs_pruned"] = server._prune_empty_parents(abs_path, server.VAULT_PATH)
        return committed
    except Exception as exc:
        log.exception("delete failed")
        return server._gate_error_envelope(exc)


@mcp.tool(
    description="Move a note from src to dst through the Gate, content and frontmatter intact. Does NOT rewrite backlinks - enumerate them with backlinks_to first."
)
def move_note(
    src: str,
    dst: str,
    actor: str = "agent",
    commit_message: str | None = None,
) -> dict[str, Any]:
    """Move a vault note from src to dst, preserving content and frontmatter."""
    from vault_mcp.provenance import Actor

    try:
        gate = server._get_gate()
        result = gate.move_note(
            src,
            dst,
            actor=Actor.HUMAN if actor == "human" else Actor.AGENT,
        )
        committed = server._commit_write(result, "move", commit_message)
        if committed.get("ok"):
            abs_src = (server.VAULT_PATH / src).resolve()
            committed["dirs_pruned"] = server._prune_empty_parents(abs_src, server.VAULT_PATH)
        return committed
    except Exception as exc:
        log.exception("move_note failed")
        return server._gate_error_envelope(exc)


@mcp.tool(
    description="Dry-run a note payload through the Convention Gate's validator and get every finding at once, writing nothing. Assemble, lint, fix, then write_note."
)
def lint(
    title: str = "",
    note_type: str | None = None,
    pillar: str | None = None,
    body: str = "",
    tags: list[str] | None = None,
    fields: dict[str, Any] | None = None,
    actor: str = "agent",
) -> dict[str, Any]:
    """Dry-run a note payload through the Convention Gate's validator — no write."""
    from vault_mcp.provenance import Actor

    try:
        gate = server._get_gate()
        return gate.lint_payload(
            title=title,
            note_type=note_type,
            pillar=pillar,
            body=body,
            tags=tags or [],
            fields=fields,
            actor=Actor.HUMAN if actor == "human" else Actor.AGENT,
        )
    except Exception as exc:
        log.exception("lint failed")
        return server._gate_error_envelope(exc)


@mcp.tool()
def list_types() -> dict[str, Any]:
    """List every schema @type with its write-mode and required-field summary."""
    try:
        return {"ok": True, "types": server._get_gate()._schema.list_types()}
    except Exception as exc:
        log.exception("list_types failed")
        return server._gate_error_envelope(exc)


@mcp.tool()
def list_tags() -> dict[str, Any]:
    """List the closed tag glossary, grouped by prefix."""
    try:
        return {"ok": True, "tags": server._get_gate()._schema.list_tags()}
    except Exception as exc:
        log.exception("list_tags failed")
        return server._gate_error_envelope(exc)


@mcp.tool()
def list_keys() -> dict[str, Any]:
    """List the global union of frontmatter property keys across all @types."""
    try:
        return {"ok": True, "keys": server._get_gate()._schema.list_keys()}
    except Exception as exc:
        log.exception("list_keys failed")
        return server._gate_error_envelope(exc)


@mcp.tool(
    description="Describe a note type's authoring contract: settable fields, value constraints, routing, and body guidance. Assemble a compliant note without reading governance prose."
)
def query(note_type: str) -> dict[str, Any]:
    """Describe a note type's authoring contract — the spec sheet for a @type."""
    try:
        spec = server._get_gate()._schema.describe_type(note_type)
        if spec is None:
            return {
                "ok": False,
                "error": "unknown_type",
                "detail": f"no @type {note_type!r} in the schema",
            }
        templates = server._load_templates()
        spec["body_template"] = note_type if note_type in templates else None
        return {"ok": True, **spec}
    except Exception as exc:
        log.exception("query failed")
        return server._gate_error_envelope(exc)


@mcp.tool(
    description="Scan a vault directory for schema drift; resolve=True heals what is deterministically fixable and reports the rest. Reports only by default."
)
def audit(directory: str = "", resolve: bool = False, all_dirs: bool = False) -> dict[str, Any]:
    """Scan a vault directory for schema drift; optionally auto-correct it."""
    try:
        return server._get_gate().audit(directory, resolve=resolve, all_dirs=all_dirs)
    except Exception as exc:
        log.exception("audit failed")
        return server._gate_error_envelope(exc)
