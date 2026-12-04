# SPDX-FileCopyrightText: 2026 Rob Fischer
#
# SPDX-License-Identifier: Apache-2.0

"""Scriptable HTTP transport: records calls and returns queued (status, text)."""

from __future__ import annotations

from typing import Any


class FakeTransport:
    """Scriptable transport: records calls, returns queued (status, text)."""

    def __init__(self, responses: list[tuple[int, str]]) -> None:
        self.responses = list(responses)
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def __call__(self, url: str, headers: dict[str, str], body: dict[str, Any]) -> tuple[int, str]:
        self.calls.append((url, body))
        assert headers["Authorization"].startswith("Bearer ")
        return self.responses.pop(0)
