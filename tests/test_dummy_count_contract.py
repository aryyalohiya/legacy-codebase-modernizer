"""DummyCount keeps the agent contract."""

from typing import Any, ClassVar

from project.agents.base import Agent
from project.agents.dummy_count import DummyCount
from tests.agent_contract import AgentContract
from tests.conftest import FIXTURES


class TestDummyCountContract(AgentContract):
    agent_cls: ClassVar[type[Agent]] = DummyCount
    input_files: ClassVar[dict[str, Any]] = {}  # reads nothing
    broken_inputs: ClassVar[list[dict[str, Any]]] = [{"unexpected": 1}]
    source: ClassVar[str] = str(FIXTURES / "dummy_count")
