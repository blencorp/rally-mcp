# rally-mcp

[![CI](https://github.com/blencorp/rally-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/blencorp/rally-mcp/actions/workflows/ci.yml)

> **Unofficial, not affiliated with or endorsed by Broadcom.**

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

Requires Python 3.10+. This installs two commands, `rally` and `rally-mcp`.

**`rally` not found / not recognized?** pip put the commands in a directory that isn't
on your `PATH`. This is common on Windows, where pip falls back to a per-user install
if Python lives in `Program Files`. Print that per-user directory with:

```powershell
python -c "import sysconfig; print(sysconfig.get_path('scripts', 'nt_user'))"
```

Add it to your `PATH` and open a new terminal, or use the full path to `rally.exe` and
`rally-mcp.exe`.

## Authenticate

Create an API key in Rally. On the default instance, that's
<https://rally1.rallydev.com/login/accounts/index.html#/keys>. Then set it:

```bash
export RALLY_API_KEY="_your_key_here"      # macOS / Linux
```

```powershell
$env:RALLY_API_KEY = "_your_key_here"      # Windows PowerShell (current session)
```

> **Not on `rally1.rallydev.com`?** If you sign in to Rally at a different host (a
> government cloud instance, for example), create the key there and also set
> `RALLY_BASE_URL` (or `base_url` in the config file) to
> `https://<your-rally-host>/slm/webservice/v2.0`. Otherwise requests go to `rally1`
> and authentication fails.

Authentication uses the `zsessionid` header (not `Authorization: Bearer`).

## Configure

The CLI and the MCP server read the same optional config file,
`~/.config/rally-mcp/config.toml` (or `$XDG_CONFIG_HOME/rally-mcp/config.toml` if
`XDG_CONFIG_HOME` is set). `rally config init` creates it, `rally config path` prints
the location in use, and `rally config show` prints the settings in effect (API key
redacted). All supported keys:

```toml
[rally]
base_url = "https://rally1.rallydev.com/slm/webservice/v2.0"
# api_key = "_your_key_here"           # prefer RALLY_API_KEY; this is plain text
# workspace = "/workspace/12345"
# project = "My Team"
default_story_template = "user-story"  # used by `rally create story`
default_defect_template = "defect"     # used by `rally create defect`
```

`RALLY_API_KEY`, `RALLY_BASE_URL`, `RALLY_WORKSPACE`, and `RALLY_PROJECT` override the
matching keys. Precedence is **environment variable → config file → built-in default**.
Unknown keys in the config file are an error, not silently ignored.

### Default project

Set one default project and override it per call when you need another:

```toml
[rally]
project = "My Team"   # name, OID, or /project/12345 ref; sub-projects included
```

- CLI: `--project` overrides it; repeat it (`-p "Team A" -p "Team B"`) to match any
  of several projects. `--project ""` queries the whole workspace.
- MCP: tools use the default unless the prompt names a project, in which case the
  model passes `project` (a name, or a list of names for `rally_query`). Creates also
  file into the default project.
- Looking up an item by ID (`rally get US1234`) and listing projects always cover the
  whole workspace.

A list of projects matches exactly those projects, **not** their sub-projects (a
single project includes its sub-projects). If the projects share a parent, name the
parent instead.

## CLI

```bash
rally get US1234                              # look up by FormattedID (type inferred)
rally query --owner me --project "My Team"    # your open stories + defects (excludes Accepted)
rally query -p "Team A" -p "Team B"          # items in either project
rally query -t defect --state Open            # defects in a specific state
rally query --owner me --iteration current    # your work in the current sprint
rally query -i "Sprint 7" --fetch Owner,PlanEstimate  # by name, choosing table columns
rally create story --title "New thing"        # create from a Markdown+frontmatter template
rally create defect --title "Boom" --dry-run  # preview the payload, no network
rally update US1234 --set ScheduleState=Completed
rally delete DE567                            # permanent; prompts unless --yes
rally projects --contains "Team"              # find project name/OID for --project
```

Every command takes `--json` for machine-readable output.

## MCP server

Run over stdio:

```bash
rally-mcp
```

It works with any MCP client that supports stdio servers. Most take a JSON config like
this (the file location and top-level key vary by client):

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

- Leave out `RALLY_API_KEY` if the key is in the config file, but keep any other `env`
  settings you need.
- If you aren't on `rally1` and `base_url` isn't in the config file, add
  `"RALLY_BASE_URL": "https://<your-rally-host>/slm/webservice/v2.0"` to `env`.
- If `rally-mcp` isn't on your `PATH`, use its full path as `command`. On Windows,
  escape the backslashes in JSON (`C:\\path\\to\\rally-mcp.exe`).

Some clients can add it from the command line instead. For example, in Claude Code:

```bash
claude mcp add rally --scope user -e RALLY_API_KEY=_your_key_here -- rally-mcp
```

Inspect it interactively:

```bash
npx @modelcontextprotocol/inspector rally-mcp
```

### Tools

| Tool | Notes |
|---|---|
| `rally_query` | Filtered list (type/query/project/owner/state/contains/iteration/order/limit); `project` defaults to config, accepts a list |
| `rally_get` | Fetch one item by FormattedID |
| `rally_list_projects` | Projects (Name/ObjectID for `project` args) |
| `rally_create_story` | Create a user story (in the configured project unless `project` is given) |
| `rally_create_defect` | Create a defect (in the configured project unless `project` is given) |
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
