"""Root Typer application for the rally CLI."""

from __future__ import annotations

import sys

import typer

from rally_core import config as config_mod

from . import __version__
from .commands import config_cmd, create, templates_cmd
from .commands.delete import delete_cmd
from .commands.get import get_cmd
from .commands.projects import projects_cmd
from .commands.query import query_cmd
from .commands.update import update_cmd

app = typer.Typer(
    name="rally",
    help="Look up, create, update, and delete Rally (Broadcom Agile Central) work items.",
    no_args_is_help=True,
    add_completion=True,
)


def _version_callback(value: bool) -> None:
    if value:
        typer.echo(f"rally {__version__}")
        raise typer.Exit()


def _use_utf8_output() -> None:
    """Write UTF-8 whatever the locale.

    Piped output on Windows defaults to a legacy code page (e.g. cp1252), which
    raises partway through on characters it lacks, truncating the output.
    ``backslashreplace`` covers lone surrogates, which UTF-8 can't encode; the
    resulting ``\\udXXX`` is still a valid JSON escape.
    """
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="backslashreplace")


@app.callback()
def main(
    ctx: typer.Context,
    version: bool = typer.Option(
        False, "--version", callback=_version_callback, is_eager=True, help="Show version and exit."
    ),
) -> None:
    """Load configuration once and stash it on the context for subcommands."""
    _use_utf8_output()
    ctx.obj = config_mod.load()


# Top-level commands.
app.command("get")(get_cmd)
app.command("query")(query_cmd)
app.command("update")(update_cmd)
app.command("delete")(delete_cmd)
app.command("projects")(projects_cmd)

# Command groups.
app.add_typer(create.app, name="create")
app.add_typer(templates_cmd.app, name="templates")
app.add_typer(config_cmd.app, name="config")


if __name__ == "__main__":  # pragma: no cover
    app()
