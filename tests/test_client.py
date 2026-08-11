"""Tests for RallyClient against a mocked WSAPI."""

from __future__ import annotations

import httpx
import pytest
import respx
from conftest import BASE_URL, create_result, operation_result, query_result, story

from rally_core.client import RallyClient
from rally_core.errors import NotFoundError, RallyError


@respx.mock
def test_query_paginates(config):
    page1 = [story(fid=f"US{i}", oid=i) for i in range(1, 3)]
    page2 = [story(fid="US3", oid=3)]
    route = respx.get(f"{BASE_URL}/hierarchicalrequirement")
    route.side_effect = [
        httpx.Response(200, json=query_result(page1, total=3)),
        httpx.Response(200, json=query_result(page2, total=3)),
    ]
    with RallyClient(config) as client:
        results = client.query("hierarchicalrequirement", pagesize=2)
    assert [r["FormattedID"] for r in results] == ["US1", "US2", "US3"]
    assert route.call_count == 2


@respx.mock
def test_query_respects_limit(config):
    items = [story(fid=f"US{i}", oid=i) for i in range(1, 6)]
    respx.get(f"{BASE_URL}/hierarchicalrequirement").mock(
        return_value=httpx.Response(200, json=query_result(items, total=5))
    )
    with RallyClient(config) as client:
        results = client.query("hierarchicalrequirement", limit=3)
    assert len(results) == 3


@respx.mock
def test_query_surfaces_errors(config):
    respx.get(f"{BASE_URL}/defect").mock(
        return_value=httpx.Response(200, json=query_result([], errors=["Invalid query"]))
    )
    with RallyClient(config) as client:
        with pytest.raises(RallyError) as excinfo:
            client.query("defect")
    assert "Invalid query" in str(excinfo.value)


@respx.mock
def test_401_raises_rally_error(config):
    respx.get(f"{BASE_URL}/defect").mock(return_value=httpx.Response(401, text="nope"))
    with RallyClient(config) as client:
        with pytest.raises(RallyError) as excinfo:
            client.query("defect")
    assert excinfo.value.status_code == 401


@respx.mock
def test_get_by_formatted_id_uses_prefix(config):
    route = respx.get(f"{BASE_URL}/defect").mock(
        return_value=httpx.Response(200, json=query_result([story(fid="DE9", oid=9)]))
    )
    with RallyClient(config) as client:
        item = client.get_by_formatted_id("DE9")
    assert item["FormattedID"] == "DE9"
    # Query used the FormattedID filter.
    assert 'FormattedID = "DE9"' in route.calls[0].request.url.params["query"]


@respx.mock
def test_get_by_formatted_id_falls_back_to_artifact(config):
    # Unknown prefix "ZZ": no PREFIX_MAP entry, so it should query the artifact type.
    artifact = respx.get(f"{BASE_URL}/artifact").mock(
        return_value=httpx.Response(200, json=query_result([story(fid="ZZ5", oid=5)]))
    )
    with RallyClient(config) as client:
        item = client.get_by_formatted_id("ZZ5")
    assert item["FormattedID"] == "ZZ5"
    assert artifact.called


@respx.mock
def test_get_by_formatted_id_not_found(config):
    respx.get(f"{BASE_URL}/defect").mock(
        return_value=httpx.Response(200, json=query_result([]))
    )
    respx.get(f"{BASE_URL}/artifact").mock(
        return_value=httpx.Response(200, json=query_result([]))
    )
    with RallyClient(config) as client:
        with pytest.raises(NotFoundError):
            client.get_by_formatted_id("DE404")


@respx.mock
def test_create_builds_typed_body(config):
    captured = {}

    def responder(request):
        import json

        captured.update(json.loads(request.content))
        return httpx.Response(200, json=create_result(story(fid="US99", oid=99)))

    respx.post(f"{BASE_URL}/hierarchicalrequirement/create").mock(side_effect=responder)
    with RallyClient(config) as client:
        created = client.create("hierarchicalrequirement", {"Name": "New story"})
    assert created["FormattedID"] == "US99"
    assert captured == {"HierarchicalRequirement": {"Name": "New story"}}


