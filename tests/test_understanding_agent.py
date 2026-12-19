"""Tests for the Understanding agent, on a small run folder built by hand, with a FakeClient."""

import json
from pathlib import Path
from typing import Any

import pytest

from project.agents import understanding
from project.agents.base import RunContext
from project.agents.understanding import UnderstandingAgent, UnderstandingError
from project.llm.client import LLMError, M, Size
from project.llm.fake import FakeClient
from project.llm.settings import LLMSettings
from project.orchestrator.run_folder import run_path
from project.orchestrator.runner import add_metrics, run_agent_step
from project.plugins.local_storage import LocalStorage
from tests.agent_contract import RUN_ID

CODE = {
    "app/util.py": "def double(x):\n    return x * 2\n",
    "main.py": "import app.util\n\nprint app.util.double(2)\n",
}
ORDER = [["app/util.py"], ["main.py"]]
BROKEN: dict[str, Any] = {"files": "not a list"}  # a bad answer


def file_answer(path: str) -> dict[str, Any]:
    """A valid answer for a unit of one file."""
    return {"files": [{"path": path, "summary": {"purpose": f"About {path}."}}]}


def good_answers() -> list[str | dict[str, Any]]:
    """Two file answers (small), then folders "" and app, then the system (large)."""
    return [
        file_answer("app/util.py"),
        file_answer("main.py"),
        {"purpose": "The top folder."},
        {"purpose": "The app folder."},
        {"purpose": "Doubles numbers.", "data_flow": "main calls app.util."},
    ]


class Run:
    """One run of the agent: its client, the events it fired, and run.json's metrics."""

    def __init__(self, client: FakeClient, events: list[tuple[str, dict[str, Any]]]) -> None:
        """client is the fake used; events are (name, data) in the order fired."""
        self.client = client
        self.events = events

    def metrics(self) -> dict[str, int | float]:
        """The metrics events summed the way the orchestrator sums them into run.json."""
        totals: dict[str, int | float] = {}
        for name, data in self.events:
            if name == "metrics":
                add_metrics(totals, data)
        return totals


