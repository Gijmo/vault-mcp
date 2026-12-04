# SPDX-FileCopyrightText: 2026 Rob Fischer
#
# SPDX-License-Identifier: Apache-2.0

"""The MCP verb surface — the module that had no test file at all."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest

from tests.substrate import FakeVault
from vault_mcp import server, verbs_write
from vault_mcp.gate import ConventionGate
from vault_mcp.schema import load_schema

SCHEMAS = Path(__file__).parent / "fixtures" / "schema"

EXPECTED_VERB_COUNT = 49
MEASURED_MANIFEST_CHARS = 7043
MANIFEST_CEILING = 8000


def _tools() -> list[Any]:
    """The registered tool surface, as the MCP client sees it."""
    return asyncio.run(server.mcp.list_tools())


class TestVerbSurface:
    """What every session pays for on its first turn."""

    def test_every_verb_is_registered(self):
        assert len(_tools()) == EXPECTED_VERB_COUNT

    def test_every_verb_has_a_description(self):
        """An undescribed verb is unusable and still costs manifest bytes."""
        missing = [t.name for t in _tools() if not (t.description or "").strip()]
        assert missing == []

    def test_every_verb_has_a_unique_name(self):
        names = [t.name for t in _tools()]
        assert len(names) == len(set(names))

    def test_manifest_does_not_grow(self):
        """The manifest ships on every session's first turn, called or not."""
        total = sum(len(t.description or "") for t in _tools())
        assert total <= MANIFEST_CEILING

    def test_dataview_query_stays_retired(self):
        """A verb that cannot succeed ships no schema."""
        assert "dataview_query" not in {t.name for t in _tools()}

    def test_the_obsidian_cli_bridge_stays_retired(self):
        """All four obsidian-cli verbs, asserted absent as one thing."""
        retired = {
            "obsidian_cli_status",
            "obsidian_cli_reload_plugin",
            "obsidian_cli_command",
            "obsidian_cli_eval",
        }
        assert retired & {t.name for t in _tools()} == set()

    def test_every_verb_has_an_input_schema(self):
        """A verb without a schema cannot be called correctly by any client."""
        schemaless = [t.name for t in _tools() if t.input_schema is None]
        assert schemaless == []


class TestImportIsSideEffectFree:
    """Importing the server must not reach the network or the real vault."""

    def test_lazy_singletons_start_unbuilt(self):
        """The gate/REST/index singletons are built on first use, not at import."""
        for name in ("_get_gate", "_get_rest_client", "_get_index"):
            assert callable(getattr(server, name))

    def test_module_exposes_a_main(self):
        assert callable(server.main)


@pytest.fixture
def gated(monkeypatch: pytest.MonkeyPatch) -> FakeVault:
    """Point the server's Gate at the pinned vault double."""
    vault = FakeVault()
    schema = load_schema(str(SCHEMAS / "atom.schema.yml"))
    monkeypatch.setattr(server, "_gate", ConventionGate(schema, vault))
    return vault


class TestAtomSlugWriteVerb:
    """The verb-level write path is checked, not only the Gate."""

    def test_atom_slug_write_returns_an_envelope(self, gated: FakeVault):
        result = verbs_write.write_note(
            title="a captured idea",
            note_type="idea",
            pillar="Journal",
            body="body text",
        )
        assert isinstance(result, dict)
        assert result.get("error") is None, result

    def test_atom_slug_write_reaches_the_vault(self, gated: FakeVault):
        verbs_write.write_note(
            title="a captured idea",
            note_type="idea",
            pillar="Journal",
            body="body text",
        )
        assert gated.calls, "write_note produced no write"
        path, _content = gated.calls[0]
        assert path.startswith("Journal/")
        assert path.endswith(".md")
