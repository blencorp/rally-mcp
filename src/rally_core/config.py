"""Configuration loading for rally-mcp.

Precedence (highest first): environment variable > config file > built-in default.
The config file lives at ``$XDG_CONFIG_HOME/rally-mcp/config.toml`` (defaulting to
``~/.config/rally-mcp/config.toml``). The API key should normally come from the
``RALLY_API_KEY`` environment variable rather than the file.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass, field, replace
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
# List-valued settings; the env form is a comma-separated string.
_ENV_LISTS = {"projects": "RALLY_PROJECTS"}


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
    projects: list[str] = field(default_factory=list)
    default_story_template: str = DEFAULT_STORY_TEMPLATE
    default_defect_template: str = DEFAULT_DEFECT_TEMPLATE

    def scope_projects(self) -> list[str]:
        """Return the default project scope for reads, most specific first.

        A singular ``project`` is an explicit single default and wins outright;
        otherwise the ``projects`` list applies. Empty means "whatever Rally
        defaults to for this API key".
        """
        if self.project:
            return [self.project]
        return list(self.projects)

    def create_project(self) -> str | None:
        """Return the project a create should default to, or None for Rally's default.

        Raises :class:`ConfigError` when the config names several projects and
        the caller picked none — creating in one of them would be a coin flip.
        """
        scopes = self.scope_projects()
        if len(scopes) > 1:
            raise ConfigError(
                "Several projects are configured (" + ", ".join(scopes) + "). "
                "Specify which one to create in."
            )
        return scopes[0] if scopes else None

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
    # Accept either a top-level [rally] table or bare top-level keys.
    if "rally" in data and isinstance(data["rally"], dict):
        return data["rally"]
    return data


def _as_list(value: object, *, source: str) -> list[str]:
    """Coerce a config value to a list of non-empty strings.

    Accepts a TOML array (``projects = ["A", "B"]``) or a comma-separated
    string, which is the only form an environment variable can take.
    """
    if value is None:
        return []
    if isinstance(value, str):
        return [part.strip() for part in value.split(",") if part.strip()]
    if isinstance(value, (list, tuple)):
        return [str(part).strip() for part in value if str(part).strip()]
    raise ConfigError(f"{source} must be a list of strings or a comma-separated string.")


def load(*, path: Path | None = None) -> Config:
    """Build a Config from the config file overlaid with environment variables."""
    file_values = _read_file(path or config_file())

    cfg = Config(
        base_url=file_values.get("base_url", DEFAULT_BASE_URL),
        api_key=file_values.get("api_key"),
        workspace=file_values.get("workspace"),
        project=file_values.get("project"),
        projects=_as_list(file_values.get("projects"), source="projects"),
        default_story_template=file_values.get("default_story_template", DEFAULT_STORY_TEMPLATE),
        default_defect_template=file_values.get("default_defect_template", DEFAULT_DEFECT_TEMPLATE),
    )

    overrides: dict[str, object] = {}
    for name, env_name in _ENV.items():
        value = os.environ.get(env_name)
        if value:
            overrides[name] = value
    for name, env_name in _ENV_LISTS.items():
        value = os.environ.get(env_name)
        if value:
            overrides[name] = _as_list(value, source=env_name)
    if overrides:
        cfg = replace(cfg, **overrides)

    # Normalize a trailing slash on the base URL.
    cfg = replace(cfg, base_url=cfg.base_url.rstrip("/"))
    return cfg
