"""Tests for the two Phase 1 dummy agents, each run on its own."""

from typing import Any

from project.agents.base import RunContext
from project.agents.dummy_count import CountOutput, DummyCount
from project.agents.dummy_loop import DummyLoop, LoopOutput, LoopResult
from project.agents.registry import get_agents
from project.orchestrator.run_folder import run_path
from project.orchestrator.runner import run_agent_step
from project.plugins.local_storage import LocalStorage
from tests.conftest import FIXTURES

RUN_ID = "2026-12-02-001"


def ignore_event(name: str, **data: Any) -> None:
    """A fire function that does nothing."""


def context(storage: LocalStorage, agent: str, source: str = "") -> RunContext:
    """A RunContext for one agent of RUN_ID whose events go nowhere."""
    return RunContext(
        run_id=RUN_ID, agent=agent, loop_round=0, storage=storage, source=source, fire=ignore_event
    )


def copy_fixture(storage: LocalStorage, name: str) -> None:
    """Put a fixture file into the run folder."""
    storage.save(run_path(RUN_ID, name), (FIXTURES / name).read_bytes())


def run_loop(storage: LocalStorage) -> LoopResult:
    """Run dummy_loop once and return the loop.json it saved."""
    _, output = run_agent_step(DummyLoop, context(storage, "dummy_loop"))
    assert isinstance(output, LoopOutput)
    return output.loop


def test_dummy_count_counts_files_in_a_folder(storage: LocalStorage) -> None:
    source = str(FIXTURES / "dummy_count")
    _, output = run_agent_step(DummyCount, context(storage, "dummy_count", source))
    assert isinstance(output, CountOutput)
    assert output.count.files == 3
    assert output.count.folder == source
    assert storage.exists(run_path(RUN_ID, "count.json"))


def test_dummy_count_gives_zero_for_a_url(storage: LocalStorage) -> None:
    ctx = context(storage, "dummy_count", "https://github.com/example/old-repo")
    _, output = run_agent_step(DummyCount, ctx)
    assert isinstance(output, CountOutput)
    assert output.count.files == 0


def test_dummy_loop_first_attempt(storage: LocalStorage) -> None:
    copy_fixture(storage, "count.json")
    result = run_loop(storage)
    assert (result.attempt, result.needs_rework) == (1, True)


def test_dummy_loop_second_attempt_from_fixture(storage: LocalStorage) -> None:
    copy_fixture(storage, "count.json")
    copy_fixture(storage, "loop.json")
    result = run_loop(storage)
    assert (result.attempt, result.needs_rework) == (2, True)


def test_dummy_loop_third_attempt_is_happy(storage: LocalStorage) -> None:
    copy_fixture(storage, "count.json")
    copy_fixture(storage, "loop.json")
    run_loop(storage)  # attempt 2 writes loop.json
    result = run_loop(storage)
    assert (result.attempt, result.needs_rework) == (3, False)


def test_both_agents_are_registered() -> None:
    agents = get_agents()
    assert agents["dummy_count"] is DummyCount
    assert agents["dummy_loop"] is DummyLoop
