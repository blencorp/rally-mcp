"""Tests for the rally_mcp MCP server: tool registration, gating, and wiring."""

from __future__ import annotations

import asyncio

import httpx
import pytest
import respx
from conftest import BASE_URL, query_result, story

from rally_core.client import RallyClient
from rally_mcp.server import ToolError, create_server

READ_TOOLS = {"rally_query", "rally_get", "rally_list_projects"}
WRITE_TOOLS = {"rally_create_story", "rally_create_defect", "rally_update"}


def _tool_names(mcp) -> set[str]:
    return {t.name for t in asyncio.run(mcp.list_tools())}


def test_default_registration_gates_delete():
    names = _tool_names(create_server(client=object()))
    assert READ_TOOLS <= names
    assert WRITE_TOOLS <= names
    assert "rally_delete" not in names  # gated off by default


def test_allow_delete_registers_delete():
    names = _tool_names(create_server(client=object(), allow_delete=True))
    assert "rally_delete" in names


def test_read_only_hides_all_writes():
    names = _tool_names(create_server(client=object(), read_only=True, allow_delete=True))
    assert READ_TOOLS <= names
    assert not (WRITE_TOOLS & names)
    assert "rally_delete" not in names


@respx.mock
def test_rally_get_tool_returns_item(config):
    respx.get(f"{BASE_URL}/defect").mock(
        return_value=httpx.Response(200, json=query_result([story(fid="DE7", oid=7)]))
    )
    mcp = create_server(client=RallyClient(config))
    result = asyncio.run(mcp.call_tool("rally_get", {"formatted_id": "DE7"}))
    # call_tool returns (content_blocks, structured_result) across mcp versions;
    # the FormattedID should appear somewhere in the serialized output.
    assert "DE7" in str(result)


@respx.mock
def test_list_projects_escapes_contains(config):
    # rally_list_projects builds its own clause rather than going through
    # build_query, so it needs quote_value too — an unescaped value would close
    # the literal and widen the query.
    route = respx.get(f"{BASE_URL}/project").mock(
        return_value=httpx.Response(200, json=query_result([]))
    )
    mcp = create_server(client=RallyClient(config))
    asyncio.run(mcp.call_tool("rally_list_projects", {"contains": 'a") OR (Name contains "b'}))
    # calls[-1], not calls[0]: a config with a named project would make
    # resolve_project issue its own GET to this same route first.
    assert route.calls[-1].request.url.params["query"] == (
        '(Name contains "a\\") OR (Name contains \\"b")'
    )


@respx.mock
def test_rally_get_translates_bad_formatted_id(config):
    # A malformed FormattedID must come back as a ToolError, not an unhandled
    # ValueError escaping the _tool_errors wrapper.
    mcp = create_server(client=RallyClient(config))
    with pytest.raises(ToolError):
        asyncio.run(mcp.call_tool("rally_get", {"formatted_id": "not-an-id"}))


@respx.mock
def test_list_projects_tool_honors_configured_list(config):
    config.projects = ["Mobile"]
    projects = [
        {"_type": "Project", "Name": "Platform", "ObjectID": 111},
        {"_type": "Project", "Name": "Mobile", "ObjectID": 222},
    ]
    respx.get(f"{BASE_URL}/project").mock(
        return_value=httpx.Response(200, json=query_result(projects))
    )
    mcp = create_server(client=RallyClient(config))
    scoped = str(asyncio.run(mcp.call_tool("rally_list_projects", {})))
    assert "Mobile" in scoped and "Platform" not in scoped

    every = str(asyncio.run(mcp.call_tool("rally_list_projects", {"all_projects": True})))
    assert "Mobile" in every and "Platform" in every


@respx.mock
def test_query_tool_ors_the_configured_projects(config):
    config.projects = ["111", "222"]
    items = [story(fid="US1", oid=1), story(fid="US2", oid=2)]
    route = respx.get(f"{BASE_URL}/hierarchicalrequirement").mock(
        return_value=httpx.Response(200, json=query_result(items))
    )
    mcp = create_server(client=RallyClient(config))
    result = str(asyncio.run(mcp.call_tool("rally_query", {"type": "story"})))
    assert "US1" in result and "US2" in result
    assert route.call_count == 1
    assert route.calls[0].request.url.params["query"] == (
        '((ScheduleState != "Accepted") AND '
        "((Project.ObjectID = 111) OR (Project.ObjectID = 222)))"
    )


def test_create_tool_refuses_to_guess_among_configured_projects(config):
    config.projects = ["A", "B"]
    mcp = create_server(client=RallyClient(config))
    try:
        asyncio.run(mcp.call_tool("rally_create_story", {"name": "X"}))
    except Exception as exc:  # ToolError, or whatever the mcp version raises
        assert "A, B" in str(exc)
    else:
        raise AssertionError("expected the ambiguous-project error")
