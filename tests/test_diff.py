import pytest

from conftest import api, op_with_body, op_with_response, rules_of, sev_of

OBJ = {"type": "object", "required": ["id"], "properties": {"id": {"type": "string"}, "name": {"type": "string"}}}


def test_identical_specs_have_no_findings(diff):
    a = api({"/a": op_with_response(OBJ)})
    assert diff(a, a) == []


def test_path_and_operation_removed_and_added(diff):
    old = api({"/a": {"get": {"responses": {}}, "delete": {"responses": {}}}, "/b": {"get": {"responses": {}}}})
    new = api({"/a": {"get": {"responses": {}}}, "/c": {"get": {"responses": {}}}})
    f = diff(old, new)
    assert rules_of(f) == ["operation-removed", "path-added", "path-removed"]
    assert sev_of(f, "path-removed") == {"breaking"}


def test_path_param_rename_is_not_a_change(diff):
    p = {"name": "id", "in": "path", "required": True, "schema": {"type": "string"}}
    old = api({"/a/{id}": {"parameters": [p], "get": {"responses": {}}}})
    q = dict(p, name="aId")
    new = api({"/a/{aId}": {"parameters": [q], "get": {"responses": {}}}})
    assert diff(old, new) == []


def test_operation_id_change(diff):
    old = api({"/a": {"get": {"operationId": "x", "responses": {}}}})
    new = api({"/a": {"get": {"operationId": "y", "responses": {}}}})
    assert rules_of(diff(old, new)) == ["operation-id-changed"]


def _params(*ps):
    return api({"/a": {"get": {"parameters": list(ps), "responses": {}}}})


def test_parameter_rules(diff):
    q = {"name": "q", "in": "query", "schema": {"type": "string"}}
    assert rules_of(diff(_params(), _params(dict(q, required=True)))) == ["param-added-required"]
    assert rules_of(diff(_params(), _params(q))) == ["param-added-optional"]
    assert rules_of(diff(_params(q), _params(dict(q, required=True)))) == ["param-became-required"]
    assert rules_of(diff(_params(dict(q, required=True)), _params(q))) == ["param-became-optional"]
    assert rules_of(diff(_params(q), _params())) == ["param-removed"]
    assert rules_of(diff(_params(q), _params(dict(q, **{"in": "header"})))) == ["param-location-changed"]
    assert rules_of(diff(_params(q), _params(dict(q, style="spaceDelimited")))) == ["param-style-changed"]


def test_header_param_names_are_case_insensitive(diff):
    h = {"name": "X-Trace", "in": "header", "schema": {"type": "string"}}
    assert diff(_params(h), _params(dict(h, name="x-trace"))) == []


def test_ignored_headers(diff):
    h = {"name": "Accept", "in": "header", "required": True, "schema": {"type": "string"}}
    assert diff(_params(), _params(h)) == []


def test_param_schema_is_request_side(diff):
    q = {"name": "q", "in": "query", "schema": {"type": "integer", "maximum": 10}}
    f = diff(_params(q), _params(dict(q, schema={"type": "integer", "maximum": 5})))
    assert [(x.rule, x.side, x.severity.value) for x in f] == [("constraint-tightened", "request", "breaking")]


def test_param_content_schema(diff):
    q = {"name": "f", "in": "query", "content": {"application/json": {"schema": {"type": "string"}}}}
    q2 = {"name": "f", "in": "query", "content": {"application/json": {"schema": {"type": "integer"}}}}
    assert rules_of(diff(_params(q), _params(q2))) == ["type-changed"]


def test_request_body_rules(diff):
    none = api({"/a": {"post": {"responses": {"204": {"description": "ok"}}}}})
    assert rules_of(diff(none, api({"/a": op_with_body(OBJ)}))) == ["request-body-added-required"]
    assert rules_of(diff(none, api({"/a": op_with_body(OBJ, required=False)}))) == ["request-body-added-optional"]
    assert rules_of(diff(api({"/a": op_with_body(OBJ)}), none)) == ["request-body-removed"]
    assert rules_of(diff(api({"/a": op_with_body(OBJ, False)}), api({"/a": op_with_body(OBJ)}))) == ["request-body-became-required"]
    xml = api({"/a": {"post": {"requestBody": {"content": {"application/xml": {"schema": OBJ}}}, "responses": {"204": {"description": "ok"}}}}})
    f = diff(api({"/a": op_with_body(OBJ, False)}), xml)
    assert rules_of(f) == ["request-media-type-added", "request-media-type-removed"]


