"""Shared printing and error handling for CLI commands (has no commands of its own)."""

from collections.abc import Callable

import typer

from project.orchestrator.models import RunState
from project.orchestrator.pipeline import PipelineError
from project.orchestrator.run_folder import RunNotFoundError, RunStateError
from project.orchestrator.runner import OrchestratorError
from project.settings import SettingsError

# errors that mean "the user asked for something wrong": shown as one line, no traceback
KNOWN_ERRORS = (SettingsError, PipelineError, RunNotFoundError, RunStateError, OrchestratorError)


def call_and_show(action: Callable[[], RunState]) -> None:
    """Run the action and show the run it returns. Exit 1 on a known error or a failed run."""
    try:
        state = action()
    except KNOWN_ERRORS as error:
        typer.echo(f"Error: {error}", err=True)
        raise typer.Exit(1) from error
    show(state)
    if state.status == "failed":
        raise typer.Exit(1)


def show(state: RunState) -> None:
    """Print the run's status line, then one line per agent."""
    line = f"Run {state.run_id}: {state.status} (loop round {state.loop_round})"
    if state.status == "paused":
        line += f", waiting at pause '{state.paused_at}'"
    typer.echo(line)
    for name, record in state.agents.items():
        agent_line = f"  {name:<20}{record.status}"
        if record.error is not None:
            agent_line += f"  {record.error.type}: {record.error.message}"
        typer.echo(agent_line)
