"""`project run <url-or-zip> [--stage <agent>]`: start a new run."""

from typing import Annotated

import typer

from project.commands._common import call_and_show
from project.orchestrator import start_run


def run(
    source: Annotated[str, typer.Argument(help="GitHub link or zip file of the legacy code")],
    stage: Annotated[
        str | None, typer.Option(help="Stop after this agent (run up to and including it)")
    ] = None,
) -> None:
    """Start a new run."""
    call_and_show(lambda: start_run(source, until=stage))


def register(app: typer.Typer) -> None:
    """Add the run command to the app."""
    app.command()(run)
