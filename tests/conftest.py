# SPDX-FileCopyrightText: 2026 Rob Fischer
#
# SPDX-License-Identifier: Apache-2.0

"""Shared fixtures and the autouse no-network guard for the suite."""

from __future__ import annotations

import os
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from forge_testkit.config import no_network

# Pins VAULT_MCP_PATH before vault_mcp.server is imported.
os.environ.setdefault("VAULT_MCP_PATH", str(Path(__file__).parent / "fixtures" / "mini-vault"))

from tests.substrate import FakeVault
from vault_mcp.gate import ConventionGate
from vault_mcp.schema import load_schema

FIXTURES = Path(__file__).parent / "fixtures"

GateFactory = Callable[..., tuple[ConventionGate, FakeVault]]


@pytest.fixture(autouse=True)
def _block_network(request: pytest.FixtureRequest) -> Iterator[None]:
    """Block real outbound sockets for every test, unless marked allow_network."""
    if request.node.get_closest_marker("allow_network") is not None:
        yield
        return
    with no_network():
        yield


@pytest.fixture
def vault() -> FakeVault:
    """An empty pinned vault double."""
    return FakeVault()


@pytest.fixture
def gate_factory() -> GateFactory:
    """Build a ConventionGate over the pinned FakeVault double."""

    def build(
        *,
        schema: str = "valid",
        store: dict[str, str] | None = None,
        refuse_create_over_existing: bool = False,
        fail: set[str] | None = None,
    ) -> tuple[ConventionGate, FakeVault]:
        vault = FakeVault(
            store=store if store is not None else {},
            refuse_create_over_existing=refuse_create_over_existing,
            fail=fail if fail is not None else set(),
        )
        loaded = load_schema(str(FIXTURES / "schema" / f"{schema}.schema.yml"))
        return ConventionGate(loaded, vault), vault

    return build
