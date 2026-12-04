# SPDX-FileCopyrightText: 2026 Rob Fischer
#
# SPDX-License-Identifier: Apache-2.0

"""Plan freshness — the one-directional vault → store refresh (F1)."""

from __future__ import annotations

import logging
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from hashlib import sha256
from pathlib import Path
from typing import TYPE_CHECKING, Any

log = logging.getLogger(__name__)

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable

DEFAULT_PLAN_DIRECTORY = "System/Pantheon/WBS"

_STAT_ERRORS = (OSError, ValueError)

_AUTH_REFUSAL_MARKERS = (
    "unmapped_subject",
    "unmapped subject",
    "not permitted",
    "denied",
    "unauthorized",
    "forbidden",
    "http 401",
    "http 403",
)


def is_auth_refusal(error: str | None) -> bool:
    """Whether *error* is the gateway refusing this caller (not one plan)."""
    low = (error or "").lower()
    return any(m in low for m in _AUTH_REFUSAL_MARKERS)


class PlanDriftState(StrEnum):
    """The closed set of per-plan outcomes (FR-008)."""

    CURRENT = "current"
    DRIFTED = "drifted"
    MISSING = "missing"
    ORPHANED = "orphaned"
    ERROR = "error"


def body_hash(body: str) -> str:
    """Hash a stripped body the way the store does — sha256 over UTF-8."""
    return sha256(body.encode("utf-8")).hexdigest()


