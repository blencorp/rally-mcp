"""Tests for the rally_mcp MCP server: tool registration, gating, and wiring."""

from __future__ import annotations

import asyncio

import httpx
import pytest
import respx
from conftest import BASE_URL, create_result, query_result, story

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


def _capture_create(captured):
    def responder(request):
        import json

        captured.append(json.loads(request.content))
        return httpx.Response(200, json=create_result(story(fid="US9", oid=9)))

    return responder


@respx.mock
def test_create_story_defaults_to_configured_project(config):
    config.project = "/project/111"
    captured: list = []
    respx.post(f"{BASE_URL}/hierarchicalrequirement/create").mock(
        side_effect=_capture_create(captured)
    )
    mcp = create_server(client=RallyClient(config))
    asyncio.run(mcp.call_tool("rally_create_story", {"name": "a"}))
    asyncio.run(mcp.call_tool("rally_create_story", {"name": "b", "project": "/project/222"}))
    asyncio.run(
        mcp.call_tool("rally_create_story", {"name": "c", "fields": {"Project": "/project/333"}})
    )
    projects = [body["HierarchicalRequirement"]["Project"] for body in captured]
    assert projects == ["/project/111", "/project/222", "/project/333"]


@respx.mock
def test_rally_query_accepts_project_list(config):
    route = respx.get(f"{BASE_URL}/defect").mock(
        return_value=httpx.Response(200, json=query_result([]))
    )
    mcp = create_server(client=RallyClient(config))
    asyncio.run(
        mcp.call_tool(
            "rally_query", {"type": "defect", "state": "Open", "project": ["111", "222"]}
        )
    )
    assert route.calls[0].request.url.params["query"] == (
        '((State = "Open") AND ((Project.ObjectID = 111) OR (Project.ObjectID = 222)))'
    )


@respx.mock
def test_list_projects_ignores_default_project(config):
    config.project = "111"
    route = respx.get(f"{BASE_URL}/project").mock(
        return_value=httpx.Response(200, json=query_result([]))
    )
    mcp = create_server(client=RallyClient(config))
    asyncio.run(mcp.call_tool("rally_list_projects", {}))
    assert "project" not in route.calls[0].request.url.params


@respx.mock
def test_rally_query_iteration(config):
    route = respx.get(f"{BASE_URL}/schedulableartifact").mock(
        return_value=httpx.Response(200, json=query_result([]))
    )
    mcp = create_server(client=RallyClient(config))
    asyncio.run(mcp.call_tool("rally_query", {"iteration": "current"}))
    assert "(Iteration.EndDate >= " in route.calls[0].request.url.params["query"]


@respx.mock
def test_mcp_story_under_feature_uses_portfolio_item(config):
    captured: list = []
    respx.get(f"{BASE_URL}/hierarchicalrequirement").mock(
        return_value=httpx.Response(200, json=query_result([story(fid="US9", oid=9)]))
    )
    for path in ("create", "9"):
        respx.post(f"{BASE_URL}/hierarchicalrequirement/{path}").mock(
            side_effect=_capture_create(captured)
        )
    mcp = create_server(client=RallyClient(config))
    ref = "/portfolioitem/feature/5"
    asyncio.run(mcp.call_tool("rally_create_story", {"name": "a", "parent": ref}))
    asyncio.run(mcp.call_tool("rally_update", {"formatted_id": "US9", "parent": ref}))
    assert [b["HierarchicalRequirement"].get("PortfolioItem") for b in captured] == [ref, ref]
    assert all("Parent" not in b["HierarchicalRequirement"] for b in captured)
