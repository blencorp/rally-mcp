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
