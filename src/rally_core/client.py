"""HTTP client for the Rally Web Services API (WSAPI v2.0)."""

from __future__ import annotations

from typing import Any

import httpx

from .config import Config
from .errors import NotFoundError, RallyError

# query.py imports this module only under TYPE_CHECKING, so this is not a cycle.
from .query import _is_single_group, combine, quote_value
from .types import (
    ARTIFACT_TYPE,
    PREFIX_MAP,
    element_name,
    parse_formatted_id,
)

# Fields worth fetching by default so tables/detail views are populated.
DEFAULT_FETCH = [
    "FormattedID",
    "Name",
    "ScheduleState",
    "State",
    "Owner",
    "Project",
    "Iteration",
    "Release",
    "Priority",
    "Severity",
    "PlanEstimate",
    "Blocked",
    "Description",
]

MAX_PAGESIZE = 2000


class RallyClient:
    """A thin wrapper over the Rally WSAPI.

    Rally returns HTTP 200 even on logical failures, embedding the real problems
    in an ``Errors`` array inside a result wrapper. Every response therefore goes
    through :meth:`_check`, which raises :class:`RallyError` on those.
    """

    def __init__(self, config: Config, *, http_client: httpx.Client | None = None) -> None:
        self.config = config
        self._project_cache: dict[str, str] = {}
        if http_client is not None:
            self._client = http_client
            return
        api_key = config.require_api_key()
        self._client = httpx.Client(
            base_url=config.base_url,
            headers={
                "zsessionid": api_key,
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
            timeout=30.0,
        )

    # -- context manager -------------------------------------------------
    def __enter__(self) -> RallyClient:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def close(self) -> None:
        self._client.close()

    # -- low-level helpers ----------------------------------------------
    def _request(self, method: str, url: str, **kwargs: Any) -> dict:
        try:
            response = self._client.request(method, url, **kwargs)
        except httpx.HTTPError as exc:
            raise RallyError(f"Request to Rally failed: {exc}") from exc
        if response.status_code == 401:
            raise RallyError(
                "Rally rejected the API key (HTTP 401). Check RALLY_API_KEY.",
                status_code=401,
            )
        if response.status_code >= 400:
            raise RallyError(
                f"Rally returned HTTP {response.status_code}: {response.text[:500]}",
                status_code=response.status_code,
            )
        try:
            return response.json()
        except ValueError as exc:
            raise RallyError(f"Rally returned a non-JSON response: {response.text[:500]}") from exc

    @staticmethod
    def _check(wrapper: dict, *, context: str) -> dict:
        """Validate a WSAPI result wrapper and return its inner payload.

        Rally wraps responses as ``{"<ResultType>": {...}}``. Errors are surfaced
        in an ``Errors`` list even on HTTP 200.
        """
        if not wrapper:
            raise RallyError(f"Empty response from Rally while {context}.")
        # The wrapper has exactly one top-level key (e.g. QueryResult, CreateResult).
        key = next(iter(wrapper))
        payload = wrapper[key]
        errors = payload.get("Errors") if isinstance(payload, dict) else None
        if errors:
            raise RallyError(f"Rally reported an error while {context}.", errors=list(errors))
        return payload

    # -- public API ------------------------------------------------------
    def query(
        self,
        wsapi_type: str,
        *,
        query: str | None = None,
        fetch: list[str] | bool | None = None,
        order: str | None = None,
        project: str | list[str] | None = None,
        workspace: str | None = None,
        project_scope_down: bool = True,
        limit: int | None = None,
        pagesize: int = 200,
    ) -> list[dict]:
        """Run a WSAPI query, transparently paginating through all results.

        ``fetch`` may be a list of field names, ``True`` (fetch everything), or
        ``None`` (use DEFAULT_FETCH). ``limit`` caps the number of returned items.

        ``project`` overrides the configured default project for this call. It
        may be a single project (name, OID, or ref) or a list of them; ``""`` or
        ``[]`` queries unscoped. See :meth:`_apply_project_scope`.
        """
        params: dict[str, Any] = {}
        if query:
            params["query"] = query
        if order:
            params["order"] = order
        if fetch is True:
            params["fetch"] = "true"
        else:
            fields = fetch if isinstance(fetch, list) else DEFAULT_FETCH
            params["fetch"] = ",".join(fields)
        if workspace:
            params["workspace"] = workspace
        elif self.config.workspace:
            params["workspace"] = self.config.workspace
        scope = project if project is not None else self.config.project
        scopes = [scope] if isinstance(scope, str) else list(scope or [])
        self._apply_project_scope(params, [s for s in scopes if s], project_scope_down)

        pagesize = max(1, min(pagesize, MAX_PAGESIZE))
        results: list[dict] = []
        start = 1
        total = None
        while True:
            page_params = dict(params, start=start, pagesize=pagesize)
            wrapper = self._request("GET", f"/{wsapi_type}", params=page_params)
            payload = self._check(wrapper, context=f"querying {wsapi_type}")
            batch = payload.get("Results", [])
            results.extend(batch)
            total = payload.get("TotalResultCount", len(results))
            if limit is not None and len(results) >= limit:
                return results[:limit]
            start += pagesize
            if start > total or not batch:
                break
        return results

    def _apply_project_scope(
        self, params: dict[str, Any], scopes: list[str], project_scope_down: bool
    ) -> None:
        """Scope a prepared query to zero, one, or several projects, in place.

        WSAPI's ``project`` parameter takes a single project, so only the
        one-project case can use it (and with it ``projectScopeDown``, which
        pulls in sub-projects). Several projects become an OR clause ANDed onto
        the query instead: one request, so ``order``, ``limit`` and pagination
        apply across the whole result set. The trade-off is that the clause
        matches exactly the named projects, *not* their sub-projects.
        """
        if not scopes:
            return
        if len(scopes) == 1:
            params["project"] = self.resolve_project(scopes[0])
            params["projectScopeDown"] = str(project_scope_down).lower()
            return
        oids = []
        for scope in scopes:
            oid = self.resolve_project(scope).rstrip("/").rsplit("/", 1)[-1]
            # ObjectID is numeric, so an unquoted comparison is safe, but only once
            # we know it *is* numeric. resolve_project passes refs through untouched,
            # so reject anything else rather than interpolate it into the query.
            if not oid.isdigit():
                raise RallyError(
                    f"Cannot scope to project '{scope}': expected a numeric ObjectID "
                    f"or a /project/{{oid}} ref, got '{oid}'."
                )
            oids.append(oid)
        clause = combine([f"(Project.ObjectID = {oid})" for oid in oids], operator="OR")
        existing = params.get("query")
        if existing and not _is_single_group(existing):
            existing = f"({existing})"
        params["query"] = combine([existing, clause])

    def get(self, wsapi_type: str, object_id: str | int, *, fetch: list[str] | bool = True) -> dict:
        """Fetch a single object by its ObjectID."""
        params: dict[str, Any] = {}
        params["fetch"] = "true" if fetch is True else ",".join(fetch)
        wrapper = self._request("GET", f"/{wsapi_type}/{object_id}", params=params)
        payload = self._check(wrapper, context=f"getting {wsapi_type} {object_id}")
        return payload

    def get_by_formatted_id(
        self,
        formatted_id: str,
        *,
        wsapi_type: str | None = None,
        fetch: list[str] | bool = True,
    ) -> dict:
        """Look up a single work item by its FormattedID (e.g. US1234).

        If the type is not given, it is inferred from the prefix. Unknown prefixes
        fall back to a query against the abstract ``artifact`` type. The lookup
        ignores the configured default project: an ID names one specific item,
        wherever it lives.
        """
        prefix, _ = parse_formatted_id(formatted_id)
        formatted_id = formatted_id.strip().upper()
        candidate = wsapi_type or PREFIX_MAP.get(prefix)
        types_to_try = [candidate] if candidate else []
        if ARTIFACT_TYPE not in types_to_try:
            types_to_try.append(ARTIFACT_TYPE)

        last_error: RallyError | None = None
        for t in types_to_try:
            try:
                results = self.query(
                    t,
                    query=f"(FormattedID = {quote_value(formatted_id)})",
                    fetch=fetch,
                    project="",
                    limit=1,
                )
            except RallyError as exc:
                last_error = exc
                continue
            if results:
                return results[0]
        if last_error is not None and not candidate:
            raise last_error
        raise NotFoundError(f"No work item found with FormattedID {formatted_id}.")

    def create(self, wsapi_type: str, fields: dict[str, Any]) -> dict:
        """Create an object of the given type and return the created object."""
        element = element_name(wsapi_type)
        body = {element: fields}
        wrapper = self._request("POST", f"/{wsapi_type}/create", json=body)
        payload = self._check(wrapper, context=f"creating {wsapi_type}")
        obj = payload.get("Object")
        if obj is None:
            raise RallyError(f"Rally did not return the created {wsapi_type}.")
        return obj

    def update(self, wsapi_type: str, object_id: str | int, fields: dict[str, Any]) -> dict:
        """Update an object by ObjectID and return the updated object.

        WSAPI uses ``POST /{type}/{oid}`` (not PUT) for updates, with the same
        ``{ElementName: fields}`` body shape as create.
        """
        element = element_name(wsapi_type)
        body = {element: fields}
        wrapper = self._request("POST", f"/{wsapi_type}/{object_id}", json=body)
        payload = self._check(wrapper, context=f"updating {wsapi_type} {object_id}")
        # OperationResult carries the updated Object; fall back to the payload.
        return payload.get("Object") or payload

    def update_by_formatted_id(
        self,
        formatted_id: str,
        fields: dict[str, Any],
        *,
        wsapi_type: str | None = None,
    ) -> dict:
        """Update a work item located by its FormattedID (e.g. US1234)."""
        item = self.get_by_formatted_id(
            formatted_id, wsapi_type=wsapi_type, fetch=["FormattedID", "ObjectID"]
        )
        resolved_type = self._type_from_ref(item, fallback=wsapi_type)
        return self.update(resolved_type, item["ObjectID"], fields)

    def delete(self, wsapi_type: str, object_id: str | int) -> None:
        """Delete an object by ObjectID."""
        wrapper = self._request("DELETE", f"/{wsapi_type}/{object_id}")
        self._check(wrapper, context=f"deleting {wsapi_type} {object_id}")

    def delete_by_formatted_id(
        self, formatted_id: str, *, wsapi_type: str | None = None
    ) -> None:
        """Delete a work item located by its FormattedID (e.g. US1234)."""
        item = self.get_by_formatted_id(
            formatted_id, wsapi_type=wsapi_type, fetch=["FormattedID", "ObjectID"]
        )
        resolved_type = self._type_from_ref(item, fallback=wsapi_type)
        self.delete(resolved_type, item["ObjectID"])

    @staticmethod
    def _type_from_ref(item: dict, *, fallback: str | None = None) -> str:
        """Derive the concrete WSAPI type endpoint from an object's ``_ref``.

        A ref like ``.../slm/webservice/v2.0/defect/12345`` yields ``defect``;
        portfolio items yield ``portfolioitem/feature`` etc. Falls back to the
        given type (or ``artifact``) when the ref can't be parsed.
        """
        ref = item.get("_ref", "")
        if ref:
            tail = ref.split("/webservice/v2.0/", 1)[-1].rstrip("/")
            segments = [s for s in tail.split("/") if s]
            # Drop the trailing ObjectID; keep the (possibly two-segment) type.
            if segments and segments[-1].isdigit():
                segments = segments[:-1]
            if segments:
                return "/".join(segments)
        return fallback or ARTIFACT_TYPE

    def resolve_project(self, name_or_ref: str) -> str:
        """Resolve a project name to a ``/project/{oid}`` short-ref.

        Values already shaped like a ref (``/project/123``), a full URL, or a bare
        numeric OID are returned as-is. Names are looked up via a WSAPI query and
        cached for the life of the client.
        """
        value = name_or_ref.strip()
        if value in self._project_cache:
            return self._project_cache[value]
        if value.startswith("/project/") or value.startswith("http"):
            return value
        if value.isdigit():
            ref = f"/project/{value}"
            self._project_cache[value] = ref
            return ref
        # Look up by name. project="" keeps the lookup unscoped: applying the
        # configured default would recurse when that default is itself a name.
        results = self.query(
            "project",
            query=f"(Name = {quote_value(value)})",
            fetch=["ObjectID", "Name"],
            project="",
            limit=1,
        )
        if not results:
            raise RallyError(f"No Rally project named '{value}' was found.")
        ref = f"/project/{results[0]['ObjectID']}"
        self._project_cache[value] = ref
        return ref
