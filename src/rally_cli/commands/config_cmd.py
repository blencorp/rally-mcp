"""`rally config init|show|path` — manage rally configuration."""

from __future__ import annotations

import stat
from importlib import resources

import typer
from rich.table import Table

from rally_core import config as config_mod

from ..render import console
from . import get_config

app = typer.Typer(help="Manage rally configuration.", no_args_is_help=True)

_CONFIG_TEMPLATE = """\
# rally configuration. The API key is best supplied via the RALLY_API_KEY
# environment variable rather than stored here.
[rally]
base_url = "{base_url}"
# api_key = "your-key"        # prefer the RALLY_API_KEY env var
# workspace = "/workspace/12345"
# project = "My Project"      # single default project: name, OID, or /project/12345 ref
# projects = ["Team A", "Team B"]   # or several — reads span them all
default_story_template = "user-story"
default_defect_template = "defect"
"""


@app.command("path")
def path() -> None:
    """Print the config file and templates directory paths."""
    console.print(f"config file:    {config_mod.config_file()}")
    console.print(f"templates dir:  {config_mod.user_templates_dir()}")


@app.command("show")
def show(ctx: typer.Context) -> None:
    """Show the effective configuration (API key redacted)."""
    cfg = get_config(ctx)
    table = Table.grid(padding=(0, 2))
    table.add_column(style="bold", justify="right")
    table.add_column()
    table.add_row("base_url", cfg.base_url)
    table.add_row("api_key", cfg.redacted_api_key())
    table.add_row("workspace", cfg.workspace or "(not set)")
    table.add_row("project", cfg.project or "(not set)")
    table.add_row("projects", ", ".join(cfg.projects) if cfg.projects else "(not set)")
    table.add_row("story template", cfg.default_story_template)
    table.add_row("defect template", cfg.default_defect_template)
    table.add_row("config file", str(config_mod.config_file()))
    console.print(table)


@app.command("init")
def init(
    force: bool = typer.Option(False, "--force", help="Overwrite an existing config file."),
) -> None:
    """Scaffold the config file and copy builtin templates to the user dir."""
    cfg_dir = config_mod.config_dir()
    cfg_dir.mkdir(parents=True, exist_ok=True)
    cfg_file = config_mod.config_file()

    if cfg_file.exists() and not force:
        console.print(
            f"[yellow]Config already exists:[/yellow] {cfg_file} (use --force to overwrite)"
        )
    else:
        cfg_file.write_text(
            _CONFIG_TEMPLATE.format(base_url=config_mod.DEFAULT_BASE_URL), encoding="utf-8"
        )
        console.print(f"[green]Wrote[/green] {cfg_file}")

    # The file may hold an API key, so tighten it even when we left it alone —
    # a hand-created config is world-readable under the default umask.
    if stat.S_IMODE(cfg_file.stat().st_mode) != 0o600:
        cfg_file.chmod(0o600)
        console.print(f"[green]Tightened[/green] {cfg_file} to mode 600")

    tmpl_dir = config_mod.user_templates_dir()
    tmpl_dir.mkdir(parents=True, exist_ok=True)
    root = resources.files("rally_core.templates_builtin")
    copied = 0
    for res in root.iterdir():
        if not res.name.endswith(".md"):
            continue
        dest = tmpl_dir / res.name
        if dest.exists() and not force:
            continue
        dest.write_text(res.read_text(encoding="utf-8"), encoding="utf-8")
        copied += 1
    console.print(f"[green]Copied[/green] {copied} template(s) to {tmpl_dir}")
