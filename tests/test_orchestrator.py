"""Tests for the orchestrator: running, failing, pausing, looping, stopping and rerunning."""

from datetime import date
from typing import Any

import pytest

from project.agents.base import Agent
from project.orchestrator.models import RunState
from project.orchestrator.run_folder import read_state, run_path
from project.orchestrator.runner import OrchestratorError
from project.plugins.local_storage import LocalStorage
from tests.helpers import (
    AlwaysReworkAgent,
    FirstAgent,
    FlakyAgent,
    NeverApprove,
    Recorder,
    ReworkTwiceAgent,
    SecondAgent,
    make_orchestrator,
)

AGENTS: dict[str, type[Agent]] = {
    agent.name: agent
    for agent in (FirstAgent, SecondAgent, FlakyAgent, ReworkTwiceAgent, AlwaysReworkAgent)
}


def steps(*names: str) -> list[dict[str, Any]]:
    """Agent steps for these agent names."""
    return [{"agent": name} for name in names]


def test_two_agent_run_finishes(storage: LocalStorage) -> None:
    recorder = Recorder()
    orch = make_orchestrator(storage, steps("first", "second"), AGENTS, hooks=[recorder])
    state = orch.start("some/folder")
    assert state.status == "done"
    assert read_state(storage, state.run_id) == state
    assert storage.exists(run_path(state.run_id, "first.json"))
    assert storage.exists(run_path(state.run_id, "second.json"))
    assert recorder.names()[0] == "run_started"
    assert recorder.names()[-1] == "run_finished"


def test_run_ids_count_up(storage: LocalStorage) -> None:
    orch = make_orchestrator(storage, steps("first"), AGENTS)
    today = date.today().isoformat()
    assert orch.start("a").run_id == f"{today}-001"
    assert orch.start("b").run_id == f"{today}-002"


