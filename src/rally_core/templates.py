"""Discovery, parsing, and rendering of Markdown-frontmatter templates.

A template is a Markdown file with a YAML frontmatter block:

    ---
    type: defect
    name: Bug Report
    fields:
      Name: "{{ title }}"
      Severity: "Major Problem"
    ---
    ## Steps to Reproduce
    {{ steps }}

The ``fields`` map becomes Rally fields; the Markdown body becomes the
``Description`` field (converted to HTML). Both are rendered with Jinja2 using a
context assembled from CLI flags. Any placeholder left unresolved is reported so
the caller can prompt for it interactively.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path
from typing import Any

import markdown as markdown_lib
import yaml
from jinja2 import Environment, StrictUndefined, meta
from jinja2.exceptions import UndefinedError

from .config import user_templates_dir
from .errors import TemplateError

_FRONTMATTER_RE = re.compile(r"^---\s*\n(.*?)\n---\s*\n?(.*)$", re.DOTALL)

# A Jinja2 environment that raises on undefined variables so we never silently
# ship an unfilled placeholder to Rally.
_JINJA = Environment(undefined=StrictUndefined, autoescape=False, keep_trailing_newline=True)


@dataclass
class Template:
    name: str
    kind: str | None  # "story" | "defect" | None
    title: str | None
    fields: dict[str, Any]
    body: str
    source: str  # "builtin" or "user"
    raw: str = field(repr=False, default="")

    def placeholders(self) -> set[str]:
        """Return the set of Jinja variable names used anywhere in the template."""
        names: set[str] = set()
        for value in self.fields.values():
            names |= _variables_in(str(value))
        names |= _variables_in(self.body)
        return names


def _variables_in(source: str) -> set[str]:
    try:
        ast = _JINJA.parse(source)
    except Exception:  # noqa: BLE001 - a malformed fragment simply has no vars we can list
        return set()
    return meta.find_undeclared_variables(ast)


def parse(text: str, *, name: str, source: str) -> Template:
    """Parse raw template text (frontmatter + body) into a Template."""
    match = _FRONTMATTER_RE.match(text)
    if not match:
        raise TemplateError(
            f"Template '{name}' is missing a YAML frontmatter block delimited by '---' lines."
        )
    front_raw, body = match.group(1), match.group(2)
    try:
        front = yaml.safe_load(front_raw) or {}
    except yaml.YAMLError as exc:
        raise TemplateError(f"Template '{name}' has invalid YAML frontmatter: {exc}") from exc
    if not isinstance(front, dict):
        raise TemplateError(f"Template '{name}' frontmatter must be a mapping.")

    fields = front.get("fields") or {}
    if not isinstance(fields, dict):
        raise TemplateError(f"Template '{name}' 'fields' must be a mapping of Rally field names.")

    return Template(
        name=name,
        kind=front.get("type"),
        title=front.get("name"),
        fields=dict(fields),
        body=body.strip(),
        source=source,
        raw=text,
    )


# -- discovery ----------------------------------------------------------

def _builtin_files() -> dict[str, Any]:
    root = resources.files("rally_core.templates_builtin")
    return {p.name: p for p in root.iterdir() if p.name.endswith(".md")}


def _user_files() -> dict[str, Path]:
    directory = user_templates_dir()
    if not directory.exists():
        return {}
    return {p.name: p for p in directory.glob("*.md")}


def list_templates() -> list[Template]:
    """Return all templates, with user templates overriding builtins by stem."""
    collected: dict[str, Template] = {}
    for filename, res in _builtin_files().items():
        stem = filename[:-3]
        collected[stem] = parse(res.read_text(encoding="utf-8"), name=stem, source="builtin")
    for filename, path in _user_files().items():
        stem = filename[:-3]
        collected[stem] = parse(path.read_text(encoding="utf-8"), name=stem, source="user")
    return sorted(collected.values(), key=lambda t: t.name)


def load_template(name: str) -> Template:
    """Load a single template by name (user dir wins over builtin)."""
    name = name[:-3] if name.endswith(".md") else name
    user = user_templates_dir() / f"{name}.md"
    if user.exists():
        return parse(user.read_text(encoding="utf-8"), name=name, source="user")
    builtins = _builtin_files()
    if f"{name}.md" in builtins:
        res = builtins[f"{name}.md"]
        return parse(res.read_text(encoding="utf-8"), name=name, source="builtin")
    available = ", ".join(t.name for t in list_templates()) or "(none)"
    raise TemplateError(f"Template '{name}' not found. Available: {available}")


# -- rendering ----------------------------------------------------------

_UNDEFINED_RE = re.compile(r"'([^']+)' is undefined")

# Callable that supplies a value for a missing variable (e.g. an interactive prompt).
Prompter = "Callable[[str], Any]"


def _render_once(template: Template, context: dict[str, Any]) -> dict[str, Any]:
    rendered: dict[str, Any] = {}
    for key, value in template.fields.items():
        rendered[key] = _JINJA.from_string(str(value)).render(**context)
    body_text = _JINJA.from_string(template.body).render(**context) if template.body else ""
    if body_text.strip() and "Description" not in rendered:
        rendered["Description"] = markdown_lib.markdown(body_text.strip())
    # Drop empty fields so we don't overwrite Rally defaults with blanks.
    return {k: v for k, v in rendered.items() if v not in (None, "")}


def render(template: Template, context: dict[str, Any], *, prompter=None) -> dict[str, Any]:
    """Render a template into a dict of Rally fields ready for creation.

    The Markdown body is rendered and converted to HTML, then stored under
    ``Description`` unless the template's ``fields`` already define one.

    Variables that resolve via a Jinja ``default(...)`` filter never count as
    missing. For a genuinely-undefined variable, ``prompter`` (if given) is
    called with the variable name to obtain a value and rendering is retried;
    without a prompter a TemplateError is raised.
    """
    context = dict(context)
    asked: set[str] = set()
    while True:
        try:
            return _render_once(template, context)
        except UndefinedError as exc:
            match = _UNDEFINED_RE.search(exc.message or "")
            name = match.group(1) if match else None
            if name is None or name in asked or prompter is None:
                raise TemplateError(
                    f"Template '{template.name}' has an unfilled placeholder: {exc.message}"
                ) from exc
            asked.add(name)
            context[name] = prompter(name)
