import copy

import pytest

from openapi_diff.diff import diff_specs
from openapi_diff.loader import Spec


def api(paths=None, components=None, version="3.0.3", **top):
    doc = {"openapi": version, "info": {"title": "Test API (synthetic)", "version": "1"}, "paths": paths or {}}
    if components:
        doc["components"] = components
    doc.update(top)
    return doc


def op_with_body(schema, required=True):
    return {"post": {"requestBody": {"required": required, "content": {"application/json": {"schema": schema}}},
                     "responses": {"204": {"description": "ok"}}}}


def op_with_response(schema):
    return {"get": {"responses": {"200": {"description": "ok", "content": {"application/json": {"schema": schema}}}}}}


@pytest.fixture
def diff(tmp_path):
    def run(old, new):
        o = Spec(tmp_path / "old.yaml", data=copy.deepcopy(old))
        n = Spec(tmp_path / "new.yaml", data=copy.deepcopy(new))
        return diff_specs(o, n).findings
    return run


def rules_of(findings):
    return sorted({f.rule for f in findings})


def sev_of(findings, rule):
    return {f.severity.value for f in findings if f.rule == rule}
