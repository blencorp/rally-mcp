"""`rally templates list|show` — inspect available templates."""

from __future__ import annotations

import typer
from rich.syntax import Syntax
from rich.table import Table

from rally_core import templates as templates_mod
from rally_core.errors import RallyCliError

from ..render import console, err_console

app = typer.Typer(help="List and inspect story/defect templates.", no_args_is_help=True)


@app.command("list")
def list_templates() -> None:
    """List available templates (user templates override builtins)."""
    items = templates_mod.list_templates()
    if not items:
        console.print("[dim]No templates found.[/dim]")
        return
    table = Table(header_style="bold cyan")
    table.add_column("Name")
    table.add_column("Type")
    table.add_column("Source")
    table.add_column("Placeholders", overflow="fold")
    for tmpl in items:
        table.add_row(
            tmpl.name,
            tmpl.kind or "-",
            tmpl.source,
            ", ".join(sorted(tmpl.placeholders())) or "-",
        )
    console.print(table)


@app.command("show")
def show(name: str = typer.Argument(..., help="Template name to display.")) -> None:
    """Show a template's raw contents."""
    try:
        tmpl = templates_mod.load_template(name)
    except RallyCliError as exc:
        err_console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(1) from exc
    console.print(Syntax(tmpl.raw, "markdown", theme="ansi_dark", word_wrap=True))
