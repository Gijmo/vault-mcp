# SPDX-FileCopyrightText: 2026 Rob Fischer
#
# SPDX-License-Identifier: Apache-2.0

"""The Bases verb surface — parse, execute, write and subscribe to Obsidian Bases."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from mcp.server.mcpserver import Context

from vault_mcp import server
from vault_mcp.bases import (
    _serialize_base,
)
from vault_mcp.bases import (
    execute_base as _execute_base_impl,
)
from vault_mcp.bases import (
    parse_file as _parse_file_impl,
)
from vault_mcp.bases import (
    validate_base as _validate_base_impl,
)
from vault_mcp.bases import (
    write_base_to_file as _write_base_to_file_impl,
)
from vault_mcp.server import mcp


@mcp.tool(
    description="Watch an Obsidian Base and get pushed a notifications/bases/update whenever its result set changes; returns a handle plus the initial results."
)
async def subscribe_base(
    path: str,
    view: str | None = None,
    base_index: int = 0,
    ctx: Context[Any, Any] | None = None,
) -> dict[str, Any]:
    """Subscribe to live updates for a base query."""
    idx = server._get_index()
    file_path = idx.vault / path
    if not file_path.exists():
        return {"error": "not_found", "path": path}

    pf = _parse_file_impl(file_path)
    if pf.errors and not pf.bases:
        return {
            "error": "parse_error",
            "path": path,
            "detail": pf.errors[0]["message"],
        }

    if base_index < 0 or base_index >= len(pf.bases):
        return {
            "error": "invalid_base_index",
            "path": path,
            "index": base_index,
            "available": len(pf.bases),
        }

    if isinstance(ctx, Context):
        server._active_sessions.add(ctx.session)

    mgr = server._get_sub_manager()
    handle = mgr.add(path, view, base_index)

    base = pf.bases[base_index]
    result = _execute_base_impl(base, idx, view_name=view)

    with mgr.lock:
        if handle in mgr.subscriptions:
            mgr.subscriptions[handle].last_result_hash = mgr._hash_result(result)

    return {
        "handle": handle,
        "initial_results": asdict(result) if hasattr(result, "__dataclass_fields__") else result,
    }


@mcp.tool()
async def unsubscribe_base(handle: str) -> dict[str, Any]:
    """Cancel a base live update subscription."""
    mgr = server._get_sub_manager()
    success = mgr.remove(handle)
    return {"ok": success}


@mcp.tool(
    description="Read the Obsidian Bases blocks in a markdown file as structure - filter tree, formulas, view configs - without executing them."
)
def parse_base(path: str) -> dict[str, Any]:
    """Parse a markdown file for Obsidian Bases code blocks."""
    file_path = server.VAULT_PATH / path
    if not file_path.exists():
        return {"error": "not_found", "path": path}
    pf = _parse_file_impl(file_path)
    return {
        "path": path,
        "count": len(pf.bases),
        "bases": [_serialize_base(b) for b in pf.bases],
        "errors": pf.errors,
    }


@mcp.tool(
    description="Run a file's Base query against the vault index and return the matching notes with their computed formula columns, optionally narrowed to one named view."
)
def execute_base(
    path: str,
    view: str | None = None,
    base_index: int = 0,
) -> dict[str, Any]:
    """Execute a base's filters and formulas against the vault index."""
    file_path = server.VAULT_PATH / path
    if not file_path.exists():
        return {"error": "not_found", "path": path}

    pf = _parse_file_impl(file_path)
    if pf.errors and not pf.bases:
        return {
            "error": "parse_error",
            "path": path,
            "detail": pf.errors[0]["message"],
        }

    if base_index < 0 or base_index >= len(pf.bases):
        return {
            "error": "invalid_base_index",
            "path": path,
            "index": base_index,
            "available": len(pf.bases),
        }

    base = pf.bases[base_index]

    if view is not None:
        view_names = [v.name for v in base.views]
        matched = [v for v in base.views if v.name == view]
        if not matched:
            return {
                "error": "view_not_found",
                "path": path,
                "view": view,
                "available": view_names,
            }
        if matched[0].type != "table":
            return {
                "error": "unsupported_view_type",
                "view": view,
                "type": matched[0].type,
                "detail": "Only table views are executable in Phase 1",
            }

    idx = server._get_index()
    result = _execute_base_impl(base, idx, view_name=view)
    return {
        "total": result.total,
        "view": result.view_name,
        "notes": result.notes,
        "warnings": result.warnings,
        "summaries": result.summaries,
    }


@mcp.tool(
    description="Write or replace an inline Base code block in a markdown file, validated first - the way to author a Base instead of hand-editing its YAML."
)
def write_base(
    path: str,
    base: dict[str, Any],
    base_index: int | None = None,
    validate: bool = True,
) -> dict[str, Any]:
    """Write or update an inline base code block in a markdown file."""
    file_path = server.VAULT_PATH / path
    if not file_path.exists() and not file_path.parent.exists():
        return {"error": "not_found", "path": path}

    if validate:
        vr = _validate_base_impl(base)
        if not vr.valid:
            return {
                "written": False,
                "path": path,
                "validation": {
                    "valid": False,
                    "errors": vr.errors,
                    "warnings": vr.warnings,
                },
            }

    result = _write_base_to_file_impl(file_path, base, base_index=base_index)
    result["path"] = path
    return result


@mcp.tool(
    description="Check a Base config - YAML, formula references, sort properties - without writing it. Use before write_base, or to diagnose a Base that matches nothing."
)
def validate_base_tool(base: dict[str, Any]) -> dict[str, Any]:
    """Validate a base configuration without writing it."""
    vr = _validate_base_impl(base)
    return {
        "valid": vr.valid,
        "errors": vr.errors,
        "warnings": vr.warnings,
    }
