"""Shared test fixtures."""

from __future__ import annotations

import pytest

from rally_core.config import Config

BASE_URL = "https://rally.example/slm/webservice/v2.0"


@pytest.fixture
def config() -> Config:
    return Config(base_url=BASE_URL, api_key="_test-key", project=None)


def query_result(results, *, total=None, errors=None):
    """Build a WSAPI QueryResult wrapper."""
    return {
        "QueryResult": {
            "TotalResultCount": total if total is not None else len(results),
            "Results": results,
            "Errors": errors or [],
            "Warnings": [],
        }
    }


def create_result(obj, *, errors=None):
    return {
        "CreateResult": {
            "Object": obj,
            "Errors": errors or [],
            "Warnings": [],
        }
    }


def operation_result(obj=None, *, errors=None):
    """Build a WSAPI OperationResult wrapper (used by update/delete)."""
    payload = {"Errors": errors or [], "Warnings": []}
    if obj is not None:
        payload["Object"] = obj
    return {"OperationResult": payload}


def story(fid="US1234", oid=1001, name="Sample story"):
    return {
        "_type": "HierarchicalRequirement",
        "_ref": f"https://rally.example/slm/webservice/v2.0/hierarchicalrequirement/{oid}",
        "ObjectID": oid,
        "FormattedID": fid,
        "Name": name,
        "ScheduleState": "Defined",
        "Owner": {"_refObjectName": "Ada Lovelace"},
        "Project": {"_refObjectName": "Platform"},
    }
