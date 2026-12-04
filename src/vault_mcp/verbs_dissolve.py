# SPDX-FileCopyrightText: 2026 Rob Fischer
#
# SPDX-License-Identifier: Apache-2.0

"""Dissolve and dissolve-sweep — the vault-carve write verbs."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from vault_mcp import server
from vault_mcp.phdb_client import _phdb_post
from vault_mcp.server import mcp

if TYPE_CHECKING:
    from collections.abc import Iterator


@mcp.tool(
    description="Carve one vault note into Calliope and delete the original: write, verify, declare the wave, delete. Idempotent, and a failure never deletes the file."
)
def dissolve(
    path: str,
    plan_slug: str,
    rationale: str,
    declared_by: str = "code",
    repo: str = "vault",
) -> dict[str, Any]:
    """Dissolve a vault note into phdb and remove the original (VDV F3)."""
    from vault_mcp.lifecycle_verbs import dissolve_note

    abs_path = (server.VAULT_PATH / path).resolve()
    try:
        abs_path.relative_to(server.VAULT_PATH.resolve())
    except ValueError:
        return {"ok": False, "error": "outside_vault", "detail": path}
    if not abs_path.is_file():
        return {"ok": False, "error": "not_found", "detail": str(abs_path)}

    raw_text = abs_path.read_text(encoding="utf-8")
    res = dissolve_note(
        source_path=str(abs_path),
        raw_text=raw_text,
        file_path=abs_path.name,
        vault_rel_path=path,
        plan_slug=plan_slug,
        rationale=rationale,
        post=_phdb_post,
        delete_file=abs_path.unlink,
        declared_by=declared_by,
        repo=repo,
    )
    if res.get("ok"):
        committer = server._get_committer()
        committer.begin_write()
        try:
            res["commit_sha"] = committer.commit_paths(
                [path], f"vault: dissolve {path}", wait_for_create=False
            )
        finally:
            committer.end_write()
        res["dirs_pruned"] = server._prune_empty_parents(abs_path, server.VAULT_PATH)
    return res


def _vault_md_paths() -> Iterator[str]:
    """Yield vault-relative POSIX paths of every ``.md`` in the vault."""
    root = server.VAULT_PATH.resolve()
    for p in sorted(root.rglob("*.md")):
        yield p.relative_to(root).as_posix()


@mcp.tool(
    description="Bulk-carve the vault into Calliope under the scope policy. Dry-run by default; a live sweep deletes every dissolvable file and also demands confirm='DISSOLVE'."
)
def dissolve_sweep(
    dry_run: bool = True,
    limit: int | None = None,
    confirm: str = "",
) -> dict[str, Any]:
    """Bulk-carve the vault into Calliope under the scope policy (C6)."""
    from vault_mcp.carve import bulk_carve, carve_preflight
    from vault_mcp.carve_policy import DEFAULT_SCOPE_POLICY

    pf = carve_preflight(hades_url=server.HADES_URL)
    if not pf.ok:
        return bulk_carve(
            list_files=_vault_md_paths,
            dissolve_one=lambda _p: {"ok": False, "error": "preflight"},
            policy=DEFAULT_SCOPE_POLICY,
            dry_run=dry_run,
            preflight=pf,
            limit=limit,
        ).to_dict()

    if not dry_run and confirm != "DISSOLVE":
        return {
            "ok": False,
            "error": "confirm_required",
            "detail": (
                "A live sweep DELETES vault files after writing them to "
                "Calliope. Re-run with dry_run=False and confirm='DISSOLVE'."
            ),
        }

    def _dissolve_one(rel_path: str) -> dict[str, Any]:
        result: dict[str, Any] = dissolve(
            path=rel_path,
            plan_slug="vault-carve",
            rationale="C6 bulk vault carve into Calliope",
        )
        return result

    report = bulk_carve(
        list_files=_vault_md_paths,
        dissolve_one=_dissolve_one,
        policy=DEFAULT_SCOPE_POLICY,
        dry_run=dry_run,
        preflight=pf,
        limit=limit,
    )
    return report.to_dict()
