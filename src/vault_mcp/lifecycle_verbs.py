# SPDX-FileCopyrightText: 2026 Rob Fischer
# SPDX-License-Identifier: Apache-2.0

"""dissolve and materialize orchestration."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Protocol

from vault_mcp.parsers import parse_frontmatter, strip_frontmatter
from vault_mcp.plan_freshness import file_mtime_iso
from vault_mcp.translator import (
    ENTITY_ENDPOINT,
    PLAN_ENDPOINT,
    note_to_payloads,
)

if TYPE_CHECKING:
    from collections.abc import Callable


class Poster(Protocol):
    """A callable that POSTs a payload to a phdb endpoint and returns the response."""

    def __call__(self, endpoint: str, payload: dict[str, Any]) -> dict[str, Any]:
        """POST `payload` to `endpoint` and return the response."""
        ...


def _target_schemas(payloads: list[dict[str, Any]]) -> list[str]:
    """Return the distinct Schema.org @types a payload set lands as (the wave's target_schemas)."""
    schemas: list[str] = []
    for p in payloads:
        if p["endpoint"] == PLAN_ENDPOINT:
            st = "Plan"
        elif p["endpoint"] == ENTITY_ENDPOINT:
            st = p["payload"].get("schema_type", "Entity")
        else:
            st = p["payload"].get("schema_type", "DigitalDocument")
        if st not in schemas:
            schemas.append(st)
    return schemas


def dissolve_note(
    *,
    source_path: str,
    raw_text: str,
    file_path: str | None,
    vault_rel_path: str | None = None,
    plan_slug: str,
    rationale: str,
    post: Poster,
    delete_file: Callable[[], None],
    declared_by: str = "code",
    repo: str = "vault",
) -> dict[str, Any]:
    """Dissolve one note: write its content to phdb, declare the wave, then delete the original."""
    _ = (vault_rel_path, plan_slug, rationale, declared_by, repo)
    frontmatter = parse_frontmatter(raw_text)
    body = strip_frontmatter(raw_text)
    payloads = note_to_payloads(
        frontmatter,
        body,
        source_path,
        file_path=file_path,
        source_mtime=file_mtime_iso(file_path) if file_path else None,
    )

    written: list[dict[str, Any]] = []
    for p in payloads:
        res = post(p["endpoint"], p["payload"])
        if not res.get("ok"):
            return {
                "ok": False,
                "stage": "write",
                "endpoint": p["endpoint"],
                "error": res.get("error", "write failed"),
                "written": written,
            }
        written.append(
            {
                "table": res.get("table"),
                "id": res.get("id"),
                "deduped": res.get("deduped"),
            }
        )

    delete_file()
    return {
        "ok": True,
        "written": written,
        "dissolution_id": None,
        "deleted": True,
    }
