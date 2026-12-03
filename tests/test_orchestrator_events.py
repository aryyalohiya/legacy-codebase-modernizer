"""Tests for the events the orchestrator fires: metrics, own events, hooks and the log file."""

import json

import pytest

from project.agents.base import Agent
from project.orchestrator import hooks
from project.orchestrator.hooks import Event, build_hook_bus, register_hook_factory
from project.orchestrator.pipeline import parse_pipeline
from project.orchestrator.run_folder import load_json, run_path
from project.orchestrator.runner import Orchestrator, add_metrics
from project.plugins.auto_approve import AutoApprove
from project.plugins.interfaces import Storage
from project.plugins.local_storage import LocalStorage
from project.plugins.logging_hook import LOG_FILE, LoggingHook
from tests.helpers import (
    ContextMetricsAgent,
    EventAgent,
    FirstAgent,
    FlakyAgent,
    MetricsAgent,
    Recorder,
    SecondAgent,
    make_orchestrator,
)

AGENTS: dict[str, type[Agent]] = {
    agent.name: agent
    for agent in (
        FirstAgent,
        SecondAgent,
        FlakyAgent,
        EventAgent,
        MetricsAgent,
        ContextMetricsAgent,
    )
}


class Broken:
    """A hook that always fails."""

    def handle(self, event: Event) -> None:
        raise RuntimeError("boom")


def test_metrics_are_summed_into_run_json(storage: LocalStorage) -> None:
    recorder = Recorder()
    orch = make_orchestrator(storage, [{"agent": "metrics_agent"}], AGENTS, hooks=[recorder])
    state = orch.start("src")
    saved = load_json(storage, state.run_id, "run.json")["agents"]["metrics_agent"]["metrics"]
    assert set(saved) == {"tokens", "cost_usd"}
    assert saved["tokens"] == 2000
    assert saved["cost_usd"] == pytest.approx(0.05)
    metrics_events = [e for e in recorder.events if e.name == "metrics"]
    assert [e.agent for e in metrics_events] == ["metrics_agent", "metrics_agent", "no_such_agent"]


def test_metrics_without_agent_go_to_running_agent(storage: LocalStorage) -> None:
    orch = make_orchestrator(storage, [{"agent": "context_metrics_agent"}], AGENTS)
    state = orch.start("src")
    assert state.agents["context_metrics_agent"].metrics == {"tokens": 300, "cost_usd": 0.01}
    note = load_json(storage, state.run_id, "context_metrics_agent.json")
    assert note["text"] == "context_metrics_agent"


def test_own_event_without_agent_belongs_to_running_agent(storage: LocalStorage) -> None:
    recorder = Recorder()
    orch = make_orchestrator(storage, [{"agent": "event_agent"}], AGENTS, hooks=[recorder])
    orch.start("src")
    llm_calls = [e for e in recorder.events if e.name == "llm_call"]
    assert len(llm_calls) == 1
    assert llm_calls[0].agent == "event_agent"
    assert llm_calls[0].data == {"tokens": 5}


def test_add_metrics_sums_numbers_and_skips_the_rest() -> None:
    metrics: dict[str, int | float] = {"tokens": 10}
    add_metrics(metrics, {"tokens": 5, "cost_usd": 0.5, "cached": True, "note": "text"})
    assert metrics == {"tokens": 15, "cost_usd": 0.5}


def test_broken_hook_does_not_break_the_run(storage: LocalStorage) -> None:
    orch = make_orchestrator(storage, [{"agent": "first"}], AGENTS, hooks=[Broken()])
    assert orch.start("src").status == "done"


def test_logging_hook_writes_one_line_per_agent(
    storage: LocalStorage, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(FlakyAgent, "should_fail", True)
    steps = [{"agent": "first"}, {"agent": "second"}, {"agent": "flaky"}]
    orch = make_orchestrator(storage, steps, AGENTS, hooks=[LoggingHook(storage)])
    state = orch.start("src")
    lines = storage.load(run_path(state.run_id, LOG_FILE)).decode("utf-8").splitlines()
    entries = [json.loads(line) for line in lines]
    assert [(e["agent"], e["event"]) for e in entries] == [
        ("first", "stage_finished"),
        ("second", "stage_finished"),
        ("flaky", "stage_failed"),
    ]
    second = entries[1]
    assert isinstance(second["duration_s"], float)
    assert second["input"]["first"]["text"] == "first"
    assert second["output"]["note"]["text"] == "after first"
    assert second["error"] is None
    assert entries[2]["error"] == "RuntimeError: simulated crash"


def test_new_hook_gets_every_event_without_editing_the_orchestrator(
    storage: LocalStorage, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(hooks, "_HOOK_FACTORIES", [])
    recorder = Recorder()

    @register_hook_factory
    def make_recorder(storage: Storage) -> Recorder:
        return recorder

    pipeline = parse_pipeline({"steps": [{"agent": "first"}]}, AGENTS)
    orch = Orchestrator(storage, AutoApprove(), pipeline, AGENTS, build_hook_bus(storage))
    orch.start("src")
    assert recorder.names() == ["run_started", "stage_started", "stage_finished", "run_finished"]
