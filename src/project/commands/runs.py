"""`project resume / status / rerun`: commands that work on an existing run.

(`project approve` is added in Phase 5 with the real review flow.)
"""

from typing import Annotated

import typer

from project.commands._common import call_and_show
from project.orchestrator import get_status, rerun_stage, resume_run

RunId = Annotated[str, typer.Argument(help="Run id, e.g. 2026-12-02-001")]


def resume(
    run_id: RunId,
    stage: Annotated[
        str | None, typer.Option(help="Stop after this agent (run up to and including it)")
    ] = None,
) -> None:
    """Continue a stopped, failed or approved run from its first unfinished step."""
    call_and_show(lambda: resume_run(run_id, until=stage))


def status(run_id: RunId) -> None:
    """Show which agents are done, failed or pending."""
    call_and_show(lambda: get_status(run_id))


def rerun(
    run_id: RunId,
    agent: Annotated[str, typer.Argument(help="Agent to run again")],
) -> None:
    """Run one agent again from the saved files."""
    call_and_show(lambda: rerun_stage(run_id, agent))


def register(app: typer.Typer) -> None:
    """Add the resume, status and rerun commands to the app."""
    app.command()(resume)
    app.command()(status)
    app.command()(rerun)