def test_failed_run_resumes_without_rerunning_done_agents(
    storage: LocalStorage, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(FlakyAgent, "should_fail", True)
    recorder = Recorder()
    orch = make_orchestrator(storage, steps("first", "flaky", "second"), AGENTS, hooks=[recorder])
    state = orch.start("src")
    assert state.status == "failed"
    error = state.agents["flaky"].error
    assert error is not None
    assert (error.type, error.message) == ("RuntimeError", "simulated crash")
    assert state.agents["second"].status == "pending"
    assert "run_failed" in recorder.names()

    monkeypatch.setattr(FlakyAgent, "should_fail", False)
    recorder.events.clear()
    state = orch.resume(state.run_id)
    assert state.status == "done"
    assert state.agents["flaky"].error is None
    assert recorder.started_agents() == ["flaky", "second"]


def test_pause_waits_for_approval(storage: LocalStorage) -> None:
    pipeline = [{"agent": "first"}, {"pause": "review"}, {"agent": "second"}]
    orch = make_orchestrator(storage, pipeline, AGENTS, approval=NeverApprove())
    state = orch.start("src")
    assert (state.status, state.paused_at) == ("paused", "review")

    state = orch.resume(state.run_id)
    assert (state.status, state.paused_at) == ("paused", "review")

    orch.approve(state.run_id)
    state = orch.resume(state.run_id)
    assert state.status == "done"
    assert state.paused_at is None


def test_paused_at_cleared_even_if_later_agent_fails(
    storage: LocalStorage, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(FlakyAgent, "should_fail", True)
    pipeline = [{"agent": "first"}, {"pause": "review"}, {"agent": "flaky"}]
    orch = make_orchestrator(storage, pipeline, AGENTS, approval=NeverApprove())
    state = orch.start("src")
    orch.approve(state.run_id)
    state = orch.resume(state.run_id)
    assert state.status == "failed"
    assert state.paused_at is None
    assert read_state(storage, state.run_id).paused_at is None


def test_approve_refuses_runs_not_paused(storage: LocalStorage) -> None:
    orch = make_orchestrator(storage, steps("first", "second"), AGENTS)
    done = orch.start("src")
    with pytest.raises(OrchestratorError, match="is not waiting at a pause"):
        orch.approve(done.run_id)
    stopped = orch.start("src", until="first")
    with pytest.raises(OrchestratorError, match="is not waiting at a pause"):
        orch.approve(stopped.run_id)


def test_loop_ends_when_no_rework_needed(storage: LocalStorage) -> None:
    pipeline: list[dict[str, Any]] = [
        {"agent": "rework_twice"},
        {"loop": {"from": "rework_twice", "back_to": "rework_twice", "max": 4}},
    ]
    state = make_orchestrator(storage, pipeline, AGENTS).start("src")
    assert state.status == "done"
    assert state.loop_round == 2


def test_loop_stops_at_max(storage: LocalStorage) -> None:
    recorder = Recorder()
    pipeline: list[dict[str, Any]] = [
        {"agent": "always_rework"},
        {"loop": {"from": "always_rework", "back_to": "always_rework", "max": 3}},
    ]
    state = make_orchestrator(storage, pipeline, AGENTS, hooks=[recorder]).start("src")
    assert state.status == "done"
    assert state.loop_round == 3
    assert recorder.started_agents() == ["always_rework"] * 4


def test_loop_reruns_every_agent_from_back_to(storage: LocalStorage) -> None:
    recorder = Recorder()
    pipeline: list[dict[str, Any]] = [
        {"agent": "first"},
        {"agent": "second"},
        {"agent": "always_rework"},
        {"loop": {"from": "always_rework", "back_to": "second", "max": 1}},
    ]
    state = make_orchestrator(storage, pipeline, AGENTS, hooks=[recorder]).start("src")
    assert state.status == "done"
    assert recorder.started_agents() == [
        "first",
        "second",
        "always_rework",
        "second",
        "always_rework",
    ]


def test_until_stops_after_that_agent(storage: LocalStorage) -> None:
    recorder = Recorder()
    orch = make_orchestrator(storage, steps("first", "second"), AGENTS, hooks=[recorder])
    state = orch.start("src", until="first")
    assert (state.status, state.paused_at) == ("stopped", None)
    assert "run_stopped" in recorder.names()
    assert state.agents["second"].status == "pending"

    recorder.events.clear()
    state = orch.resume(state.run_id)
    assert state.status == "done"
    assert recorder.started_agents() == ["second"]


def test_resume_with_until_stops_there(storage: LocalStorage) -> None:
    orch = make_orchestrator(storage, steps("first", "second", "flaky"), AGENTS)
    state = orch.start("src", until="first")
    state = orch.resume(state.run_id, until="second")
    assert state.status == "stopped"
    assert state.agents["second"].status == "done"
    assert state.agents["flaky"].status == "pending"


def test_unknown_until_creates_no_run(storage: LocalStorage) -> None:
    orch = make_orchestrator(storage, steps("first"), AGENTS)
    with pytest.raises(OrchestratorError, match="--stage 'nope' is not an agent"):
        orch.start("src", until="nope")
    assert not storage.root.exists() or not any(storage.root.iterdir())


def test_create_runs_nothing_then_resume_starts(storage: LocalStorage) -> None:
    recorder = Recorder()
    orch = make_orchestrator(storage, steps("first"), AGENTS, hooks=[recorder])
    created = orch.create("src")
    assert read_state(storage, created.run_id).status == "created"
    assert created.agents["first"].status == "pending"
    assert recorder.events == []

    state = orch.resume(created.run_id)
    assert state.status == "done"
    assert "run_started" in recorder.names()
    assert "run_resumed" not in recorder.names()


def test_rerun_with_extra_input(storage: LocalStorage) -> None:
    recorder = Recorder()
    orch = make_orchestrator(storage, steps("first", "second"), AGENTS, hooks=[recorder])
    state = orch.start("src", until="first")
    orch.start("other")  # a second run, to show rerun only touches its own run

    rerun = orch.rerun(state.run_id, "second", extra={"first": {"text": "feedback"}})
    assert rerun.status == "stopped"  # unchanged
    finished = [e for e in recorder.events if e.name == "stage_finished" and e.agent == "second"]
    assert finished[-1].data["input"]["first"]["text"] == "feedback"
    assert finished[-1].data["output"]["note"]["text"] == "after feedback"


def test_rerun_with_broken_extra_fails_the_agent(storage: LocalStorage) -> None:
    orch = make_orchestrator(storage, steps("first", "second"), AGENTS)
    state = orch.start("src", until="first")
    rerun = orch.rerun(state.run_id, "second", extra={"first": "not a note"})
    assert rerun.status == "stopped"
    error = rerun.agents["second"].error
    assert error is not None and error.type == "ValidationError"
    assert read_state(storage, state.run_id) == rerun


def test_rerun_unknown_stage(storage: LocalStorage) -> None:
    orch = make_orchestrator(storage, steps("first"), AGENTS)
    state = orch.start("src")
    with pytest.raises(OrchestratorError, match="'nope' is not an agent in the pipeline"):
        orch.rerun(state.run_id, "nope")


def test_pipeline_gaining_an_agent(storage: LocalStorage) -> None:
    old = make_orchestrator(storage, steps("first"), AGENTS)
    created = old.create("src")
    stopped = old.start("src", until="first")

    new = make_orchestrator(storage, steps("first", "second"), AGENTS)
    state = new.resume(created.run_id)
    assert state.status == "done"
    assert state.agents["second"].status == "done"

    state = new.rerun(stopped.run_id, "second")
    assert state.agents["second"].status == "done"


def test_resume_of_done_run_changes_nothing(storage: LocalStorage) -> None:
    recorder = Recorder()
    orch = make_orchestrator(storage, steps("first"), AGENTS, hooks=[recorder])
    done = orch.start("src")
    recorder.events.clear()
    state: RunState = orch.resume(done.run_id)
    assert state == done
    assert read_state(storage, done.run_id) == done
    assert recorder.events == []
