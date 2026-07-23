"""CLI subcommands for the rally CLI (thin adapters over rally_core)."""

from __future__ import annotations

import typer

from rally_core.client import RallyClient
from rally_core.config import Config


def get_config(ctx: typer.Context) -> Config:
    """Return the Config stashed on the Typer context by the root callback."""
    if ctx.obj is None:
        from rally_core import config as config_module

        ctx.obj = config_module.load()
    return ctx.obj


def build_client(ctx: typer.Context) -> RallyClient:
    """Build a RallyClient from the active config (validates the API key)."""
    return RallyClient(get_config(ctx))


def parse_set_options(pairs: list[str] | None) -> dict[str, str]:
    """Parse repeated ``--set KEY=VALUE`` options into a dict."""
    result: dict[str, str] = {}
    for pair in pairs or []:
        if "=" not in pair:
            raise typer.BadParameter(f"--set expects KEY=VALUE, got '{pair}'")
        key, value = pair.split("=", 1)
        result[key.strip()] = value
    return result