def test_response_status_and_media(diff):
    old = api({"/a": {"get": {"responses": {"200": {"description": "", "content": {"application/json": {}}}, "404": {"description": ""}}}}})
    new = api({"/a": {"get": {"responses": {"201": {"description": "", "content": {"text/csv": {}}}, "429": {"description": ""}}}}})
    assert rules_of(diff(old, new)) == ["response-error-status-added", "response-error-status-removed",
                                        "response-success-status-added", "response-success-status-removed"]
    new2 = api({"/a": {"get": {"responses": {"200": {"description": "", "content": {"text/csv": {}}}, "404": {"description": ""}}}}})
    assert rules_of(diff(old, new2)) == ["response-media-type-added", "response-media-type-removed"]


def test_response_header_removed_and_changed(diff):
    def r(headers):
        return api({"/a": {"get": {"responses": {"200": {"description": "", "headers": headers}}}}})
    assert rules_of(diff(r({"ETag": {"schema": {"type": "string"}}}), r({}))) == ["response-header-removed"]
    assert rules_of(diff(r({"X-N": {"schema": {"type": "integer"}}}), r({"x-n": {"schema": {"type": "string"}}}))) == ["type-changed"]


@pytest.mark.parametrize("old_s,new_s,rule,req,resp", [
    ({"type": "string", "enum": ["a", "b"]}, {"type": "string", "enum": ["a", "b", "c"]}, "enum-value-added", "non-breaking", "potentially-breaking"),
    ({"type": "string", "enum": ["a", "b"]}, {"type": "string", "enum": ["a"]}, "enum-value-removed", "breaking", "non-breaking"),
    ({"type": "string"}, {"type": "string", "enum": ["a"]}, "enum-added", "breaking", "non-breaking"),
    ({"type": "string", "enum": ["a"]}, {"type": "string"}, "enum-removed", "non-breaking", "potentially-breaking"),
    ({"type": "integer"}, {"type": "number"}, "type-widened", "non-breaking", "breaking"),
    ({"type": "number"}, {"type": "integer"}, "type-narrowed", "breaking", "non-breaking"),
    ({"type": "string"}, {"type": "string", "nullable": True}, "nullable-added", "non-breaking", "breaking"),
    ({"type": ["string", "null"]}, {"type": "string"}, "nullable-removed", "breaking", "non-breaking"),
    ({"type": "string", "maxLength": 10}, {"type": "string", "maxLength": 5}, "constraint-tightened", "breaking", "non-breaking"),
    ({"type": "string", "maxLength": 5}, {"type": "string", "maxLength": 10}, "constraint-loosened", "non-breaking", "breaking"),
    ({"type": "string"}, {"type": "string", "pattern": "^a"}, "constraint-tightened", "breaking", "non-breaking"),
    ({"type": "string", "pattern": "^a"}, {"type": "string", "pattern": "^b"}, "constraint-changed", "potentially-breaking", "potentially-breaking"),
    ({"type": "integer", "minimum": 0}, {"type": "integer", "minimum": 1}, "constraint-tightened", "breaking", "non-breaking"),
    ({"type": "integer", "minimum": 1}, {"type": "integer"}, "constraint-loosened", "non-breaking", "breaking"),
    ({"type": "array", "items": {"type": "string"}}, {"type": "array", "items": {"type": "string"}, "uniqueItems": True}, "constraint-tightened", "breaking", "non-breaking"),
    ({"type": "integer", "multipleOf": 2}, {"type": "integer", "multipleOf": 4}, "constraint-tightened", "breaking", "non-breaking"),
    ({"type": "string"}, {"type": "string", "format": "uuid"}, "format-added", "potentially-breaking", "non-breaking"),
    ({"type": "string", "format": "date-time"}, {"type": "string", "format": "date"}, "format-changed", "breaking", "breaking"),
    ({"type": "string", "default": "a"}, {"type": "string", "default": "b"}, "default-changed", "potentially-breaking", "non-breaking"),
    ({"type": "object"}, {"type": "object", "additionalProperties": False}, "additional-properties-restricted", "breaking", "non-breaking"),
    ({"type": "object", "additionalProperties": False}, {"type": "object"}, "additional-properties-allowed", "non-breaking", "potentially-breaking"),
    ({"type": "string"}, {"type": "integer"}, "type-changed", "breaking", "breaking"),
])
def test_schema_rules_are_direction_aware(diff, old_s, new_s, rule, req, resp):
    fr = diff(api({"/a": op_with_body(old_s)}), api({"/a": op_with_body(new_s)}))
    assert rules_of(fr) == [rule]
    assert sev_of(fr, rule) == {req}
    fs = diff(api({"/a": op_with_response(old_s)}), api({"/a": op_with_response(new_s)}))
    assert rules_of(fs) == [rule]
    assert sev_of(fs, rule) == {resp}


