"""Mappings between Rally FormattedID prefixes, friendly names, and WSAPI types."""

from __future__ import annotations

import re

from .errors import ValidationError

# FormattedID prefix -> WSAPI type endpoint.
# Order matters for parsing: longer prefixes are matched first (see parse_formatted_id).
PREFIX_MAP: dict[str, str] = {
    "US": "hierarchicalrequirement",
    "S": "hierarchicalrequirement",  # legacy story prefix
    "DE": "defect",
    "DS": "defectsuite",
    "TA": "task",
    "TC": "testcase",
    "F": "portfolioitem/feature",
    "FE": "portfolioitem/feature",  # common alternative; prefixes are configurable
    "E": "portfolioitem/epic",
    "I": "portfolioitem/initiative",
    "T": "portfolioitem/theme",
}

# Friendly --type value -> WSAPI type endpoint.
TYPE_ALIASES: dict[str, str] = {
    "artifact": "artifact",
    "story": "hierarchicalrequirement",
    "userstory": "hierarchicalrequirement",
    "user-story": "hierarchicalrequirement",
    "hierarchicalrequirement": "hierarchicalrequirement",
    "defect": "defect",
    "bug": "defect",
    "defectsuite": "defectsuite",
    "task": "task",
    "testcase": "testcase",
    "test": "testcase",
    "feature": "portfolioitem/feature",
    "epic": "portfolioitem/epic",
    "initiative": "portfolioitem/initiative",
    "theme": "portfolioitem/theme",
}

# WSAPI type -> the JSON key used in request/response wrappers.
TYPE_ELEMENT_NAME: dict[str, str] = {
    "hierarchicalrequirement": "HierarchicalRequirement",
    "defect": "Defect",
    "defectsuite": "DefectSuite",
    "task": "Task",
    "testcase": "TestCase",
    "portfolioitem/feature": "Feature",
    "portfolioitem/epic": "Epic",
    "portfolioitem/initiative": "Initiative",
    "portfolioitem/theme": "Theme",
}

# The abstract parent type covering stories/defects/tasks/testcases (NOT portfolio items).
# Handy for resolving a FormattedID whose prefix we don't recognize.
ARTIFACT_TYPE = "artifact"

# The abstract parent of the types that can be scheduled into an iteration/release
# (stories, defects, defect suites, test sets).
SCHEDULABLE_ARTIFACT_TYPE = "schedulableartifact"

_FORMATTED_ID_RE = re.compile(r"^([A-Za-z]+)(\d+)$")


def parse_formatted_id(value: str) -> tuple[str, int]:
    """Split a FormattedID like ``US1234`` into ``("US", 1234)``.

    Raises ValueError if the value is not a well-formed FormattedID.
    """
    match = _FORMATTED_ID_RE.match(value.strip())
    if not match:
        raise ValidationError(
            f"'{value}' is not a valid FormattedID (expected e.g. US1234, DE567, F89)"
        )
    return match.group(1).upper(), int(match.group(2))


def type_for_formatted_id(value: str) -> str | None:
    """Return the WSAPI type for a FormattedID, or None if the prefix is unknown."""
    prefix, _ = parse_formatted_id(value)
    return PREFIX_MAP.get(prefix)


def resolve_type(name: str) -> str:
    """Resolve a friendly type name/alias to a WSAPI type.

    Raises ValueError for an unknown alias.
    """
    key = name.strip().lower()
    if key in TYPE_ALIASES:
        return TYPE_ALIASES[key]
    raise ValidationError(
        f"Unknown type '{name}'. Valid types: " + ", ".join(sorted(set(TYPE_ALIASES)))
    )


def element_name(wsapi_type: str) -> str:
    """Return the JSON wrapper key for a WSAPI type (e.g. 'HierarchicalRequirement')."""
    if wsapi_type in TYPE_ELEMENT_NAME:
        return TYPE_ELEMENT_NAME[wsapi_type]
    # Fall back to the last path segment, title-cased (works for most types).
    return wsapi_type.split("/")[-1].title()
