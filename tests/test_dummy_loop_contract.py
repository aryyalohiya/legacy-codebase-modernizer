"""DummyLoop keeps the agent contract."""

import json
from typing import Any, ClassVar

from project.agents.base import Agent
from project.agents.dummy_loop import DummyLoop
from tests.agent_contract import AgentContract
from tests.conftest import FIXTURES


class TestDummyLoopContract(AgentContract):
    agent_cls: ClassVar[type[Agent]] = DummyLoop
    input_files: ClassVar[dict[str, Any]] = {
        "count.json": json.loads((FIXTURES / "count.json").read_text(encoding="utf-8")),
    }
    broken_inputs: ClassVar[list[dict[str, Any]]] = [
        {"count": {}},  # missing field
        {"count": {"files": "many"}},  # wrong type
        {"loop": {"attempt": 1}},  # previous output missing needs_rework
    ]
