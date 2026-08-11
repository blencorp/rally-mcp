"""Tests for configuration loading and precedence."""

from __future__ import annotations

import pytest

from rally_core import config as C
from rally_core.errors import ConfigError


def test_env_overrides_file(tmp_path, monkeypatch):
    cfg_file = tmp_path / "config.toml"
    cfg_file.write_text(
        '[rally]\nbase_url = "https://file.example/v2.0"\napi_key = "file-key"\n'
        'project = "FileProject"\n'
    )
    monkeypatch.setenv("RALLY_API_KEY", "env-key")
    monkeypatch.setenv("RALLY_PROJECT", "EnvProject")
    monkeypatch.delenv("RALLY_BASE_URL", raising=False)

    cfg = C.load(path=cfg_file)
    assert cfg.api_key == "env-key"  # env wins
    assert cfg.project == "EnvProject"  # env wins
    assert cfg.base_url == "https://file.example/v2.0"  # from file


def test_defaults_when_no_file_or_env(tmp_path, monkeypatch):
    for var in ("RALLY_API_KEY", "RALLY_BASE_URL", "RALLY_PROJECT", "RALLY_WORKSPACE"):
        monkeypatch.delenv(var, raising=False)
    cfg = C.load(path=tmp_path / "missing.toml")
    assert cfg.base_url == C.DEFAULT_BASE_URL
    assert cfg.api_key is None
    assert cfg.default_story_template == "user-story"


def test_base_url_trailing_slash_stripped(tmp_path, monkeypatch):
    monkeypatch.setenv("RALLY_BASE_URL", "https://x.example/v2.0/")
    monkeypatch.delenv("RALLY_API_KEY", raising=False)
    cfg = C.load(path=tmp_path / "missing.toml")
    assert cfg.base_url == "https://x.example/v2.0"


def test_projects_list_from_file(tmp_path, monkeypatch):
    cfg_file = tmp_path / "config.toml"
    cfg_file.write_text('projects = ["Project1", "Project2"]\n')
    monkeypatch.delenv("RALLY_PROJECT", raising=False)
    monkeypatch.delenv("RALLY_PROJECTS", raising=False)

    cfg = C.load(path=cfg_file)
    assert cfg.projects == ["Project1", "Project2"]
    assert cfg.scope_projects() == ["Project1", "Project2"]


def test_projects_env_is_comma_separated_and_wins(tmp_path, monkeypatch):
    cfg_file = tmp_path / "config.toml"
    cfg_file.write_text('projects = ["FromFile"]\n')
    monkeypatch.delenv("RALLY_PROJECT", raising=False)
    monkeypatch.setenv("RALLY_PROJECTS", "A, B ,")

    cfg = C.load(path=cfg_file)
    assert cfg.projects == ["A", "B"]


def test_singular_project_wins_over_projects_list(tmp_path, monkeypatch):
    cfg_file = tmp_path / "config.toml"
    cfg_file.write_text('project = "Only"\nprojects = ["A", "B"]\n')
    monkeypatch.delenv("RALLY_PROJECT", raising=False)
    monkeypatch.delenv("RALLY_PROJECTS", raising=False)

    cfg = C.load(path=cfg_file)
    assert cfg.scope_projects() == ["Only"]
    assert cfg.create_project() == "Only"


def test_projects_rejects_non_list_value(tmp_path, monkeypatch):
    cfg_file = tmp_path / "config.toml"
    cfg_file.write_text("projects = 12\n")
    monkeypatch.delenv("RALLY_PROJECTS", raising=False)
    with pytest.raises(ConfigError):
        C.load(path=cfg_file)


def test_create_project_is_ambiguous_with_several():
    cfg = C.Config(projects=["A", "B"])
    with pytest.raises(ConfigError) as excinfo:
        cfg.create_project()
    assert "A, B" in str(excinfo.value)
    assert C.Config(projects=["A"]).create_project() == "A"
    assert C.Config().create_project() is None


def test_require_api_key_raises():
    cfg = C.Config(api_key=None)
    with pytest.raises(ConfigError):
        cfg.require_api_key()


def test_redacted_api_key():
    assert C.Config(api_key="abcdefghij").redacted_api_key() == "abcd…ghij"
    assert C.Config(api_key=None).redacted_api_key() == "(not set)"
