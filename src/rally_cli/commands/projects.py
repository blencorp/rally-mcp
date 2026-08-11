"""`rally projects` — list Rally projects."""

from __future__ import annotations

import typer

from rally_core.errors import RallyCliError
from rally_core.query import PROJECT_FETCH, filter_projects, project_name_query

from ..render import err_console, print_projects
from . import build_client, get_config


def projects_cmd(
    ctx: typer.Context,
    contains: str = typer.Option(None, "--contains", help="Match a substring in the name."),
    workspace: str = typer.Option(None, "--workspace", help="Workspace ref/OID to scope to."),
    limit: int = typer.Option(200, "--limit", "-n", help="Maximum projects to return."),
    all_projects: bool = typer.Option(
        False, "--all", "-a", help="Ignore the configured projects list and show every project."
    ),
    as_json: bool = typer.Option(False, "--json", help="Emit raw JSON instead of a table."),
) -> None:
    """List projects (Name and ObjectID are what --project accepts).

    When the config file sets a `projects` list, only those are shown; pass
    --all to see everything the API key can reach.
    """
    query = project_name_query(contains)
    wanted = [] if all_projects else get_config(ctx).projects
    try:
        with build_client(ctx) as client:
            items = client.query(
                "project",
                query=query,
                fetch=PROJECT_FETCH,
                order="Name",
                workspace=workspace,
                # Filtering happens after the fetch, so don't let the cap trim
                # away configured projects before we get to look at them.
                limit=None if wanted else limit,
                project="",
            )
    except RallyCliError as exc:
        err_console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(1) from exc
    items = filter_projects(items, wanted)[:limit]
    print_projects(items, as_json=as_json)
