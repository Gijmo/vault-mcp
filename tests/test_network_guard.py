# SPDX-FileCopyrightText: 2026 Rob Fischer
#
# SPDX-License-Identifier: Apache-2.0

"""The no-network guard is proven, not assumed."""

from __future__ import annotations

import socket

import pytest
from forge_testkit.config import NetworkBlocked


def test_outbound_ipv4_is_refused() -> None:
    """The guard raises before a socket object exists at all."""
    with pytest.raises(NetworkBlocked, match="no_network"):
        socket.socket(socket.AF_INET, socket.SOCK_STREAM)


def test_outbound_ipv6_is_refused() -> None:
    """IPv6 is blocked on the same footing — not an escape hatch."""
    with pytest.raises(NetworkBlocked, match="no_network"):
        socket.socket(socket.AF_INET6, socket.SOCK_STREAM)


def test_a_real_dial_cannot_be_reached() -> None:
    """`create_connection` never gets far enough to emit a SYN."""
    with pytest.raises(NetworkBlocked, match="no_network"):
        socket.create_connection(("10.255.255.1", 29092), timeout=0.01)


def test_local_socketpair_still_works() -> None:
    """AF_UNIX passes through: an event loop's self-pipe is not a network dial."""
    left, right = socket.socketpair()
    with left, right:
        left.sendall(b"local")
        assert right.recv(5) == b"local"


@pytest.mark.allow_network
def test_the_marker_opts_a_test_out() -> None:
    """The escape hatch works, proven without dialling anything."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        assert sock.family is socket.AF_INET
