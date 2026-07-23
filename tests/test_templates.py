"""Tests for template parsing and rendering."""

from __future__ import annotations

import pytest

from rally_core import templates as T
from rally_core.errors import TemplateError

SAMPLE = """\
---
type: defect
name: Bug
fields:
  Name: "{{ title }}"
  Severity: "{{ severity | default('Major Problem') }}"
---
## Steps
{{ steps }}
"""


def test_parse_frontmatter_and_body():
    tmpl = T.parse(SAMPLE, name="bug", source="user")
    assert tmpl.kind == "defect"
    assert tmpl.fields["Name"] == "{{ title }}"
    assert "Steps" in tmpl.body
    assert tmpl.placeholders() == {"title", "severity", "steps"}


def test_parse_requires_frontmatter():
    with pytest.raises(TemplateError):
        T.parse("no frontmatter here", name="x", source="user")


def test_render_fills_and_converts_body_to_html():
    tmpl = T.parse(SAMPLE, name="bug", source="user")
    fields = T.render(tmpl, {"title": "Crash", "steps": "1. do it"})
    assert fields["Name"] == "Crash"
    assert fields["Severity"] == "Major Problem"  # default applied
    assert "<h2>Steps</h2>" in fields["Description"]
    assert "<li>do it</li>" in fields["Description"]


def test_render_missing_variable_raises_without_prompter():
    tmpl = T.parse(SAMPLE, name="bug", source="user")
    with pytest.raises(TemplateError) as excinfo:
        T.render(tmpl, {"title": "Crash"})  # 'steps' missing, no default
    assert "steps" in str(excinfo.value)


def test_render_uses_prompter_for_missing_variable():
    tmpl = T.parse(SAMPLE, name="bug", source="user")
    asked = []

    def prompter(name):
        asked.append(name)
        return "prompted value"

    fields = T.render(tmpl, {"title": "Crash"}, prompter=prompter)
    assert asked == ["steps"]
    assert "prompted value" in fields["Description"]


def test_render_drops_empty_fields():
    tmpl = T.parse(
        '---\nfields:\n  Name: "{{ title }}"\n  Extra: "{{ extra | default(\'\') }}"\n---\n',
        name="t",
        source="user",
    )
    fields = T.render(tmpl, {"title": "X"})
    assert "Extra" not in fields


def test_builtin_templates_load():
    names = {t.name for t in T.list_templates()}
    assert {"user-story", "defect"} <= names
