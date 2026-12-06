"""Load an OpenAPI 3.x document from JSON or YAML text.

JSON needs only the standard library. YAML needs PyYAML (imported lazily, so the
engine also runs where PyYAML is missing, e.g. in the browser demo, which converts
YAML to JSON first).
"""

import datetime
import json


class SpecError(ValueError):
    """The input is not a readable OpenAPI 3.x document."""


def _normalise(node):
    # YAML 1.1 turns `200:` into an int key and `2024-01-01` into a date; OpenAPI wants strings.
    if isinstance(node, dict):
        return {str(k) if not isinstance(k, bool) else str(k).lower(): _normalise(v) for k, v in node.items()}
    if isinstance(node, list):
        return [_normalise(v) for v in node]
    if isinstance(node, (datetime.date, datetime.datetime)):
        return node.isoformat()
    return node


def parse_text(text, name="spec"):
    """Parse JSON or YAML text into a dict and check that it looks like OpenAPI 3.x."""
    if isinstance(text, bytes):
        text = text.decode("utf-8-sig")
    stripped = text.lstrip("﻿ \t\r\n")
    doc = None
    if stripped.startswith("{"):
        try:
            doc = json.loads(stripped)
        except json.JSONDecodeError:
            doc = None   # may still be YAML flow style
    if doc is None:
        try:
            import yaml
        except ImportError as exc:   # pragma: no cover - depends on environment
            raise SpecError(f"{name}: not valid JSON, and PyYAML is not installed to read YAML") from exc
        try:
            doc = yaml.safe_load(stripped)
        except yaml.YAMLError as exc:
            raise SpecError(f"{name}: could not parse YAML: {exc}") from exc
    return check_spec(_normalise(doc), name)


def check_spec(doc, name="spec"):
    if not isinstance(doc, dict):
        raise SpecError(f"{name}: top level must be an object")
    version = str(doc.get("openapi", ""))
    if not version:
        if "swagger" in doc:
            raise SpecError(f"{name}: Swagger/OpenAPI 2.0 is not supported, only OpenAPI 3.x")
        raise SpecError(f"{name}: missing the 'openapi' field (is this an OpenAPI 3.x document?)")
    if not version.startswith("3."):
        raise SpecError(f"{name}: openapi {version} is not supported, only 3.x")
    return doc


def load_file(path):
    with open(path, "rb") as fh:
        return parse_text(fh.read(), name=str(path))