@pytest.fixture(autouse=True)
def isolated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """No .env, no API key, and a cache in tmp_path, so nothing touches the real ./cache."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setenv("CACHE_DIR", str(tmp_path / "cache"))


def write_run_folder(storage: LocalStorage, order: list[list[str]] = ORDER) -> None:
    """Write the workspace and manifest.json, symbols.json and graph.json to match it."""
    for path, text in CODE.items():
        storage.local_path(f"{RUN_ID}/workspace/{path}").write_text(text, encoding="utf-8")
    files = [
        {"path": path, "language": "python", "sha256": f"sha-{path}", "is_test": False}
        for path in CODE
    ]
    inputs = {
        "manifest.json": {"language": "python", "language_version": "2.7", "files": files},
        "symbols.json": {"files": {path: {"path": path} for path in CODE}},
        "graph.json": {
            "order": order,
            "edges": [{"source": "main.py", "target": "app/util.py"}],
        },
    }
    for name, data in inputs.items():
        storage.save(run_path(RUN_ID, name), json.dumps(data).encode("utf-8"))


def run_agent(
    storage: LocalStorage, monkeypatch: pytest.MonkeyPatch, answers: list[str | dict[str, Any]]
) -> Run:
    """Run the agent with a FakeClient giving these answers, recording every fired event."""
    events: list[tuple[str, dict[str, Any]]] = []

    def fire(name: str, **data: Any) -> None:
        """Keep the event."""
        events.append((name, data))

    client = FakeClient(answers)

    def fake_make_client(settings: LLMSettings, fire: Any) -> FakeClient:
        """Hand out the fake, firing through the fire the agent passes on (its ctx.fire)."""
        client.fire = fire
        return client

    monkeypatch.setattr(understanding, "make_client", fake_make_client)
    ctx = RunContext(
        run_id=RUN_ID, agent="understanding", loop_round=0, storage=storage, source=".", fire=fire
    )
    run_agent_step(UnderstandingAgent, ctx)
    return Run(client, events)


def saved_summaries(storage: LocalStorage) -> dict[str, Any]:
    """summaries.json as saved in the run folder."""
    data: dict[str, Any] = json.loads(storage.load(run_path(RUN_ID, "summaries.json")))
    return data


def test_full_run(storage: LocalStorage, monkeypatch: pytest.MonkeyPatch) -> None:
    write_run_folder(storage)
    run = run_agent(storage, monkeypatch, good_answers())

    assert [call.size for call in run.client.calls] == ["small", "small", "large", "large", "large"]
    summaries = saved_summaries(storage)
    assert sorted(summaries["files"]) == ["app/util.py", "main.py"]
    assert sorted(summaries["packages"]) == ["", "app"]
    assert summaries["system"]["purpose"] == "Doubles numbers."
    assert summaries["flagged"] == []


def test_metrics_and_second_run_from_cache(
    storage: LocalStorage, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_run_folder(storage)
    first = run_agent(storage, monkeypatch, good_answers())
    first_saved = storage.load(run_path(RUN_ID, "summaries.json"))
    assert first.metrics()["llm_calls"] == 5
    assert first.metrics()["cache_hits"] == 0

    second = run_agent(storage, monkeypatch, [])  # an empty client: every answer is cached
    assert second.client.calls == []
    assert storage.load(run_path(RUN_ID, "summaries.json")) == first_saved
    assert second.metrics().get("llm_calls", 0) == 0
    assert second.metrics()["cache_hits"] == 5  # 2 file units, 2 folders, 1 system


def test_file_with_two_bad_answers_is_flagged(
    storage: LocalStorage, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_run_folder(storage)
    answers: list[str | dict[str, Any]] = [
        BROKEN,
        BROKEN,  # app/util.py fails twice
        file_answer("main.py"),
        {"purpose": "The top folder."},
        {"purpose": "Starts things.", "data_flow": "main runs."},
    ]
    run_agent(storage, monkeypatch, answers)

    summaries = saved_summaries(storage)
    assert [flag["path"] for flag in summaries["flagged"]] == ["app/util.py"]
    assert list(summaries["files"]) == ["main.py"]
    assert list(summaries["packages"]) == [""]
    assert summaries["system"]["purpose"] == "Starts things."


def test_missing_workspace_file_makes_no_calls(
    storage: LocalStorage, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_run_folder(storage, order=[["app/gone.py"]])
    client = FakeClient(good_answers())
    monkeypatch.setattr(understanding, "make_client", lambda settings, fire: client)
    ctx = RunContext(
        run_id=RUN_ID,
        agent="understanding",
        loop_round=0,
        storage=storage,
        source=".",
        fire=lambda *args, **data: None,
    )
    with pytest.raises(UnderstandingError, match=r"app/gone\.py is in graph\.json but not in"):
        run_agent_step(UnderstandingAgent, ctx)
    assert client.calls == []
    assert not storage.exists(run_path(RUN_ID, "summaries.json"))


class FailingClient(FakeClient):
    """A client whose every call fails as if the API were down."""

    def ask_structured(
        self, prompt: str, schema: type[M], *, size: Size, purpose: str, system: str | None = None
    ) -> M:
        """Always fail with a plain LLMError, not a bad answer."""
        raise LLMError("Claude call failed (APIConnectionError)")


def test_llm_error_fails_the_agent(storage: LocalStorage, monkeypatch: pytest.MonkeyPatch) -> None:
    write_run_folder(storage)
    monkeypatch.setattr(understanding, "make_client", lambda settings, fire: FailingClient())
    ctx = RunContext(
        run_id=RUN_ID,
        agent="understanding",
        loop_round=0,
        storage=storage,
        source=".",
        fire=lambda *args, **data: None,
    )
    with pytest.raises(LLMError, match="APIConnectionError"):
        run_agent_step(UnderstandingAgent, ctx)
    assert not storage.exists(run_path(RUN_ID, "summaries.json"))
