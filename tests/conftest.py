"""Shared pytest fixtures."""

import socket
from pathlib import Path
from typing import Any, NoReturn

import pytest

FIXTURES = Path(__file__).parent / "fixtures"


def _refuse_network(*args: Any, **kwargs: Any) -> NoReturn:
    raise RuntimeError("Network access is not allowed in this test")


@pytest.fixture
def no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make any attempt to open a network connection raise RuntimeError."""
    monkeypatch.setattr(socket, "socket", _refuse_network)
    monkeypatch.setattr(socket, "create_connection", _refuse_network)
