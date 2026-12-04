# SPDX-FileCopyrightText: 2026 Rob Fischer
#
# SPDX-License-Identifier: Apache-2.0

"""Test doubles: the sanctioned home for `Fake*`/`Stub*` classes in this repo."""

from tests.substrate.poster import FakePoster
from tests.substrate.transport import FakeTransport
from tests.substrate.vault import FakeVault, VaultCall

__all__ = [
    "FakePoster",
    "FakeTransport",
    "FakeVault",
    "VaultCall",
]
