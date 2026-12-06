"""Tiny builders for test specs."""
import copy

from specguard.diff import compare, diff_specs


def api(paths=None, schemas=None, version="1.0.0", **extra):
    d = {"openapi": "3.0.3", "info": {"title": "Test API", "version": version}, "paths": paths or {}}
    if schemas is not None:
        d.setdefault("components", {})["schemas"] = schemas
    d.update(extra)
    return d


def both_sides(schema):
    """POST /x with `schema` as the request body and as the 200 response."""
    return api({"/x": {"post": {
        "requestBody": {"required": True, "content": {"application/json": {"schema": copy.deepcopy(schema)}}},
        "responses": {"200": {"description": "ok", "content": {"application/json": {"schema": copy.deepcopy(schema)}}}}}}})


def changes(old, new):
    return diff_specs(old, new)[0]


def pairs(old, new):
    return {(c["rule"], c["location"]) for c in changes(old, new)}


def run(old, new, **kw):
    return compare(old, new, **kw)
