"""`rally query` — list work items matching filters."""

from __future__ import annotations

import typer

from rally_core.errors import RallyCliError
from rally_core.query import build_query
from rally_core.types import resolve_type

from ..render import err_console, print_items
from . import build_client


def query_cmd(
    ctx: typer.Context,
    type_: str = typer.Option(
        "artifact", "--type", "-t", help="Type: story, defect, artifact, feature, task, ..."
    ),
    raw_query: str = typer.Option(
        None, "--query", "-q", help='Raw WSAPI query, e.g. (State = "Defined").'
    ),
    project: list[str] = typer.Option(
        None,
        "--project",
        "-p",
        help="Project name, OID, or ref (default: configured project). Repeat to "
        "match any of several projects (sub-projects not included).",
    ),
    owner: str = typer.Option(None, "--owner", help='Owner name/email, or "me".'),
    state: str = typer.Option(None, "--state", help="ScheduleState/State value, e.g. Defined."),
    contains: str = typer.Option(None, "--contains", help="Match a substring in Name."),
    fetch: str = typer.Option(None, "--fetch", help="Comma-separated fields to fetch."),
    order: str = typer.Option(None, "--order", help='Sort, e.g. "Rank" or "CreationDate DESC".'),
    limit: int = typer.Option(50, "--limit", "-n", help="Maximum items to return."),
    all_states: bool = typer.Option(False, "--all", help="Include Accepted items."),
    as_json: bool = typer.Option(False, "--json", help="Emit raw JSON instead of a table."),
) -> None:
    """Query work items with convenience filters (AND-combined with --query).

    Defaults to all artifact types (stories + defects) excluding Accepted items.
    Pass --state to filter to a specific state, or --all to include everything.
    """
    try:
        wsapi_type = resolve_type(type_)
    except ValueError as exc:
        raise typer.BadParameter(str(exc)) from exc

    fetch_fields: list[str] | None = None
    if fetch:
        fetch_fields = [f.strip() for f in fetch.split(",") if f.strip()]

    try:
        with build_client(ctx) as client:
            query = build_query(
                client,
                wsapi_type,
                raw_query=raw_query,
                state=state,
                contains=contains,
                owner=owner,
                all_states=all_states,
            )
            items = client.query(
                wsapi_type,
                query=query,
                fetch=fetch_fields,
                order=order,
                project=_project_scope(project),
                limit=limit,
            )
    except RallyCliError as exc:
        err_console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(1) from exc
    print_items(items, as_json=as_json)


def _project_scope(projects: list[str] | None) -> str | list[str] | None:
    """Map repeated ``--project`` values onto ``RallyClient.query``'s ``project``.

    None keeps the configured default; one value keeps ``projectScopeDown``.
    """
    if not projects:
        return None
    return projects[0] if len(projects) == 1 else list(projects)
