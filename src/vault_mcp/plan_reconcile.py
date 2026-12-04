# SPDX-FileCopyrightText: 2026 Rob Fischer
#
# SPDX-License-Identifier: Apache-2.0

"""The automatic re-dissolve trigger (F4)."""

from __future__ import annotations

import logging
import os
import threading
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Callable

    from vault_mcp.plan_freshness import PlanSweepReport

log = logging.getLogger(__name__)

DEFAULT_INTERVAL_SECONDS = 900

MAX_BACKOFF_SECONDS = 6 * 3600


def backoff_delay(every: int, failures: int, cap: int = MAX_BACKOFF_SECONDS) -> int:
    """Seconds to wait before the next pass after *failures* auth refusals."""
    if failures <= 0:
        return every
    return min(every << failures, max(cap, every))


def reconcile_interval(env: dict[str, str] | None = None) -> int:
    """Resolve the reconcile interval from the environment."""
    src = os.environ if env is None else env
    raw = src.get("VAULT_MCP_PLAN_RECONCILE_SECONDS", "")
    try:
        val = int(raw)
    except ValueError:
        return DEFAULT_INTERVAL_SECONDS
    return val if val > 0 else DEFAULT_INTERVAL_SECONDS


def reconcile_enabled(env: dict[str, str] | None = None) -> bool:
    """Is the automatic reconcile on? Default yes; ``0``/``false`` disables."""
    src = os.environ if env is None else env
    raw = src.get("VAULT_MCP_PLAN_RECONCILE", "").strip().lower()
    return raw not in {"0", "false", "no", "off"}


def reconcile_once(
    sweep: Callable[[], PlanSweepReport],
    *,
    now: str | None = None,
) -> dict[str, Any]:
    """Run one reconcile pass and report what it did — observably."""
    try:
        report = sweep()
    except Exception as exc:
        log.exception("plan-reconcile: pass failed")
        return {"ok": False, "error": str(exc), "refreshed": 0, "at": now}

    if report.aborted_auth:
        return {
            "ok": False,
            "auth_refused": True,
            "error": report.aborted_auth,
            "at": now,
            "scanned": report.scanned,
            "refreshed": 0,
        }

    refreshed = [r for r in report.records if r.refreshed]
    errored = [r for r in report.records if r.error]

    if refreshed:
        for r in refreshed:
            log.info(
                "plan-reconcile: re-dissolved %s (%+d bytes)",
                r.source_path,
                r.delta_bytes,
            )
    else:
        log.debug("plan-reconcile: no change (%d plans checked)", report.scanned)
    for r in errored:
        log.warning("plan-reconcile: %s failed: %s", r.source_path, r.error)

    return {
        "ok": True,
        "at": now,
        "scanned": report.scanned,
        "refreshed": len(refreshed),
        "errors": len(errored),
        "plans": [r.source_path for r in refreshed],
    }


def start_plan_reconcile(
    sweep: Callable[[], PlanSweepReport],
    *,
    interval: int | None = None,
    enabled: bool | None = None,
) -> threading.Thread | None:
    """Start the background reconcile loop; ``None`` when disabled."""
    on = reconcile_enabled() if enabled is None else enabled
    if not on:
        log.info("plan-reconcile: disabled by environment")
        return None

    every = interval if interval is not None else reconcile_interval()
    stop = threading.Event()

    def _loop() -> None:
        failures = 0
        wait = every
        while not stop.wait(wait):
            out = reconcile_once(sweep)
            if out.get("auth_refused"):
                if failures == 0:
                    log.warning(
                        "plan-reconcile: gateway refused this caller (%s); "
                        "backing off exponentially (cap %ds) until a call "
                        "succeeds. Set VAULT_MCP_PLAN_RECONCILE=0 to stop it.",
                        out.get("error"),
                        MAX_BACKOFF_SECONDS,
                    )
                failures += 1
            elif failures:
                log.info(
                    "plan-reconcile: gateway accepted the caller again after %d refused pass(es)",
                    failures,
                )
                failures = 0
            wait = backoff_delay(every, failures)

    thread = threading.Thread(target=_loop, name="plan-reconcile", daemon=True)
    thread.start()
    log.info("plan-reconcile: started, every %ds", every)
    return thread
