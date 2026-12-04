# SPDX-FileCopyrightText: 2026 Rob Fischer
#
# SPDX-License-Identifier: Apache-2.0

"""Materialize / compute-receiver / atom — the lifecycle write verbs."""

from __future__ import annotations

import logging
from typing import Any

from vault_mcp import server
from vault_mcp.phdb_client import _phdb_post
from vault_mcp.server import mcp
from vault_mcp.verbs_plan import _read_dissolved_row

log = logging.getLogger(__name__)


@mcp.tool(
    description="Rehydrate a dissolved row from Calliope back into a Convention-Gate note. The inverse of dissolve, and the sanctioned path for materialize-only @types such as Plan."
)
def materialize(table: str, row_id: int) -> dict[str, Any]:
    """Materialize a dissolved row back into a Convention-Gate note (VDV F3)."""
    from vault_mcp.translator import row_to_payload

    if table not in ("documents", "plans"):
        return {"ok": False, "error": "bad_table", "detail": table}

    read = _read_dissolved_row(table, row_id)
    if not read.get("ok"):
        return read
    row = read["row"]
    paired_body: str | None = read.get("paired_body")

    note_type = "Plan" if table == "plans" else (row.get("schema_type") or "DigitalDocument")

    try:
        directory = server._get_gate()._schema.resolve_directory(note_type)
        payload = row_to_payload(row, table, directory=directory, paired_body=paired_body)
        result = server._get_materializer().materialize(payload)
        return server._commit_write(result.to_dict(), "materialize")
    except Exception as exc:
        log.exception("materialize failed")
        return server._gate_error_envelope(exc)


@mcp.tool(
    description="Render a periodic compute job's payload through a named template (substitution only, no LLM) and write it as an ai-computed note by the Gate's compute-only path."
)
def compute_receive(payload: dict[str, Any], created: str | None = None) -> dict[str, Any]:
    """Render a structured compute payload into an ai-computed vault note."""
    from vault_mcp.compute import ComputePayloadError

    try:
        result = server._get_compute_receiver().receive(payload, created=created)
        return server._commit_write(result.to_dict(), "compute")
    except ComputePayloadError as exc:
        return {"ok": False, "error": "bad_payload", "detail": str(exc)}
    except Exception as exc:
        log.exception("compute_receive failed")
        return server._gate_error_envelope(exc)


@mcp.tool(
    description="Write a compute result as a durable note through the Gate with mode=COMPUTE - the path for materialize-only @types that agent-create refuses. Same payload, same bytes."
)
def compute_receiver(payload: dict[str, Any], created: str | None = None) -> dict[str, Any]:
    """Receive a compute result and write it as a durable note (Compute Receiver)."""
    from vault_mcp.lifecycle import MaterializePayloadError

    try:
        result = server._get_materializer().materialize(payload, created=created)
        return server._commit_write(result.to_dict(), "compute")
    except MaterializePayloadError as exc:
        return {"ok": False, "error": "bad_payload", "detail": str(exc)}
    except Exception as exc:
        log.exception("compute_receiver failed")
        return server._gate_error_envelope(exc)


@mcp.tool(
    description="Record an AI-observed atom - decision, reversal, tension or pushback - straight onto the session plane, touching no vault file."
)
def atom(
    atom_type: str,
    payload: dict[str, Any],
    ts: str | None = None,
) -> dict[str, Any]:
    """Emit an AI-observed atom (decision/reversal/tension/pushback) to phdb."""
    from vault_mcp.phdb_client import (
        AtomError,
        PhdbUnavailableError,
        emit_atom,
    )

    try:
        result = emit_atom(atom_type, payload, ts=ts, post=_phdb_post)
        return result.to_dict()
    except AtomError as exc:
        return {"ok": False, "error": "bad_payload", "detail": str(exc)}
    except PhdbUnavailableError as exc:
        return {"ok": False, "error": "phdb_unavailable", "detail": str(exc)}
