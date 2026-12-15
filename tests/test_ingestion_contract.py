"""The Ingestion agent keeps the agent contract."""

import atexit
import shutil
import tempfile
from pathlib import Path
from typing import Any, ClassVar

import pytest

from project.agents.base import Agent
from project.agents.ingestion import IngestionAgent
from tests.agent_contract import AgentContract
from tests.test_ingestion_agent import PYTHON_3_REPO, make_zip, use_scanner

# Built once, when this module is imported, and deleted when the test run ends.
ZIP_FOLDER = Path(tempfile.mkdtemp())
atexit.register(shutil.rmtree, ZIP_FOLDER, ignore_errors=True)
REPO_ZIP = make_zip(ZIP_FOLDER / "repo.zip", PYTHON_3_REPO)


@pytest.fixture(autouse=True)
def fake_scanner_and_small_limits(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Use a scanner that finds nothing, small limits, and a folder without a .env file."""
    use_scanner(monkeypatch)
    monkeypatch.setenv("MAX_LINES", "200")
    monkeypatch.setenv("MAX_UNZIPPED_MB", "5")
    monkeypatch.chdir(tmp_path)


class TestIngestionContract(AgentContract):
    """Runs every contract test on a small Python 3 repo."""

    agent_cls: ClassVar[type[Agent]] = IngestionAgent
    input_files: ClassVar[dict[str, Any]] = {}  # reads nothing
    broken_inputs: ClassVar[list[dict[str, Any]]] = [{"unexpected": 1}]
    source: ClassVar[str] = REPO_ZIP
