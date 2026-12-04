# SPDX-FileCopyrightText: 2026 Rob Fischer
# SPDX-License-Identifier: Apache-2.0

"""The vault carve bulk-sweep driver."""

from __future__ import annotations

import logging
from dataclasses import asdict, dataclass, field
from typing import TYPE_CHECKING, Any

from vault_mcp.carve_policy import DEFAULT_SCOPE_POLICY, ScopePolicy

log = logging.getLogger(__name__)

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable


@dataclass(frozen=True)
class PreflightResult:
    """Whether the sweep may proceed, and why not when it may not."""

    ok: bool
    error: str | None = None
    detail: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serialize the pre-flight verdict to a plain dict."""
        return {"ok": self.ok, "error": self.error, "detail": self.detail}


def carve_preflight(
    *,
    hades_url: str,
    calliope_check: Callable[[], bool] | None = None,
) -> PreflightResult:
    """Refuse the sweep unless Calliope is the wired write target."""
    if not hades_url.strip():
        return PreflightResult(
            ok=False,
            error="hades_url_unset",
            detail=(
                "HADES_URL is unset — the dissolve leg would fall back to the "
                "retired phdb /write/document (404) and halt mid-sweep. "
                "Refusing the bulk carve until Calliope is the wired target."
            ),
        )
    if calliope_check is not None:
        try:
            if not calliope_check():
                return PreflightResult(
                    ok=False,
                    error="calliope_unreachable",
                    detail="Calliope doc verbs did not answer the pre-flight smoke.",
                )
        except Exception as exc:
            log.exception("Calliope pre-flight smoke raised")
            return PreflightResult(
                ok=False,
                error="calliope_unreachable",
                detail=f"Calliope pre-flight smoke raised: {exc}",
            )
    return PreflightResult(ok=True)


@dataclass(frozen=True)
class CarveFileResult:
    """The outcome for one file in the sweep."""

    path: str
    pillar: str
    action: str
    reason: str
    detail: str | None = None


@dataclass
class CarveReport:
    """The structured sweep report."""

    dry_run: bool
    preflight: dict[str, Any]
    scanned: int = 0
    selected: int = 0
    dissolved: int = 0
    skipped: int = 0
    failed: int = 0
    open_decisions: tuple[str, ...] = ()
    files: list[CarveFileResult] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        """Serialize the sweep report to a plain dict (the MCP result)."""
        return {
            "ok": bool(self.preflight.get("ok")),
            "dry_run": self.dry_run,
            "preflight": self.preflight,
            "scanned": self.scanned,
            "selected": self.selected,
            "dissolved": self.dissolved,
            "skipped": self.skipped,
            "failed": self.failed,
            "open_decisions": list(self.open_decisions),
            "files": [asdict(f) for f in self.files],
        }


def bulk_carve(
    *,
    list_files: Callable[[], Iterable[str]],
    dissolve_one: Callable[[str], dict[str, Any]],
    policy: ScopePolicy = DEFAULT_SCOPE_POLICY,
    dry_run: bool = True,
    preflight: PreflightResult | None = None,
    limit: int | None = None,
) -> CarveReport:
    """Sweep the vault under ``policy``; write->verify->delete each dissolvable file."""
    pf = preflight if preflight is not None else PreflightResult(ok=True)
    report = CarveReport(
        dry_run=dry_run,
        preflight=pf.to_dict(),
        open_decisions=policy.open_decisions,
    )
    if not pf.ok:
        return report

    acted = 0
    for path in list_files():
        report.scanned += 1
        decision = policy.classify(path)
        if not decision.dissolve:
            report.skipped += 1
            report.files.append(
                CarveFileResult(
                    path=decision.path,
                    pillar=decision.pillar,
                    action="skipped",
                    reason=decision.reason,
                )
            )
            continue

        if limit is not None and acted >= limit:
            report.skipped += 1
            report.files.append(
                CarveFileResult(
                    path=decision.path,
                    pillar=decision.pillar,
                    action="skipped",
                    reason="limit-reached",
                )
            )
            continue

        if dry_run:
            acted += 1
            report.selected += 1
            report.files.append(
                CarveFileResult(
                    path=decision.path,
                    pillar=decision.pillar,
                    action="would-dissolve",
                    reason=decision.reason,
                )
            )
            continue

        acted += 1
        try:
            res = dissolve_one(decision.path)
        except Exception as exc:
            log.exception("Carve driver failed on %s", decision.path)
            report.failed += 1
            report.files.append(
                CarveFileResult(
                    path=decision.path,
                    pillar=decision.pillar,
                    action="failed",
                    reason="dissolve-raised",
                    detail=str(exc),
                )
            )
            continue
        if res.get("ok"):
            report.selected += 1
            report.dissolved += 1
            report.files.append(
                CarveFileResult(
                    path=decision.path,
                    pillar=decision.pillar,
                    action="dissolved",
                    reason=decision.reason,
                )
            )
        else:
            report.failed += 1
            report.files.append(
                CarveFileResult(
                    path=decision.path,
                    pillar=decision.pillar,
                    action="failed",
                    reason=str(res.get("error", "dissolve-failed")),
                    detail=str(res.get("stage") or res.get("detail") or ""),
                )
            )
    return report


def documents_to_waves(
    documents: Iterable[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Project Calliope ``documents`` rows into the dissolution-wave view."""
    waves: list[dict[str, Any]] = []
    for doc in documents:
        waves.append(
            {
                "id": doc.get("id"),
                "source_path": doc.get("source_path"),
                "schema_type": doc.get("schema_type"),
                "target_schemas": [doc.get("schema_type") or "DigitalDocument"],
                "target_tables": ["documents"],
                "dissolved_at": doc.get("created_at"),
                "linked_files": 1,
            }
        )
    return waves
