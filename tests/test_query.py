"""Tests for rally_core.query helpers."""

from __future__ import annotations

import httpx
import respx
from conftest import BASE_URL, query_result, story

from rally_core import query as Q
from rally_core.client import RallyClient


def test_combine_binary_nesting():
    assert Q.combine([]) is None
    assert Q.combine(["(a)"]) == "(a)"
    assert Q.combine(["(a)", "(b)", "(c)"]) == "(((a) AND (b)) AND (c))"
    assert Q.combine(["(a)", "", None]) == "(a)"  # empties dropped


def test_quote_value_escapes_quotes_and_backslashes():
    assert Q.quote_value("login") == '"login"'
    assert Q.quote_value('say "hi"') == '"say \\"hi\\""'
    assert Q.quote_value("c:\\path") == '"c:\\\\path"'


def test_build_query_escapes_injected_clause(config):
    # Unescaped, this value would close the clause and OR in a second one,
    # widening the query beyond what the caller asked for. Escaped, the whole
    # payload stays inside one string literal.
    q = Q.build_query(
        RallyClient(config),
        "hierarchicalrequirement",
        contains='a") OR (Name contains "b',
    )
    assert q == (
        '((ScheduleState != "Accepted") AND (Name contains "a\\") OR (Name contains \\"b"))'
    )


def test_build_query_wraps_raw_query_with_top_level_or(config):
    # A raw_query that is a top-level OR only *starts* with "(" — appending it
    # unwrapped would yield ((a) OR (b) AND (c)), which is not binary-nested.
    q = Q.build_query(
        RallyClient(config),
        "hierarchicalrequirement",
        raw_query='(Name contains "a") OR (Name contains "b")',
    )
    assert q == (
        '(((Name contains "a") OR (Name contains "b")) AND (ScheduleState != "Accepted"))'
    )


def test_build_query_leaves_single_group_raw_query_alone(config):
    # Already one balanced group — no redundant extra parens.
    q = Q.build_query(
        RallyClient(config),
        "hierarchicalrequirement",
        raw_query='(Owner.Name = "ada")',
        all_states=True,
    )
    assert q == '(Owner.Name = "ada")'


def test_is_single_group_ignores_parens_inside_strings():
    assert Q._is_single_group('(Name = "a")')
    assert Q._is_single_group('(Name contains "a) OR (b")')  # parens are inside the literal
    assert Q._is_single_group('((a) AND (b))')
    assert not Q._is_single_group('(a) OR (b)')
    assert not Q._is_single_group('Name = "a"')


def test_project_name_query_shared_by_both_edges():
    assert Q.project_name_query(None) is None
    assert Q.project_name_query("") is None
    assert Q.project_name_query('a") OR (Name contains "b') == (
        '(Name contains "a\\") OR (Name contains \\"b")'
    )


def test_state_field_selection():
    assert Q.state_field("defect") == "State"
    assert Q.state_field("portfolioitem/feature") == "State"
    assert Q.state_field("hierarchicalrequirement") == "ScheduleState"


def test_build_query_excludes_accepted_by_default(config):
    q = Q.build_query(RallyClient(config), "hierarchicalrequirement", contains="login")
    assert '(ScheduleState != "Accepted")' in q
    assert '(Name contains "login")' in q


def test_build_query_all_states_skips_exclusion(config):
    q = Q.build_query(RallyClient(config), "hierarchicalrequirement", all_states=True)
    assert q is None


def test_build_query_state_uses_right_field(config):
    q = Q.build_query(RallyClient(config), "defect", state="Fixed")
    assert '(State = "Fixed")' in q


@respx.mock
def test_build_query_resolves_owner_me(config):
    respx.get(f"{BASE_URL}/user:current").mock(
        return_value=httpx.Response(200, json={"User": {"UserName": "ada@example.com"}})
    )
    with RallyClient(config) as client:
        q = Q.build_query(client, "hierarchicalrequirement", owner="me")
    assert '(Owner.Name = "ada@example.com")' in q


@respx.mock
def test_resolve_parent_looks_up_formatted_id(config):
    feature = story(fid="F5", oid=5)
    feature["_ref"] = f"{BASE_URL}/portfolioitem/feature/5"
    respx.get(f"{BASE_URL}/portfolioitem/feature").mock(
        return_value=httpx.Response(200, json=query_result([feature]))
    )
    with RallyClient(config) as client:
        ref = Q.resolve_parent(client, "F5")
    assert ref == f"{BASE_URL}/portfolioitem/feature/5"


def test_resolve_parent_passthrough(config):
    with RallyClient(config) as client:
        assert Q.resolve_parent(client, "/portfolioitem/feature/9") == "/portfolioitem/feature/9"


def _project(name, oid):
    return {
        "_type": "Project",
        "_ref": f"{BASE_URL}/project/{oid}",
        "Name": name,
        "ObjectID": oid,
    }


def test_filter_projects_matches_names_oids_and_refs():
    items = [_project("Platform", 111), _project("Mobile", 222), _project("Data", 333)]
    by_name = Q.filter_projects(items, ["platform"])  # case-insensitive
    assert [p["Name"] for p in by_name] == ["Platform"]

    by_oid = Q.filter_projects(items, ["222"])
    assert [p["Name"] for p in by_oid] == ["Mobile"]

    by_ref = Q.filter_projects(items, ["/project/333"])
    assert [p["Name"] for p in by_ref] == ["Data"]

    by_url = Q.filter_projects(items, [f"{BASE_URL}/project/111"])
    assert [p["Name"] for p in by_url] == ["Platform"]


def test_filter_projects_empty_wanted_passes_everything_through():
    items = [_project("Platform", 111)]
    assert Q.filter_projects(items, []) == items
    assert Q.filter_projects(items, ["  "]) == items


def test_filter_projects_drops_unconfigured():
    items = [_project("Platform", 111), _project("Mobile", 222)]
    assert Q.filter_projects(items, ["Mobile", "Nope"]) == [items[1]]
