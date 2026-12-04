#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Rob Fischer
#
# SPDX-License-Identifier: Apache-2.0

"""MCP server for vault-mcp."""

from __future__ import annotations

import logging
import os
import sys
import threading
from pathlib import Path
from typing import TYPE_CHECKING, Any

from mcp.server.mcpserver import MCPServer

if TYPE_CHECKING:
    from vault_mcp.compute import ComputeReceiver
    from vault_mcp.gate import ConventionGate
    from vault_mcp.gitops import GitCommitter
    from vault_mcp.lifecycle import Materializer
    from vault_mcp.rest_client import ObsidianRESTClient
    from vault_mcp.subscriptions import SubscriptionManager

from vault_mcp.index import VaultIndex
from vault_mcp.rest_client import DEFAULT_REST_URL

log = logging.getLogger(__name__)


def _resolve_vault_path() -> Path:
    if p := os.environ.get("VAULT_MCP_PATH"):
        return Path(p).resolve()
    if p := os.environ.get("OBSIDIAN_VAULT_PATH"):
        return Path(p).resolve()
    cursor = Path(__file__).resolve().parent
    while cursor != cursor.parent:
        if (cursor / ".obsidian").is_dir():
            return cursor
        cursor = cursor.parent
    raise FileNotFoundError(
        "Could not locate an Obsidian vault. Set VAULT_MCP_PATH or OBSIDIAN_VAULT_PATH env var."
    )


VAULT_PATH = _resolve_vault_path()
TTL_SECONDS = int(os.environ.get("VAULT_MCP_TTL_SECONDS", "300"))
WATCH_ENABLED = os.environ.get("VAULT_MCP_WATCH", "1") != "0"

REST_DISABLE = os.environ.get("VAULT_MCP_REST_DISABLE", "0") == "1"
REST_URL = os.environ.get("VAULT_MCP_REST_URL", DEFAULT_REST_URL)
REST_KEY_PATH = os.environ.get(
    "VAULT_MCP_REST_KEY_PATH",
    "",
)
REST_KEY = os.environ.get("VAULT_MCP_REST_KEY", "")


_active_sessions: set[Any] = set()


_sub_manager: SubscriptionManager | None = None


def _get_sub_manager() -> SubscriptionManager:
    from vault_mcp.subscriptions import SubscriptionManager

    global _sub_manager
    if _sub_manager is None:
        _sub_manager = SubscriptionManager(mcp)
        _get_index().on_invalidate.append(_sub_manager.on_file_invalidated)
    return _sub_manager


_index: VaultIndex | None = None
_observer = None


def _get_index() -> VaultIndex:
    global _index, _observer
    if _index is None:
        _index = VaultIndex(VAULT_PATH, ttl_seconds=TTL_SECONDS)
        if WATCH_ENABLED:
            from vault_mcp.watcher import start_watcher

            _index.enable_watcher()
            _observer = start_watcher(_index)
        _start_plan_reconcile_once()
    return _index


_plan_reconcile_thread: object | None = None


def _start_plan_reconcile_once() -> None:
    """Start the periodic plan reconcile (F4), at most once per process."""
    global _plan_reconcile_thread
    if _plan_reconcile_thread is not None or not HADES_URL:
        return
    from vault_mcp.plan_reconcile import start_plan_reconcile
    from vault_mcp.verbs_plan import _plan_sweep

    _plan_reconcile_thread = start_plan_reconcile(
        lambda: _plan_sweep(refresh=True, cheap_gate=True)
    )


_rest_client: ObsidianRESTClient | None = None


def _get_rest_client() -> ObsidianRESTClient:
    global _rest_client
    if _rest_client is None:
        from vault_mcp.rest_client import ObsidianRESTClient

        _rest_client = ObsidianRESTClient(
            base_url=REST_URL,
            key_path=REST_KEY_PATH or None,
            api_key=REST_KEY or None,
        )
        _rest_client.probe()
    return _rest_client


mcp: MCPServer[Any] = MCPServer("vault-mcp")


