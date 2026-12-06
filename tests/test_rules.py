"""One or more tests for every rule in the catalogue."""
import copy

import pytest

from helpers import api, both_sides, changes, pairs
from specguard.rules import RULES, SEVERITIES

REQ = "POST /x request body"
RESP = "POST /x response 200"


def obj(props, required=()):
    d = {"type": "object", "properties": props}
    if required:
        d["required"] = list(required)
    return d


SCHEMA_CASES = [
    # (id, old schema, new schema, expected {(rule, location)})
    ("property removed",
     obj({"a": {"type": "string"}, "b": {"type": "string"}}), obj({"a": {"type": "string"}}),
     {("request-property-removed", f"{REQ} .b"), ("response-property-removed", f"{RESP} .b")}),
    ("optional property added",
     obj({"a": {"type": "string"}}), obj({"a": {"type": "string"}, "b": {"type": "string"}}),
     {("request-property-added-optional", f"{REQ} .b"), ("response-property-added", f"{RESP} .b")}),
    ("required property added",
     obj({"a": {"type": "string"}}), obj({"a": {"type": "string"}, "b": {"type": "string"}}, ["b"]),
     {("request-property-added-required", f"{REQ} .b"), ("response-property-added", f"{RESP} .b")}),
    ("became required",
     obj({"a": {"type": "string"}}), obj({"a": {"type": "string"}}, ["a"]),
     {("request-property-became-required", f"{REQ} .a"), ("response-property-became-required", f"{RESP} .a")}),
    ("became optional",
     obj({"a": {"type": "string"}}, ["a"]), obj({"a": {"type": "string"}}),
     {("request-property-became-optional", f"{REQ} .a"), ("response-property-became-optional", f"{RESP} .a")}),
    ("type changed",
     obj({"price": {"type": "number"}}), obj({"price": {"type": "string"}}),
     {("type-changed", f"{REQ} .price"), ("type-changed", f"{RESP} .price")}),
    ("enum narrowed",
     obj({"s": {"type": "string", "enum": ["a", "b", "c"]}}), obj({"s": {"type": "string", "enum": ["a", "b"]}}),
     {("request-enum-value-removed", f"{REQ} .s"), ("response-enum-value-removed", f"{RESP} .s")}),
    ("enum widened",
     obj({"s": {"type": "string", "enum": ["a", "b"]}}), obj({"s": {"type": "string", "enum": ["a", "b", "c"]}}),
     {("request-enum-value-added", f"{REQ} .s"), ("response-enum-value-added", f"{RESP} .s")}),
    ("enum added",
     obj({"s": {"type": "string"}}), obj({"s": {"type": "string", "enum": ["a"]}}),
     {("request-constraint-tightened", f"{REQ} .s"), ("response-constraint-tightened", f"{RESP} .s")}),
    ("format changed",
     obj({"d": {"type": "string", "format": "date"}}), obj({"d": {"type": "string", "format": "date-time"}}),
     {("request-format-changed", f"{REQ} .d"), ("response-format-changed", f"{RESP} .d")}),
    ("format removed",
     obj({"d": {"type": "string", "format": "date"}}), obj({"d": {"type": "string"}}),
     {("request-format-removed", f"{REQ} .d"), ("response-format-changed", f"{RESP} .d")}),
    ("maxLength lowered",
     obj({"n": {"type": "string", "maxLength": 50}}), obj({"n": {"type": "string", "maxLength": 20}}),
     {("request-constraint-tightened", f"{REQ} .n"), ("response-constraint-tightened", f"{RESP} .n")}),
    ("minimum lowered",
     obj({"n": {"type": "integer", "minimum": 5}}), obj({"n": {"type": "integer", "minimum": 1}}),
     {("request-constraint-relaxed", f"{REQ} .n"), ("response-constraint-relaxed", f"{RESP} .n")}),
    ("pattern added",
     obj({"n": {"type": "string"}}), obj({"n": {"type": "string", "pattern": "^[A-Z]+$"}}),
     {("request-constraint-tightened", f"{REQ} .n"), ("response-constraint-tightened", f"{RESP} .n")}),
    ("additionalProperties false added",
     obj({"n": {"type": "string"}}), {**obj({"n": {"type": "string"}}), "additionalProperties": False},
     {("request-constraint-tightened", REQ), ("response-constraint-tightened", RESP)}),
    ("became nullable",
     obj({"n": {"type": "string"}}), obj({"n": {"type": "string", "nullable": True}}),
     {("request-became-nullable", f"{REQ} .n"), ("response-became-nullable", f"{RESP} .n")}),
    ("became non-nullable (3.1 type list)",
     obj({"n": {"type": ["string", "null"]}}), obj({"n": {"type": "string"}}),
     {("request-became-non-nullable", f"{REQ} .n"), ("response-became-non-nullable", f"{RESP} .n")}),
    ("default changed",
     obj({"n": {"type": "integer", "default": 1}}), obj({"n": {"type": "integer", "default": 2}}),
     {("default-changed", f"{REQ} .n"), ("default-changed", f"{RESP} .n")}),
    ("description changed",
     obj({"n": {"type": "integer", "description": "a"}}), obj({"n": {"type": "integer", "description": "b"}}),
     {("docs-changed", f"{REQ} .n"), ("docs-changed", f"{RESP} .n")}),
    ("array items type changed",
     obj({"t": {"type": "array", "items": {"type": "string"}}}), obj({"t": {"type": "array", "items": {"type": "integer"}}}),
     {("type-changed", f"{REQ} .t[]"), ("type-changed", f"{RESP} .t[]")}),
    ("nested property in array removed",
     obj({"items": {"type": "array", "items": obj({"price": {"type": "number"}, "sku": {"type": "string"}})}}),
     obj({"items": {"type": "array", "items": obj({"sku": {"type": "string"}})}}),
     {("request-property-removed", f"{REQ} .items[].price"), ("response-property-removed", f"{RESP} .items[].price")}),
    ("map values changed",
     obj({"m": {"type": "object", "additionalProperties": {"type": "string"}}}),
     obj({"m": {"type": "object", "additionalProperties": {"type": "integer"}}}),
     {("type-changed", f"{REQ} .m.*"), ("type-changed", f"{RESP} .m.*")}),
    ("oneOf alternative added",
     {"oneOf": [{"title": "Card", "type": "object"}]}, {"oneOf": [{"title": "Card", "type": "object"}, {"title": "Cash", "type": "object"}]},
     {("request-variant-added", f"{REQ} (oneOf:Cash)"), ("response-variant-added", f"{RESP} (oneOf:Cash)")}),
    ("oneOf alternative removed",
     {"anyOf": [{"title": "A", "type": "string"}, {"title": "B", "type": "integer"}]}, {"anyOf": [{"title": "A", "type": "string"}]},
     {("request-variant-removed", f"{REQ} (anyOf:B)"), ("response-variant-removed", f"{RESP} (anyOf:B)")}),
    ("became nullable (3.1 anyOf with null)",
     obj({"n": {"$ref": "#/components/schemas/N"}}), obj({"n": {"anyOf": [{"$ref": "#/components/schemas/N"}, {"type": "null"}]}}),
     {("request-became-nullable", f"{REQ} .n"), ("response-became-nullable", f"{RESP} .n")}),
    ("const changed",
     obj({"k": {"type": "string", "const": "a"}}), obj({"k": {"type": "string", "const": "b"}}),
     {("request-enum-value-removed", f"{REQ} .k"), ("request-enum-value-added", f"{REQ} .k"),
      ("response-enum-value-removed", f"{RESP} .k"), ("response-enum-value-added", f"{RESP} .k")}),
    ("no change",
     obj({"a": {"type": "string", "enum": ["x", "y"]}}, ["a"]), obj({"a": {"type": "string", "enum": ["y", "x"]}}, ["a"]),
     set()),
]


