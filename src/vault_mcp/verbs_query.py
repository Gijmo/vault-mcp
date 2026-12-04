# SPDX-FileCopyrightText: 2026 Rob Fischer
#
# SPDX-License-Identifier: Apache-2.0

"""The query, graph and governance verb surface — 13 read-side verbs."""

from __future__ import annotations

from typing import Any

from vault_mcp import server
from vault_mcp.index import VaultIndex
from vault_mcp.server import mcp


@mcp.tool(
    description="Find notes whose frontmatter matches every given key=value (a list field matches on membership), optionally under a path prefix. The frontmatter query surface."
)
def find_notes_by_frontmatter(
    filters: dict[str, str],
    scope: str | None = None,
) -> dict[str, Any]:
    """Find notes whose frontmatter fields match all given key-value pairs."""
    results = server._get_index().find_notes_by_frontmatter(filters, scope=scope)
    return {"count": len(results), "results": results}


@mcp.tool(
    description="Find notes by a glob over filename stems, e.g. '2026-05-*-handoff*', optionally under a path prefix. Use when you know part of a name but not the path."
)
def find_by_filename(
    pattern: str,
    scope: str | None = None,
) -> dict[str, Any]:
    """Find notes by filename glob pattern."""
    results = server._get_index().find_by_filename(pattern, scope=scope)
    return {"count": len(results), "results": results}


@mcp.tool(
    description="List notes modified since an ISO-8601 date, newest first, optionally under a path prefix. Use to pick up where the vault was last touched."
)
def recent_edits(
    since: str,
    scope: str | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    """List recently modified notes, sorted newest-first."""
    results = server._get_index().recent_edits(since, scope=scope, limit=limit)
    return {"count": len(results), "results": results}


@mcp.tool(
    description="Read one note's frontmatter, body and resolved outbound links, addressed by wikilink stem ('AGENTS') or vault-relative path. The default way to open a note."
)
def read_note(
    stem_or_path: str,
) -> dict[str, Any]:
    """Read a note's frontmatter and body by wikilink stem or vault-relative path."""
    return server._get_index().read_note(stem_or_path)


@mcp.tool(
    description="Force a full vault index rebuild from disk. Only when results look stale - the index already refreshes on a TTL and on a file watcher."
)
def reindex() -> dict[str, Any]:
    """Force a full vault index rebuild."""
    return server._get_index().reindex()


_AUDIT_IGNORES_REL = "System/Tools/Skills/vault-propagation/audit-ignores.md"


@mcp.tool(
    description="List every note pointing at a stem, by wikilink or `up:` frontmatter. Check it before moving or dissolving a note, to see what would break."
)
def backlinks_to(stem: str) -> dict[str, Any]:
    """Find all notes that link to a given note (by wikilink or `up:` frontmatter)."""
    results = server._get_index().backlinks_to(stem)
    return {"stem": stem, "count": len(results), "results": results}


@mcp.tool(
    description="List the wikilinks in one note's body, each resolved to a path or flagged ambiguous/unresolved. Image embeds are excluded unless asked for."
)
def outbound_links(
    stem: str,
    include_image_embeds: bool = False,
) -> dict[str, Any]:
    """List all wikilinks from a note's body."""
    results = server._get_index().outbound_links(stem, include_image_embeds=include_image_embeds)
    return {"stem": stem, "count": len(results), "results": results}


@mcp.tool(
    description="Find notes with no inbound link and no `up:` - the ones nothing reaches. Honors the audit-ignores exemptions; optionally scoped to a path prefix."
)
def find_orphans(scope: str | None = None) -> dict[str, Any]:
    """Find notes with no inbound links and no `up:` frontmatter."""
    idx = server._get_index()
    ignores_path = server.VAULT_PATH / _AUDIT_IGNORES_REL
    exempt = VaultIndex.parse_audit_ignores(ignores_path)
    results = idx.find_orphans(scope=scope, exempt_prefixes=exempt)
    return {"count": len(results), "results": results}


@mcp.tool(
    description="Find wikilinks and `up:` values pointing at notes that do not exist - the stale references left behind by moves, renames and dissolutions."
)
def find_dangling_links(scope: str | None = None) -> dict[str, Any]:
    """Find wikilinks and ``up:`` values that point at non-existent notes."""
    idx = server._get_index()
    results = idx.find_dangling_links(scope=scope)
    return {"count": len(results), "results": results}


_TAGS_GLOSSARY_REL = "System/Tags Glossary.md"


@mcp.tool(
    description="Find body #tags that are not in the closed Tags Glossary - the compliance check before adding tags, or when auditing a pillar."
)
def tag_glossary_check() -> dict[str, Any]:
    """Find body #tags not in the Tags Glossary."""
    idx = server._get_index()
    glossary_path = server.VAULT_PATH / _TAGS_GLOSSARY_REL
    results = idx.tag_glossary_check(glossary_path)
    return {"files_with_violations": len(results), "results": results}


@mcp.tool(
    description="Every tag in the vault with counts, read from the index rather than Obsidian, so it works headless. Use vault_tags for Obsidian's live hierarchical counts instead."
)
def all_tags(include_body: bool = True) -> dict[str, Any]:
    """Get all tags in the vault with counts (parser-backed, no Obsidian needed)."""
    results = server._get_index().all_tags(include_body=include_body)
    return {"count": len(results), "tags": results}


@mcp.tool(
    description="Aggregate vault statistics - counts by @type, top tags, edit volume by ISO week, last index rebuild. The orientation call for an unfamiliar vault."
)
def vault_stats() -> dict[str, Any]:
    """Aggregate vault statistics."""
    idx = server._get_index()
    stats = idx.vault_stats()
    stats["last_indexed_at"] = idx.last_indexed_at
    stats["watcher_active"] = idx._watcher_active
    return stats
