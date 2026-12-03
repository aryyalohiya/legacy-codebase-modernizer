"""Tests for the no_network fixture."""

import socket

import pytest


@pytest.mark.usefixtures("no_network")
def test_network_is_blocked() -> None:
    with pytest.raises(RuntimeError, match="Network access is not allowed"):
        socket.create_connection(("example.com", 80))