PHDB_HTTP_URL = os.environ.get("PHDB_HTTP_URL", "http://localhost:8101").rstrip("/")
HADES_URL = os.environ.get("HADES_URL", "").rstrip("/")
HADES_TOKEN = os.environ.get("HADES_TOKEN", "")


def _prune_empty_parents(child_path: Path, root: Path) -> list[str]:
    """Walk up from child_path's parent, removing empty dirs until root."""
    pruned: list[str] = []
    d = child_path.parent
    while d != root and d.is_relative_to(root):
        try:
            if not any(d.iterdir()):
                d.rmdir()
                pruned.append(str(d.relative_to(root)))
            else:
                break
        except OSError:
            break
        d = d.parent
    return pruned


_gate: ConventionGate | None = None
_compute_receiver: ComputeReceiver | None = None


def _get_gate() -> ConventionGate:
    """Lazily build the Convention Gate from VAULT_MCP_SCHEMA + the Obsidian REST API."""
    global _gate
    if _gate is None:
        from vault_mcp.gate import ConventionGate
        from vault_mcp.rest_client import RestNoteIO
        from vault_mcp.schema import load_schema

        _gate = ConventionGate(load_schema(), RestNoteIO(_get_rest_client()))
    return _gate


_committer: GitCommitter | None = None


def _get_committer() -> GitCommitter:
    """Lazily build the git committer from VAULT_MCP_GIT_* env, rooted at the vault."""
    global _committer
    if _committer is None:
        from vault_mcp.gitops import committer_from_env

        _committer = committer_from_env(VAULT_PATH)
    return _committer


def _commit_write(
    result: dict[str, Any],
    op: str,
    commit_message: str | None = None,
    *,
    is_delete: bool = False,
) -> dict[str, Any]:
    """Commit a successful Gate write and attach ``commit_sha`` (the checkpoint handshake)."""
    if not result.get("ok"):
        return result
    path = result.get("path")
    src, dst = result.get("src"), result.get("dst")
    paths: list[str]
    if isinstance(path, str) and path:
        paths = [path]
        label = path
    elif isinstance(src, str) and isinstance(dst, str) and src and dst:
        paths = [src, dst]
        label = f"{src} -> {dst}"
    else:
        return result
    committer = _get_committer()
    message = commit_message or f"vault: {op} {label}"
    committer.begin_write()
    try:
        sha = committer.commit_paths(
            paths, message, wait_for_create=not is_delete and len(paths) == 1
        )
    finally:
        committer.end_write()
    if sha is not None and not committer.commit_exists(sha):
        log.warning("commit_paths returned %s but no such commit exists; dropping it", sha)
        sha = None
        result["commit_skipped"] = "unverified_sha"
    elif sha is None:
        result["commit_skipped"] = "disabled" if not committer.enabled else "nothing_committed"
    result["commit_sha"] = sha
    return result


def _start_sweep_scheduler() -> None:
    """Start the whole-tree sweep daemon (captures human Obsidian edits)."""
    import time as _time
    from datetime import datetime

    log = logging.getLogger(__name__)
    committer = _get_committer()
    if not committer.enabled:
        print(
            "vault-mcp: git sweep disabled (VAULT_MCP_GIT_COMMIT != 1)",
            file=sys.stderr,
        )
        return
    interval = int(os.environ.get("VAULT_MCP_GIT_SWEEP_SECONDS", "3600"))

    def _loop() -> None:
        while True:
            _time.sleep(interval)
            try:
                stamp = datetime.now().astimezone().strftime("%Y-%m-%d %H:%M")
                res = committer.sweep_commit(f"vault: periodic sweep {stamp}")
                if res.get("committed"):
                    log.info(
                        "git sweep committed %s (pushed=%s)",
                        res.get("sha"),
                        res.get("pushed"),
                    )
            except Exception:
                log.exception("git sweep tick failed")

    threading.Thread(target=_loop, name="vault-git-sweep", daemon=True).start()
    push_state = "on" if committer.push_enabled else "off"
    print(
        f"vault-mcp: git sweep every {interval}s (push={push_state})",
        file=sys.stderr,
    )


