"""The Analysis agent keeps the agent contract."""

from typing import Any, ClassVar

from project.agents.analysis import AnalysisAgent
from project.agents.base import Agent
from tests.agent_contract import AgentContract


class TestAnalysisContract(AgentContract):
    """Runs every contract test on a manifest without files, so no workspace is needed."""

    agent_cls: ClassVar[type[Agent]] = AnalysisAgent
    input_files: ClassVar[dict[str, Any]] = {
        "manifest.json": {"language": "python", "language_version": "2.7", "files": []}
    }
    broken_inputs: ClassVar[list[dict[str, Any]]] = [
        {"manifest": {}},  # missing fields
        {"manifest": {"language": "python", "language_version": "2.7", "files": "x"}},  # wrong type
        {"unexpected": 1},
    ]
