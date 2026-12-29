"""MCP server exposing Rally work-item operations as MCP tools.

Every tool is a thin, synchronous adapter over :class:`rally_core.client.RallyClient`
and returns structured JSON (dicts/lists) — never Rich/CLI output. Writes can be
disabled entirely (``RALLY_MCP_READONLY=1``); the destructive delete tool is
registered only when ``RALLY_MCP_ALLOW_DELETE=1``.
"""

from __future__ import annotations

import functools
import os
from collections.abc import Callable
from typing import Any

from mcp.server.mcpserver import MCPServer

from rally_core import config as config_mod
from rally_core.client import RallyClient
from rally_core.errors import RallyCliError
from rally_core.query import (
    PROJECT_FETCH,
    build_query,
    item_type,
    project_name_query,
    query_type,
    resolve_parent_fields,
)
from rally_core.types import resolve_type

try:  # ToolError sends a clean message to the client (no traceback).
    from mcp.server.mcpserver.exceptions import ToolError
except Exception:  # pragma: no cover - depends on mcp version
    ToolError = RuntimeError  # type: ignore[assignment,misc]


def _env_flag(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in {"1", "true", "yes", "on"}


def _tool_errors(func: Callable) -> Callable:
    """Translate rally_core errors into a clean MCP ToolError."""

    @functools.wraps(func)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        try:
            return func(*args, **kwargs)
        except RallyCliError as exc:
            raise ToolError(str(exc)) from exc

    return wrapper


class _ClientHolder:
    """Lazily builds and reuses a single RallyClient.

    Constructing the client validates the API key, so we defer it until the
    first tool call — this lets tool discovery work without credentials.
    """

    def __init__(self, client: RallyClient | None = None) -> None:
        self._client = client

    def get(self) -> RallyClient:
        if self._client is None:
            self._client = RallyClient(config_mod.load())
        return self._client


def create_server(
    *,
    client: RallyClient | None = None,
    read_only: bool | None = None,
    allow_delete: bool | None = None,
) -> MCPServer:
    """Build the MCP server with Rally tools registered.

    ``client`` may be injected for testing. ``read_only`` / ``allow_delete``
    default to the ``RALLY_MCP_READONLY`` / ``RALLY_MCP_ALLOW_DELETE`` env flags.
    """
    if read_only is None:
        read_only = _env_flag("RALLY_MCP_READONLY")
    if allow_delete is None:
        allow_delete = _env_flag("RALLY_MCP_ALLOW_DELETE")

    holder = _ClientHolder(client)
    mcp = MCPServer("rally")

    # -- read tools -----------------------------------------------------
    @mcp.tool()
    @_tool_errors
    def rally_query(
        type: str = "artifact",
        query: str | None = None,
        project: str | list[str] | None = None,
        owner: str | None = None,
        state: str | None = None,
        contains: str | None = None,
        iteration: str | None = None,
        fetch: list[str] | None = None,
        order: str | None = None,
        limit: int = 50,
    ) -> list[dict]:
        """Query Rally work items with convenience filters.

        ``type`` is a friendly name (story, defect, task, feature, artifact, ...).
        Filters are AND-combined; ``owner="me"`` resolves to the current user.
        Without an explicit ``state``, Accepted items are excluded by default.

        ``iteration`` is an iteration (sprint) name, or ``"current"`` for the one
        in progress today.

        ``project`` defaults to the configured project (including its
        sub-projects); pass it only when the user names a different project.
        A list of projects matches items in any of them, but not their
        sub-projects. ``""`` searches the whole workspace.
        """
        wsapi_type = query_type(
            _resolve(type), iteration=iteration, raw_query=query, order=order
        )
        client = holder.get()
        wsapi_query = build_query(
            client,
            wsapi_type,
            raw_query=query,
            state=state,
            contains=contains,
            owner=owner,
            iteration=iteration,
        )
        return client.query(
            wsapi_type,
            query=wsapi_query,
            fetch=fetch,
            order=order,
            project=project,
            limit=limit,
        )

    @mcp.tool()
    @_tool_errors
    def rally_get(formatted_id: str, fetch: list[str] | None = None) -> dict:
        """Fetch a single work item by its FormattedID (e.g. US1234, DE567).

        The type is inferred from the prefix. ``fetch`` limits returned fields;
        omit it to fetch all fields.
        """
        return holder.get().get_by_formatted_id(
            formatted_id, fetch=fetch if fetch else True
        )

    @mcp.tool()
    @_tool_errors
    def rally_list_projects(contains: str | None = None, limit: int = 200) -> list[dict]:
        """List Rally projects (Name and ObjectID feed the ``project`` argument)."""
        return holder.get().query(
            "project",
            query=project_name_query(contains),
            fetch=PROJECT_FETCH,
            order="Name",
            project="",  # list everything, not just the default project
            limit=limit,
        )

    # -- write tools ----------------------------------------------------
    if not read_only:

        @mcp.tool()
        @_tool_errors
        def rally_create_story(
            name: str,
            description: str | None = None,
            project: str | None = None,
            parent: str | None = None,
            fields: dict[str, Any] | None = None,
        ) -> dict:
            """Create a user story (HierarchicalRequirement) and return it.

            ``project`` defaults to the configured project; pass it only when the
            user names a different one. ``parent`` may be a feature/story
            FormattedID (e.g. F123) or a ref. ``fields`` supplies any additional
            Rally fields.
            """
            return _create(
                holder.get(), "hierarchicalrequirement", name, description, project, parent, fields
            )

        @mcp.tool()
        @_tool_errors
        def rally_create_defect(
            name: str,
            description: str | None = None,
            project: str | None = None,
            parent: str | None = None,
            fields: dict[str, Any] | None = None,
        ) -> dict:
            """Create a defect and return it.

            ``project`` defaults to the configured project; pass it only when the
            user names a different one. ``parent`` may be a story
            FormattedID or a ref, not a feature; ``fields`` supplies additional Rally fields
            (e.g. Severity, Priority).
            """
            return _create(
                holder.get(), "defect", name, description, project, parent, fields
            )

        @mcp.tool()
        @_tool_errors
        def rally_update(
            formatted_id: str,
            fields: dict[str, Any] | None = None,
            project: str | None = None,
            parent: str | None = None,
        ) -> dict:
            """Update fields on a work item located by its FormattedID.

            ``fields`` is a Rally field→value map; ``project`` (moves the item) and
            ``parent`` are resolved to references before the write. Returns the
            updated object.
            """
            client = holder.get()
            payload: dict[str, Any] = dict(fields or {})
            if project is not None:
                payload["Project"] = client.resolve_project(project)
            if parent is not None:
                child_type = item_type(client, formatted_id)
                payload.update(resolve_parent_fields(client, child_type, parent))
            if not payload:
                raise ToolError("Nothing to update: provide fields, project, or parent.")
            return client.update_by_formatted_id(formatted_id, payload)

        if allow_delete:

            @mcp.tool()
            @_tool_errors
            def rally_delete(formatted_id: str) -> dict:
                """Permanently delete a work item by its FormattedID.

                Registered only when RALLY_MCP_ALLOW_DELETE is enabled.
                """
                holder.get().delete_by_formatted_id(formatted_id)
                return {"deleted": formatted_id.upper()}

    return mcp


def _resolve(type_name: str) -> str:
    try:
        return resolve_type(type_name)
    except ValueError as exc:
        raise ToolError(str(exc)) from exc


def _create(
    client: RallyClient,
    wsapi_type: str,
    name: str,
    description: str | None,
    project: str | None,
    parent: str | None,
    extra: dict[str, Any] | None,
) -> dict:
    fields: dict[str, Any] = {"Name": name}
    if description:
        fields["Description"] = description
    if extra:
        fields.update(extra)
    # An explicit ``project`` wins; otherwise fall back to the configured default
    # unless ``fields`` already names one. Without this Rally would file the item
    # under the API user's own default project, which may be a different team.
    if project is None and "Project" not in fields:
        project = client.config.project
    if project:
        fields["Project"] = client.resolve_project(project)
    if parent is not None:
        fields.update(resolve_parent_fields(client, wsapi_type, parent))
    return client.create(wsapi_type, fields)
