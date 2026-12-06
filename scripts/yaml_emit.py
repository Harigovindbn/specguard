"""A tiny deterministic YAML emitter (block style) so generated data does not depend on
the installed PyYAML version. Strings that could be misread are written JSON-quoted,
which is valid YAML."""

import json
import re

_PLAIN = re.compile(r"^[A-Za-z_/][A-Za-z0-9 _./{}()-]*$")
_RESERVED = {"y", "n", "yes", "no", "on", "off", "true", "false", "null", "~"}


def scalar(v):
    if v is None:
        return "null"
    if v is True:
        return "true"
    if v is False:
        return "false"
    if isinstance(v, (int, float)):
        return json.dumps(v)
    s = str(v)
    if (_PLAIN.match(s) and s.lower() not in _RESERVED and not s.endswith(" ")
            and ": " not in s and " #" not in s):
        return s
    return json.dumps(s)


def key(k):
    s = str(k)
    if _PLAIN.match(s) and s.lower() not in _RESERVED and " " not in s:
        return s
    return json.dumps(s)


def _is_leaf(v):
    return not isinstance(v, (dict, list)) or len(v) == 0


def _leaf(v):
    if isinstance(v, dict):
        return "{}"
    if isinstance(v, list):
        return "[]"
    return scalar(v)


def _emit(obj, ind, out):
    pad = "  " * ind
    if isinstance(obj, dict):
        for k, v in obj.items():
            if _is_leaf(v):
                out.append(f"{pad}{key(k)}: {_leaf(v)}")
            else:
                out.append(f"{pad}{key(k)}:")
                _emit(v, ind + 1, out)
    else:
        for v in obj:
            if _is_leaf(v):
                out.append(f"{pad}- {_leaf(v)}")
            else:
                sub = []
                _emit(v, ind + 1, sub)
                out.append(f"{pad}- " + sub[0][len(pad) + 2:])
                out.extend(sub[1:])


def dump(obj):
    out = []
    _emit(obj, 0, out)
    return "\n".join(out) + "\n"