def test_property_rules_by_side(diff):
    smaller = {"type": "object", "required": ["id"], "properties": {"id": {"type": "string"}}}
    req = diff(api({"/a": op_with_body(OBJ)}), api({"/a": op_with_body(smaller)}))
    resp = diff(api({"/a": op_with_response(OBJ)}), api({"/a": op_with_response(smaller)}))
    assert sev_of(req, "property-removed") == {"potentially-breaking"}
    assert sev_of(resp, "property-removed") == {"breaking"}
    bigger = {"type": "object", "required": ["id", "extra"], "properties": {**OBJ["properties"], "extra": {"type": "string"}}}
    assert rules_of(diff(api({"/a": op_with_body(OBJ)}), api({"/a": op_with_body(bigger)}))) == ["request-property-added-required"]
    assert rules_of(diff(api({"/a": op_with_response(OBJ)}), api({"/a": op_with_response(bigger)}))) == ["property-added"]
    loose = {**OBJ, "required": []}
    assert sev_of(diff(api({"/a": op_with_body(OBJ)}), api({"/a": op_with_body(loose)})), "required-removed") == {"non-breaking"}
    assert sev_of(diff(api({"/a": op_with_response(OBJ)}), api({"/a": op_with_response(loose)})), "required-removed") == {"breaking"}
    strict = {**OBJ, "required": ["id", "name"]}
    assert sev_of(diff(api({"/a": op_with_body(OBJ)}), api({"/a": op_with_body(strict)})), "required-added") == {"breaking"}


def test_read_only_ignored_in_requests_write_only_in_responses(diff):
    ro = {"type": "object", "properties": {"id": {"type": "string", "readOnly": True}}}
    wo = {"type": "object", "properties": {"pw": {"type": "string", "writeOnly": True}}}
    empty = {"type": "object"}
    assert diff(api({"/a": op_with_body(ro)}), api({"/a": op_with_body(empty)})) == []
    assert diff(api({"/a": op_with_response(wo)}), api({"/a": op_with_response(empty)})) == []
    assert rules_of(diff(api({"/a": op_with_response(ro)}), api({"/a": op_with_response(empty)}))) == ["property-removed"]


def test_30_to_31_equivalent_forms_are_quiet(diff):
    old = {"type": "object", "properties": {"n": {"type": "number", "nullable": True, "minimum": 0, "exclusiveMinimum": True}}}
    new = {"type": "object", "properties": {"n": {"type": ["number", "null"], "exclusiveMinimum": 0}}}
    assert diff(api({"/a": op_with_response(old)}), api({"/a": op_with_response(new)}, version="3.1.0")) == []


def test_31_const_counts_as_enum(diff):
    old = {"type": "string", "const": "a"}
    new = {"type": "string", "enum": ["a", "b"]}
    f = diff(api({"/a": op_with_response(old)}, version="3.1.0"), api({"/a": op_with_response(new)}, version="3.1.0"))
    assert rules_of(f) == ["enum-value-added"]


def test_recursive_schema_terminates_and_reports_once_per_level(diff):
    def comp(t):
        return {"schemas": {"Node": {"type": "object", "properties": {"v": {"type": t}, "kids": {"type": "array", "items": {"$ref": "#/components/schemas/Node"}}}}}}
    ref = {"$ref": "#/components/schemas/Node"}
    f = diff(api({"/a": op_with_response(ref)}, comp("string")), api({"/a": op_with_response(ref)}, comp("integer")))
    assert rules_of(f) == ["type-changed"]
    assert len(f) == 1
    assert f[0].old == "/components/schemas/Node/properties/v"


