# SPDX-FileCopyrightText: 2026 Rob Fischer
# SPDX-License-Identifier: Apache-2.0

"""The Bases data model — the dataclasses and the module constants."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import Any

log = logging.getLogger(__name__)


@dataclass
class FilterNode:
    """A Bases filter node: a leaf condition (field/value) or a boolean group over children."""

    op: str
    field: str | None = None
    value: str | None = None
    children: list[FilterNode] | None = None


@dataclass
class Formula:
    """A named computed-property formula, evaluated at a given dependency tier."""

    name: str
    expression: str
    tier: int


@dataclass
class Summary:
    """A column summary: an aggregate function over a property."""

    name: str
    function: str
    property: str | None


@dataclass
class SortDirective:
    """One sort key: a property and a direction (ASC/DESC)."""

    property: str
    direction: str


@dataclass
class GroupByConfig:
    """Group-by setting for a view: the property to group on and the group direction."""

    property: str
    direction: str


@dataclass
class ViewConfig:
    """One Bases view (table/board/etc.) with its filters, order, sort, grouping and summaries."""

    name: str
    type: str
    filters: FilterNode | None = None
    order: list[str] = field(default_factory=list)
    sort: list[SortDirective] = field(default_factory=list)
    group_by: GroupByConfig | None = None
    summaries: list[Summary] = field(default_factory=list)
    markers: str | None = None
    column_sizes: dict[str, int] = field(default_factory=dict)
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass
class Base:
    """A parsed `.base` file: its top-level filters, named formulas, and views."""

    filters: FilterNode | None
    formulas: dict[str, Formula]
    views: list[ViewConfig]
    summaries: list[Summary] = field(default_factory=list)
    raw_yaml: str = ""
    line_number: int = 0


@dataclass
class ParsedFile:
    """The result of parsing one `.base` file: its bases plus any parse errors."""

    path: str
    bases: list[Base]
    errors: list[dict[str, Any]]


@dataclass
class GroupResult:
    """One group in a grouped query result: its label, row count, and member notes."""

    label: str
    count: int
    notes: list[dict[str, Any]]


@dataclass
class QueryResult:
    """Result of running a Bases view: notes, computed properties, summaries, groups, total."""

    notes: list[dict[str, Any]]
    warnings: list[dict[str, str]]
    view_name: str | None
    view_properties: dict[str, Any] = field(default_factory=dict)
    summaries: dict[str, Any] = field(default_factory=dict)
    groups: list[GroupResult] = field(default_factory=list)
    total: int = 0


@dataclass
class ValidationResult:
    """The outcome of validating a base: valid plus structured errors and warnings."""

    valid: bool
    errors: list[dict[str, Any]]
    warnings: list[dict[str, Any]]


_BASE_BLOCK_RE = re.compile(r"(?sm)^```base\s*\n(.*?)^```")

_NOTE_KEY_RE = re.compile(r'^note\["([^"]+)"\]$')
_LINKS_FILTER_RE = re.compile(r"^file\.(links|backlinks)\.filter\(.*\)\.length$")

_CARD_PROPS = {"cardSize", "image", "imageAspectRatio", "indentProperties"}
_MAP_PROPS = {
    "latProperty",
    "lngProperty",
    "defaultZoom",
    "markerConfig",
    "lat property",
    "lng property",
    "default zoom",
    "marker config",
}

_SUMMARY_RE = re.compile(r"^(\w+)(?:\((.+)\))?$")


def _classify_formula_tier(expression: str) -> int:
    """Classify formula into Tier 1 (simple) or Tier 2 (complex)."""
    if _NOTE_KEY_RE.match(expression):
        return 1
    if expression.startswith("file."):
        if _LINKS_FILTER_RE.match(expression):
            return 1
        if expression in (
            "file.name",
            "file.folder",
            "file.path",
            "file.ext",
            "file.mtime",
        ):
            return 1

    if any(op in expression for op in ("+", "==", "!=", "(", "=>")):
        return 2

    if re.match(r"^[a-zA-Z_]\w*$", expression):
        return 1

    return 2


def _parse_summary(name: str, expression: str) -> Summary:
    """Parse summary expression into Summary dataclass."""
    m = _SUMMARY_RE.match(expression.strip())
    if not m:
        return Summary(name=name, function="count", property=None)
    func = m.group(1)
    prop = m.group(2)
    return Summary(name=name, function=func, property=prop)


def extract_base_blocks(text: str) -> list[tuple[str, int]]:
    """Extract base fenced code blocks from markdown text."""
    results: list[tuple[str, int]] = []
    for m in _BASE_BLOCK_RE.finditer(text):
        start_offset = m.start()
        line_number = text[:start_offset].count("\n") + 1
        results.append((m.group(1), line_number))
    return results
