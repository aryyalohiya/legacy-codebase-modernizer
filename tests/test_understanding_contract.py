"""The Understanding agent keeps the agent contract."""

from pathlib import Path
from typing import Any, ClassVar

import pytest

from project.agents import understanding
from project.agents.base import Agent
from project.agents.understanding import UnderstandingAgent
from project.llm.fake import FakeClient
from tests.agent_contract import AgentContract


class TestUnderstandingContract(AgentContract):
    """Runs every contract test on empty inputs, so no workspace is needed and no call is made."""

    agent_cls: ClassVar[type[Agent]] = UnderstandingAgent
    input_files: ClassVar[dict[str, Any]] = {
        "manifest.json": {"language": "python", "language_version": "2.7", "files": []},
        "symbols.json": {"files": {}},
        "graph.json": {"order": [], "edges": []},
    }
    broken_inputs: ClassVar[list[dict[str, Any]]] = [
        {"manifest": {}},  # missing fields
        {"graph": {"order": "x"}},  # wrong type
        {"unexpected": 1},
    ]

    @pytest.fixture(autouse=True)
    def fake_client_and_cache(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """Use a FakeClient with no answers and keep the cache in tmp_path."""
        monkeypatch.setattr(
            understanding, "make_client", lambda settings, fire: FakeClient(fire=fire)
        )
        monkeypatch.setenv("CACHE_DIR", str(tmp_path / "cache"))