def test_shared_component_judged_per_side(diff):
    comps_old = {"schemas": {"S": {"type": "string", "enum": ["a"]}}}
    comps_new = {"schemas": {"S": {"type": "string", "enum": ["a", "b"]}}}
    ref = {"$ref": "#/components/schemas/S"}
    paths = {"/a": {**op_with_body(ref), **op_with_response(ref)}}
    f = diff(api(paths, comps_old), api(paths, comps_new))
    assert {(x.side, x.severity.value) for x in f} == {("request", "non-breaking"), ("response", "potentially-breaking")}


def test_composition(diff):
    comps = {"schemas": {n: {"type": "object", "properties": {"k": {"type": "string"}}} for n in ("A", "B", "C")}}
    def one(*names):
        return {"oneOf": [{"$ref": f"#/components/schemas/{n}"} for n in names]}
    f = diff(api({"/a": op_with_response(one("A", "B"))}, comps), api({"/a": op_with_response(one("B", "A", "C"))}, comps))
    assert rules_of(f) == ["composition-variant-added"]
    assert sev_of(f, "composition-variant-added") == {"potentially-breaking"}
    f = diff(api({"/a": op_with_body(one("A", "B"))}, comps), api({"/a": op_with_body(one("A"))}, comps))
    assert sev_of(f, "composition-variant-removed") == {"breaking"}
    all_ = {"allOf": [{"$ref": "#/components/schemas/A"}]}
    all2 = {"allOf": [{"$ref": "#/components/schemas/A"}, {"$ref": "#/components/schemas/B"}]}
    assert rules_of(diff(api({"/a": op_with_body(all_)}, comps), api({"/a": op_with_body(all2)}, comps))) == ["allof-member-added"]
    # Documented limit: wrapping a schema in allOf is not merged, so the old fields read as removed.
    assert "composition-changed" in rules_of(diff(api({"/a": op_with_body(OBJ)}, comps), api({"/a": op_with_body(all_)}, comps)))


def test_security(diff):
    schemes = {"securitySchemes": {"k": {"type": "apiKey", "in": "header", "name": "X-K"},
                                   "o": {"type": "oauth2", "flows": {"clientCredentials": {"tokenUrl": "https://auth.example.test/t", "scopes": {"r": "", "w": ""}}}}}}
    def spec(security, op_security=None, comps=schemes):
        op = {"responses": {}}
        if op_security is not None:
            op["security"] = op_security
        return api({"/a": {"get": op}}, comps, security=security)
    assert rules_of(diff(spec([]), spec([{"k": []}]))) == ["security-added"]
    assert rules_of(diff(spec([{"k": []}]), spec([{"k": []}], op_security=[]))) == ["security-removed"]
    assert rules_of(diff(spec([{"k": []}, {"o": ["r"]}]), spec([{"k": []}]))) == ["security-alternative-removed"]
    assert rules_of(diff(spec([{"k": []}]), spec([{"k": []}, {"o": ["r"]}]))) == ["security-alternative-added"]
    assert rules_of(diff(spec([{"o": ["r"]}]), spec([{"o": ["r", "w"]}]))) == ["security-scope-added"]
    changed = {"securitySchemes": {**schemes["securitySchemes"], "k": {"type": "apiKey", "in": "query", "name": "k"}}}
    f = diff(spec([{"k": []}]), spec([{"k": []}], comps=changed))
    assert rules_of(f) == ["security-scheme-changed"]


def test_servers(diff):
    old = api(servers=[{"url": "https://api.example.com/v1"}])
    new = api(servers=[{"url": "https://api.example.com/v2/"}])
    assert rules_of(diff(old, new)) == ["server-added", "server-removed"]


def test_findings_sorted_worst_first(diff):
    old = api({"/a": {"get": {"responses": {}}}}, servers=[{"url": "https://a.example.com"}])
    new = api({"/b": {"get": {"responses": {}}}})
    ranks = [f.severity.rank for f in diff(old, new)]
    assert ranks == sorted(ranks, reverse=True)
