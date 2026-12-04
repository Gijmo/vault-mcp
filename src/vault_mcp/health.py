# SPDX-FileCopyrightText: 2026 Rob Fischer
# SPDX-License-Identifier: Apache-2.0

"""Operational health surface for vault-mcp."""

from __future__ import annotations

from dataclasses import dataclass, field

MetricValue = int | float | str | bool


@dataclass(frozen=True)
class HealthState:
    """The {live, ready, metrics} contract value."""

    live: bool
    ready: bool
    metrics: dict[str, MetricValue] = field(default_factory=dict)

    def introspect(self) -> dict[str, object]:
        """Return {live, ready, metrics} as a JSON-serialisable dict."""
        return {
            "live": self.live,
            "ready": self.ready,
            "metrics": dict(self.metrics),
        }


def current_health() -> HealthState:
    """Return this star's {live, ready, metrics} state."""
    return HealthState(live=True, ready=True)
