"""rally_core: shared library for the Rally (Broadcom Agile Central) WSAPI v2.0.

This package is the single source of truth for talking to Rally. It has no
dependency on Typer, Rich, or MCP — the CLI (`rally_cli`) and the MCP server
(`rally_mcp`) are thin adapters over it.
"""

__version__ = "0.1.0"