@pytest.mark.parametrize("old,new,expected", [c[1:] for c in SCHEMA_CASES], ids=[c[0] for c in SCHEMA_CASES])
def test_schema_rules(old, new, expected):
    comps = {"N": {"type": "object", "properties": {"v": {"type": "string"}}}}
    o, n = both_sides(old), both_sides(new)
    o["components"] = n["components"] = {"schemas": comps}
    assert pairs(o, n) == expected


def test_type_change_hides_other_changes_at_that_location():
    got = pairs(both_sides(obj({"p": {"type": "number", "format": "double", "description": "x"}})),
                both_sides(obj({"p": {"type": "string", "description": "y"}})))
    assert got == {("type-changed", f"{REQ} .p"), ("type-changed", f"{RESP} .p")}


def test_read_only_ignored_in_request_and_write_only_in_response():
    old = obj({"id": {"type": "string", "readOnly": True}, "pw": {"type": "string", "writeOnly": True}})
    new = obj({"id": {"type": "integer", "readOnly": True}, "pw": {"type": "integer", "writeOnly": True},
               "rid": {"type": "string", "readOnly": True}}, ["rid"])
    assert pairs(both_sides(old), both_sides(new)) == {
        ("type-changed", f"{RESP} .id"), ("type-changed", f"{REQ} .pw"), ("response-property-added", f"{RESP} .rid")}


