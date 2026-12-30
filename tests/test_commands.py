"""End-to-end CLI tests via Typer's CliRunner with a mocked WSAPI."""

from __future__ import annotations

import json
import os
import stat

import httpx
import pytest
import respx
from conftest import BASE_URL, create_result, operation_result, query_result, story
from typer.testing import CliRunner

from rally_cli.cli import app

runner = CliRunner()


def _env(tmp_path, **extra):
    env = {
        "XDG_CONFIG_HOME": str(tmp_path),  # isolate from the developer's real config
        "RALLY_BASE_URL": BASE_URL,
        "RALLY_API_KEY": "_test-key",
    }
    env.update(extra)
    return env


@respx.mock
def test_get_command(tmp_path):
    respx.get(f"{BASE_URL}/defect").mock(
        return_value=httpx.Response(200, json=query_result([story(fid="DE7", oid=7)]))
    )
    result = runner.invoke(app, ["get", "DE7"], env=_env(tmp_path))
    assert result.exit_code == 0, result.output
    assert "DE7" in result.output


@respx.mock
def test_query_command_table(tmp_path):
    items = [story(fid="US1", oid=1), story(fid="US2", oid=2)]
    respx.get(f"{BASE_URL}/hierarchicalrequirement").mock(
        return_value=httpx.Response(200, json=query_result(items))
    )
    result = runner.invoke(
        app, ["query", "--type", "story", "--state", "Defined"], env=_env(tmp_path)
    )
    assert result.exit_code == 0, result.output
    assert "US1" in result.output and "US2" in result.output


@respx.mock
def test_query_builds_state_clause(tmp_path):
    route = respx.get(f"{BASE_URL}/hierarchicalrequirement").mock(
        return_value=httpx.Response(200, json=query_result([]))
    )
    runner.invoke(app, ["query", "-t", "story", "--state", "Defined"], env=_env(tmp_path))
    assert 'ScheduleState = "Defined"' in route.calls[0].request.url.params["query"]


@respx.mock
def test_query_repeated_project_flag(tmp_path):
    route = respx.get(f"{BASE_URL}/defect").mock(
        return_value=httpx.Response(200, json=query_result([]))
    )
    env = _env(tmp_path, RALLY_PROJECT="/project/111")
    runner.invoke(app, ["query", "-t", "defect", "--state", "Open"], env=env)
    runner.invoke(app, ["query", "-t", "defect", "--state", "Open", "-p", "2", "-p", "3"], env=env)
    assert route.calls[0].request.url.params["project"] == "/project/111"
    second = route.calls[1].request.url.params
    assert "project" not in second
    assert "(Project.ObjectID = 2) OR (Project.ObjectID = 3)" in second["query"]


def test_create_dry_run_needs_no_key(tmp_path):
    # No RALLY_API_KEY provided; dry-run must still work.
    env = {"XDG_CONFIG_HOME": str(tmp_path), "RALLY_BASE_URL": BASE_URL}
    result = runner.invoke(
        app,
        ["create", "defect", "--title", "Boom", "--set", "steps=1. x", "--dry-run"],
        env=env,
    )
    assert result.exit_code == 0, result.output
    assert '"Defect"' in result.output
    assert "Boom" in result.output
    assert "Dry run" in result.output


@respx.mock
def test_create_defect_real(tmp_path):
    captured = {}

    def responder(request):
        import json

        captured.update(json.loads(request.content))
        return httpx.Response(200, json=create_result(story(fid="DE100", oid=100)))

    respx.post(f"{BASE_URL}/defect/create").mock(side_effect=responder)
    result = runner.invoke(
        app,
        ["create", "defect", "--title", "Real bug", "--set", "steps=1. x", "--yes"],
        env=_env(tmp_path),
    )
    assert result.exit_code == 0, result.output
    assert "DE100" in result.output
    assert captured["Defect"]["Name"] == "Real bug"


