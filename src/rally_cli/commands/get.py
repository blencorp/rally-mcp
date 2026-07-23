"""`rally get <FormattedID>` — look up a single work item."""

from __future__ import annotations

import typer

from rally_core.errors import RallyCliError
from rally_core.types import resolve_type

from ..render import err_console, print_item_detail
from . import build_client


def get_cmd(
    ctx: typer.Context,
    formatted_id: str = typer.Argument(..., help="FormattedID, e.g. US1234, DE567, F89"),
    type_: str = typer.Option(
        None, "--type", "-t", help="Force the work-item type instead of inferring from the prefix."
    ),
    fetch: str = typer.Option(
        None, "--fetch", help="Comma-separated field names to fetch (default: all)."
    ),
    as_json: bool = typer.Option(False, "--json", help="Emit raw JSON instead of a table."),
) -> None:
    """Look up a single work item by its FormattedID."""
    wsapi_type = None
    if type_:
        try:
            wsapi_type = resolve_type(type_)
        except ValueError as exc:
            raise typer.BadParameter(str(exc)) from exc
    fetch_fields: list[str] | bool = True
    if fetch:
        fetch_fields = [f.strip() for f in fetch.split(",") if f.strip()]
    try:
        with build_client(ctx) as client:
            item = client.get_by_formatted_id(
                formatted_id, wsapi_type=wsapi_type, fetch=fetch_fields
            )
    except RallyCliError as exc:
        err_console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(1) from exc
    print_item_detail(item, as_json=as_json)
