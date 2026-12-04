# SPDX-FileCopyrightText: 2026 Rob Fischer
#
# SPDX-License-Identifier: Apache-2.0

"""A pinned `NoteIO` double that mirrors RestNoteIO, the production implementation."""

from __future__ import annotations

from dataclasses import dataclass, field

from vault_mcp.gate import ObsidianIOError

_TRASH = ".trash"


@dataclass(frozen=True)
class VaultCall:
    """One recorded call, so a test can assert on the traffic, not just the state."""

    verb: str
    path: str
    content: str | None = None


@dataclass
class FakeVault:
    """In-memory `NoteIO` with RestNoteIO semantics, including its failure modes."""

    store: dict[str, str] = field(default_factory=dict)
    refuse_create_over_existing: bool = False
    fail: set[str] = field(default_factory=set)
    log: list[VaultCall] = field(default_factory=list)

    # --- NoteIO ----------------------------------------------------------

    def create_note(self, path: str, content: str) -> None:
        """Create a note. REST PUT overwrites; the CLI flavour refuses."""
        self.log.append(VaultCall("create_note", path, content))
        self._guard(path)
        if self.refuse_create_over_existing and path in self.store:
            raise ObsidianIOError(
                f"write to {path} not confirmed (got None); "
                f"is obsidian-cli connected and the path's parent folder present?"
            )
        self.store[path] = content

    def write_note(self, path: str, content: str) -> None:
        """Overwrite the note at `path`."""
        self.log.append(VaultCall("write_note", path, content))
        self._guard(path)
        self.store[path] = content

    def read_note(self, path: str) -> str:
        """Read the note at `path`; raises ObsidianIOError when absent."""
        self.log.append(VaultCall("read_note", path))
        self._guard(path)
        if path not in self.store:
            raise ObsidianIOError(f"REST read {path}: not_found: 404")
        return self.store[path]

    def delete_note(self, path: str) -> None:
        """Move the note to the vault-local `.trash/`."""
        self._guard(path)
        if path not in self.store:
            raise ObsidianIOError(f"REST read {path}: not_found: 404")
        self.log.append(VaultCall("delete_note", path))
        self.store[f"{_TRASH}/{path}"] = self.store[path]
        del self.store[path]

    def list_notes(self, directory: str = "", *, recursive: bool = True) -> list[str]:
        """List `.md` paths under `directory`, skipping `.trash/`."""
        self.log.append(VaultCall("list_notes", directory))
        prefix = directory.strip("/")
        out = [
            p
            for p in self.store
            if p.endswith(".md")
            and not p.startswith(f"{_TRASH}/")
            and (not prefix or p.startswith(f"{prefix}/"))
        ]
        if recursive:
            return sorted(out)
        depth = prefix.count("/") + 1 if prefix else 0
        return sorted(p for p in out if p.count("/") == depth)

    # --- helpers ---------------------------------------------------------

    def _guard(self, path: str) -> None:
        """Refuse an injected-failure path the way a dead REST call would."""
        if path in self.fail:
            raise ObsidianIOError(f"REST read {path}: unreachable: injected")

    # --- assertion surface (`calls` counts writes only) ---

    @property
    def calls(self) -> list[tuple[str, str]]:
        """(path, content) per note CREATED — writes only, never reads."""
        return [(c.path, c.content or "") for c in self.log if c.verb == "create_note"]

    @property
    def deleted(self) -> list[str]:
        """Every path passed to a SUCCESSFUL delete, in order."""
        return [c.path for c in self.log if c.verb == "delete_note"]

    def paths_touched(self, verb: str) -> list[str]:
        """Every path `verb` was called with, in order."""
        return [c.path for c in self.log if c.verb == verb]
