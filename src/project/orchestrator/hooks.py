"""The hook bus: events the orchestrator fires, and the hooks that receive them.

- Hooks are the observer pattern: the orchestrator fires events and every registered hook
  gets them.
- New hooks are added by calling register_hook_factory in a new module, never by editing
  the orchestrator.
- Any code can fire its own events (e.g. "llm_call" later) through RunContext.fire.
- Hooks never write run.json. To record numbers, fire a "metrics" event and the orchestrator
  adds them to that agent's metrics.
- An event fired through a RunContext without agent= belongs to the running agent.
"""

import logging
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import Any, Protocol

from project.plugins.interfaces import Storage

logger = logging.getLogger(__name__)

RUN_STARTED = "run_started"
STAGE_STARTED = "stage_started"
STAGE_FINISHED = "stage_finished"
STAGE_FAILED = "stage_failed"
RUN_PAUSED = "run_paused"
RUN_STOPPED = "run_stopped"
RUN_RESUMED = "run_resumed"
RUN_FINISHED = "run_finished"
RUN_FAILED = "run_failed"
METRICS = "metrics"  # numbers the orchestrator sums into the agent's metrics in run.json


@dataclass(frozen=True)
class Event:
    """One thing that happened during a run."""

    name: str
    run_id: str
    agent: str | None = None
    error: str | None = None
    data: dict[str, Any] = field(default_factory=dict)  # anything else, e.g. input, output, timing


class Hook(Protocol):
    """Anything with a handle(event) method can be a hook."""

    def handle(self, event: Event) -> None: ...


class HookBus:
    """Holds the hooks of one orchestrator and sends every event to all of them."""

    def __init__(self, hooks: Iterable[Hook] = ()) -> None:
        self.hooks: list[Hook] = list(hooks)

    def register(self, hook: Hook) -> None:
        """Add one more hook."""
        self.hooks.append(hook)

    def fire(
        self,
        name: str,
        run_id: str,
        agent: str | None = None,
        error: str | None = None,
        **data: Any,
    ) -> None:
        """Build one Event and give it to every hook."""
        event = Event(name=name, run_id=run_id, agent=agent, error=error, data=data)
        for hook in self.hooks:
            try:
                hook.handle(event)
            except Exception:
                # a broken hook must never break a run
                logger.exception("Hook %r failed on event %r", hook, name)


HookFactory = Callable[[Storage], Hook]
_HOOK_FACTORIES: list[HookFactory] = []


def register_hook_factory(factory: HookFactory) -> HookFactory:
    """Decorator: register a function that builds a hook from the run storage."""
    _HOOK_FACTORIES.append(factory)
    return factory


def build_hook_bus(storage: Storage) -> HookBus:
    """A HookBus with one hook from every registered factory."""
    # plug-ins must be loaded first, so their factories are registered
    return HookBus(factory(storage) for factory in _HOOK_FACTORIES)