def file_mtime_iso(path: str | Path) -> str | None:
    """Read the source file's modification time as ISO-8601 UTC (F2)."""
    if not path:
        return None
    try:
        ts = Path(path).stat().st_mtime
    except _STAT_ERRORS:
        return None
    return datetime.fromtimestamp(ts, tz=UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


@dataclass(frozen=True)
class StoredCopy:
    """The minimal projection of a stored document the engine needs."""

    source_path: str
    raw_hash: str
    body_bytes: int | None = None
    mtime: str | None = None


@dataclass(frozen=True)
class PlanDriftRecord:
    """One plan's comparison outcome."""

    source_path: str
    state: PlanDriftState
    vault_bytes: int | None = None
    stored_bytes: int | None = None
    delta_bytes: int = 0
    vault_hash: str | None = None
    stored_hash: str | None = None
    vault_file_bytes: int | None = None
    stored_mtime: str | None = None
    refreshed: bool = False
    backfilled: bool = False
    gated: bool = False
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serialize, with the enum flattened to its string value."""
        d = asdict(self)
        d["state"] = self.state.value
        return d


@dataclass
class PlanSweepReport:
    """The structured sweep report (the MCP result)."""

    dry_run: bool
    directory: str
    records: list[PlanDriftRecord] = field(default_factory=list)
    preflight: dict[str, Any] | None = None
    aborted_auth: str | None = None

    @property
    def scanned(self) -> int:
        """How many plans were considered."""
        return len(self.records)

    @property
    def refreshed(self) -> int:
        """How many stored versions this run wrote."""
        return sum(1 for r in self.records if r.refreshed)

    @property
    def backfilled(self) -> int:
        """How many stored copies had provenance reconciled without a new body."""
        return sum(1 for r in self.records if r.backfilled)

    @property
    def counts(self) -> dict[str, int]:
        """Per-state totals, derived from ``records`` — one source of truth."""
        out = {s.value: 0 for s in PlanDriftState}
        for r in self.records:
            out[r.state.value] += 1
        return out

    def to_dict(self) -> dict[str, Any]:
        """Serialize the sweep report to a plain dict."""
        return {
            "ok": self.preflight is None or bool(self.preflight.get("ok")),
            "dry_run": self.dry_run,
            "directory": self.directory,
            "scanned": self.scanned,
            "refreshed": self.refreshed,
            "backfilled": self.backfilled,
            "counts": self.counts,
            **({"preflight": self.preflight} if self.preflight else {}),
            **({"aborted_auth": self.aborted_auth} if self.aborted_auth else {}),
            "records": [r.to_dict() for r in self.records],
        }


def parse_instant(text: str | None) -> datetime | None:
    """Parse an ISO-8601 / RFC3339 time to an aware datetime, or ``None``."""
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.strip())
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)


def is_probably_stale(
    source_path: str,
    *,
    vault_root: str,
    stored_mtime: str | None,
) -> bool:
    """Decide cheaply whether a plan may be stale (F4) — one comparison."""
    if stored_mtime is None:
        return True
    disk = file_mtime_iso(f"{vault_root}/{source_path}")
    if disk is None:
        return True
    disk_at = parse_instant(disk)
    stored_at = parse_instant(stored_mtime)
    if disk_at is None or stored_at is None:
        return True
    return disk_at > stored_at


def compare_plan(
    source_path: str,
    *,
    vault_text: str | None,
    stored: StoredCopy | None,
) -> PlanDriftRecord:
    """Compare one plan's vault body against its stored copy."""
    from vault_mcp.parsers import strip_frontmatter

    if vault_text is None:
        if stored is None:
            return PlanDriftRecord(
                source_path=source_path,
                state=PlanDriftState.ERROR,
                error="neither a vault file nor a stored copy exists",
            )
        return PlanDriftRecord(
            source_path=source_path,
            state=PlanDriftState.ORPHANED,
            stored_bytes=stored.body_bytes,
            stored_hash=stored.raw_hash,
            stored_mtime=stored.mtime,
        )

    body = strip_frontmatter(vault_text)
    vault_bytes = len(body.encode("utf-8"))
    vault_file_bytes = len(vault_text.encode("utf-8"))
    vhash = body_hash(body)

    if stored is None:
        return PlanDriftRecord(
            source_path=source_path,
            state=PlanDriftState.MISSING,
            vault_bytes=vault_bytes,
            vault_hash=vhash,
            vault_file_bytes=vault_file_bytes,
        )

    if stored.raw_hash == vhash:
        state = PlanDriftState.CURRENT
        delta = 0
    else:
        state = PlanDriftState.DRIFTED
        delta = vault_bytes - stored.body_bytes if stored.body_bytes is not None else 0

    return PlanDriftRecord(
        source_path=source_path,
        state=state,
        vault_bytes=vault_bytes,
        stored_bytes=stored.body_bytes,
        delta_bytes=delta,
        vault_hash=vhash,
        stored_hash=stored.raw_hash,
        stored_mtime=stored.mtime,
        vault_file_bytes=vault_file_bytes,
    )


def sweep_plans(
    *,
    list_files: Callable[[str], Iterable[str]],
    read_vault: Callable[[str], str],
    read_stored: Callable[[str], StoredCopy | None],
    build_payload: Callable[[str, str], dict[str, Any]],
    write_stored: Callable[[dict[str, Any]], dict[str, Any]],
    directory: str = DEFAULT_PLAN_DIRECTORY,
    refresh: bool = False,
    include_missing: bool = False,
    backfill: bool = False,
    cheap_gate: Callable[[str], bool] | None = None,
    limit: int | None = None,
    preflight: dict[str, Any] | None = None,
) -> PlanSweepReport:
    """Compare every plan under *directory*; optionally refresh the stale ones."""
    report = PlanSweepReport(
        dry_run=not (refresh or backfill),
        directory=directory,
        preflight=preflight,
    )
    if preflight is not None and not preflight.get("ok"):
        return report

    acted = 0
    for source_path in list_files(directory):
        if limit is not None and acted >= limit:
            break
        acted += 1
        try:
            raw = read_vault(source_path)
        except Exception as exc:
            log.exception("vault read failed for %s", source_path)
            report.records.append(
                PlanDriftRecord(
                    source_path=source_path,
                    state=PlanDriftState.ERROR,
                    error=f"vault read failed: {exc}",
                )
            )
            continue

        if cheap_gate is not None and not cheap_gate(source_path):
            report.records.append(
                PlanDriftRecord(
                    source_path=source_path,
                    state=PlanDriftState.CURRENT,
                    gated=True,
                )
            )
            continue

        try:
            stored = read_stored(source_path)
        except Exception as exc:
            if not is_auth_refusal(str(exc)):
                log.exception("store read failed for %s", source_path)
            report.records.append(
                PlanDriftRecord(
                    source_path=source_path,
                    state=PlanDriftState.ERROR,
                    error=f"store read failed: {exc}",
                )
            )
            if is_auth_refusal(str(exc)):
                report.aborted_auth = str(exc)
                break
            continue

        record = compare_plan(source_path, vault_text=raw, stored=stored)

        writable = {PlanDriftState.DRIFTED}
        if include_missing:
            writable.add(PlanDriftState.MISSING)
        if refresh and record.state in writable:
            record = _refresh_one(
                record,
                raw=raw,
                build_payload=build_payload,
                write_stored=write_stored,
            )
        elif backfill and record.state is PlanDriftState.CURRENT:
            record = _backfill_one(
                record,
                raw=raw,
                build_payload=build_payload,
                write_stored=write_stored,
            )

        report.records.append(record)
        if is_auth_refusal(record.error):
            report.aborted_auth = record.error
            break

    return report


def _refresh_one(
    record: PlanDriftRecord,
    *,
    raw: str,
    build_payload: Callable[[str, str], dict[str, Any]],
    write_stored: Callable[[dict[str, Any]], dict[str, Any]],
) -> PlanDriftRecord:
    """Write one plan's current bytes to the store; never touches the vault."""
    from dataclasses import replace

    try:
        payload = build_payload(record.source_path, raw)
        result = write_stored(payload)
    except Exception as exc:
        log.exception("store write raised for %s", record.source_path)
        return replace(
            record,
            state=PlanDriftState.ERROR,
            error=f"store write raised: {exc}",
        )

    if not result.get("ok"):
        return replace(
            record,
            state=PlanDriftState.ERROR,
            error=f"store write failed: {result.get('error', 'unknown')}",
        )

    return replace(
        record,
        state=PlanDriftState.CURRENT,
        stored_bytes=record.vault_bytes,
        stored_hash=record.vault_hash,
        delta_bytes=0,
        refreshed=True,
    )


def _backfill_one(
    record: PlanDriftRecord,
    *,
    raw: str,
    build_payload: Callable[[str, str], dict[str, Any]],
    write_stored: Callable[[dict[str, Any]], dict[str, Any]],
) -> PlanDriftRecord:
    """Reconcile one CURRENT plan's stored provenance (F2) — no new body."""
    from dataclasses import replace

    try:
        result = write_stored(build_payload(record.source_path, raw))
    except Exception as exc:
        log.exception("backfill raised for %s", record.source_path)
        return replace(record, state=PlanDriftState.ERROR, error=f"backfill raised: {exc}")

    if not result.get("ok"):
        return replace(
            record,
            state=PlanDriftState.ERROR,
            error=f"backfill failed: {result.get('error', 'unknown')}",
        )

    return replace(record, backfilled=True)
