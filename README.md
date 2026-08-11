# rally-mcp

[![CI](https://github.com/blencorp/rally-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/blencorp/rally-mcp/actions/workflows/ci.yml)

Rally (Broadcom Agile Central) integration for the Web Services API (WSAPI v2.0),
shipped as three pieces over one shared core:

- **`rally_core`** — a presentation-free Python library wrapping the WSAPI
  (`RallyClient`: query, get, create, update, delete + query builders).
- **`rally` CLI** — a Typer command-line client.
- **`rally-mcp` server** — an [MCP](https://modelcontextprotocol.io) server exposing
  Rally to Claude and other MCP clients.

The CLI and MCP server are thin adapters; `rally_core` is the single source of truth
for talking to Rally.

## Install

```bash
pip install -e ".[dev]"     # from a clone (editable + pytest/respx/ruff)
```

Requires Python 3.10+.

## Authenticate

Create an API key at <https://rally1.rallydev.com/login/accounts/index.html#/keys>, then:

```bash
export RALLY_API_KEY="_your_key_here"
```

Authentication uses the `zsessionid` header (not `Authorization: Bearer`). Other env
overrides: `RALLY_BASE_URL`, `RALLY_WORKSPACE`, `RALLY_PROJECT`, `RALLY_PROJECTS`.
Configuration precedence is **environment variable → config file → built-in default**;
the CLI reads an optional `~/.config/rally-mcp/config.toml` (`rally config init`
scaffolds it).

### Default project scope

Set one project, or several, and reads use them when no project is given explicitly:

```toml
[rally]
project = "My Team"                  # a single default, or…
projects = ["Team A", "Team B"]      # …several (RALLY_PROJECTS="Team A,Team B")
```

Entries are project names, ObjectIDs, or `/project/12345` refs. `project` (singular)
wins if both are set. With several projects configured:

- `rally query` / `rally_query` add an OR clause to the query
  (`((Project.ObjectID = 111) OR (Project.ObjectID = 222))`) rather than issuing
  one request per project, so `--order`, `--limit`, and pagination still apply
  across the whole result set. `--project` overrides the list entirely.
- `rally projects` / `rally_list_projects` show only the configured projects;
  pass `--all` (`all_projects=true`) to list everything the key can reach.
- `rally create` refuses to guess which project to create in — pass `--project`.

**Sub-projects:** a single `project` uses Rally's `projectScopeDown`, which includes
its children. The multi-project OR clause matches only the projects you name. If your
projects share a parent, prefer the singular `project` set to that parent — it covers
the whole subtree in one query and is the better fit.

## CLI

```bash
rally get US1234                              # look up by FormattedID (type inferred)
rally query --owner me --project "My Team"    # your open stories + defects (excludes Accepted)
rally query -t defect --state Open            # defects in a specific state
rally create story --title "New thing"        # create from a Markdown+frontmatter template
rally create defect --title "Boom" --dry-run  # preview the payload, no network
rally update US1234 --set ScheduleState=Completed
rally delete DE567                            # permanent; prompts unless --yes
rally projects --contains "Team"              # find project name/OID for --project
```

Every command takes `--json` for machine-readable output.

## MCP server

Run over stdio (the standard transport for Claude Desktop / Claude Code):

```bash
rally-mcp
```

Add it to an MCP client config, e.g. Claude Code:

```json
{
  "mcpServers": {
    "rally": {
      "command": "rally-mcp",
      "env": { "RALLY_API_KEY": "_your_key_here" }
    }
  }
}
```

Inspect it interactively:

```bash
npx @modelcontextprotocol/inspector rally-mcp
```

### Tools

| Tool | Notes |
|---|---|
| `rally_query` | Filtered list (type/query/project/owner/state/contains/order/limit) |
| `rally_get` | Fetch one item by FormattedID |
| `rally_list_projects` | Projects (Name/ObjectID for `project` args) |
| `rally_create_story` | Create a user story |
| `rally_create_defect` | Create a defect |
| `rally_update` | Update fields on an item by FormattedID |
| `rally_delete` | **Gated** — registered only when `RALLY_MCP_ALLOW_DELETE=1` |

Write safety:

- `RALLY_MCP_READONLY=1` — disables all write tools (create/update/delete).
- `RALLY_MCP_ALLOW_DELETE=1` — registers the destructive `rally_delete` tool
  (off by default).

See [SECURITY.md](SECURITY.md) for credential handling and for what read-only does
and doesn't guarantee.

The stdio server is the default; HTTP/SSE transport can be added later without
touching the tools.

## Develop

```bash
pytest                # WSAPI is mocked with respx — no network
ruff check            # lint (line length 100)
```

## Architecture

```
rally_core/   client.py · config.py · types.py · errors.py · query.py · templates.py
rally_cli/    cli.py · commands/ · render.py            (imports rally_core)
rally_mcp/    server.py · __main__.py                   (imports rally_core)
```

- **Key WSAPI invariant:** Rally returns HTTP 200 even on logical failures, embedding
  problems in an `Errors` array inside a single-key result wrapper. `RallyClient._check()`
  unwraps every response and raises `RallyError` when `Errors` is non-empty.
- `query()` transparently paginates. `resolve_project()` caches name→ref lookups.
- Errors raise `RallyCliError` subclasses; the CLI converts them to exit codes, the MCP
  server to `ToolError`.
