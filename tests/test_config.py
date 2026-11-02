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


def test_require_api_key_raises():
    cfg = C.Config(api_key=None)
    with pytest.raises(ConfigError):
        cfg.require_api_key()


def test_redacted_api_key():
    assert C.Config(api_key="abcdefghij").redacted_api_key() == "abcd…ghij"
    assert C.Config(api_key=None).redacted_api_key() == "(not set)"


def test_unknown_key_is_rejected_with_hint(tmp_path):
    # `projects = [...]` used to be parsed and silently dropped.
    cfg_file = tmp_path / "config.toml"
    cfg_file.write_text('[rally]\nprojects = ["Team A", "Team B"]\n')
    with pytest.raises(ConfigError, match="'projects' \\(did you mean 'project'\\?\\)"):
        C.load(path=cfg_file)


def test_bare_keys_ignore_foreign_tables(tmp_path, monkeypatch):
    monkeypatch.delenv("RALLY_PROJECT", raising=False)
    cfg_file = tmp_path / "config.toml"
    cfg_file.write_text('project = "Team A"\n[other_tool]\nfoo = 1\n')
    assert C.load(path=cfg_file).project == "Team A"
