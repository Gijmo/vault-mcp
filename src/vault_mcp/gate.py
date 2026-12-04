# SPDX-FileCopyrightText: 2026 Rob Fischer
# SPDX-License-Identifier: Apache-2.0

"""Convention Gate — the deterministic write API for vault-mcp."""

from __future__ import annotations

import logging
import os
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, Protocol

import yaml

from .lint import Code, Linter
from .provenance import (
    Actor,
    AuthorType,
    Provenance,
    WriteMode,
)

if TYPE_CHECKING:
    from .schema import VaultSchema, WriteProtectionRule

log = logging.getLogger(__name__)

DiffSink = Callable[[dict[str, Any]], None]


class ObsidianIOError(Exception):
    """A vault read or write through Obsidian failed."""


class GateError(Exception):
    """Base class for Convention Gate rejections."""


class TagError(GateError):
    """One or more tags are outside the closed glossary."""


class FieldError(GateError):
    """A required frontmatter field is missing or invalid."""


class MoveVerifyError(GateError):
    """A move's destination could not be verified after the write; source kept."""


class ProtectionError(GateError):
    """The target directory is write-protected for this write."""


class BodyError(GateError):
    """The note body violates a content rule (placeholder / stub / template)."""


class LinkError(GateError):
    """A frontmatter link (prev/next) does not resolve to an existing note."""


class WriteModeError(GateError):
    """The note's @type write-mode forbids this write path (materialize-only / pure-DB)."""


class FilenameError(GateError):
    """The target filename or path uses a forbidden convention."""


_CODE_TO_EXC: dict[Code, type[GateError]] = {
    Code.TAG: TagError,
    Code.FIELD: FieldError,
    Code.PROTECTION: ProtectionError,
    Code.BODY: BodyError,
    Code.LINK: LinkError,
    Code.WRITE_MODE: WriteModeError,
    Code.FILENAME: FilenameError,
}


class NoteIO(Protocol):
    """The vault IO surface the Gate depends on (Obsidian CLI implements it)."""

    def create_note(self, path: str, content: str) -> None:
        """Create a note at `path` with `content`."""

    def read_note(self, path: str) -> str:
        """Read and return the note body at `path`."""
        ...

    def write_note(self, path: str, content: str) -> None:
        """Overwrite the note at `path` with `content`."""

    def delete_note(self, path: str) -> None:
        """Delete the note at `path`."""

    def list_notes(self, directory: str = "", *, recursive: bool = True) -> list[str]:
        """List note paths under `directory`."""
        ...


@dataclass
class WriteResult:
    """The structured echo returned for every successful write."""

    path: str
    frontmatter: dict[str, Any]
    provenance: Provenance
    author_type: AuthorType = AuthorType.AI
    ai_model: str | None = None
    created: bool = field(default=True)
    warnings: list[str] = field(default_factory=list)

    @property
    def author_level(self) -> Provenance:
        """Return the author level (alias of provenance)."""
        return self.provenance

    def to_dict(self) -> dict[str, Any]:
        """Return this write result as a JSON-serializable dict."""
        return {
            "ok": True,
            "path": self.path,
            "created": self.created,
            "frontmatter": self.frontmatter,
            "author_type": self.author_type.value,
            "author_level": self.provenance.value,
            "ai_model": self.ai_model,
            "warnings": self.warnings,
        }


def _today() -> str:
    return datetime.now(UTC).date().isoformat()


def _slugify(text: str) -> str:
    """Kebab-case slug of ``text`` for identifier autogen (lower, alnum + hyphens)."""
    return re.sub(r"[^a-z0-9]+", "-", text.strip().lower()).strip("-")


def _title_case_note_type(value: str) -> str:
    """Capitalize the first letter, keep the rest (``plan`` -> ``Plan``, ``TVSeries`` kept)."""
    return value[:1].upper() + value[1:] if value else value


_AT_KEY_RE = re.compile(r"(?m)^(\s*)'(@[^']+)':")

_INLINE_TAG_RE = re.compile(r"(?<!\S)#([A-Za-z][\w/-]*)")
_TAG_ESCAPE_EXEMPT = ("activity/processed",)


