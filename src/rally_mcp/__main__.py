"""Entry point for the Rally MCP server (stdio transport)."""

from __future__ import annotations

from .server import create_server


def main() -> None:
    """Run the Rally MCP server over stdio (for Claude Desktop / Claude Code)."""
    server = create_server()
    server.run()


if __name__ == "__main__":  # pragma: no cover
    main()
