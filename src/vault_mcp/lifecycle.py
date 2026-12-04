# SPDX-FileCopyrightText: 2026 Rob Fischer
# SPDX-License-Identifier: Apache-2.0

"""Lifecycle Verbs — the materialize write path."""

from __future__ import annotations

from dataclasses import dataclass
from string import Template
from typing import TYPE_CHECKING, Any

from .provenance import Actor, WriteMode

if TYPE_CHECKING:
    from .gate import ConventionGate, WriteResult

_REQUIRED_KEYS: tuple[str, ...] = ("title", "note_type", "directory")

DEFAULT_TEMPLATE: str = "note.stub"
_BUILTIN_TEMPLATES: dict[str, str] = {DEFAULT_TEMPLATE: "$body"}


class MaterializePayloadError(Exception):
    """A materialize payload does not conform to the published contract."""


@dataclass(frozen=True)
class MaterializePayload:
    """A validated materialize payload."""

    title: str
    note_type: str
    directory: str
    body: str
    frontmatter: dict[str, Any]
    template: str
    data: dict[str, Any]


def parse_payload(raw: object) -> MaterializePayload:
    """Validate a raw payload against the contract; raise on any nonconformance."""
    if not isinstance(raw, dict):
        raise MaterializePayloadError("materialize payload must be a mapping")

    missing = [k for k in _REQUIRED_KEYS if not raw.get(k)]
    if missing:
        raise MaterializePayloadError(f"materialize payload missing required field(s): {missing}")
    for key in _REQUIRED_KEYS:
        if not isinstance(raw[key], str):
            raise MaterializePayloadError(f"materialize payload field {key!r} must be a string")

    body = raw.get("body") or ""
    frontmatter = raw.get("frontmatter") or {}
    data = raw.get("data") or {}
    if not isinstance(body, str):
        raise MaterializePayloadError("materialize payload 'body' must be a string")
    if not isinstance(frontmatter, dict):
        raise MaterializePayloadError("materialize payload 'frontmatter' must be a mapping")
    if not isinstance(data, dict):
        raise MaterializePayloadError("materialize payload 'data' must be a mapping")

    template = raw.get("template") or DEFAULT_TEMPLATE
    if not isinstance(template, str):
        raise MaterializePayloadError("materialize payload 'template' must be a string")

    return MaterializePayload(
        title=raw["title"],
        note_type=raw["note_type"],
        directory=raw["directory"],
        body=body,
        frontmatter=frontmatter,
        template=template,
        data=data,
    )


def _render_body(template_src: str, data: dict[str, Any]) -> str:
    """Render a note body deterministically from payload data (no LLM)."""
    return Template(template_src).safe_substitute({k: str(v) for k, v in data.items()})


class Materializer:
    """Renders materialize payloads into notes via the Convention Gate."""

    def __init__(self, gate: ConventionGate, templates: dict[str, str] | None = None) -> None:
        """Build a materializer that renders payloads through the Gate using `templates`."""
        self._gate = gate
        self._templates = {**_BUILTIN_TEMPLATES, **(templates or {})}

    def materialize(self, raw_payload: object, created: str | None = None) -> WriteResult:
        """Validate, render, and write a payload as a materialized note."""
        payload = parse_payload(raw_payload)
        if payload.template not in self._templates:
            raise MaterializePayloadError(
                f"unknown template {payload.template!r}; known: {sorted(self._templates)}"
            )

        body = _render_body(
            self._templates[payload.template],
            {**payload.data, "body": payload.body, "title": payload.title},
        )
        return self._gate.create_note(
            title=payload.title,
            note_type=payload.note_type,
            body=body,
            directory=payload.directory,
            actor=Actor.AGENT,
            mode=WriteMode.COMPUTE,
            extra_fields=payload.frontmatter,
            created=created,
        )
