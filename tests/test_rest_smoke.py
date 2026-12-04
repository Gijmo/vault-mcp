# SPDX-FileCopyrightText: 2026 Rob Fischer
#
# SPDX-License-Identifier: Apache-2.0

"""REST-seam tests, replayed from a golden tape by default and live on demand."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from tests.substrate.rest import TapeRESTClient
from vault_mcp.rest_client import ObsidianRESTClient

KEY_PATH = os.environ.get(
    "VAULT_MCP_REST_KEY_PATH",
    str(Path.home() / "Obsidian" / ".local" / "rest-api-key.txt"),
)
REST_URL = os.environ.get("VAULT_MCP_REST_URL", "http://127.0.0.1:27123")
NOTE_JSON = "application/vnd.olrapi.note+json"
MAP_JSON = "application/vnd.olrapi.document-map+json"
JSONLOGIC = "application/vnd.olrapi.jsonlogic+json"

REAL_DIR = "System"

REQUIRED_ENV = "VAULT_MCP_REST_REQUIRED"
_TRUTHY = frozenset({"1", "true", "yes", "on"})


def _rest_required() -> bool:
    """True when an unreachable REST API must FAIL the live arm, not skip it."""
    return os.environ.get(REQUIRED_ENV, "").strip().lower() in _TRUTHY


def _live() -> ObsidianRESTClient:
    """Build the live client, honouring the skip-vs-fail contract."""
    api_key = os.environ.get("VAULT_MCP_REST_KEY", "")
    c = ObsidianRESTClient(
        base_url=REST_URL,
        key_path=None if api_key else KEY_PATH,
        api_key=api_key or None,
    )
    health = c.probe()
    if not health["reachable"]:
        msg = f"Obsidian REST API not reachable at {REST_URL}"
        if _rest_required():
            pytest.fail(
                f"{msg} — {REQUIRED_ENV} is armed, so these tests must RUN, "
                "not skip. A skipped gate reports success, which is the "
                "outcome arming the variable exists to prevent."
            )
        pytest.skip(f"{msg} — skipping the live arm")
    return c


@pytest.fixture(
    params=[
        pytest.param("tape", id="tape"),
        pytest.param(
            "live",
            id="live",
            marks=[pytest.mark.live, pytest.mark.allow_network],
        ),
    ]
)
def client(request: pytest.FixtureRequest):
    """Every assertion below runs against BOTH backends."""
    if request.param == "tape":
        yield TapeRESTClient()
        return
    live = _live()
    try:
        yield live
    finally:
        live.close()


class TestHealthSmoke:
    def test_reachable(self, client):
        result = client.probe()
        assert result["reachable"] is True
        assert result["version"] is not None

    def test_version_string(self, client):
        result = client.probe()
        assert "." in result["version"]


class TestActiveNote:
    def test_returns_path(self, client):
        result = client.get("/active/", accept=NOTE_JSON)
        assert result["ok"] is True
        assert "path" in result["data"]

    def test_has_frontmatter(self, client):
        result = client.get("/active/", accept=NOTE_JSON)
        assert "frontmatter" in result["data"]


class TestPeriodicNote:
    def test_daily_today(self, client):
        """Today's daily note either exists or does not — both are well-formed."""
        result = client.get(
            "/periodic/daily/",
            accept=NOTE_JSON,
            extra_headers={"Target-Type": "note"},
        )
        if result["ok"]:
            assert "path" in result["data"]
            assert "frontmatter" in result["data"]
        else:
            assert result["error"] == "rest_not_found"


class TestVaultRead:
    def test_read_known_file(self, client):
        result = client.get(
            "/vault/CLAUDE.md",
            accept=NOTE_JSON,
        )
        assert result["ok"] is True
        assert "content" in result["data"]

    def test_read_missing_file(self, client):
        result = client.get("/vault/DOES_NOT_EXIST_12345.md")
        assert result["ok"] is False
        assert result["error"] == "rest_not_found"


class TestSearch:
    def test_simple_search(self, client):
        result = client.post("/search/simple/", params={"query": "CLAUDE"})
        assert result["ok"] is True
        data = result["data"]
        assert isinstance(data, list)
        assert len(data) > 0

    def test_empty_query(self, client):
        result = client.post("/search/simple/", params={"query": ""})
        assert "ok" in result


class TestCommands:
    def test_list_commands(self, client):
        result = client.get("/commands/")
        assert result["ok"] is True
        assert "commands" in result["data"]

    def test_execute_focus(self, client):
        result = client.post("/commands/editor:focus/")
        assert result["ok"] is True


class TestJsonLogic:
    def test_glob_query(self, client):
        result = client.post(
            "/search/",
            json_body={"glob": ["System/*", {"var": "path"}]},
            content_type=JSONLOGIC,
        )
        assert result["ok"] is True
        data = result["data"]
        assert isinstance(data, list)
        assert len(data) > 0

    def test_frontmatter_equality(self, client):
        result = client.post(
            "/search/",
            json_body={"==": [{"var": "frontmatter.note_type"}, "folder-note"]},
            content_type=JSONLOGIC,
        )
        assert result["ok"] is True
        assert isinstance(result["data"], list)
        assert len(result["data"]) > 0


class TestTags:
    def test_returns_tags(self, client):
        result = client.get("/tags/")
        assert result["ok"] is True
        data = result["data"]
        assert "tags" in data
        assert isinstance(data["tags"], list)
        assert len(data["tags"]) > 0

    def test_tag_has_name_and_count(self, client):
        result = client.get("/tags/")
        tag = result["data"]["tags"][0]
        assert "name" in tag
        assert "count" in tag


class TestListDirectory:
    def test_vault_root(self, client):
        result = client.get("/vault/")
        assert result["ok"] is True
        assert "files" in result["data"]
        files = result["data"]["files"]
        assert len(files) > 0
        assert any(f.endswith("/") for f in files)

    def test_subdirectory(self, client):
        """A real subdirectory lists both notes and nested folders."""
        result = client.get(f"/vault/{REAL_DIR}/")
        assert result["ok"] is True
        files = result["data"]["files"]
        assert len(files) > 0
        assert any(f.endswith(".md") for f in files)
        assert any(f.endswith("/") for f in files)

    def test_missing_directory(self, client):
        result = client.get("/vault/NONEXISTENT_DIR_12345/")
        assert result["ok"] is False
        assert result["error"] == "rest_not_found"


class TestOpenInObsidian:
    def test_open_existing_file(self, client):
        result = client.post("/open/CLAUDE.md")
        assert result["ok"] is True

    def test_open_returns_empty_body(self, client):
        result = client.post("/open/CLAUDE.md")
        assert result["ok"] is True
        assert result["data"] is None


class TestDocumentMap:
    def test_active_note_map(self, client):
        result = client.get(
            "/active/",
            accept=MAP_JSON,
        )
        assert result["ok"] is True
        data = result["data"]
        assert "headings" in data
        assert "blocks" in data
        assert "frontmatterFields" in data

    def test_specific_file_map(self, client):
        result = client.get(
            "/vault/CLAUDE.md",
            accept=MAP_JSON,
        )
        assert result["ok"] is True
        data = result["data"]
        assert isinstance(data["headings"], list)
        assert len(data["headings"]) > 0
