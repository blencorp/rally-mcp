"""`rally delete <FormattedID>` — permanently delete a work item."""

from __future__ import annotations

import typer

from rally_core.errors import RallyCliError
from rally_core.types import resolve_type

from ..render import console, err_console
from . import build_client


def delete_cmd(
    ctx: typer.Context,
    formatted_id: str = typer.Argument(..., help="FormattedID to delete, e.g. US1234, DE567"),
    type_: str = typer.Option(
        None, "--type", "-t", help="Force the work-item type instead of inferring from the prefix."
    ),
    assume_yes: bool = typer.Option(
        False, "--yes", "-y", help="Skip the confirmation prompt (deletion is permanent)."
    ),
) -> None:
    """Permanently delete a work item located by its FormattedID."""
    wsapi_type = None
    if type_:
        try:
            wsapi_type = resolve_type(type_)
        except ValueError as exc:
            raise typer.BadParameter(str(exc)) from exc

    fid = formatted_id.upper()
    # Destructive: default the confirmation to No.
    if not assume_yes and not typer.confirm(
        f"Permanently delete {fid} from Rally?", default=False
    ):
        raise typer.Exit(0)

    try:
        with build_client(ctx) as client:
            client.delete_by_formatted_id(formatted_id, wsapi_type=wsapi_type)
    except RallyCliError as exc:
        err_console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(1) from exc

    console.print(f"[green]✓ Deleted {fid}[/green]")
