# SPDX-FileCopyrightText: 2026 Rob Fischer
# SPDX-License-Identifier: Apache-2.0

"""Scope policy for the vault carve — which files dissolve, which stay."""

from __future__ import annotations

from dataclasses import dataclass, field, replace

OPEN_DECISIONS: tuple[str, ...] = (
    "SCOPE CUT UNCONFIRMED [Rob]: default dissolve set is the master-plan's "
    "named pillars {Journal, Brain Soup, Records, Resources, Entities}. This "
    "vault has no 'Resources/' dir — its analogue is 'References/'; confirm "
    "whether References dissolves. Undecided for Inbox / Atlas / Garden / "
    "Artifacts / Archives / Outputs / Responsibilities — all default to STAY.",
    "OBSIDIAN DISPOSITION UNDECIDED [Rob]: vestigial render over Calliope vs "
    "fully retired. Informational — does not change the sweep (the .md is "
    "deleted either way); recorded so the end-state is a choice, not a drift.",
)


@dataclass(frozen=True)
class CarveDecision:
    """The disposition of one file under a :class:`ScopePolicy`."""

    path: str
    pillar: str
    dissolve: bool
    reason: str


@dataclass(frozen=True)
class ScopePolicy:
    """Which vault pillars dissolve into Calliope and which stay put."""

    dissolve_pillars: frozenset[str]
    protect_pillars: frozenset[str]
    obsidian_disposition: str = "undecided"
    open_decisions: tuple[str, ...] = field(default=OPEN_DECISIONS)

    def classify(self, vault_rel_path: str) -> CarveDecision:
        """Decide whether ``vault_rel_path`` dissolves. Default is STAY."""
        norm = vault_rel_path.replace("\\", "/").lstrip("/")
        parts = norm.split("/")
        pillar = parts[0] if parts and parts[0] else ""

        if not norm.endswith(".md"):
            return CarveDecision(norm, pillar, False, "not-markdown")
        if len(parts) < 2:
            return CarveDecision(norm, pillar, False, "root-file-no-pillar")
        if pillar in self.protect_pillars:
            return CarveDecision(norm, pillar, False, "protected-pillar")
        if pillar in self.dissolve_pillars:
            return CarveDecision(norm, pillar, True, "dissolvable-pillar")
        return CarveDecision(norm, pillar, False, "unlisted-pillar-default-stay")

    def with_overrides(
        self,
        *,
        dissolve_pillars: frozenset[str] | None = None,
        protect_pillars: frozenset[str] | None = None,
        obsidian_disposition: str | None = None,
    ) -> ScopePolicy:
        """Return a copy with the given fields replaced (config override)."""
        return replace(
            self,
            dissolve_pillars=(
                self.dissolve_pillars if dissolve_pillars is None else dissolve_pillars
            ),
            protect_pillars=(self.protect_pillars if protect_pillars is None else protect_pillars),
            obsidian_disposition=(
                self.obsidian_disposition if obsidian_disposition is None else obsidian_disposition
            ),
        )


DEFAULT_SCOPE_POLICY = ScopePolicy(
    dissolve_pillars=frozenset({"Journal", "Brain Soup", "Records", "Resources", "Entities"}),
    protect_pillars=frozenset({"System"}),
)
