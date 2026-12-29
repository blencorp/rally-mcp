"""`rally update <FormattedID>` — modify fields on an existing work item."""

from __future__ import annotations

import typer

from rally_core.errors import RallyCliError
from rally_core.query import item_type, resolve_parent_fields
from rally_core.types import resolve_type

from ..render import console, err_console, print_created
from . import build_client, parse_set_options


def update_cmd(
    ctx: typer.Context,
    formatted_id: str = typer.Argument(..., help="FormattedID to update, e.g. US1234, DE567"),
    set_: list[str] = typer.Option(
        None, "--set", "-s", help="Set a Rally field: KEY=VALUE (repeatable)."
    ),
    type_: str = typer.Option(
        None, "--type", "-t", help="Force the work-item type instead of inferring from the prefix."
    ),
    project: str = typer.Option(None, "--project", "-p", help="Reassign Project (name/OID/ref)."),
    parent: str = typer.Option(None, "--parent", help="Reparent to a FormattedID or ref."),
    assume_yes: bool = typer.Option(False, "--yes", "-y", help="Skip the confirmation prompt."),
    as_json: bool = typer.Option(False, "--json", help="Emit the updated item as JSON."),
) -> None:
    """Update fields on a work item located by its FormattedID.

    Field values come from repeated ``--set Field=Value``; ``--project`` and
    ``--parent`` are resolved to Rally references before the write.
    """
    wsapi_type = None
    if type_:
        try:
            wsapi_type = resolve_type(type_)
        except ValueError as exc:
            raise typer.BadParameter(str(exc)) from exc

    fields: dict[str, object] = dict(parse_set_options(set_))
    if not fields and project is None and parent is None:
        raise typer.BadParameter("Nothing to update: pass --set, --project, or --parent.")

    try:
        with build_client(ctx) as client:
            if project is not None:
                fields["Project"] = client.resolve_project(project)
            if parent is not None:
                child_type = item_type(client, formatted_id, wsapi_type)
                fields.update(resolve_parent_fields(client, child_type, parent))

            _preview(formatted_id, fields)
            if not assume_yes and not typer.confirm(
                f"Update {formatted_id.upper()} in Rally?", default=True
            ):
                raise typer.Exit(0)

            updated = client.update_by_formatted_id(
                formatted_id, fields, wsapi_type=wsapi_type
            )
    except RallyCliError as exc:
        err_console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(1) from exc

    config = ctx.obj
    console.print(f"[green]✓ Updated {formatted_id.upper()}[/green]")
    print_created(updated, config.base_url, as_json=as_json)


def _preview(formatted_id: str, fields: dict) -> None:
    console.print(f"[bold cyan]About to update {formatted_id.upper()}[/bold cyan]")
    for key, value in fields.items():
        shown = value if len(str(value)) <= 120 else f"{str(value)[:117]}..."
        console.print(f"  [bold]{key}[/bold]: {shown}")
