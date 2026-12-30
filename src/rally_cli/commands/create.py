"""`rally create story|defect` — create work items from templates."""

from __future__ import annotations

import json

import typer

from rally_core import templates as templates_mod
from rally_core.config import Config
from rally_core.errors import RallyCliError
from rally_core.query import parent_field, parent_type_offline, resolve_parent_fields
from rally_core.types import element_name

from ..render import console, err_console, print_created
from . import build_client, get_config, parse_set_options

app = typer.Typer(help="Create work items from templates.", no_args_is_help=True)


def _default_template(config: Config, kind: str) -> str:
    return config.default_story_template if kind == "story" else config.default_defect_template


def _create(
    ctx: typer.Context,
    *,
    kind: str,
    wsapi_type: str,
    template_name: str | None,
    title: str | None,
    set_pairs: list[str] | None,
    project: str | None,
    parent: str | None,
    dry_run: bool,
    no_input: bool,
    assume_yes: bool,
    as_json: bool,
) -> None:
    config = get_config(ctx)
    template_name = template_name or _default_template(config, kind)

    try:
        template = templates_mod.load_template(template_name)
    except RallyCliError as exc:
        err_console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(1) from exc

    context: dict[str, object] = {}
    if config.project:
        context["project"] = config.project
    context.update(parse_set_options(set_pairs))
    if title is not None:
        context["title"] = title
    elif "title" not in context and not no_input:
        context["title"] = typer.prompt("title")

    prompter = None if no_input else (lambda name: typer.prompt(name))
    try:
        fields = templates_mod.render(template, context, prompter=prompter)
    except RallyCliError as exc:
        err_console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(1) from exc

    # Reference fields. On a dry run we avoid network lookups (and don't require an
    # API key), showing the raw values instead.
    project_value = project if project is not None else config.project
    parent_value = parent

    if dry_run:
        if project_value and "Project" not in fields:
            fields["Project"] = project_value
        if parent_value:
            try:
                parent_type = parent_type_offline(parent_value)
                field = parent_field(wsapi_type, parent_type)
            except RallyCliError as exc:
                err_console.print(f"[red]Error:[/red] {exc}")
                raise typer.Exit(1) from exc
            fields[field] = parent_value
            if parent_type is None:
                err_console.print(
                    f"[yellow]Note:[/yellow] unrecognized ID prefix in {parent_value}, so "
                    f"{field} is a guess. A real create looks up the parent's type."
                )
        payload = {element_name(wsapi_type): fields}
        console.print(f"[bold]POST[/bold] {config.base_url}/{wsapi_type}/create")
        console.print_json(json.dumps(payload, default=str))
        console.print("[yellow]Dry run — nothing was created.[/yellow]")
        return

    try:
        with build_client(ctx) as client:
            if project_value:
                fields["Project"] = client.resolve_project(project_value)
            if parent_value:
                fields.update(resolve_parent_fields(client, wsapi_type, parent_value))

            _preview(wsapi_type, fields)
            if not assume_yes and not typer.confirm("Create this item in Rally?", default=True):
                raise typer.Exit(0)

            created = client.create(wsapi_type, fields)
    except RallyCliError as exc:
        err_console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(1) from exc

    print_created(created, config.base_url, as_json=as_json)


def _preview(wsapi_type: str, fields: dict) -> None:
    console.print(f"[bold cyan]About to create {wsapi_type}[/bold cyan]")
    for key, value in fields.items():
        shown = value if len(str(value)) <= 120 else f"{str(value)[:117]}..."
        console.print(f"  [bold]{key}[/bold]: {shown}")


@app.command("story")
def story(
    ctx: typer.Context,
    title: str = typer.Option(None, "--title", help="Story title (Name)."),
    template: str = typer.Option(None, "--template", "-T", help="Template name."),
    set_: list[str] = typer.Option(
        None, "--set", "-s", help="Set a template variable or Rally field: KEY=VALUE (repeatable)."
    ),
    project: str = typer.Option(None, "--project", "-p", help="Project name, OID, or ref."),
    parent: str = typer.Option(None, "--parent", help="Parent FormattedID (e.g. F123) or ref."),
    dry_run: bool = typer.Option(False, "--dry-run", help="Print the payload without creating."),
    no_input: bool = typer.Option(False, "--no-input", help="Never prompt; error on missing vars."),
    assume_yes: bool = typer.Option(False, "--yes", "-y", help="Skip the confirmation prompt."),
    as_json: bool = typer.Option(False, "--json", help="Emit the created item as JSON."),
) -> None:
    """Create a user story."""
    _create(
        ctx,
        kind="story",
        wsapi_type="hierarchicalrequirement",
        template_name=template,
        title=title,
        set_pairs=set_,
        project=project,
        parent=parent,
        dry_run=dry_run,
        no_input=no_input,
        assume_yes=assume_yes,
        as_json=as_json,
    )


@app.command("defect")
def defect(
    ctx: typer.Context,
    title: str = typer.Option(None, "--title", help="Defect title (Name)."),
    template: str = typer.Option(None, "--template", "-T", help="Template name."),
    set_: list[str] = typer.Option(
        None, "--set", "-s", help="Set a template variable or Rally field: KEY=VALUE (repeatable)."
    ),
    project: str = typer.Option(None, "--project", "-p", help="Project name, OID, or ref."),
    parent: str = typer.Option(None, "--parent", help="Parent story FormattedID or ref."),
    dry_run: bool = typer.Option(False, "--dry-run", help="Print the payload without creating."),
    no_input: bool = typer.Option(False, "--no-input", help="Never prompt; error on missing vars."),
    assume_yes: bool = typer.Option(False, "--yes", "-y", help="Skip the confirmation prompt."),
    as_json: bool = typer.Option(False, "--json", help="Emit the created item as JSON."),
) -> None:
    """Create a defect."""
    _create(
        ctx,
        kind="defect",
        wsapi_type="defect",
        template_name=template,
        title=title,
        set_pairs=set_,
        project=project,
        parent=parent,
        dry_run=dry_run,
        no_input=no_input,
        assume_yes=assume_yes,
        as_json=as_json,
    )