@respx.mock
def test_create_surfaces_errors(config):
    respx.post(f"{BASE_URL}/defect/create").mock(
        return_value=httpx.Response(200, json=create_result(None, errors=["Name required"]))
    )
    with RallyClient(config) as client:
        with pytest.raises(RallyError) as excinfo:
            client.create("defect", {})
    assert "Name required" in str(excinfo.value)


@respx.mock
def test_resolve_project_by_name_is_cached(config):
    route = respx.get(f"{BASE_URL}/project").mock(
        return_value=httpx.Response(
            200, json=query_result([{"ObjectID": 777, "Name": "Platform"}])
        )
    )
    with RallyClient(config) as client:
        ref1 = client.resolve_project("Platform")
        ref2 = client.resolve_project("Platform")
    assert ref1 == ref2 == "/project/777"
    assert route.call_count == 1  # second call served from cache


def test_resolve_project_passthrough(config):
    with RallyClient(config) as client:
        assert client.resolve_project("/project/42") == "/project/42"
        assert client.resolve_project("42") == "/project/42"


@respx.mock
def test_configured_projects_scope_a_single_query(config):
    config.projects = ["11"]
    route = respx.get(f"{BASE_URL}/hierarchicalrequirement").mock(
        return_value=httpx.Response(200, json=query_result([story()]))
    )
    with RallyClient(config) as client:
        client.query("hierarchicalrequirement")
    assert route.calls[0].request.url.params["project"] == "/project/11"


@respx.mock
def test_several_projects_become_one_or_clause(config):
    config.projects = ["11", "22"]
    route = respx.get(f"{BASE_URL}/hierarchicalrequirement").mock(
        return_value=httpx.Response(200, json=query_result([story()]))
    )
    with RallyClient(config) as client:
        client.query("hierarchicalrequirement")

    # One request, so order/limit/pagination still span the whole result set.
    assert route.call_count == 1
    params = route.calls[0].request.url.params
    assert "project" not in params
    assert params["query"] == "((Project.ObjectID = 11) OR (Project.ObjectID = 22))"


@respx.mock
def test_project_or_clause_is_anded_onto_the_caller_query(config):
    config.projects = ["11", "22"]
    route = respx.get(f"{BASE_URL}/hierarchicalrequirement").mock(
        return_value=httpx.Response(200, json=query_result([story()]))
    )
    with RallyClient(config) as client:
        client.query("hierarchicalrequirement", query='(ScheduleState = "Defined")')

    assert route.calls[0].request.url.params["query"] == (
        '((ScheduleState = "Defined") AND '
        "((Project.ObjectID = 11) OR (Project.ObjectID = 22)))"
    )


@respx.mock
def test_explicit_project_overrides_configured_list(config):
    config.projects = ["11", "22"]
    route = respx.get(f"{BASE_URL}/hierarchicalrequirement").mock(
        return_value=httpx.Response(200, json=query_result([story()]))
    )
    with RallyClient(config) as client:
        client.query("hierarchicalrequirement", project="33")
    assert route.call_count == 1
    assert route.calls[0].request.url.params["project"] == "/project/33"
    assert "query" not in route.calls[0].request.url.params


@respx.mock
def test_empty_project_forces_an_unscoped_query(config):
    config.projects = ["11", "22"]
    route = respx.get(f"{BASE_URL}/hierarchicalrequirement").mock(
        return_value=httpx.Response(200, json=query_result([story()]))
    )
    with RallyClient(config) as client:
        client.query("hierarchicalrequirement", project="")
    assert route.call_count == 1
    assert "project" not in route.calls[0].request.url.params
    assert "query" not in route.calls[0].request.url.params