def _load_templates() -> dict[str, str]:
    d = os.environ.get("VAULT_MCP_TEMPLATES")
    if not d:
        return {}
    base = Path(d)
    if not base.is_dir():
        return {}
    return {p.stem: p.read_text(encoding="utf-8") for p in base.glob("*.md")}


def _get_compute_receiver() -> ComputeReceiver:
    global _compute_receiver
    if _compute_receiver is None:
        from vault_mcp.compute import ComputeReceiver

        _compute_receiver = ComputeReceiver(_get_gate(), _load_templates())
    return _compute_receiver


_materializer: Materializer | None = None


def _get_materializer() -> Materializer:
    global _materializer
    if _materializer is None:
        from vault_mcp.lifecycle import Materializer

        _materializer = Materializer(_get_gate(), _load_templates())
    return _materializer


def _gate_error_envelope(exc: Exception) -> dict[str, Any]:
    """Map Gate/schema/IO exceptions to a structured tool error."""
    from vault_mcp.gate import GateError, ObsidianIOError
    from vault_mcp.schema import RouteError, SchemaError

    if isinstance(exc, SchemaError) and not isinstance(exc, RouteError):
        return {"ok": False, "error": "schema_unavailable", "detail": str(exc)}
    if isinstance(exc, RouteError):
        return {"ok": False, "error": "no_route", "detail": str(exc)}
    if isinstance(exc, GateError):
        return {"ok": False, "error": "rejected", "detail": str(exc)}
    if isinstance(exc, ObsidianIOError):
        return {"ok": False, "error": "io_error", "detail": str(exc)}
    raise exc


_VERB_MODULES = (
    "vault_mcp.verbs_bases",
    "vault_mcp.verbs_compute",
    "vault_mcp.verbs_dissolve",
    "vault_mcp.verbs_plan",
    "vault_mcp.verbs_query",
    "vault_mcp.verbs_rest",
    "vault_mcp.verbs_write",
)


def _register_verb_modules() -> None:
    """Import every verb module for the side effect of its `@mcp.tool()` calls."""
    import importlib

    for name in _VERB_MODULES:
        importlib.import_module(name)


_register_verb_modules()


def main() -> None:
    """Parse CLI args and run the MCP server over the chosen transport."""
    import argparse

    parser = argparse.ArgumentParser(description="vault-mcp MCP server")
    parser.add_argument(
        "--transport",
        choices=["stdio", "sse", "streamable-http"],
        default="stdio",
        help="Transport protocol (default: stdio)",
    )
    parser.add_argument(
        "--host",
        default=os.environ.get("VAULT_MCP_HOST", "127.0.0.1"),
        help=(
            "Bind host for HTTP transports (env VAULT_MCP_HOST; default "
            "127.0.0.1 — set VAULT_MCP_HOST=0.0.0.0 explicitly to bind all "
            "interfaces)"
        ),
    )
    parser.add_argument(
        "--port",
        type=int,
        default=int(os.environ.get("PORT", "8100")),
        help="Bind port for HTTP transports (env PORT; default 8100)",
    )
    args = parser.parse_args()

    watch_status = "watch=on" if WATCH_ENABLED else "watch=off"
    rest_status = "rest=off" if REST_DISABLE else f"rest={REST_URL}"
    print(
        f"vault-mcp: vault={VAULT_PATH}, ttl={TTL_SECONDS}s, "
        f"{watch_status}, {rest_status}, "
        f"transport={args.transport}",
        file=sys.stderr,
    )

    if args.transport == "stdio":
        _start_sweep_scheduler()
        mcp.run(transport="stdio")
        return

    from mcp.server.transport_security import TransportSecuritySettings

    security = TransportSecuritySettings(enable_dns_rebinding_protection=False)
    print(f"vault-mcp: listening on {args.host}:{args.port}", file=sys.stderr)
    _start_sweep_scheduler()
    if args.transport == "sse":
        mcp.run(
            transport="sse",
            host=args.host,
            port=args.port,
            transport_security=security,
        )
    else:
        mcp.run(
            transport="streamable-http",
            host=args.host,
            port=args.port,
            transport_security=security,
        )


if __name__ == "__main__":
    main()
