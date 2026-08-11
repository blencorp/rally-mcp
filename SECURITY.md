# Security Policy

## Reporting a vulnerability

Please report security issues privately through GitHub's
[private vulnerability reporting](https://github.com/blencorp/rally-mcp/security/advisories/new)
rather than opening a public issue.

Include what you'd need to reproduce it: affected version, the command or MCP tool
call involved, and what happens. We'll acknowledge within a week and keep you
updated as we work on a fix.

## Supported versions

`rally-mcp` is pre-1.0. Fixes land on the latest released version only.

## Handling your Rally credentials

`rally-mcp` talks to Rally with an API key that carries your full Rally
permissions — it is not scoped down.

- Supply the key via the `RALLY_API_KEY` environment variable. Storing it in
  `~/.config/rally-mcp/config.toml` is supported; `rally config init` writes that
  file with mode `600`, and re-tightens an existing one to `600` if it is looser.
- The key is sent only as the `zsessionid` header to the configured `RALLY_BASE_URL`.
  It is never logged, and `rally config show` prints it redacted.
- Setting `RALLY_BASE_URL` points the key at that host. Only set it to a Rally
  instance you trust.
- Keys are revocable at <https://rally1.rallydev.com/login/accounts/index.html#/keys>.
  Revoke and reissue if one is ever exposed.

## MCP write safety

The MCP server exposes tools to a model, and a model acting on untrusted content
(a story description, a defect comment, a linked page) can be induced to call
them. Writes are enabled by default. Two env flags gate them:

- `RALLY_MCP_READONLY=1` — registers only the read tools.
- `RALLY_MCP_ALLOW_DELETE=1` — additionally registers `rally_delete`, which is
  off by default because Rally deletes are permanent.

Run with `RALLY_MCP_READONLY=1` wherever a model's input isn't trusted.

Note that `rally_query` accepts a raw WSAPI query expression by design, so a model
can read anything the API key can read regardless of the other filters. Read-only
does not mean scope-limited — scope the Rally API key itself if that matters.
