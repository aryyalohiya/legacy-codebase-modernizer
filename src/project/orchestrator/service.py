"""The public orchestrator functions.

Each one builds an Orchestrator from the settings and calls it. This is what the CLI
(and later the web API and the worker) use.
"""

from typing import Any

from project.agents.registry import get_agents
from project.orchestrator.hooks import build_hook_bus
from project.orchestrator.models import RunState
from project.orchestrator.pipeline import load_pipeline
from project.orchestrator.runner import Orchestrator
from project.plugins.registry import build_plugins
from project.settings import Settings, load_settings


def build_orchestrator(settings: Settings | None = None) -> Orchestrator:
    """An Orchestrator with the plug-ins, agents, pipeline and hooks named in the settings."""
    settings = settings or load_settings()
    plugins = build_plugins(settings)  # also loads every plug-in and hook module
    agents = get_agents()
    return Orchestrator(
        plugins.storage,
        plugins.approval,
        load_pipeline(settings.pipeline_file, agents),
        agents,
        build_hook_bus(plugins.storage),
    )


def create_run(source: str) -> RunState:
    """Make a new run without running it."""
    return build_orchestrator().create(source)


def start_run(source: str, until: str | None = None) -> RunState:
    """Make a new run and run it, stopping after the agent `until` if given."""
    return build_orchestrator().start(source, until)


def resume_run(run_id: str, until: str | None = None) -> RunState:
    """Continue a run from its first unfinished step."""
    return build_orchestrator().resume(run_id, until)


def rerun_stage(run_id: str, stage: str, extra: dict[str, Any] | None = None) -> RunState:
    """Run one agent of a run again, with optional extra input."""
    return build_orchestrator().rerun(run_id, stage, extra)


def approve(run_id: str) -> RunState:
    """Approve the pause a run is waiting at."""
    return build_orchestrator().approve(run_id)


def get_status(run_id: str) -> RunState:
    """The current state of a run."""
    return build_orchestrator().status(run_id)
