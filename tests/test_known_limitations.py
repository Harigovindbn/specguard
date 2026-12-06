"""Known limitations, written after the held-out run. These tests pin down what the frozen
engine does today in cases where a human reviewer might decide differently. They are listed
in the README; they are not fixed, because the engine is frozen."""
from helpers import api, both_sides, changes, pairs

REQ = "POST /x request body"


def obj(props, required=()):
    d = {"type": "object", "properties": props}
    if required:
        d["required"] = list(required)
    return d


def test_any_pattern_change_counts_as_stricter_even_when_it_is_looser():
    got = pairs(both_sides(obj({"c": {"type": "string", "pattern": "^[A-Z]{3}$"}})),
                both_sides(obj({"c": {"type": "string", "pattern": "^[A-Z]{3,4}$"}})))
    assert ("request-constraint-tightened", f"{REQ} .c") in got      # a false block: regexes are not compared


def test_integer_to_number_widening_is_reported_as_a_type_change():
    got = pairs(both_sides(obj({"n": {"type": "integer"}})), both_sides(obj({"n": {"type": "number"}})))
    assert ("type-changed", f"{REQ} .n") in got                     # breaking, although every old value still validates


def test_a_renamed_property_is_a_removal_plus_an_addition():
    got = pairs(both_sides(obj({"phone": {"type": "string"}})), both_sides(obj({"phone_number": {"type": "string"}})))
    assert ("request-property-removed", f"{REQ} .phone") in got
    assert ("request-property-added-optional", f"{REQ} .phone_number") in got


def test_property_becoming_read_only_is_not_reported():
    got = pairs(both_sides(obj({"id": {"type": "string"}})), both_sides(obj({"id": {"type": "string", "readOnly": True}})))
    assert not any(r.startswith("request-property") for r, _ in got)   # clients that send it are not warned


def test_webhooks_and_callbacks_are_not_compared():
    old = api(webhooks={"orderPaid": {"post": {"requestBody": {"content": {"application/json": {"schema": obj({"id": {"type": "string"}})}}}, "responses": {"200": {"description": "ok"}}}}})
    new = api(webhooks={})
    assert changes(old, new) == []


def test_external_refs_are_not_followed():
    s = lambda f: api({"/a": {"get": {"responses": {"200": {"description": "ok", "content": {"application/json": {"schema": {"$ref": f}}}}}}}})
    from specguard.diff import diff_specs
    ch, warnings = diff_specs(s("common.yaml#/Order"), s("common.yaml#/Order"))
    assert ch == [] and any("external $ref" in w for w in warnings)


def test_parameter_style_and_discriminator_changes_are_ignored():
    q = lambda style: {"name": "ids", "in": "query", "style": style, "schema": {"type": "array", "items": {"type": "string"}}}
    old = api({"/a": {"get": {"parameters": [q("form")], "responses": {"200": {"description": "ok"}}}}})
    new = api({"/a": {"get": {"parameters": [q("pipeDelimited")], "responses": {"200": {"description": "ok"}}}}})
    assert changes(old, new) == []
