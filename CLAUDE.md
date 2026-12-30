# CLAUDE.md

Guidance for Claude Code (claude.ai/code) when working in this repository.

## What this is

`rally-mcp` integrates with **Rally (Broadcom Agile Central)** via its Web Services
API (WSAPI v2.0). It ships three pieces over one shared core:

- **`rally_core`** — a presentation-free library (no Typer/Rich/MCP) wrapping the WSAPI.
- **`rally` CLI** (`rally_cli`) — a Typer app; Rich for humans, `--json` for scripts.
- **`rally-mcp` server** (`rally_mcp`) — an MCP stdio server exposing Rally to MCP clients.

`rally_core` is the single source of truth for talking to Rally; the CLI and MCP server
are thin adapters over it. New Rally capabilities go in `rally_core` first, then get
surfaced by each edge.

## Dev commands

```bash
pip install -e ".[dev]"          # editable install + pytest/respx/ruff
pytest                           # run the suite (WSAPI mocked with respx — no network)
pytest tests/test_client.py      # single file
pytest tests/test_client.py::test_name   # single test
ruff check                       # lint (line length 100)
ruff check --fix                 # autofix
python -m build                  # build wheel/sdist (hatchling)
```

Requires Python 3.10+. Auth comes from `RALLY_API_KEY` (see the README); other env
overrides: `RALLY_BASE_URL`, `RALLY_WORKSPACE`, `RALLY_PROJECT`.

## Architecture

```
src/
  rally_core/   client.py · config.py · types.py · errors.py · query.py · templates.py
  rally_cli/    cli.py · commands/ · render.py            (imports rally_core)
  rally_mcp/    server.py · __main__.py                   (imports rally_core)
```

Layers, from the edges inward:

- **`rally_cli/cli.py`** — the root Typer `app`. Its `@app.callback` runs
  `rally_core.config.load()` once and stashes the `Config` on `ctx.obj`; subcommands
  read it back via `commands.get_config(ctx)`. Top-level commands (`get`, `query`,
  `update`, `delete`, `projects`) and groups (`create`, `templates`, `config`) are wired here.
- **`rally_cli/commands/`** — one module per command surface. `commands/__init__.py` holds
  `get_config`, `build_client` (constructs a `RallyClient` — where the API key is validated),
  and `parse_set_options`. Commands are the only CLI layer that touches Typer/prompting; they
  catch `RallyCliError` and translate to `typer.Exit(1)` with a red error line. `render.py`
  owns all Rich/JSON output.
- **`rally_mcp/server.py`** — `create_server(...)` builds an `MCPServer("rally")` and registers
  tools. Tools are **sync** functions returning structured dicts/lists (never Rich output).
  A `_ClientHolder` builds the `RallyClient` lazily on first use so tool discovery works
  without credentials. `RallyCliError` is translated to `ToolError`.
- **`rally_core/client.py`** — `RallyClient`, a thin WSAPI wrapper. Methods: `query`, `get`,
  `get_by_formatted_id`, `create`, `update`, `update_by_formatted_id`, `delete`,
  `delete_by_formatted_id`, `resolve_project`.
- **`rally_core/query.py`** — WSAPI query construction shared by both edges: `quote_value`
  (escape + quote a value), `combine` (binary-nested AND, or `operator="OR"`), `build_query` (filters +
  `owner="me"` resolution), `query_type`, `iteration_clause`, `state_field`,
  `resolve_parent_fields`.
- **`rally_core/types.py`** — pure mapping/parsing between FormattedID prefixes
  (`US`→`hierarchicalrequirement`), friendly `--type`/tool aliases, and the JSON wrapper
  element name used in create/update bodies (`HierarchicalRequirement`).
- **`rally_core/templates.py`** — Markdown + YAML-frontmatter templates rendered with Jinja2
  (`StrictUndefined`); the body becomes the HTML `Description`. Builtins live in
  `rally_core/templates_builtin/`; user templates in `~/.config/rally-mcp/templates/*.md`
  override builtins by filename stem.

## Key invariants

- **Rally returns HTTP 200 even on logical failures**, embedding problems in an `Errors`
  array inside a single-key result wrapper (`{"QueryResult": {...}}`, `{"CreateResult": {...}}`,
  `{"OperationResult": {...}}`). Every response passes through `RallyClient._check()`, which
  unwraps the payload and raises `RallyError` if `Errors` is non-empty. **Never bypass `_check`.**
