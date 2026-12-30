"""Tests for rally_core.query helpers."""

from __future__ import annotations

import re

import httpx
import pytest
import respx
from conftest import BASE_URL, query_result, story

from rally_core import query as Q
from rally_core.client import RallyClient
from rally_core.errors import ValidationError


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


def test_combine_or_operator():
    assert Q.combine(["(a)", "(b)", "(c)"], operator="OR") == "(((a) OR (b)) OR (c))"
    with pytest.raises(ValueError):
        Q.combine(["(a)"], operator="XOR")


def test_iteration_clause_by_name_is_escaped():
    assert Q.iteration_clause('Sprint "7"') == '(Iteration.Name = "Sprint \\"7\\"")'


def test_iteration_clause_current_brackets_now():
    ts = r'"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.000Z"'
    assert re.fullmatch(
        rf"\(\(Iteration\.StartDate <= ({ts})\) AND \(Iteration\.EndDate >= \1\)\)",
        Q.iteration_clause("Current"),
    )


@pytest.mark.parametrize(
    ("wsapi_type", "kwargs", "expected"),
    [
        ("artifact", {}, "artifact"),
        ("artifact", {"iteration": "current"}, "schedulableartifact"),
        ("artifact", {"raw_query": '(Iteration.Name = "S7")'}, "schedulableartifact"),
        ("artifact", {"order": "PlanEstimate DESC"}, "schedulableartifact"),
        # The field name inside a string literal is a value, not a field.
        ("artifact", {"raw_query": '(Name contains "a \\" Release")'}, "artifact"),
        ("defect", {"iteration": "current"}, "defect"),
    ],
)
def test_query_type(wsapi_type, kwargs, expected):
    assert Q.query_type(wsapi_type, **kwargs) == expected


@pytest.mark.parametrize("wsapi_type", ["portfolioitem/feature", "testcase"])
def test_query_type_rejects_iteration_on_types_without_one(wsapi_type):
    with pytest.raises(ValidationError):
        Q.query_type(wsapi_type, iteration="current")


@pytest.mark.parametrize(
    ("child", "parent", "field"),
    [
        ("hierarchicalrequirement", "F12", "PortfolioItem"),
        ("hierarchicalrequirement", "FE12", "PortfolioItem"),
        ("hierarchicalrequirement", "/portfolioitem/feature/9", "PortfolioItem"),
        ("hierarchicalrequirement", f"{BASE_URL}/portfolioitem/feature/9", "PortfolioItem"),
        ("hierarchicalrequirement", "US1", "Parent"),
        ("hierarchicalrequirement", "/hierarchicalrequirement/9", "Parent"),
        ("defect", "US1", "Requirement"),
        ("task", "DE1", "WorkProduct"),
        ("testcase", "US1", "WorkProduct"),
        ("portfolioitem/feature", "E1", "Parent"),
    ],
)
def test_parent_field(child, parent, field):
    assert Q.parent_field(child, Q.parent_type_offline(parent)) == field


def test_defect_rejects_feature_parent():
    with pytest.raises(ValidationError):
        Q.parent_field("defect", "portfolioitem/feature")


@respx.mock
def test_item_type_looks_up_unknown_prefix(config):
    respx.get(f"{BASE_URL}/artifact").mock(
        return_value=httpx.Response(200, json=query_result([story(fid="ZZ1", oid=1)]))
    )
    with RallyClient(config) as client:
        assert Q.item_type(client, "ZZ1") == "hierarchicalrequirement"
        assert Q.item_type(client, "DE1", "artifact") == "defect"
