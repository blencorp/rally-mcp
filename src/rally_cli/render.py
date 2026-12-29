"""Output helpers: Rich tables/panels for humans, JSON for scripts."""

from __future__ import annotations

import json
from typing import Any

from rich.console import Console
from rich.panel import Panel
from rich.table import Table

console = Console()
err_console = Console(stderr=True)

# Columns shown in the list/query table, in order.
TABLE_COLUMNS = [
    ("FormattedID", "ID"),
    ("_type", "Type"),
    ("Name", "Name"),
    ("state", "State"),
    ("Owner", "Owner"),
    ("Project", "Project"),
]


def _ref_display(value: Any) -> str:
    """Render a Rally value: reference objects show their _refObjectName."""
    if isinstance(value, dict):
        name = value.get("_refObjectName") or value.get("Name")
        if not name and "Count" in value:  # a collection, e.g. Tasks
            return str(value["Count"])
        return name or value.get("_ref", "") or ""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "yes" if value else "no"
    return str(value)


def _state(item: dict) -> str:
    return _ref_display(item.get("ScheduleState") or item.get("State") or "")


def _type(item: dict) -> str:
    t = item.get("_type", "")
    return {
        "HierarchicalRequirement": "Story",
        "Defect": "Defect",
        "Task": "Task",
        "Feature": "Feature",
    }.get(t, t)


def print_projects(items: list[dict], *, as_json: bool = False) -> None:
    if as_json:
        console.print_json(json.dumps(items, default=str))
        return
    if not items:
        console.print("[dim]No projects found.[/dim]")
        return
    table = Table(header_style="bold cyan")
    table.add_column("Name", overflow="fold")
    table.add_column("ObjectID")
    table.add_column("State")
    table.add_column("Parent", overflow="fold")
    for item in items:
        table.add_row(
            _ref_display(item.get("Name")),
            str(item.get("ObjectID", "")),
            _ref_display(item.get("State")),
            _ref_display(item.get("Parent")),
        )
    console.print(table)
    console.print(f"[dim]{len(items)} project(s).[/dim]")


def print_items(
    items: list[dict], *, as_json: bool = False, columns: list[str] | None = None
) -> None:
    """Print items as a table, or JSON.

    ``columns`` names Rally fields to show after ID/Type/Name in place of the
    default State/Owner/Project.
    """
    if as_json:
        console.print_json(json.dumps(items, default=str))
        return
    if not items:
        console.print("[dim]No matching work items.[/dim]")
        return
    table = Table(show_lines=False, header_style="bold cyan")
    shown = TABLE_COLUMNS
    if columns is not None:
        fixed = TABLE_COLUMNS[:3]  # ID, Type, Name
        fixed_keys = {key for key, _ in fixed}
        shown = fixed + [(c, c) for c in dict.fromkeys(columns) if c not in fixed_keys]
    for _, header in shown:
        table.add_column(header, overflow="fold")
    computed = {"_type": _type, "state": _state}
    for item in items:
        table.add_row(
            *(
                computed[key](item) if key in computed else _ref_display(item.get(key))
                for key, _ in shown
            )
        )
    console.print(table)
    console.print(f"[dim]{len(items)} item(s).[/dim]")


# Fields highlighted (in order) in the detail panel; everything else that is set
# follows underneath.
DETAIL_PRIMARY = [
    "FormattedID",
    "Name",
    "ScheduleState",
    "State",
    "Owner",
    "Project",
    "Iteration",
    "Release",
    "Priority",
    "Severity",
    "PlanEstimate",
    "Blocked",
]


def print_item_detail(item: dict, *, as_json: bool = False) -> None:
    if as_json:
        console.print_json(json.dumps(item, default=str))
        return

    title = item.get("FormattedID", "Work Item")
    name = _ref_display(item.get("Name"))
    table = Table.grid(padding=(0, 2))
    table.add_column(style="bold", justify="right")
    table.add_column(overflow="fold")

    shown = {"_type", "Name", "FormattedID"}
    for key in DETAIL_PRIMARY:
        if key in item and item[key] not in (None, ""):
            table.add_row(key, _ref_display(item[key]))
            shown.add(key)

    description = item.get("Description")
    if description:
        table.add_row("Description", _strip_html(description))
        shown.add("Description")

    header = f"[bold]{title}[/bold]  {name}"
    if item.get("_type"):
        header += f"  [dim]({_type(item)})[/dim]"
    console.print(Panel(table, title=header, title_align="left", border_style="cyan"))


def print_created(item: dict, base_url: str, *, as_json: bool = False) -> None:
    if as_json:
        console.print_json(json.dumps(item, default=str))
        return
    fid = item.get("FormattedID", "?")
    name = _ref_display(item.get("Name"))
    link = detail_url(item, base_url)
    console.print(f"[green]✓ Created {fid}[/green]  {name}")
    if link:
        console.print(f"  [dim]{link}[/dim]")


def detail_url(item: dict, base_url: str) -> str | None:
    """Best-effort browser URL for a created/looked-up item's detail page."""
    oid = item.get("ObjectID")
    if not oid:
        ref = item.get("_ref", "")
        oid = ref.rstrip("/").split("/")[-1] if ref else None
    if not oid:
        return None
    host = base_url.split("/slm/")[0]
    return f"{host}/#/detail/{_url_type(item)}/{oid}"


def _url_type(item: dict) -> str:
    return {
        "HierarchicalRequirement": "userstory",
        "Defect": "defect",
        "Task": "task",
    }.get(item.get("_type", ""), "artifact")


def _strip_html(text: str) -> str:
    import re

    text = re.sub(r"<br\s*/?>", "\n", text)
    text = re.sub(r"</p>", "\n", text)
    text = re.sub(r"<[^>]+>", "", text)
    return text.strip()