def op_api(op, path="/items", method="get", **extra):
    return api({path: {method: op}}, **extra)


def resp(code="200", **kw):
    return {code: {"description": "ok", **kw}}


def test_operation_removed_and_added():
    old = api({"/a": {"get": {"responses": resp()}, "post": {"responses": resp()}}})
    new = api({"/a": {"get": {"responses": resp()}}, "/b": {"get": {"responses": resp()}}})
    assert pairs(old, new) == {("operation-removed", "POST /a"), ("operation-added", "GET /b")}


def test_whole_path_removed():
    old = api({"/a": {"get": {"responses": resp()}, "delete": {"responses": resp()}}})
    assert pairs(old, api({})) == {("operation-removed", "GET /a"), ("operation-removed", "DELETE /a")}


def test_path_parameter_renamed_is_matched_and_parameters_follow():
    p = lambda n: {"name": n, "in": "path", "required": True, "schema": {"type": "string"}}
    old = api({"/o/{id}": {"get": {"parameters": [p("id")], "responses": resp()}}})
    new = api({"/o/{orderId}": {"get": {"parameters": [p("orderId")], "responses": resp()}}})
    assert pairs(old, new) == {("path-parameter-renamed", "GET /o/{orderId}")}


def test_path_level_parameters_are_merged():
    q = {"name": "tenant", "in": "query", "schema": {"type": "string"}}
    old = api({"/a": {"parameters": [q], "get": {"responses": resp()}}})
    new = api({"/a": {"parameters": [{**q, "required": True}], "get": {"responses": resp()}}})
    assert pairs(old, new) == {("request-parameter-became-required", "GET /a parameter query.tenant")}


def test_operation_id_deprecated_and_docs():
    old = op_api({"operationId": "a", "summary": "x", "responses": resp()})
    new = op_api({"operationId": "b", "summary": "y", "deprecated": True, "responses": resp()})
    assert pairs(old, new) == {("operation-id-changed", "GET /items"), ("operation-deprecated", "GET /items"),
                               ("docs-changed", "GET /items")}


def test_parameter_rules():
    q = lambda name, **kw: {"name": name, "in": "query", "schema": {"type": "string"}, **kw}
    old = op_api({"parameters": [q("a"), q("b"), q("c", required=True), q("gone")], "responses": resp()})
    new = op_api({"parameters": [q("a", required=True), q("b"), q("c"), q("new_req", required=True), q("new_opt")],
                  "responses": resp()})
    assert pairs(old, new) == {
        ("request-parameter-became-required", "GET /items parameter query.a"),
        ("request-parameter-became-optional", "GET /items parameter query.c"),
        ("request-parameter-removed", "GET /items parameter query.gone"),
        ("request-parameter-added-required", "GET /items parameter query.new_req"),
        ("request-parameter-added-optional", "GET /items parameter query.new_opt"),
    }


def test_parameter_ref_and_header_case():
    comp = lambda req: {"parameters": {"Ver": {"name": "X-Ver", "in": "header", "required": req, "schema": {"type": "string"}}}}
    old = op_api({"parameters": [{"$ref": "#/components/parameters/Ver"}], "responses": resp()}, components=comp(False))
    new = op_api({"parameters": [{"name": "x-ver", "in": "header", "required": True, "schema": {"type": "string"}}],
                  "responses": resp()})
    assert pairs(old, new) == {("request-parameter-became-required", "GET /items parameter header.x-ver")}


def body(required, mts=("application/json",)):
    return {"required": required, "content": {mt: {"schema": {"type": "object"}} for mt in mts}}


@pytest.mark.parametrize("old,new,rule", [
    (None, body(True), "request-body-added-required"),
    (None, body(False), "request-body-added-optional"),
    (body(False), body(True), "request-body-became-required"),
    (body(True), body(False), "request-body-became-optional"),
    (body(True), None, "request-body-removed"),
])
def test_request_body_rules(old, new, rule):
    mk = lambda b: op_api({**({"requestBody": b} if b else {}), "responses": resp()}, method="post")
    assert pairs(mk(old), mk(new)) == {(rule, "POST /items request body")}


def test_media_types():
    old = op_api({"requestBody": body(True, ("application/json", "application/xml")),
                  "responses": resp(content={"application/json": {"schema": {}}})}, method="post")
    new = op_api({"requestBody": body(True, ("application/json; charset=utf-8", "text/csv")),
                  "responses": resp(content={"application/xml": {"schema": {}}})}, method="post")
    assert pairs(old, new) == {
        ("request-media-type-removed", "POST /items request body [application/xml]"),
        ("request-media-type-added", "POST /items request body [text/csv]"),
        ("response-media-type-removed", "POST /items response 200 [application/json]"),
        ("response-media-type-added", "POST /items response 200 [application/xml]"),
    }


