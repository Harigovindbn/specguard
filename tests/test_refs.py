"""$ref resolution: components, cycles, allOf, oneOf, renamed refs, broken refs."""
from helpers import api, changes, pairs

R = "#/components/schemas/"


def tree(extra_prop=True):
    props = {"id": {"type": "string"}, "children": {"type": "array", "items": {"$ref": R + "Node"}},
             "parent": {"$ref": R + "Node"}}
    if extra_prop:
        props["label"] = {"type": "string"}
    return api({"/nodes": {"get": {"responses": {"200": {"description": "ok", "content": {
        "application/json": {"schema": {"$ref": R + "Node"}}}}}}}}, {"Node": {"type": "object", "properties": props}})


def test_recursive_schema_terminates_and_reports_once():
    got = pairs(tree(True), tree(False))
    assert got == {("response-property-removed", "GET /nodes response 200 .label")}


def test_identical_recursive_schemas_have_no_changes():
    assert changes(tree(), tree()) == []


def test_mutually_recursive_schemas():
    def spec(t):
        return api({"/a": {"get": {"responses": {"200": {"description": "ok", "content": {"application/json": {"schema": {"$ref": R + "A"}}}}}}}},
                   {"A": {"type": "object", "properties": {"b": {"$ref": R + "B"}, "n": {"type": t}}},
                    "B": {"type": "object", "properties": {"a": {"$ref": R + "A"}}}})
    # A -> B -> A is a cycle: the change is reported where A is first reached, not again inside the loop
    assert pairs(spec("string"), spec("integer")) == {("type-changed", "GET /a response 200 .n")}


def test_self_referencing_ref_warns_instead_of_looping():
    s = api({"/a": {"get": {"responses": {"200": {"description": "ok", "content": {"application/json": {"schema": {"$ref": R + "Loop"}}}}}}}},
            {"Loop": {"$ref": R + "Loop"}})
    from specguard.diff import diff_specs
    ch, warnings = diff_specs(s, s)
    assert ch == [] and any("refers to itself" in w for w in warnings)


def test_unresolvable_ref_is_a_warning():
    s = api({"/a": {"get": {"responses": {"200": {"description": "ok", "content": {"application/json": {"schema": {"$ref": R + "Missing"}}}}}}}}, {})
    from specguard.diff import diff_specs
    _, warnings = diff_specs(s, s)
    assert any("could not be resolved" in w for w in warnings)


def test_inline_vs_ref_with_same_shape_is_no_change():
    shape = {"type": "object", "properties": {"x": {"type": "integer"}}}
    a = api({"/a": {"get": {"responses": {"200": {"description": "ok", "content": {"application/json": {"schema": shape}}}}}}})
    b = api({"/a": {"get": {"responses": {"200": {"description": "ok", "content": {"application/json": {"schema": {"$ref": R + "Renamed"}}}}}}}},
            {"Renamed": shape})
    assert changes(a, b) == []


def test_allof_merges_properties_and_required():
    def spec(extra_required):
        return api({"/p": {"post": {"requestBody": {"content": {"application/json": {"schema": {"$ref": R + "Pet"}}}},
                                    "responses": {"201": {"description": "ok"}}}}},
                   {"Base": {"type": "object", "properties": {"name": {"type": "string"}}},
                    "Pet": {"allOf": [{"$ref": R + "Base"},
                                      {"type": "object", "required": ["name"] + extra_required,
                                       "properties": {"age": {"type": "integer"}}}]}})
    assert pairs(spec([]), spec(["age"])) == {("request-property-became-required", "POST /p request body .age")}


def test_oneof_renamed_ref_with_same_shape_is_no_change():
    def spec(name):
        return api({"/p": {"get": {"responses": {"200": {"description": "ok", "content": {"application/json": {"schema": {
            "oneOf": [{"$ref": R + name}, {"$ref": R + "Cash"}]}}}}}}}},
            {name: {"type": "object", "properties": {"last4": {"type": "string"}}}, "Cash": {"type": "object", "properties": {"amount": {"type": "number"}}}})
    assert changes(spec("Card"), spec("CardPayment")) == []


def test_oneof_untitled_inline_variants_compared_in_order():
    def spec(t):
        return api({"/p": {"get": {"responses": {"200": {"description": "ok", "content": {"application/json": {"schema": {
            "oneOf": [{"type": "object", "properties": {"a": {"type": t}}}, {"type": "string"}]}}}}}}}})
    assert pairs(spec("string"), spec("integer")) == {("type-changed", "GET /p response 200 (oneOf:#0).a")}


def test_response_and_request_body_refs():
    comps = lambda t: {"responses": {"Ok": {"description": "ok", "content": {"application/json": {"schema": {"type": "object", "properties": {"v": {"type": t}}}}}}},
                       "requestBodies": {"In": {"required": True, "content": {"application/json": {"schema": {"type": "object", "properties": {"w": {"type": t}}}}}}}}
    mk = lambda t: api({"/a": {"put": {"requestBody": {"$ref": "#/components/requestBodies/In"},
                                       "responses": {"200": {"$ref": "#/components/responses/Ok"}}}}}, components=comps(t))
    assert pairs(mk("string"), mk("integer")) == {("type-changed", "PUT /a request body .w"), ("type-changed", "PUT /a response 200 .v")}


def test_yaml_anchors_are_resolved_by_the_loader():
    from specguard.loader import parse_text
    text = """openapi: 3.0.3
info: {title: t, version: '1'}
x-common: &id {name: id, in: path, required: true, schema: {type: string}}
paths:
  /a/{id}:
    get:
      parameters: [*id]
      responses:
        200: {description: ok}
"""
    doc = parse_text(text)
    assert doc["paths"]["/a/{id}"]["get"]["parameters"][0]["name"] == "id"
    assert "200" in doc["paths"]["/a/{id}"]["get"]["responses"]   # int YAML key normalised to str
