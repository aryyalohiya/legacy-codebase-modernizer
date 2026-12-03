"""Tests for the hook bus."""

import pytest

from project.orchestrator import hooks
from project.orchestrator.hooks import Event, HookBus, build_hook_bus, register_hook_factory
from project.plugins.interfaces import Storage
from project.plugins.local_storage import LocalStorage


class Recorder:
    """A hook that keeps every event it gets."""

    def __init__(self) -> None:
        self.events: list[Event] = []

    def handle(self, event: Event) -> None:
        self.events.append(event)


class Broken:
    """A hook that always fails."""

    def handle(self, event: Event) -> None:
        raise RuntimeError("boom")


def test_fire_reaches_registered_hook() -> None:
    bus = HookBus()
    recorder = Recorder()
    bus.register(recorder)
    bus.fire("custom", "run-1", extra=1)
    assert recorder.events == [Event("custom", "run-1", data={"extra": 1})]


def test_agent_and_error_are_own_fields() -> None:
    recorder = Recorder()
    bus = HookBus([recorder])
    bus.fire("stage_failed", "run-1", agent="count", error="bad input")
    event = recorder.events[0]
    assert event.agent == "count"
    assert event.error == "bad input"
    assert event.data == {}


def test_broken_hook_does_not_stop_others() -> None:
    recorder = Recorder()
    bus = HookBus([Broken(), recorder])
    bus.fire("custom", "run-1")  # must not raise
    assert len(recorder.events) == 1


def test_build_hook_bus_uses_registered_factories(
    storage: LocalStorage, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(hooks, "_HOOK_FACTORIES", [])
    recorder = Recorder()

    @register_hook_factory
    def make_recorder(storage: Storage) -> Recorder:
        return recorder

    bus = build_hook_bus(storage)
    assert bus.hooks == [recorder]
