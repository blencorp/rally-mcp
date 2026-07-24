---
name: add-rally-operation
description: Add a new Rally WSAPI capability (a new operation like comments/attachments/ranking, or a new artifact type) and surface it consistently through both the CLI and the MCP server. Use when extending rally_core's coverage, adding a rally subcommand, or adding an MCP tool. Covers the per-layer checklist plus the WSAPI invariants that are easy to get wrong.
---

# Add a Rally operation across the three layers

This repo is "one capability, surfaced three ways." A new capability starts in
`rally_core`, then the CLI and MCP server wrap it. Follow the layers in order; do
not add behavior directly in `rally_cli` or `rally_mcp`.

## 0. Decide: new operation vs new artifact type

- **New artifact type** (e.g. another portfolio item, `milestone`): often needs
  *no* client method — `query`/`get`/`create`/`update`/`delete` already take a
  `wsapi_type`. Usually just a mapping in `types.py` (steps 1 + 3 + 4).
- **New operation** (e.g. comments, attachments, ranking, tasks-on-a-story):
  needs a new `RallyClient` method plus CLI + MCP surfaces (all steps).

## 1. `rally_core/client.py` — the operation

Add the method on `RallyClient`, mirroring the existing ones:

- Build the request through `self._request(method, url, ...)` and pass the result
  through `self._check(wrapper, context=...)`. **Never bypass `_check`** — Rally
  returns HTTP 200 even on logical failure, with problems in an `Errors` array
  inside a single-key wrapper (`QueryResult`/`CreateResult`/`OperationResult`).
- Create/update bodies are `{element_name(wsapi_type): fields}`. **Update is
  `POST /{type}/{oid}`** (not PUT). Delete is `DELETE /{type}/{oid}`.
- For a `*_by_formatted_id` variant, resolve via `get_by_formatted_id` then derive
  the concrete type from the object's `_ref` using `_type_from_ref` (more robust
  than trusting the FormattedID prefix — e.g. queries via the abstract `artifact`
  type return the real type in `_ref`).
- Raise `RallyError` (or `NotFoundError`) on problems. Do not print or format
  errors here — that's the edges' job.

## 2. `rally_core/query.py` — shared query/reference logic (if needed)

If the operation needs filter clauses or reference resolution, put it here so both
edges reuse it: `combine` (binary-nested AND), `build_query`, `state_field`,
`resolve_parent`. Keep it pure/near-pure (depends only on `client`/`types`).

## 3. `rally_core/types.py` — mappings (for a new artifact type)

Add to `PREFIX_MAP` (FormattedID prefix → WSAPI type), `TYPE_ALIASES` (friendly
`--type`/tool name → WSAPI type), and `TYPE_ELEMENT_NAME` (WSAPI type → JSON
wrapper element, e.g. `HierarchicalRequirement`). Missing entries make
`get_by_formatted_id`/`create` fall back or fail.

## 4. `rally_cli/` — the CLI surface

- Add a command module under `commands/` (or extend an existing one). Build the
  client with `build_client(ctx)`; parse `--set KEY=VALUE` with
  `parse_set_options`. Resolve references (`resolve_project`, `resolve_parent`)
  only in the non-dry-run branch.
- Register it in `cli.py` (`app.command(...)` or `app.add_typer(...)`).
- **Every command takes `--json`.** Human output goes through `render.py`; errors
  are caught as `RallyCliError` → `typer.Exit(1)` with a red line.
- If it's a `create`-like command, preserve the `--dry-run` property: it prints
  the exact POST payload **with no network calls and no API key**.
- Destructive commands default the confirmation prompt to **No** (see `delete.py`).

## 5. `rally_mcp/server.py` — the MCP tool

- Register inside `create_server(...)` with `@mcp.tool()` + `@_tool_errors`
  (translates `RallyCliError` → `ToolError`). Tools are **sync** and return
  structured dicts/lists — never Rich output.
- Get the client via `holder.get()` (lazy, so tool discovery works without creds).
- **Respect write safety:** any create/update/delete tool goes inside the
  `if not read_only:` block; a destructive delete-style tool goes inside the
  nested `if allow_delete:` block. Read tools stay unconditional.

## 6. `tests/` — respx-mocked coverage

- Add cases mirroring `test_client.py` / `test_query.py` / `test_mcp.py`, using the
  `conftest.py` wrapper helpers (`query_result`, `create_result`,
  `operation_result`, `story`). There is **no live-network path**.
- `RallyClient` accepts an injected `http_client`; MCP tests inject a client and
  drive tools via `asyncio.run(mcp.call_tool(...))` or assert registration via
  `mcp.list_tools()`.
- For a new MCP write tool, add a gating test (present by default / absent under
  `read_only` / delete-style gated behind `allow_delete`).

## 7. Verify

```bash
ruff check          # line length 100; E,F,I,UP,B (B008 ignored)
pytest -q           # fast, network-free
```

Then a manual smoke: `rally <cmd> ...` (and `--dry-run` for creates), plus
`asyncio.run(create_server(client=...).list_tools())` to confirm the tool shows up
with the right gating.

## Also update

- **README.md** — add the CLI example and, for MCP tools, a row in the tools table.
- **CLAUDE.md** — if it changes the method list, the tool list, or the scope note.