- **Authentication is the `zsessionid` header**, not `Authorization: Bearer`.
- **Every value interpolated into a query string goes through `query.quote_value()`.** An
  unescaped `"` closes the string literal early and the rest of the value is parsed as query
  syntax. `build_query`'s `raw_query` is the one deliberate passthrough — it's an expression,
  not a value.
- **WSAPI update is `POST /{type}/{oid}`** (not PUT), same `{ElementName: fields}` body as create.
- **One default project, overridden per call.** `config.project` scopes item queries
  and creates unless the caller passes `project`. Lookups by FormattedID, project-name
  resolution, and project listings pass `project=""` so they are never scoped by it
  (scoping name resolution would recurse). `query(project=...)` takes a string
  (WSAPI `project` + `projectScopeDown`, so sub-projects included), a list (an
  `(Project.ObjectID = n) OR ...` clause ANDed onto the query — exact projects only,
  non-numeric OIDs rejected), or `""`/`[]` (unscoped). There is deliberately no
  multi-project config key.
- **`artifact` has no Iteration/Release/PlanEstimate.** Both edges pass the type through
  `query.query_type()`, which switches to `schedulableartifact` when a query touches one.
- **The parent field depends on both types.** Write parents through
  `query.resolve_parent_fields()`: a story under a feature uses `PortfolioItem`, a story under
  a story `Parent`, a defect `Requirement`, a task or test case `WorkProduct`. ID prefixes are
  configurable in Rally, so `--dry-run` warns when it can't infer the parent's type offline.
- `config.load()` rejects unknown keys (with a did-you-mean hint) rather than dropping them.
- `query()` transparently paginates (pagesize capped at 2000). `resolve_project()` caches
  name→`/project/{oid}` refs per client. `update_by_formatted_id`/`delete_by_formatted_id`
  derive the concrete type from the fetched object's `_ref` (more robust than the prefix).

## Conventions

- All error paths raise a `RallyCliError` subclass. Only the edges convert them: the CLI to
  exit codes + printed messages, the MCP server to `ToolError`. Don't print or format errors
  in `rally_core`.
- Every CLI command takes `--json`; preserve it when adding commands.
- `create --dry-run` prints the exact POST payload **without any network calls or an API key** —
  keep that property (reference-field resolution like `Project`/`Parent` stays in the non-dry-run
  branch).
- Tests mock WSAPI with `respx` and build wrapper dicts via `conftest.py` helpers
  (`query_result`, `create_result`, `operation_result`, `story`). There is no live-network path.
  `RallyClient` accepts an injected `http_client` for testing.
- Ruff lint selects `E,F,I,UP,B` and ignores `B008` (Typer's `Option()`/`Argument()`-as-default
  pattern is intentional).

## MCP write safety

Writes are enabled by default. Two env flags gate them (read by `create_server`):

- `RALLY_MCP_READONLY=1` — registers only the read tools (no create/update/delete).
- `RALLY_MCP_ALLOW_DELETE=1` — additionally registers the destructive `rally_delete` tool
  (off by default).

Tools: `rally_query`, `rally_get`, `rally_list_projects`, `rally_create_story`,
`rally_create_defect`, `rally_update`, and (gated) `rally_delete`.

## Raw WSAPI access with curl

Authentication is via the `zsessionid` header. Rally always returns HTTP 200 — check
`QueryResult.Errors` (array) to detect failures. `fetch=true` returns all fields; pass a
comma-separated list for lighter requests. Paginate with `start`/`pagesize`, incrementing
`start` until `start > TotalResultCount`. Custom fields are prefixed `c_`.

```bash
curl -s \
  -H "zsessionid: $RALLY_API_KEY" \
  -H "Accept: application/json" \
  "$RALLY_BASE_URL/hierarchicalrequirement?query=(FormattedID+%3D+%22US1234%22)&fetch=true"
```

### WSAPI type names by FormattedID prefix

| Prefix | WSAPI type |
|---|---|
| `US` | `hierarchicalrequirement` |
| `DE` | `defect` |
| `TA` | `task` |
| `TC` | `testcase` |
| `F`, `FE` | `portfolioitem/feature` |

## Scope

Read (query/get) and write (create/update/delete) of stories, defects, tasks, test cases,
and portfolio items. Comments, attachments, and ranking/reordering are not yet implemented.
