"""WSAPI query construction and reference-resolution helpers.

These are the pieces of query/create logic that both the CLI and the MCP server
need, lifted out of the CLI command modules so there is one implementation. They
depend only on :class:`~rally_core.client.RallyClient` and pure helpers.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import TYPE_CHECKING

from .errors import ValidationError
from .types import ARTIFACT_TYPE, SCHEDULABLE_ARTIFACT_TYPE, type_for_formatted_id

if TYPE_CHECKING:  # pragma: no cover
    from .client import RallyClient

# Types whose lifecycle field is ``State`` rather than ``ScheduleState``.
_STATE_FIELD_TYPES = {"defect", "portfolioitem/feature"}
# Types that carry a ScheduleState and so support the "exclude Accepted" default.
_SCHEDULE_STATE_TYPES = {
    ARTIFACT_TYPE,
    SCHEDULABLE_ARTIFACT_TYPE,
    "hierarchicalrequirement",
    "defect",
}
# Scheduling fields the abstract ``artifact`` type doesn't have. Filtering or
# sorting on one there fails with "Could not read ... class Artifact".
_SCHEDULING_FIELD_RE = re.compile(r"\b(?:Iteration|Release|PlanEstimate)\b", re.IGNORECASE)
_STRING_LITERAL_RE = re.compile(r'"(?:\\.|[^"\\])*"')


def quote_value(value: str) -> str:
    """Quote a value for use on the right-hand side of a WSAPI query clause.

    Every value interpolated into a query string must go through this. An
    unescaped ``"`` would otherwise close the string early and let the rest of
    the value be parsed as query syntax — so ``--contains 'a") OR (Name contains "b'``
    would silently widen the query. That matters most for the MCP server, whose
    arguments come from a model that may be acting on untrusted content.

    The escaping matches Rally's own ``Rally.data.wsapi.Filter``: backslashes are
    doubled and double quotes are backslash-escaped, then the whole value is
    wrapped in double quotes.
    """
    escaped = value.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def _is_single_group(expr: str) -> bool:
    """True if ``expr`` is exactly one balanced parenthesized group.

    ``(Name = "a")`` is; ``(Name = "a") OR (Name = "b")`` is not — it merely
    starts with ``(``. Parentheses and quotes inside a string literal are
    skipped, so a value like ``"a) OR ("`` does not fool the scan.
    """
    if not expr.startswith("(") or not expr.endswith(")"):
        return False
    depth = 0
    in_string = False
    escaped = False
    for i, char in enumerate(expr):
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
            # Closing the opening paren before the end means there is more to
            # come, e.g. the ``OR`` in ``(a) OR (b)``.
            if depth == 0 and i != len(expr) - 1:
                return False
    return depth == 0


def combine(clauses: list[str | None], *, operator: str = "AND") -> str | None:
    """Combine query clauses using WSAPI's binary-nesting syntax.

    Rally requires each operator to wrap exactly two operands, e.g.
    ``(((a) AND (b)) AND (c))``. Empty clauses are dropped; an empty list
    returns ``None``. ``operator`` is ``AND`` (the default) or ``OR``.
    """
    if operator not in ("AND", "OR"):
        raise ValueError(f"operator must be AND or OR, not {operator!r}")
    kept = [c for c in clauses if c]
    if not kept:
        return None
    expr = kept[0]
    for clause in kept[1:]:
        expr = f"({expr} {operator} {clause})"
    return expr


def state_field(wsapi_type: str) -> str:
    """Return the lifecycle field name (``State`` or ``ScheduleState``) for a type."""
    return "State" if wsapi_type in _STATE_FIELD_TYPES else "ScheduleState"


def query_type(
    wsapi_type: str,
    *,
    iteration: str | None = None,
    raw_query: str | None = None,
    order: str | None = None,
) -> str:
    """Return the type to query, given the fields the query touches.

    ``artifact`` has no Iteration/Release/PlanEstimate, so a query that filters or
    sorts on one is sent to ``schedulableartifact`` instead: the parent type of
    stories, defects, defect suites and test sets. Other types are unchanged.
    """
    if iteration and (wsapi_type == "testcase" or wsapi_type.startswith("portfolioitem/")):
        raise ValidationError(f"Cannot filter {wsapi_type} by iteration: it has no Iteration.")
    if wsapi_type != ARTIFACT_TYPE:
        return wsapi_type
    # Drop string literals so a *value* like "Release notes" doesn't count.
    expression = _STRING_LITERAL_RE.sub("", f"{raw_query or ''} {order or ''}")
    if iteration or _SCHEDULING_FIELD_RE.search(expression):
        return SCHEDULABLE_ARTIFACT_TYPE
    return wsapi_type


def iteration_clause(iteration: str) -> str:
    """Build the clause for an iteration name, or ``"current"`` for the one in progress.

    ``current`` compares against a UTC timestamp rather than a bare date, whose
    time zone would be ambiguous on the first and last day of an iteration.
    """
    if iteration.strip().lower() != "current":
        return f"(Iteration.Name = {quote_value(iteration)})"
    now = quote_value(datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z"))
    return f"((Iteration.StartDate <= {now}) AND (Iteration.EndDate >= {now}))"


def current_user(client: RallyClient) -> str:
    """Return the authenticated user's ``UserName`` (for ``owner="me"`` filters)."""
    result = client._request("GET", "/user:current", params={"fetch": "UserName"})
    payload = client._check(result, context="resolving the current user")
    return payload.get("UserName", "")


def build_query(
    client: RallyClient,
    wsapi_type: str,
    *,
    raw_query: str | None = None,
    state: str | None = None,
    contains: str | None = None,
    owner: str | None = None,
    iteration: str | None = None,
    all_states: bool = False,
) -> str | None:
    """Assemble a WSAPI query string from convenience filters.

    Filters are AND-combined. ``owner="me"`` is resolved to the current user's
    UserName via ``/user:current``. When no explicit ``state`` is given and the
    type supports a ScheduleState, Accepted items are excluded unless
    ``all_states`` is set — mirroring the CLI's default.

    ``iteration`` is a name or ``"current"``; pass ``wsapi_type`` through
    :func:`query_type` first, since ``artifact`` can't be filtered by it.

    Filter values are escaped with :func:`quote_value`. ``raw_query`` is the
    deliberate exception: it is a WSAPI expression, not a value, so its contents
    are passed through as written — but it is still wrapped in parentheses unless
    it is already a single balanced group, so that AND-combining a top-level
    ``OR`` produces a valid binary-nested expression.
    """
    clauses: list[str] = []
    if raw_query:
        clauses.append(raw_query if _is_single_group(raw_query) else f"({raw_query})")
    if state:
        clauses.append(f"({state_field(wsapi_type)} = {quote_value(state)})")
    elif not all_states and wsapi_type in _SCHEDULE_STATE_TYPES:
        clauses.append('(ScheduleState != "Accepted")')
    if contains:
        clauses.append(f"(Name contains {quote_value(contains)})")
    if iteration:
        clauses.append(iteration_clause(iteration))
    if owner:
        if owner.lower() == "me":
            user = current_user(client)
            clauses.append(f"(Owner.Name = {quote_value(user)})")
        else:
            clauses.append(f"(Owner.Name = {quote_value(owner)})")
    return combine(clauses)


# Fields a project listing shows; Name/ObjectID are what --project and the MCP
# ``project`` argument accept.
PROJECT_FETCH = ["Name", "ObjectID", "State", "Parent"]


def project_name_query(contains: str | None) -> str | None:
    """Build the project-listing query for a name substring (``None`` for no filter).

    Both edges list projects, so the clause lives here rather than being spelled
    out twice — the CLI and the MCP tool must return the same projects for the
    same input.
    """
    if not contains:
        return None
    return f"(Name contains {quote_value(contains)})"


def resolve_parent(client: RallyClient, parent: str) -> str:
    """Resolve a parent FormattedID (or an existing ref) to a ``_ref``.

    Values already shaped like a ref (``/...``) or URL are returned as-is;
    a FormattedID (e.g. ``F123``) is looked up and its ``_ref`` returned.
    """
    if parent.startswith("/") or parent.startswith("http"):
        return parent
    item = client.get_by_formatted_id(parent, fetch=["FormattedID"])
    return item["_ref"]


def parent_field(child_type: str, parent_type: str | None) -> str:
    """Return the field that links a ``child_type`` item to its parent.

    Rally has no single parent field. A story's ``Parent`` only takes another
    story; a feature goes in ``PortfolioItem``. Defects link to a story through
    ``Requirement``, and tasks and test cases through ``WorkProduct``.
    """
    parent_is_portfolio = (parent_type or "").startswith("portfolioitem")
    if child_type == "hierarchicalrequirement":
        return "PortfolioItem" if parent_is_portfolio else "Parent"
    if child_type == "defect":
        if parent_is_portfolio:
            raise ValidationError(
                "A defect's parent must be a user story, not a portfolio item such as a feature."
            )
        return "Requirement"
    if child_type in ("task", "testcase"):
        return "WorkProduct"
    return "Parent"


def parent_type_offline(parent: str) -> str | None:
    """Infer a parent's type from its ref or FormattedID prefix, without a lookup.

    Returns ``None`` for an unrecognized prefix.
    """
    if parent.startswith("/") or parent.startswith("http"):
        path = parent.split("/webservice/v2.0/", 1)[-1].strip("/")
        return path.rsplit("/", 1)[0].lower()
    return type_for_formatted_id(parent)


def resolve_parent_fields(client: RallyClient, child_type: str, parent: str) -> dict[str, str]:
    """Resolve ``parent`` and return the ``{field: ref}`` to write on the child."""
    ref = resolve_parent(client, parent)
    return {parent_field(child_type, parent_type_offline(ref)): ref}


def item_type(client: RallyClient, formatted_id: str, wsapi_type: str | None = None) -> str:
    """Return an item's concrete type, looking it up only if the prefix is unknown."""
    known = wsapi_type if wsapi_type != ARTIFACT_TYPE else None
    known = known or type_for_formatted_id(formatted_id)
    if known:
        return known
    item = client.get_by_formatted_id(formatted_id, fetch=["FormattedID"])
    return client._type_from_ref(item)
