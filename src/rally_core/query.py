"""WSAPI query construction and reference-resolution helpers.

These are the pieces of query/create logic that both the CLI and the MCP server
need, lifted out of the CLI command modules so there is one implementation. They
depend only on :class:`~rally_core.client.RallyClient` and pure helpers.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:  # pragma: no cover
    from .client import RallyClient

# Types whose lifecycle field is ``State`` rather than ``ScheduleState``.
_STATE_FIELD_TYPES = {"defect", "portfolioitem/feature"}
# Types that carry a ScheduleState and so support the "exclude Accepted" default.
_SCHEDULE_STATE_TYPES = {"artifact", "hierarchicalrequirement", "defect"}


def combine(clauses: list[str]) -> str | None:
    """Combine query clauses with AND using WSAPI's binary-nesting syntax.

    Rally requires each AND to wrap exactly two operands, e.g.
    ``(((a) AND (b)) AND (c))``. Empty clauses are dropped; an empty list
    returns ``None``.
    """
    clauses = [c for c in clauses if c]
    if not clauses:
        return None
    expr = clauses[0]
    for clause in clauses[1:]:
        expr = f"({expr} AND {clause})"
    return expr


def state_field(wsapi_type: str) -> str:
    """Return the lifecycle field name (``State`` or ``ScheduleState``) for a type."""
    return "State" if wsapi_type in _STATE_FIELD_TYPES else "ScheduleState"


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
    all_states: bool = False,
) -> str | None:
    """Assemble a WSAPI query string from convenience filters.

    Filters are AND-combined. ``owner="me"`` is resolved to the current user's
    UserName via ``/user:current``. When no explicit ``state`` is given and the
    type supports a ScheduleState, Accepted items are excluded unless
    ``all_states`` is set — mirroring the CLI's default.
    """
    clauses: list[str] = []
    if raw_query:
        clauses.append(raw_query if raw_query.startswith("(") else f"({raw_query})")
    if state:
        clauses.append(f'({state_field(wsapi_type)} = "{state}")')
    elif not all_states and wsapi_type in _SCHEDULE_STATE_TYPES:
        clauses.append('(ScheduleState != "Accepted")')
    if contains:
        clauses.append(f'(Name contains "{contains}")')
    if owner:
        if owner.lower() == "me":
            user = current_user(client)
            clauses.append(f'(Owner.Name = "{user}")')
        else:
            clauses.append(f'(Owner.Name = "{owner}")')
    return combine(clauses)


def resolve_parent(client: RallyClient, parent: str) -> str:
    """Resolve a parent FormattedID (or an existing ref) to a ``_ref``.

    Values already shaped like a ref (``/...``) or URL are returned as-is;
    a FormattedID (e.g. ``F123``) is looked up and its ``_ref`` returned.
    """
    if parent.startswith("/") or parent.startswith("http"):
        return parent
    item = client.get_by_formatted_id(parent, fetch=["FormattedID"])
    return item["_ref"]
