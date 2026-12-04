# SPDX-FileCopyrightText: 2026 Rob Fischer
#
# SPDX-License-Identifier: Apache-2.0

"""Note <-> typed-payload translator (VDV F2)."""

from __future__ import annotations

from typing import Any

_DOC_SCHEMA_TYPES = frozenset(
    {
        "DigitalDocument",
        "CreativeWork",
        "Article",
        "Message",
        "SocialMediaPosting",
        "EmailMessage",
        "Book",
        "Observation",
        "Dataset",
        "CollectionPage",
        "Restaurant",
        "CafeOrCoffeeShop",
        "SoftwareApplication",
    }
)

_ENTITY_SCHEMA_TYPES = frozenset(
    {
        "WebPage",
        "Book",
        "VideoGame",
        "Movie",
        "TVSeries",
        "PodcastSeries",
    }
)

_ENTITY_TABLE_MAP: dict[str, str] = {
    "WebPage": "web_pages",
    "Book": "books",
    "VideoGame": "games",
    "Movie": "movies",
    "TVSeries": "tv_series",
    "PodcastSeries": "podcasts",
}

_VAULT_INTERNAL_KEYS = frozenset(
    {
        "note_type",
        "author_type",
        "author_level",
        "tags",
        "aliases",
        "cssclasses",
        "pillar",
        "up",
        "nn_icon",
        "permalink",
        "@type",
        "type",
        "created",
        "updated",
    }
)

DOC_ENDPOINT = "/write/document"
PLAN_ENDPOINT = "/write/plan"
ENTITY_ENDPOINT = "/write/entity"


def _schema_type(frontmatter: dict[str, Any]) -> str:
    """Derive the stored type label for a note (F3)."""
    declared = frontmatter.get("note_type")
    if declared:
        return str(declared)
    at = frontmatter.get("@type") or frontmatter.get("type")
    return at if at in _DOC_SCHEMA_TYPES else "DigitalDocument"


def _subject(frontmatter: dict[str, Any]) -> str | None:
    return frontmatter.get("name") or frontmatter.get("title")


def _raw_type(frontmatter: dict[str, Any]) -> str | None:
    return frontmatter.get("@type") or frontmatter.get("type") or None


def _entity_fields(frontmatter: dict[str, Any], body: str) -> dict[str, Any]:
    """Extract entity column values from frontmatter + body."""
    fields: dict[str, Any] = {}
    for k, v in frontmatter.items():
        if k not in _VAULT_INTERNAL_KEYS and v is not None:
            fields[k] = v
    if "name" not in fields:
        fields["name"] = _subject(frontmatter)
    if "description" not in fields and body.strip():
        fields["description"] = body.strip()
    return fields


def note_to_payloads(
    frontmatter: dict[str, Any],
    body: str,
    source_path: str,
    *,
    file_path: str | None = None,
    source_mtime: str | None = None,
) -> list[dict[str, Any]]:
    """Translate one parsed note into the typed-write payloads phdb expects."""
    raw_at = _raw_type(frontmatter)

    if raw_at and raw_at in _ENTITY_SCHEMA_TYPES:
        return [
            {
                "endpoint": ENTITY_ENDPOINT,
                "payload": {
                    "schema_type": raw_at,
                    "source_path": source_path,
                    "fields": _entity_fields(frontmatter, body),
                    "file_path": file_path,
                },
            }
        ]

    doc_payload: dict[str, Any] = {
        "source_path": source_path,
        "body_text": body,
        "schema_type": _schema_type(frontmatter),
        "subject": _subject(frontmatter),
        "file_path": file_path,
    }
    fm_updated = frontmatter.get("updated")
    mtime = source_mtime or (str(fm_updated) if fm_updated else None)
    if mtime:
        doc_payload["mtime"] = mtime
    fm_created = frontmatter.get("created")
    if fm_created:
        doc_payload["ctime"] = str(fm_created)

    payloads: list[dict[str, Any]] = [
        {
            "endpoint": DOC_ENDPOINT,
            "payload": doc_payload,
        }
    ]

    return payloads


def target_tables(payloads: list[dict[str, Any]]) -> list[str]:
    """Return the phdb tables a payload set lands in (deduped, order-preserving)."""
    mapping = {DOC_ENDPOINT: "documents", PLAN_ENDPOINT: "plans"}
    seen: list[str] = []
    for p in payloads:
        if p["endpoint"] == ENTITY_ENDPOINT:
            t = _ENTITY_TABLE_MAP.get(p["payload"].get("schema_type", ""), "")
            if t and t not in seen:
                seen.append(t)
        else:
            t = mapping.get(p["endpoint"], "")
            if t and t not in seen:
                seen.append(t)
    return seen


def calliope_document_to_row(doc: dict[str, Any]) -> dict[str, Any]:
    """Normalize a Calliope ``documents`` row to the phdb documents-row shape (C6)."""
    return {
        "subject": doc.get("subject") or doc.get("title"),
        "schema_type": doc.get("schema_type"),
        "body_text": doc.get("body_text"),
        "source_path": doc.get("source_path"),
    }


def row_to_payload(
    row: dict[str, Any],
    table: str,
    *,
    directory: str,
    paired_body: str | None = None,
) -> dict[str, Any]:
    """Map a typed phdb row to a Materializer payload (the reverse, materialize direction)."""
    if table == "documents":
        return {
            "title": row.get("subject") or "Untitled",
            "note_type": row.get("schema_type") or "DigitalDocument",
            "directory": directory,
            "body": row.get("body_text") or "",
            "frontmatter": {},
        }
    if table == "plans":
        meta = {}
        if row.get("description"):
            meta["description"] = row["description"]
        return {
            "title": row.get("name") or "Untitled Plan",
            "note_type": "Plan",
            "directory": directory,
            "body": paired_body or "",
            "frontmatter": meta,
        }
    raise ValueError(f"no materialize mapping for table {table!r}")
