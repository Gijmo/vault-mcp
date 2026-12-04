# SPDX-FileCopyrightText: 2026 Rob Fischer
#
# SPDX-License-Identifier: Apache-2.0

"""Atom write client — the atom-emit write surface for ``session_events``."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

_ATOM_REQUIRED: dict[str, frozenset[str]] = {
    "decision": frozenset({"polarity"}),
    "reversal": frozenset({"reverses", "position_before", "position_after"}),
    "tension": frozenset({"position_a", "position_b"}),
    "pushback": frozenset({"from", "challenge", "response"}),
}
_ATOM_ALLOWED: dict[str, frozenset[str]] = {
    "decision": frozenset({"polarity", "reversed_by"}),
    "reversal": frozenset(
        {
            "reverses",
            "trigger",
            "position_before",
            "position_after",
            "captured_when",
        }
    ),
    "tension": frozenset(
        {
            "position_a",
            "position_b",
            "held_since",
            "resolution",
            "captured_when",
        }
    ),
    "pushback": frozenset({"from", "challenge", "response", "position_changed", "captured_when"}),
}

ATOM_TYPES: frozenset[str] = frozenset(_ATOM_REQUIRED)

Poster = Callable[[str, dict[str, Any]], dict[str, Any]]


class AtomError(Exception):
    """An atom type is unknown or its payload violates the per-type contract."""


class PhdbUnavailableError(Exception):
    """phdb's HTTP /emit route is unreachable or returned a non-success result."""


@dataclass(frozen=True)
class AtomResult:
    """The structured echo returned for a successful atom emit."""

    atom_type: str
    event_id: int | None
    ts: str | None
    born_token: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Return this result as a JSON-serializable dict."""
        return {
            "ok": True,
            "atom_type": self.atom_type,
            "event_id": self.event_id,
            "born_token": self.born_token,
            "ts": self.ts,
        }


def validate_atom(atom_type: str, payload: object) -> dict[str, Any]:
    """Validate an atom payload against its per-type contract; return it intact."""
    if atom_type not in _ATOM_REQUIRED:
        raise AtomError(f"unknown atom type {atom_type!r}; expected one of {sorted(ATOM_TYPES)}")
    if not isinstance(payload, dict):
        raise AtomError(f"{atom_type} payload must be a mapping")

    keys = set(payload)
    allowed = _ATOM_ALLOWED[atom_type]
    unknown = keys - allowed
    if unknown:
        raise AtomError(
            f"{atom_type} payload has unknown field(s) {sorted(unknown)}; "
            f"allowed: {sorted(allowed)}"
        )
    missing = _ATOM_REQUIRED[atom_type] - keys
    if missing:
        raise AtomError(f"{atom_type} payload missing required field(s): {sorted(missing)}")
    return dict(payload)


def _event_ts(payload: dict[str, Any], ts: str | None) -> str | None:
    """Resolve the event timestamp: explicit ``ts`` wins, else ``captured_when``."""
    if ts is not None:
        return ts
    captured = payload.get("captured_when")
    return captured if isinstance(captured, str) and captured != "" else None


def emit_atom(
    atom_type: str,
    payload: object,
    *,
    ts: str | None = None,
    post: Poster,
) -> AtomResult:
    """Emit an atom through the injected ``/emit`` poster."""
    validated = validate_atom(atom_type, payload)
    event_ts = _event_ts(validated, ts)
    result = post(
        "/emit",
        {
            "event_type": atom_type,
            "payload": validated,
            "ts": event_ts,
        },
    )
    if not result.get("ok"):
        raise PhdbUnavailableError(str(result.get("error", "/emit returned no success flag")))
    event_id = result.get("event_id")
    born_token = result.get("born_token")
    if not isinstance(event_id, int) and not isinstance(born_token, str):
        raise PhdbUnavailableError(f"/emit returned neither event_id nor born_token: {result}")
    return AtomResult(
        atom_type=atom_type,
        event_id=event_id if isinstance(event_id, int) else None,
        ts=event_ts,
        born_token=born_token if isinstance(born_token, str) else None,
    )


_ERROR_BODY_PARSE_ERRORS = (ValueError, KeyError, AttributeError)


def _phdb_post(endpoint: str, payload: dict[str, Any]) -> dict[str, Any]:
    """POST a typed-write/declare payload to phdb's HTTP route; structured result."""
    from vault_mcp import server

    if endpoint == "/write/entity" and server.HADES_URL:
        from vault_mcp.hades_client import write_entity_typed

        return write_entity_typed(payload, url=f"{server.HADES_URL}/", token=server.HADES_TOKEN)

    if endpoint == "/write/document" and server.HADES_URL:
        from vault_mcp.hades_client import write_document

        return write_document(payload, url=f"{server.HADES_URL}/", token=server.HADES_TOKEN)

    if endpoint == "/emit" and server.HADES_URL:
        from vault_mcp.hades_client import emit_session_event

        return emit_session_event(payload, url=f"{server.HADES_URL}/", token=server.HADES_TOKEN)

    import httpx

    try:
        resp = httpx.post(f"{server.PHDB_HTTP_URL}{endpoint}", json=payload, timeout=30.0)
    except httpx.HTTPError as e:
        return {"ok": False, "error": f"phdb unreachable: {e}"}
    if resp.status_code != 200:
        try:
            detail = resp.json().get("error", resp.text)
        except _ERROR_BODY_PARSE_ERRORS:
            detail = resp.text
        return {"ok": False, "error": f"phdb HTTP {resp.status_code}: {detail}"}
    body = resp.json()
    if not isinstance(body, dict):
        return {
            "ok": False,
            "error": f"phdb returned {type(body).__name__}, expected an object",
        }
    return body
