# SPDX-FileCopyrightText: 2026 Rob Fischer
# SPDX-License-Identifier: Apache-2.0

"""Hades write client — the constellation seam for Calliope and phdb concerns."""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from typing import Any

log = logging.getLogger(__name__)

Transport = Callable[[str, dict[str, str], dict[str, Any]], tuple[int, str]]

_PROTOCOL_VERSION = "2024-11-05"

_VERB_DISSOLVE_NOTE = "calliope_dissolve_note"
_VERB_MATERIALIZE_NOTE = "calliope_materialize_note"

_JSON_DECODE_ERRORS = (ValueError, TypeError)


def _default_transport(url: str, headers: dict[str, str], body: dict[str, Any]) -> tuple[int, str]:
    """POST one JSON-RPC message; return (status, text). Thin transport wrapper."""
    import httpx

    resp = httpx.post(url, headers=headers, json=body, timeout=30.0)
    return resp.status_code, resp.text


def _decode_rpc(text: str) -> dict[str, Any]:
    """Decode a streamable-HTTP response body — bare JSON or SSE ``data:`` lines."""
    for line in text.splitlines():
        if line.startswith("data:"):
            decoded: dict[str, Any] = json.loads(line[5:])
            return decoded
    if not text.strip():
        return {}
    decoded_body: dict[str, Any] = json.loads(text)
    return decoded_body


def parse_tool_result(rpc: dict[str, Any]) -> dict[str, Any]:
    """Map one ``tools/call`` JSON-RPC response onto the ``{ok, ...}`` contract."""
    if "error" in rpc:
        return {"ok": False, "error": f"hades rpc error: {rpc['error']}"}
    result = rpc.get("result", {})
    content = result.get("content") or []
    text = content[0].get("text", "") if content else ""
    if result.get("isError"):
        return {"ok": False, "error": text or "tool call failed"}
    structured = result.get("structuredContent")
    if structured is not None:
        return dict(structured)
    try:
        return dict(json.loads(text))
    except _JSON_DECODE_ERRORS:
        return {"ok": False, "error": f"unparseable tool result: {text[:200]}"}


def call_verb(
    verb: str,
    arguments: dict[str, Any],
    *,
    url: str,
    token: str,
    transport: Transport | None = None,
) -> dict[str, Any]:
    """Call one Hades verb (initialize + tools/call); structured result."""
    post = transport or _default_transport
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
        "Authorization": f"Bearer {token}",
    }
    init = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": _PROTOCOL_VERSION,
            "capabilities": {},
            "clientInfo": {"name": "vault-mcp", "version": "0"},
        },
    }
    call = {
        "jsonrpc": "2.0",
        "id": 2,
        "method": "tools/call",
        "params": {"name": verb, "arguments": arguments},
    }
    try:
        status, _ = post(url, headers, init)
        if status != 200:
            return {"ok": False, "error": f"hades initialize HTTP {status}"}
        status, text = post(url, headers, call)
    except Exception as e:
        log.exception("hades transport unreachable")
        return {"ok": False, "error": f"hades unreachable at {url}: {e}"}
    if status != 200:
        return {"ok": False, "error": f"hades HTTP {status}: {text[:200]}"}
    try:
        return parse_tool_result(_decode_rpc(text))
    except ValueError as e:
        return {"ok": False, "error": f"hades response undecodable: {e}"}


def write_entity_typed(
    payload: dict[str, Any],
    *,
    url: str,
    token: str,
    transport: Transport | None = None,
) -> dict[str, Any]:
    """Route one ``/write/entity`` payload to ``harmonia_write_entity_typed``."""
    args = {
        "schema_type": payload.get("schema_type"),
        "source_path": payload.get("source_path"),
        "fields": payload.get("fields") or {},
        "file_path": payload.get("file_path"),
    }
    return call_verb(
        "harmonia_write_entity_typed",
        args,
        url=url,
        token=token,
        transport=transport,
    )


def write_document(
    payload: dict[str, Any],
    *,
    url: str,
    token: str,
    transport: Transport | None = None,
) -> dict[str, Any]:
    """Route one ``/write/document`` payload onto ``dissolve_note``."""
    args: dict[str, Any] = {
        "source_path": payload.get("source_path"),
        "blocks": [{"text": payload.get("body_text") or ""}],
        "title": payload.get("subject"),
        "schema_type": payload.get("schema_type"),
        "file_path": payload.get("file_path"),
        "mtime": payload.get("mtime"),
        "ctime": payload.get("ctime"),
        "raw_hash": payload.get("raw_hash"),
    }
    args = {k: v for k, v in args.items() if v is not None}
    res = call_verb(
        _VERB_DISSOLVE_NOTE,
        args,
        url=url,
        token=token,
        transport=transport,
    )
    if res.get("ok") is False:
        return res
    return {
        "ok": True,
        "table": "notes",
        "id": res.get("node_id"),
        "deduped": res.get("generation") == "nooped",
        "generation": res.get("generation"),
    }


def _note_to_document_row(res: dict[str, Any]) -> dict[str, Any]:
    """Project one ``materialize_note`` answer onto the documents-row shape."""
    blocks = res.get("blocks") or []
    provenance = res.get("provenance") or {}
    return {
        "id": res.get("container_id"),
        "source_path": provenance.get("source_path"),
        "body_text": "\n\n".join(str(b.get("text") or "") for b in blocks if isinstance(b, dict)),
        "raw_hash": provenance.get("raw_hash"),
        "mtime": provenance.get("mtime"),
        "ctime": provenance.get("ctime"),
        "schema_type": provenance.get("schema_type"),
        "subject": provenance.get("title"),
        "source_kind": provenance.get("source_kind"),
    }


def _is_not_found(res: dict[str, Any]) -> bool:
    """Whether a failed call is calliope's ``not_found`` refusal (``{code, detail}``)."""
    return str(res.get("error", "")).startswith("not_found:")


def read_document(
    doc_id: int,
    *,
    url: str,
    token: str,
    transport: Transport | None = None,
) -> dict[str, Any]:
    """Read one dissolved note back by container id via ``materialize_note``."""
    res = call_verb(
        _VERB_MATERIALIZE_NOTE,
        {"container_id": str(doc_id)},
        url=url,
        token=token,
        transport=transport,
    )
    if res.get("ok") is False:
        if _is_not_found(res):
            return {"documents": []}
        return res
    return {"documents": [_note_to_document_row(res)]}


def read_document_by_source_path(
    source_path: str,
    *,
    url: str,
    token: str,
    transport: Transport | None = None,
) -> dict[str, Any]:
    """Read the stored copy for one ``source_path`` via ``materialize_note``."""
    res = call_verb(
        _VERB_MATERIALIZE_NOTE,
        {"source_path": source_path},
        url=url,
        token=token,
        transport=transport,
    )
    if res.get("ok") is False:
        if _is_not_found(res):
            return {"documents": []}
        return res
    return {"documents": [_note_to_document_row(res)]}


def emit_session_event(
    payload: dict[str, Any],
    *,
    url: str,
    token: str,
    transport: Transport | None = None,
) -> dict[str, Any]:
    """Route one ``/emit`` payload to Tartarus's ``tartarus_emit``."""
    args = {
        "event_type": payload.get("event_type"),
        "payload": payload.get("payload") or {},
        "ts": payload.get("ts"),
    }
    return call_verb(
        "tartarus_emit",
        args,
        url=url,
        token=token,
        transport=transport,
    )
