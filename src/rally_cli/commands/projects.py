"""`rally projects` — list Rally projects."""

from __future__ import annotations

import typer

from rally_core.errors import RallyCliError
from rally_core.query import quote_value

from ..render import err_console, print_projects
from . import build_client

# Fields worth showing; Name/ObjectID feed the --project option elsewhere.
_FETCH = ["Name", "ObjectID", "State", "Parent"]


def projects_cmd(
    ctx: typer.Context,
    contains: str = typer.Option(None, "--contains", help="Match a substring in the name."),
    workspace: str = typer.Option(None, "--workspace", help="Workspace ref/OID to scope to."),
    limit: int = typer.Option(200, "--limit", "-n", help="Maximum projects to return."),
    as_json: bool = typer.Option(False, "--json", help="Emit raw JSON instead of a table."),
) -> None:
    """List projects (Name and ObjectID are what --project accepts)."""
    query = f"(Name contains {quote_value(contains)})" if contains else None
    try:
        with build_client(ctx) as client:
            items = client.query(
                "project",
                query=query,
                fetch=_FETCH,
                order="Name",
                workspace=workspace,
                limit=limit,
            )
    except RallyCliError as exc:
        err_console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(1) from exc
    print_projects(items, as_json=as_json)
