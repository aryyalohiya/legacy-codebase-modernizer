"""The `project` command.

Commands are loaded from the commands/ folder at startup. To add commands, add a module
there with a register(app) function; this file is not edited.
"""

import typer

from project.discovery import import_submodules
from project.plugins.registry import build_plugins
from project.settings import SettingsError, load_settings

app = typer.Typer(help="Legacy Codebase Modernizer", no_args_is_help=True)


@app.callback()
def startup() -> None:
    """Check settings and plug-in names before any command runs."""
    try:
        build_plugins(load_settings())
    except SettingsError as error:
        typer.echo(f"Error: {error}", err=True)
        raise typer.Exit(1) from error


def register_commands(target: typer.Typer) -> None:
    """Add the commands of every module in project.commands that has a register function."""
    for module in import_submodules("project.commands"):
        register = getattr(module, "register", None)
        if register is not None:
            register(target)


register_commands(app)