def test_response_status_rules():
    old = op_api({"responses": {"200": {"description": "a"}, "404": {"description": "b"}}})
    new = op_api({"responses": {"201": {"description": "a"}, "202": {"description": "c"}, "409": {"description": "d"}}})
    assert pairs(old, new) == {
        ("response-status-removed", "GET /items response 200"),
        ("response-success-status-added", "GET /items response 201"),
        ("response-success-status-added", "GET /items response 202"),
        ("response-error-status-removed", "GET /items response 404"),
        ("response-error-status-added", "GET /items response 409"),
    }


def test_response_headers():
    h = {"schema": {"type": "integer"}}
    old = op_api({"responses": resp(headers={"X-Total": h, "X-Old": h})})
    new = op_api({"responses": resp(headers={"x-total": h, "X-New": h})})
    assert pairs(old, new) == {("response-header-removed", "GET /items response 200 header X-Old"),
                               ("response-header-added", "GET /items response 200 header X-New")}


def sec_api(op_security=None, global_security=None, schemes=None):
    op = {"responses": resp()}
    if op_security is not None:
        op["security"] = op_security
    extra = {"components": {"securitySchemes": schemes or {
        "bearer": {"type": "http", "scheme": "bearer"}, "key": {"type": "apiKey", "in": "header", "name": "X-Key"},
        "oauth": {"type": "oauth2", "flows": {"clientCredentials": {"tokenUrl": "https://auth.example/token", "scopes": {}}}}}}}
    if global_security is not None:
        extra["security"] = global_security
    return op_api(op, **extra)


@pytest.mark.parametrize("old,new,rule", [
    (sec_api(), sec_api(global_security=[{"bearer": []}]), "security-added"),
    (sec_api([]), sec_api([{"key": []}]), "security-added"),
    (sec_api(global_security=[{"bearer": []}]), sec_api([], [{"bearer": []}]), "security-removed"),
    (sec_api([{"bearer": []}]), sec_api([{"key": []}]), "security-changed"),
    (sec_api([{"oauth": ["read"]}]), sec_api([{"oauth": ["read", "write"]}]), "security-changed"),
    (sec_api([{"bearer": []}, {"key": []}]), sec_api([{"bearer": []}]), "security-changed"),
    (sec_api([{"bearer": []}]), sec_api([{"bearer": []}, {"key": []}]), "security-relaxed"),
    (sec_api([{"oauth": ["read", "write"]}]), sec_api([{"oauth": ["read"]}]), "security-relaxed"),
    (sec_api([{"bearer": [], "key": []}]), sec_api([{"bearer": []}]), "security-relaxed"),
])
def test_security_rules(old, new, rule):
    assert pairs(old, new) == {(rule, "GET /items security")}


def test_security_unchanged_when_op_repeats_global():
    assert pairs(sec_api(global_security=[{"bearer": []}]), sec_api([{"bearer": []}], [{"bearer": []}])) == set()


def test_renamed_security_scheme_with_same_definition_is_not_a_change():
    old = sec_api([{"bearer": []}], schemes={"bearer": {"type": "http", "scheme": "bearer"}})
    new = sec_api([{"BearerAuth": []}], schemes={"BearerAuth": {"type": "http", "scheme": "bearer"}})
    assert pairs(old, new) == set()


def test_security_scheme_changed():
    old = sec_api([{"key": []}])
    new = copy.deepcopy(old)
    new["components"]["securitySchemes"]["key"]["name"] = "X-Token"
    assert pairs(old, new) == {("security-scheme-changed", "securityScheme key")}


def test_servers_info_and_tags():
    old = api(servers=[{"url": "https://a.example/v1"}], tags=[{"name": "x"}])
    new = api(servers=[{"url": "https://b.example/v1"}], tags=[{"name": "x", "description": "d"}])
    new["info"]["description"] = "new"
    assert pairs(old, new) == {("servers-changed", "servers"), ("docs-changed", "info"), ("docs-changed", "tags")}


def test_version_change_alone_is_not_a_change():
    assert changes(api(version="1.0.0"), api(version="2.0.0")) == []


def test_every_rule_has_a_valid_severity_and_is_exercised_here():
    import inspect
    import sys
    src = inspect.getsource(sys.modules[__name__])
    for rule, (sev, group, why) in RULES.items():
        assert sev in SEVERITIES
        assert why.endswith(".") or why.endswith(")")
        assert f'"{rule}"' in src, f"no unit test mentions {rule}"
