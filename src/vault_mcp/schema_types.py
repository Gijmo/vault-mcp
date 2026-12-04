# SPDX-FileCopyrightText: 2026 Rob Fischer
#
# SPDX-License-Identifier: Apache-2.0

"""The vault-schema type model — its exceptions and its dataclasses."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

SCHEMA_ENV_VAR = "VAULT_MCP_SCHEMA"

PROTECTION_RULES: frozenset[str] = frozenset(
    {
        "body-immutable",
        "fully-immutable",
        "compute-only",
        "voice-only",
        "exempt",
    }
)

WRITE_MODES: frozenset[str] = frozenset({"agent", "materialize-only", "pure-DB"})


def _is_geo(value: object) -> bool:
    """Validate a ``"lat,long"`` geo string (two comma-separated floats)."""
    parts = str(value).split(",")
    if len(parts) != 2:
        return False
    try:
        float(parts[0].strip())
        float(parts[1].strip())
    except ValueError:
        return False
    return True


FORMAT_VALIDATORS: dict[str, Callable[[object], bool]] = {"geo": _is_geo}


class SchemaError(Exception):
    """Base class for all schema-engine failures."""


class SchemaConfigError(SchemaError):
    """The schema config could not be located or read."""


class SchemaValidationError(SchemaError):
    """The schema document loaded but is internally inconsistent."""


class RouteError(SchemaError):
    """No (or ambiguous) routing rule for the given note attributes."""


@dataclass(frozen=True)
class Route:
    """A routing rule: match optional note_type / pillar / discriminator."""

    directory: str
    note_type: str | None = None
    pillar: str | None = None
    discriminator: tuple[str, tuple[str, ...]] | None = None

    def matches(
        self,
        note_type: str | None,
        pillar: str | None,
        attrs: Mapping[str, Any] | None = None,
    ) -> bool:
        """Return True if this type config matches the given note_type, pillar, and attrs."""
        if self.note_type is not None and self.note_type != note_type:
            return False
        if self.pillar is not None and self.pillar != pillar:
            return False
        if self.discriminator is not None:
            field_name, allowed = self.discriminator
            value = (attrs or {}).get(field_name)
            if value is None or str(value) not in allowed:
                return False
        return True

    def specificity(self) -> int:
        """How many constraints this route pins — higher wins on overlap."""
        return sum(1 for c in (self.note_type, self.pillar, self.discriminator) if c is not None)


@dataclass(frozen=True)
class WriteProtectionRule:
    """A per-directory write-protection rule with its caller-facing message."""

    directory: str
    rule: str
    error: str


@dataclass(frozen=True)
class PillarDefault:
    """Per-pillar visual-identity defaults the Gate stamps when omitted."""

    pillar: str
    nn_color: str | None = None
    nn_icon: str | None = None


@dataclass(frozen=True)
class TypeConfig:
    """Per-@type governance configuration resolved from the schema's ``types``."""

    type_name: str
    required_fields: tuple[str, ...] = ()
    freeform_fields: tuple[str, ...] = ()
    write_mode: str = "agent"
    body_empty: bool = False
    atom_slug: bool = False
    value_constraints: tuple[tuple[str, tuple[str, ...]], ...] = ()
    formats: tuple[tuple[str, str], ...] = ()
    body_guidance: str | None = None

    def allowed_values(self, field_name: str) -> tuple[str, ...] | None:
        """Return the closed value set for ``field_name``, or None if unconstrained."""
        for fname, allowed in self.value_constraints:
            if fname == field_name:
                return allowed
        return None

    def format_for(self, field_name: str) -> str | None:
        """Return the named format ``field_name`` must satisfy, or None."""
        for fname, fmt in self.formats:
            if fname == field_name:
                return fmt
        return None