@respx.mock
def test_projects_command(tmp_path):
    projects = [
        {"_type": "Project", "Name": "Platform", "ObjectID": 111, "State": "Open"},
        {"_type": "Project", "Name": "Mobile", "ObjectID": 222, "State": "Open"},
    ]
    route = respx.get(f"{BASE_URL}/project").mock(
        return_value=httpx.Response(200, json=query_result(projects))
    )
    result = runner.invoke(app, ["projects"], env=_env(tmp_path))
    assert result.exit_code == 0, result.output
    assert "Platform" in result.output and "111" in result.output
    assert route.calls[0].request.url.params["order"] == "Name"


@respx.mock
def test_projects_contains_filter(tmp_path):
    route = respx.get(f"{BASE_URL}/project").mock(
        return_value=httpx.Response(200, json=query_result([]))
    )
    runner.invoke(app, ["projects", "--contains", "Plat"], env=_env(tmp_path))
    assert 'Name contains "Plat"' in route.calls[0].request.url.params["query"]


def test_config_show(tmp_path):
    result = runner.invoke(app, ["config", "show"], env=_env(tmp_path))
    assert result.exit_code == 0, result.output
    assert "_tes…-key" in result.output or "…" in result.output  # redacted key


def test_templates_list(tmp_path):
    result = runner.invoke(app, ["templates", "list"], env=_env(tmp_path))
    assert result.exit_code == 0, result.output
    assert "defect" in result.output and "user-story" in result.output


def test_missing_key_errors_cleanly(tmp_path):
    env = {"XDG_CONFIG_HOME": str(tmp_path), "RALLY_BASE_URL": BASE_URL}
    result = runner.invoke(app, ["query", "-t", "story"], env=env)
    assert result.exit_code == 1
    assert "API key" in result.output


def test_bad_formatted_id_errors_cleanly(tmp_path):
    # A malformed FormattedID must be a red error line and exit 1, not a traceback.
    result = runner.invoke(app, ["get", "US-1234"], env=_env(tmp_path))
    assert result.exit_code == 1
    assert result.exception is None or isinstance(result.exception, SystemExit)
    assert "not a valid FormattedID" in result.output


@pytest.mark.skipif(os.name == "nt", reason="Windows has no POSIX file modes")
def test_config_init_tightens_existing_file(tmp_path):
    cfg_file = tmp_path / "rally-mcp" / "config.toml"
    cfg_file.parent.mkdir(parents=True)
    cfg_file.write_text('[rally]\napi_key = "leaked-if-world-readable"\n')
    cfg_file.chmod(0o644)

    result = runner.invoke(app, ["config", "init"], env=_env(tmp_path))
    assert result.exit_code == 0, result.output
    assert "already exists" in result.output  # left the contents alone...
    assert stat.S_IMODE(cfg_file.stat().st_mode) == 0o600  # ...but not the mode


@respx.mock
def test_projects_ignores_default_project(tmp_path):
    route = respx.get(f"{BASE_URL}/project").mock(
        return_value=httpx.Response(200, json=query_result([]))
    )
    result = runner.invoke(app, ["projects"], env=_env(tmp_path, RALLY_PROJECT="111"))
    assert result.exit_code == 0, result.output
    assert "project" not in route.calls[0].request.url.params


@respx.mock
def test_query_iteration_and_fetch_columns(tmp_path):
    item = story(fid="US1", oid=1)
    item.update(PlanEstimate=5.0, Iteration={"_refObjectName": "Sprint 7"}, Tasks={"Count": 4})
    route = respx.get(f"{BASE_URL}/schedulableartifact").mock(
        return_value=httpx.Response(200, json=query_result([item]))
    )
    args = ["query", "-i", "Sprint 7", "--fetch", "Iteration,PlanEstimate,Tasks"]
    result = runner.invoke(app, args, env=_env(tmp_path, COLUMNS="160"))
    assert result.exit_code == 0, result.output
    params = route.calls[0].request.url.params
    assert params["query"] == '((ScheduleState != "Accepted") AND (Iteration.Name = "Sprint 7"))'
    assert params["fetch"] == "FormattedID,Name,Iteration,PlanEstimate,Tasks"
    for text in ("US1", "Sample story", "Sprint 7", "PlanEstimate", "5.0", "4"):
        assert text in result.output
    assert "Owner" not in result.output  # not requested, so no blank column

    runner.invoke(app, [*args, "--json"], env=_env(tmp_path))
    assert route.calls[1].request.url.params["fetch"] == "Iteration,PlanEstimate,Tasks"


