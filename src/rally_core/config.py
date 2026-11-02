"""Configuration loading for rally-mcp.

Precedence (highest first): environment variable > config file > built-in default.
The config file lives at ``$XDG_CONFIG_HOME/rally-mcp/config.toml`` (defaulting to
``~/.config/rally-mcp/config.toml``). The API key should normally come from the
``RALLY_API_KEY`` environment variable rather than the file.
"""

from __future__ import annotations

import difflib
import os
import sys
from dataclasses import dataclass, fields, replace
from pathlib import Path

if sys.version_info >= (3, 11):
    import tomllib
else:  # pragma: no cover - exercised only on <3.11
    import tomli as tomllib

from .errors import ConfigError

DEFAULT_BASE_URL = "https://rally1.rallydev.com/slm/webservice/v2.0"
DEFAULT_STORY_TEMPLATE = "user-story"
DEFAULT_DEFECT_TEMPLATE = "defect"

_ENV = {
    "api_key": "RALLY_API_KEY",
    "base_url": "RALLY_BASE_URL",
    "workspace": "RALLY_WORKSPACE",
    "project": "RALLY_PROJECT",
}


def config_dir() -> Path:
    """Return the rally-mcp config directory (respects XDG_CONFIG_HOME)."""
    base = os.environ.get("XDG_CONFIG_HOME")
    root = Path(base) if base else Path.home() / ".config"
    return root / "rally-mcp"


def config_file() -> Path:
    return config_dir() / "config.toml"


def user_templates_dir() -> Path:
    return config_dir() / "templates"


@dataclass
class Config:
    base_url: str = DEFAULT_BASE_URL
    api_key: str | None = None
    workspace: str | None = None
    project: str | None = None
    default_story_template: str = DEFAULT_STORY_TEMPLATE
    default_defect_template: str = DEFAULT_DEFECT_TEMPLATE

    def require_api_key(self) -> str:
        """Return the API key or raise a ConfigError with guidance."""
        if not self.api_key:
            raise ConfigError(
                "No Rally API key found. Set the RALLY_API_KEY environment variable "
                "(create a key at https://rally1.rallydev.com/login/accounts/index.html#/keys), "
                "or add it to " + str(config_file()) + " under [rally] api_key."
            )
        return self.api_key

    def redacted_api_key(self) -> str:
        if not self.api_key:
            return "(not set)"
        if len(self.api_key) <= 8:
            return "****"
        return f"{self.api_key[:4]}…{self.api_key[-4:]}"


def _read_file(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        with path.open("rb") as fh:
            data = tomllib.load(fh)
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise ConfigError(f"Could not read config file {path}: {exc}") from exc
    # Accept either a top-level [rally] table or bare top-level keys. In the bare
    # form, other tables belong to someone else and are left alone.
    if "rally" in data and isinstance(data["rally"], dict):
        values = data["rally"]
    else:
        values = {k: v for k, v in data.items() if not isinstance(v, dict)}
    _reject_unknown_keys(values, path)
    return values


def _reject_unknown_keys(values: dict, path: Path) -> None:
    """Raise on keys Config doesn't know, rather than silently dropping them.

    A typo (or a plausible-looking ``projects = [...]``) would otherwise be
    parsed and ignored, leaving the user believing a setting is in effect.
    """
    known = [f.name for f in fields(Config)]
    unknown = sorted(set(values) - set(known))
    if not unknown:
        return
    hints = []
    for key in unknown:
        close = difflib.get_close_matches(key, known, n=1)
        hints.append(f"'{key}' (did you mean '{close[0]}'?)" if close else f"'{key}'")
    raise ConfigError(
        f"Unknown key(s) in {path}: {', '.join(hints)}. "
        f"Valid keys: {', '.join(known)}."
    )


def load(*, path: Path | None = None) -> Config:
    """Build a Config from the config file overlaid with environment variables."""
    file_values = _read_file(path or config_file())

    cfg = Config(
        base_url=file_values.get("base_url", DEFAULT_BASE_URL),
        api_key=file_values.get("api_key"),
        workspace=file_values.get("workspace"),
        project=file_values.get("project"),
        default_story_template=file_values.get("default_story_template", DEFAULT_STORY_TEMPLATE),
        default_defect_template=file_values.get("default_defect_template", DEFAULT_DEFECT_TEMPLATE),
    )

    overrides = {}
    for field, env_name in _ENV.items():
        value = os.environ.get(env_name)
        if value:
            overrides[field] = value
    if overrides:
        cfg = replace(cfg, **overrides)

    # Normalize a trailing slash on the base URL.
    cfg = replace(cfg, base_url=cfg.base_url.rstrip("/"))
    return cfg
