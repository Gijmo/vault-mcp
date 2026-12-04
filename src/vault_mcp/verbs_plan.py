# SPDX-FileCopyrightText: 2026 Rob Fischer
#
# SPDX-License-Identifier: Apache-2.0

"""Plan freshness — the stored-copy sweep and its helpers."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from vault_mcp import server
from vault_mcp.server import mcp

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

    from vault_mcp.plan_freshness import PlanSweepReport, StoredCopy

_PLAN_CLOCKS: dict[str, str] = {}


def _plan_md_paths(directory: str) -> Iterator[str]:
    """Yield vault-relative POSIX paths of every ``.md`` under *directory*."""
    root = server.VAULT_PATH.resolve()
    base = (root / directory).resolve()
    if not base.is_dir():
        return
    if not base.is_relative_to(root):
        return
    for p in sorted(base.rglob("*.md")):
        yield p.relative_to(root).as_posix()


def _read_stored_copy(source_path: str) -> StoredCopy | None:
    """Newest stored copy for *source_path*, as the freshness engine's projection."""
    from vault_mcp.hades_client import read_document_by_source_path
    from vault_mcp.plan_freshness import StoredCopy

    res = read_document_by_source_path(
        source_path, url=f"{server.HADES_URL}/", token=server.HADES_TOKEN
    )
    if res.get("ok") is False:
        raise RuntimeError(str(res.get("error", "read_documents failed")))
    docs = res.get("documents") or []
    if not docs:
        return None
    newest = docs[0]
    body = newest.get("body_text") or ""
    stored_mtime = newest.get("mtime")
    return StoredCopy(
        source_path=source_path,
        raw_hash=str(newest.get("raw_hash") or ""),
        body_bytes=len(body.encode("utf-8")),
        mtime=str(stored_mtime) if stored_mtime else None,
    )


def _build_plan_payload(source_path: str, raw_text: str) -> dict[str, Any]:
    """Build the ``write_document`` payload for one plan."""
    from vault_mcp.parsers import parse_frontmatter, strip_frontmatter
    from vault_mcp.plan_freshness import file_mtime_iso
    from vault_mcp.translator import DOC_ENDPOINT, note_to_payloads

    frontmatter = parse_frontmatter(raw_text)
    body = strip_frontmatter(raw_text)
    file_path = str(server.VAULT_PATH.resolve() / source_path)
    payloads = note_to_payloads(
        frontmatter,
        body,
        source_path,
        file_path=file_path,
        source_mtime=file_mtime_iso(file_path),
    )
    doc: object = next((p["payload"] for p in payloads if p["endpoint"] == DOC_ENDPOINT), None)
    if doc is None:
        msg = f"{source_path} does not translate to a document payload"
        raise ValueError(msg)
    if not isinstance(doc, dict):
        msg = f"{source_path}: expected a mapping document payload, got {type(doc).__name__}"
        raise TypeError(msg)
    return doc


@mcp.tool(
    description="Report drift between vault master-plans and their Calliope copies, which freeze at first write because the store is insert-only. refresh=True repairs it; never destructive."
)
def plan_freshness(
    refresh: bool = False,
    directory: str = "System/Pantheon/WBS",
    source_path: str | None = None,
    include_missing: bool = False,
    backfill: bool = False,
    limit: int | None = None,
) -> dict[str, Any]:
    """Report (and optionally repair) drift between vault plans and their stored copies."""
    return _plan_sweep(
        refresh=refresh,
        directory=directory,
        source_path=source_path,
        include_missing=include_missing,
        backfill=backfill,
        limit=limit,
    ).to_dict()


def _plan_sweep(
    *,
    refresh: bool = False,
    directory: str = "System/Pantheon/WBS",
    source_path: str | None = None,
    include_missing: bool = False,
    backfill: bool = False,
    cheap_gate: bool = False,
    limit: int | None = None,
) -> PlanSweepReport:
    """Configure and run one sweep — shared by the verb and F4's reconcile."""
    from vault_mcp.carve import carve_preflight
    from vault_mcp.hades_client import write_document
    from vault_mcp.plan_freshness import is_probably_stale, sweep_plans

    pf = carve_preflight(hades_url=server.HADES_URL)

    def _list(d: str) -> Iterator[str]:
        if source_path is not None:
            yield source_path
        else:
            yield from _plan_md_paths(d)

    def _read_vault(p: str) -> str:
        return (server.VAULT_PATH.resolve() / p).read_text(encoding="utf-8")

    def _write(payload: dict[str, Any]) -> dict[str, Any]:
        return write_document(payload, url=f"{server.HADES_URL}/", token=server.HADES_TOKEN)

    root = str(server.VAULT_PATH.resolve())

    def _gate(p: str) -> bool:
        if p not in _PLAN_CLOCKS:
            return True
        return is_probably_stale(p, vault_root=root, stored_mtime=_PLAN_CLOCKS[p])

    gate: Callable[[str], bool] | None = _gate if cheap_gate else None

    report = sweep_plans(
        list_files=_list,
        read_vault=_read_vault,
        read_stored=_read_stored_copy,
        build_payload=_build_plan_payload,
        write_stored=_write,
        directory=directory,
        refresh=refresh,
        include_missing=include_missing,
        backfill=backfill,
        cheap_gate=gate,
        limit=limit,
        preflight=pf.to_dict(),
    )
    for rec in report.records:
        if not rec.gated and rec.stored_mtime is not None:
            _PLAN_CLOCKS[rec.source_path] = rec.stored_mtime
        elif rec.refreshed or rec.backfilled:
            _PLAN_CLOCKS.pop(rec.source_path, None)
    return report


def _read_dissolved_row(table: str, row_id: int) -> dict[str, Any]:
    """Read a dissolved row for materialize — from Calliope, not the dead phdb (C6)."""
    if table == "documents" and server.HADES_URL:
        from vault_mcp.hades_client import read_document
        from vault_mcp.translator import calliope_document_to_row

        res = read_document(row_id, url=f"{server.HADES_URL}/", token=server.HADES_TOKEN)
        if res.get("ok") is False:
            return {
                "ok": False,
                "error": "calliope_read_failed",
                "detail": str(res.get("error")),
            }
        docs = res.get("documents") or []
        if not docs:
            return {
                "ok": False,
                "error": "row_not_found",
                "detail": f"documents#{row_id} (Calliope)",
            }
        return {
            "ok": True,
            "row": calliope_document_to_row(docs[0]),
            "paired_body": None,
        }

    import httpx

    try:
        resp = httpx.get(
            f"{server.PHDB_HTTP_URL}/read/{table}",
            params={"id": row_id},
            timeout=30.0,
        )
    except httpx.HTTPError as e:
        return {"ok": False, "error": f"phdb unreachable: {e}"}
    if resp.status_code == 404:
        return {
            "ok": False,
            "error": "row_not_found",
            "detail": f"{table}#{row_id}",
        }
    if resp.status_code != 200:
        return {
            "ok": False,
            "error": f"phdb HTTP {resp.status_code}",
            "detail": resp.text,
        }
    data = resp.json()
    return {
        "ok": True,
        "row": data.get("row") or {},
        "paired_body": data.get("paired_body"),
    }