def test_query_iteration_on_feature_errors_cleanly(tmp_path):
    result = runner.invoke(app, ["query", "-t", "feature", "-i", "current"], env=_env(tmp_path))
    assert result.exit_code == 1
    assert "no Iteration" in result.output


def _mock_feature():
    feature = {"FormattedID": "F5", "_ref": f"{BASE_URL}/portfolioitem/feature/5"}
    respx.get(f"{BASE_URL}/portfolioitem/feature").mock(
        return_value=httpx.Response(200, json=query_result([feature]))
    )
    return feature["_ref"]


@respx.mock
def test_story_under_feature_uses_portfolio_item(tmp_path):
    ref = _mock_feature()
    respx.get(f"{BASE_URL}/hierarchicalrequirement").mock(
        return_value=httpx.Response(200, json=query_result([story(fid="US9", oid=9)]))
    )
    create = respx.post(f"{BASE_URL}/hierarchicalrequirement/create").mock(
        return_value=httpx.Response(200, json=create_result(story(fid="US9", oid=9)))
    )
    update = respx.post(f"{BASE_URL}/hierarchicalrequirement/9").mock(
        return_value=httpx.Response(200, json=operation_result(story(fid="US9", oid=9)))
    )
    for args in (
        ["create", "story", "--title", "x", "--no-input", "--parent", "F5", "--yes"],
        ["update", "US9", "--parent", "F5", "--yes"],
    ):
        result = runner.invoke(app, args, env=_env(tmp_path))
        assert result.exit_code == 0, result.output
    for route in (create, update):
        body = json.loads(route.calls[0].request.content)["HierarchicalRequirement"]
        assert body["PortfolioItem"] == ref
        assert "Parent" not in body


def test_dry_run_parent_field_matches_real_payload(tmp_path):
    env = {"XDG_CONFIG_HOME": str(tmp_path), "RALLY_BASE_URL": BASE_URL}
    args = ["create", "defect", "--title", "x", "-s", "steps=1", "--dry-run", "--parent"]
    ok = runner.invoke(app, [*args, "US1"], env=env)
    assert ok.exit_code == 0, ok.output
    assert '"Requirement": "US1"' in ok.output
    assert "Note:" not in ok.output
    for feature in ("F5", "FE5"):
        bad = runner.invoke(app, [*args, feature], env=env)
        assert bad.exit_code == 1
        assert "must be a user story" in bad.output


def test_dry_run_warns_on_unknown_parent_prefix(tmp_path):
    env = {"XDG_CONFIG_HOME": str(tmp_path), "RALLY_BASE_URL": BASE_URL}
    args = ["create", "story", "--title", "x", "--no-input", "--dry-run", "--parent", "ZZ5"]
    result = runner.invoke(app, args, env=env)
    assert result.exit_code == 0, result.output
    assert "unrecognized ID prefix in ZZ5" in result.output


@pytest.mark.parametrize("extra", [["--json"], []])
@respx.mock
def test_output_is_utf8_on_legacy_code_page(tmp_path, extra):
    item = story(fid="US1", oid=1)
    item["Description"] = "a \u2192 b \ud83d"  # not in cp1252; the second is a lone surrogate
    item["Last"] = "end"
    respx.get(f"{BASE_URL}/hierarchicalrequirement").mock(
        # content, not json=: httpx would refuse to encode the lone surrogate.
        return_value=httpx.Response(200, content=json.dumps(query_result([item])))
    )
    result = CliRunner(charset="cp1252").invoke(app, ["get", "US1", *extra], env=_env(tmp_path))
    assert result.exit_code == 0, result.exception
    text = result.stdout_bytes.decode("utf-8")
    assert "a \u2192 b" in text
    if extra:
        assert json.loads(text) == item