def test_non_numeric_project_ref_is_rejected_not_interpolated(config):
    # resolve_project passes /project/... refs through untouched, so a hostile
    # entry must be refused rather than spliced into the OR clause.
    config.projects = ["/project/11", '/project/1) OR (Name != "']
    with RallyClient(config) as client:
        with pytest.raises(RallyError) as excinfo:
            client.query("hierarchicalrequirement")
    assert "numeric ObjectID" in str(excinfo.value)


@respx.mock
def test_limit_applies_across_all_configured_projects(config):
    # The one-request form means a busy first project can't starve the rest:
    # the limit is applied by Rally over the whole OR'd result set.
    config.projects = ["11", "22"]
    items = [story(fid=f"US{i}", oid=i) for i in range(1, 6)]
    route = respx.get(f"{BASE_URL}/hierarchicalrequirement").mock(
        return_value=httpx.Response(200, json=query_result(items, total=5))
    )
    with RallyClient(config) as client:
        results = client.query("hierarchicalrequirement", limit=3)
    assert len(results) == 3
    assert route.call_count == 1


@respx.mock
def test_update_posts_typed_body(config):
    captured = {}

    def responder(request):
        import json

        captured.update(json.loads(request.content))
        return httpx.Response(
            200, json=operation_result(story(fid="US1234", oid=1001, name="Renamed"))
        )

    route = respx.post(f"{BASE_URL}/hierarchicalrequirement/1001").mock(side_effect=responder)
    with RallyClient(config) as client:
        updated = client.update("hierarchicalrequirement", 1001, {"Name": "Renamed"})
    assert route.called
    assert captured == {"HierarchicalRequirement": {"Name": "Renamed"}}
    assert updated["Name"] == "Renamed"


@respx.mock
def test_update_by_formatted_id_resolves_then_posts(config):
    # First a query resolves the FormattedID; the concrete type + OID come from
    # the returned object's _ref, then the POST update is issued against it.
    defect = story(fid="DE9", oid=9)
    defect["_type"] = "Defect"
    defect["_ref"] = f"{BASE_URL}/defect/9"
    respx.get(f"{BASE_URL}/defect").mock(
        return_value=httpx.Response(200, json=query_result([defect]))
    )
    route = respx.post(f"{BASE_URL}/defect/9").mock(
        return_value=httpx.Response(200, json=operation_result())
    )
    with RallyClient(config) as client:
        client.update_by_formatted_id("DE9", {"State": "Fixed"})
    assert route.called


@respx.mock
def test_update_surfaces_errors(config):
    respx.post(f"{BASE_URL}/defect/9").mock(
        return_value=httpx.Response(200, json=operation_result(errors=["Not permitted"]))
    )
    with RallyClient(config) as client:
        with pytest.raises(RallyError) as excinfo:
            client.update("defect", 9, {"State": "Fixed"})
    assert "Not permitted" in str(excinfo.value)


@respx.mock
def test_delete_by_formatted_id(config):
    story_obj = story(fid="US7", oid=7)
    respx.get(f"{BASE_URL}/hierarchicalrequirement").mock(
        return_value=httpx.Response(200, json=query_result([story_obj]))
    )
    route = respx.delete(f"{BASE_URL}/hierarchicalrequirement/7").mock(
        return_value=httpx.Response(200, json=operation_result())
    )
    with RallyClient(config) as client:
        client.delete_by_formatted_id("US7")
    assert route.called


def test_type_from_ref_parses_endpoint():
    story_obj = story(fid="DE9", oid=9)
    story_obj["_ref"] = f"{BASE_URL}/defect/9"
    assert RallyClient._type_from_ref(story_obj) == "defect"
    feature = {"_ref": f"{BASE_URL}/portfolioitem/feature/12"}
    assert RallyClient._type_from_ref(feature) == "portfolioitem/feature"
    assert RallyClient._type_from_ref({}, fallback="task") == "task"