def _escape_inline_tags(body: str) -> str:
    r"""Escape bare ``#tag`` to ``\#tag`` in imported body text, outside fenced code."""

    def repl(m: re.Match[str]) -> str:
        tag = m.group(1)
        if tag.startswith(_TAG_ESCAPE_EXEMPT):
            return m.group(0)
        return "\\#" + tag

    parts = re.split(r"(```.*?```)", body, flags=re.DOTALL)
    for i in range(0, len(parts), 2):
        parts[i] = _INLINE_TAG_RE.sub(repl, parts[i])
    return "".join(parts)


def _split_note(text: str) -> tuple[dict[str, Any], str]:
    """Split a note into (frontmatter dict, body). Body excludes the fences."""
    if not text.startswith("---"):
        return {}, text
    end = text.find("\n---", 3)
    if end == -1:
        return {}, text
    loaded = yaml.safe_load(text[3:end])
    fm: dict[str, Any] = loaded if isinstance(loaded, dict) else {}
    body = text[end + 4 :].lstrip("\n")
    return fm, body


def _render_note(frontmatter: dict[str, Any], body: str) -> str:
    """Serialize frontmatter + body into a markdown note."""
    fm_yaml = yaml.safe_dump(frontmatter, sort_keys=False, allow_unicode=True).rstrip("\n")
    fm_yaml = _AT_KEY_RE.sub(r'\1"\2":', fm_yaml)
    return f"---\n{fm_yaml}\n---\n\n{body}\n"


class ConventionGate:
    """Schema- and provenance-aware write API over an injected NoteIO."""

    def __init__(self, schema: VaultSchema, io: NoteIO, diff_sink: DiffSink | None = None) -> None:
        """Build a Gate over a schema and NoteIO, with an optional diff sink."""
        self._schema = schema
        self._io = io
        self._diff_sink = diff_sink
        self._linter = Linter(schema, self._note_exists)
        self._lint_on_compute = os.environ.get("VAULT_MCP_MATERIALIZE_LINT", "1") != "0"

        from vault_mcp.gate_auditor import GateAuditor
        from vault_mcp.gate_frontmatter import FrontmatterBuilder
        from vault_mcp.gate_writer import GateWriter

        self._writer = GateWriter(self)
        self._auditor = GateAuditor(self)
        self._frontmatter = FrontmatterBuilder(self)

    def _protection_for(self, directory: str) -> WriteProtectionRule | None:
        for rule in self._schema.write_protection:
            if directory == rule.directory or directory.startswith(rule.directory + "/"):
                return rule
        return None

    def check_protection(
        self,
        directory: str,
        actor: Actor,
        mode: WriteMode,
        touches_body: bool = True,
    ) -> None:
        """Raise ProtectionError if this write is barred from ``directory``."""
        rule = self._protection_for(directory)
        if rule is None:
            return
        if rule.rule == "exempt":
            return
        if rule.rule == "fully-immutable":
            raise ProtectionError(rule.error)
        if rule.rule == "body-immutable" and touches_body:
            raise ProtectionError(rule.error)
        if rule.rule == "compute-only" and mode is not WriteMode.COMPUTE:
            raise ProtectionError(rule.error)
        if rule.rule == "voice-only" and actor is not Actor.HUMAN:
            raise ProtectionError(rule.error)

    def create_note(self, *args: Any, **kwargs: Any) -> WriteResult:
        """Create compliant note through the Gate — delegates to GateWriter."""
        return self._writer.create_note(*args, **kwargs)

    def update_note(self, *args: Any, **kwargs: Any) -> WriteResult:
        """Update existing note through the Gate — delegates to GateWriter."""
        return self._writer.update_note(*args, **kwargs)

    def write_note(self, *args: Any, **kwargs: Any) -> WriteResult:
        """Create-or-update through the Gate. Delegates to GateWriter."""
        return self._writer.write_note(*args, **kwargs)

    def delete(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        """Delete note through the Gate — delegates to GateWriter."""
        return self._writer.delete(*args, **kwargs)

    def move_note(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        """Move note through the Gate — delegates to GateWriter."""
        return self._writer.move_note(*args, **kwargs)

    def audit(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        """Scan the vault for drift and optionally heal it — delegates to GateAuditor."""
        return self._auditor.audit(*args, **kwargs)

    def lint_payload(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        """Lint prospective write — delegates to FrontmatterBuilder."""
        return self._frontmatter.lint_payload(*args, **kwargs)

    def _note_exists(self, target: str) -> bool:
        """Link-resolution predicate, used by the linter. Delegates to GateWriter."""
        return self._writer._note_exists(target)
