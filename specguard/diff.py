"""The diff engine: walks two OpenAPI 3.x documents side by side and classifies changes.

Pure standard library. Input documents are plain dicts (see loader.py).

Locations look like ``GET /orders/{id} response 200 .items[].price``:
  ``<METHOD> <path>``                            the operation (paths use the NEW spec's names)
  ``... parameter <in>.<name>``                  a parameter
  ``... request body`` / ``... response <code>`` the body; a non-JSON media type is added in
                                                 brackets, e.g. ``request body [application/xml]``
  ``... response <code> header <Name>``          a response header
  ``.name`` / ``[]`` / ``.*``                    property / array items / additionalProperties
  ``(oneOf:Card)``                               a oneOf/anyOf alternative (by $ref name, title or #index)
Spec-wide locations: ``info``, ``servers``, ``tags``, ``securityScheme <name>``.
"""

import json
import re

from .rules import severity_of
from .version import decide

HTTP_METHODS = ("get", "put", "post", "delete", "options", "head", "patch", "trace")
DOC_KEYS = ("description", "title", "example", "examples", "externalDocs", "summary", "deprecated")
_MISSING = object()
_UPPER = ("maxLength", "maximum", "maxItems", "maxProperties")
_LOWER = ("minLength", "minimum", "minItems", "minProperties")
_MAX_DEPTH = 60
_MAX_VISITS = 1_000_000
_MAX_REF_REPEATS = 10


def _jkey(v):
    return json.dumps(v, sort_keys=True, default=str)


def _fmt_values(values):
    return ", ".join(json.dumps(v, default=str) for v in values)


def _norm_path(p):
    return re.sub(r"\{[^}]*\}", "{}", p)


def _path_params(p):
    return re.findall(r"\{([^}]*)\}", p)


class Differ:
    def __init__(self, old, new):
        self.old = old
        self.new = new
        self.changes = []
        self.warnings = []
        self._keys = set()
        self._visits = 0
        self._skipped_repeats = 0
        self._skipped_example = None
        self._site_counts = {}
        self._tainted = self._changed_refs()

    @staticmethod
    def _refs_in(node, acc):
        todo = [node]
        while todo:
            x = todo.pop()
            if isinstance(x, dict):
                r = x.get("$ref")
                if isinstance(r, str):
                    acc.add(r)
                todo.extend(x.values())
            elif isinstance(x, list):
                todo.extend(x)
        return acc

    @staticmethod
    def _pointer(doc, ref):
        if not isinstance(ref, str) or not ref.startswith("#/"):
            return None
        target = doc
        for part in ref[2:].split("/"):
            part = part.replace("~1", "/").replace("~0", "~")
            if not isinstance(target, dict) or part not in target:
                return None
            target = target[part]
        return target

    def _changed_refs(self):
        """Every $ref target that differs between the specs, or that can reach one that does.
        A $ref outside this set is identical in both specs, so comparing it can be skipped
        (this keeps big specs such as Stripe's or GitHub's fast)."""
        start = self._refs_in(self.old, set())
        self._refs_in(self.new, start)
        edges, changed, seen, todo = {}, set(), set(), list(start)
        while todo:
            r = todo.pop()
            if r in seen:
                continue
            seen.add(r)
            o, n = self._pointer(self.old, r), self._pointer(self.new, r)
            out = self._refs_in(o, set())
            self._refs_in(n, out)
            edges[r] = out
            todo.extend(out)
            if o is None or n is None or o != n:
                changed.add(r)
        reverse = {}
        for r, outs in edges.items():
            for t in outs:
                reverse.setdefault(t, set()).add(r)
        tainted, todo = set(changed), list(changed)
        while todo:
            for r in reverse.get(todo.pop(), ()):
                if r not in tainted:
                    tainted.add(r)
                    todo.append(r)
        return tainted

    # ----------------------------------------------------------------- helpers
    def add(self, rule, location, message):
        key = (rule, location)
        if key in self._keys:
            return
        self._keys.add(key)
        self.changes.append({"severity": severity_of(rule), "rule": rule,
                             "location": location, "message": message})

    def warn(self, msg):
        if msg not in self.warnings:
            self.warnings.append(msg)

    def resolve(self, doc, node):
        """Follow local $refs. Returns (node, last_ref_or_None). Unresolvable -> ({}, ref)."""
        seen = []
        while isinstance(node, dict) and "$ref" in node:
            ref = node["$ref"]
            if not isinstance(ref, str) or not ref.startswith("#/"):
                self.warn(f"external $ref {ref!r} is not followed")
                return {}, ref
            if ref in seen:
                self.warn(f"$ref {ref!r} refers to itself")
                return {}, ref
            seen.append(ref)
            target = doc
            for part in ref[2:].split("/"):
                part = part.replace("~1", "/").replace("~0", "~")
                if isinstance(target, dict) and part in target:
                    target = target[part]
                else:
                    target = None
                    break
            if target is None:
                self.warn(f"$ref {ref!r} could not be resolved")
                return {}, ref
            node = target
        if not isinstance(node, dict):
            node = {}
        return node, (seen[-1] if seen else None)

    def flatten(self, doc, s, depth=0):
        """Merge allOf members into one schema (properties and required are unioned)."""
        if "allOf" not in s or not isinstance(s["allOf"], list):
            return s
        out = {k: v for k, v in s.items() if k != "allOf"}
        props = dict(out.get("properties") or {})
        req = list(out.get("required") or [])
        for sub in s["allOf"]:
            sub, _ = self.resolve(doc, sub)
            if depth < 20:
                sub = self.flatten(doc, sub, depth + 1)
            for k, v in sub.items():
                if k == "properties" and isinstance(v, dict):
                    for pk, pv in v.items():
                        props.setdefault(pk, pv)
                elif k == "required" and isinstance(v, list):
                    req += [r for r in v if r not in req]
                elif k not in out:
                    out[k] = v
        if props:
            out["properties"] = props
        if req:
            out["required"] = req
        return out

    def _normalise(self, doc, s):
        """const -> one-value enum; `anyOf/oneOf: [X, {type: 'null'}]` (the OpenAPI 3.1 idiom) -> X + nullable."""
        if "const" in s and "enum" not in s:
            s = {**s, "enum": [s["const"]]}
        for kw in ("anyOf", "oneOf"):
            v = s.get(kw)
            if isinstance(v, list) and len(v) == 2:
                nulls = [x for x in v if isinstance(x, dict) and x.get("type") in ("null", ["null"])]
                if len(nulls) == 1:
                    other = v[1] if v[0] is nulls[0] else v[0]
                    inner = self.flatten(doc, self.resolve(doc, other)[0])
                    merged = dict(inner)
                    merged.update({k: val for k, val in s.items() if k != kw})
                    merged["nullable"] = True
                    return merged
        return s

    @staticmethod
    def _types(s):
        t = s.get("type")
        nullable = s.get("nullable") is True
        if isinstance(t, list):
            types = {x for x in t if x != "null"}
            nullable = nullable or "null" in t
        elif isinstance(t, str):
            types = {t} if t != "null" else set()
            nullable = nullable or t == "null"
        elif "properties" in s:
            types = {"object"}
        elif "items" in s:
            types = {"array"}
        else:
            types = set()
        return types, nullable

    def _flag(self, doc, schema, key):
        s, _ = self.resolve(doc, schema)
        return s.get(key) is True

    @staticmethod
    def _loc(base, path):
        return f"{base} {path}" if path else base

    def _docs(self, o, n, loc, what, keys=DOC_KEYS):
        changed = [k for k in keys if o.get(k, _MISSING) != n.get(k, _MISSING)]
        if changed:
            self.add("docs-changed", loc, f"Documentation of {what} changed ({', '.join(changed)}).")

    # ----------------------------------------------------------------- schemas
    def schema(self, o, n, side, base, path="", stack=frozenset(), depth=0):
        if depth > _MAX_DEPTH:
            self.warn(f"stopped comparing below {self._loc(base, path)}: nesting deeper than {_MAX_DEPTH}")
            return
        self._visits += 1
        if self._visits > _MAX_VISITS:
            self.warn(f"comparison stopped after {_MAX_VISITS} schema nodes; results may be incomplete")
            return
        o, oref = self.resolve(self.old, o)
        n, nref = self.resolve(self.new, n)
        if oref is not None and oref == nref and oref not in self._tainted:
            return   # same component, identical (with everything it references) in both specs
        if depth == 0:
            self._site_counts = {}
        if oref is not None and nref is not None:
            key = (oref, nref, side)
            if key in stack:   # recursive schema: this pair is already being compared further up
                return
            seen = self._site_counts.get(key, 0)
            if seen >= _MAX_REF_REPEATS:   # e.g. Stripe: one component reachable along thousands of paths
                self._skipped_repeats += 1
                if self._skipped_example is None:
                    self._skipped_example = f"{oref} under {base}"
                return
            self._site_counts[key] = seen + 1
            stack = stack | {key}
        o = self._normalise(self.old, self.flatten(self.old, o))
        n = self._normalise(self.new, self.flatten(self.new, n))
        loc = self._loc(base, path)
        req = side == "request"
        where = "request" if req else "response"

        for kw in ("oneOf", "anyOf"):
            if isinstance(o.get(kw), list) and isinstance(n.get(kw), list):
                self.variants(o[kw], n[kw], kw, side, base, path, stack, depth)

        ot, onull = self._types(o)
        nt, nnull = self._types(n)
        if ot and nt and ot != nt:
            self.add("type-changed", loc,
                     f"Type changed from {'/'.join(sorted(ot))} to {'/'.join(sorted(nt))} in the {where}.")
            return
        self._docs(o, n, loc, "this field" if path else "this schema")
        if onull != nnull:
            if req:
                rule = "request-became-nullable" if nnull else "request-became-non-nullable"
            else:
                rule = "response-became-nullable" if nnull else "response-became-non-nullable"
            self.add(rule, loc, f"The {where} value {'may now be' if nnull else 'can no longer be'} null.")

        of, nf = o.get("format"), n.get("format")
        if of != nf:
            if req:
                rule = "request-format-removed" if nf is None else "request-format-changed"
            else:
                rule = "response-format-changed"
            self.add(rule, loc, f"Format changed from {of or 'none'} to {nf or 'none'} in the {where}.")

        tightened, relaxed = [], []
        if isinstance(o.get("enum"), list) and isinstance(n.get("enum"), list):
            ok = {_jkey(v): v for v in o["enum"]}
            nk = {_jkey(v): v for v in n["enum"]}
            gone = [ok[k] for k in ok if k not in nk]
            new = [nk[k] for k in nk if k not in ok]
            if gone:
                self.add("request-enum-value-removed" if req else "response-enum-value-removed", loc,
                         f"Enum value(s) {_fmt_values(gone)} removed from the {where}.")
            if new:
                self.add("request-enum-value-added" if req else "response-enum-value-added", loc,
                         f"Enum value(s) {_fmt_values(new)} added to the {where}.")
        elif isinstance(n.get("enum"), list):
            tightened.append("enum added")
        elif isinstance(o.get("enum"), list):
            relaxed.append("enum removed")

        for k in _UPPER + _LOWER + ("exclusiveMaximum", "exclusiveMinimum"):
            ov, nv = o.get(k, _MISSING), n.get(k, _MISSING)
            if ov == nv:
                continue
            if isinstance(ov, bool) or isinstance(nv, bool):   # OpenAPI 3.0 boolean exclusive*
                (tightened if nv is True else relaxed).append(f"{k} {ov if ov is not _MISSING else 'unset'} -> {nv if nv is not _MISSING else 'unset'}")
                continue
            upper = k in _UPPER or k == "exclusiveMaximum"
            if ov is _MISSING:
                tightened.append(f"{k} {nv} added")
            elif nv is _MISSING:
                relaxed.append(f"{k} {ov} removed")
            else:
                try:
                    stricter = nv < ov if upper else nv > ov
                except TypeError:
                    stricter = True
                (tightened if stricter else relaxed).append(f"{k} {ov} -> {nv}")
        for k in ("pattern", "multipleOf"):
            ov, nv = o.get(k, _MISSING), n.get(k, _MISSING)
            if ov != nv:
                if nv is _MISSING:
                    relaxed.append(f"{k} removed")
                else:
                    tightened.append(f"{k} {'added' if ov is _MISSING else 'changed'}")
        oap, nap = o.get("additionalProperties"), n.get("additionalProperties")
        if (oap is False) != (nap is False) and ("properties" in o or "properties" in n):
            (tightened if nap is False else relaxed).append(
                f"additionalProperties: false {'added' if nap is False else 'removed'}")
        if bool(o.get("uniqueItems")) != bool(n.get("uniqueItems")):
            (tightened if n.get("uniqueItems") else relaxed).append(
                f"uniqueItems {'added' if n.get('uniqueItems') else 'removed'}")
        if tightened:
            self.add("request-constraint-tightened" if req else "response-constraint-tightened", loc,
                     f"Validation got stricter in the {where}: {'; '.join(tightened)}.")
        if relaxed:
            self.add("request-constraint-relaxed" if req else "response-constraint-relaxed", loc,
                     f"Validation got looser in the {where}: {'; '.join(relaxed)}.")

        od, nd = o.get("default", _MISSING), n.get("default", _MISSING)
        if od != nd:
            show = lambda v: "none" if v is _MISSING else json.dumps(v, default=str)
            self.add("default-changed", loc, f"Default changed from {show(od)} to {show(nd)}.")

        self.properties(o, n, side, base, path, stack, depth)

        if "items" in o and "items" in n:
            self.schema(o["items"], n["items"], side, base, path + "[]", stack, depth + 1)
        oa, na = o.get("additionalProperties"), n.get("additionalProperties")
        if isinstance(oa, dict) and isinstance(na, dict):
            self.schema(oa, na, side, base, path + ".*", stack, depth + 1)

    def properties(self, o, n, side, base, path, stack, depth):
        op, np = o.get("properties") or {}, n.get("properties") or {}
        if not isinstance(op, dict) or not isinstance(np, dict) or (not op and not np):
            return
        oreq, nreq = set(o.get("required") or []), set(n.get("required") or [])
        req = side == "request"
        hidden = "readOnly" if req else "writeOnly"   # readOnly fields are never sent, writeOnly never returned
        for name in list(op) + [k for k in np if k not in op]:
            sub = f"{path}.{name}"
            loc = self._loc(base, sub)
            if name not in np:
                if self._flag(self.old, op[name], hidden):
                    continue
                if req:
                    self.add("request-property-removed", loc, f"Request property '{name}' was removed.")
                else:
                    self.add("response-property-removed", loc, f"Response property '{name}' was removed.")
            elif name not in op:
                if self._flag(self.new, np[name], hidden):
                    continue
                if req:
                    if name in nreq:
                        self.add("request-property-added-required", loc, f"New required request property '{name}'.")
                    else:
                        self.add("request-property-added-optional", loc, f"New optional request property '{name}'.")
                else:
                    self.add("response-property-added", loc, f"New response property '{name}'.")
            else:
                if self._flag(self.old, op[name], hidden) or self._flag(self.new, np[name], hidden):
                    continue
                was, now = name in oreq, name in nreq
                if was != now:
                    if req:
                        rule = "request-property-became-required" if now else "request-property-became-optional"
                        self.add(rule, loc, f"Request property '{name}' became {'required' if now else 'optional'}.")
                    else:
                        rule = "response-property-became-required" if now else "response-property-became-optional"
                        self.add(rule, loc, f"Response property '{name}' is {'now always present' if now else 'no longer required (may be missing)'}.")
                self.schema(op[name], np[name], side, base, sub, stack, depth + 1)

    def _variant_key(self, doc, s, i):
        if isinstance(s, dict) and isinstance(s.get("$ref"), str):
            return s["$ref"].rsplit("/", 1)[-1]
        r, _ = self.resolve(doc, s)
        if isinstance(r.get("title"), str):
            return r["title"]
        return f"#{i}"

    def _silent_equal(self, o, n, side, stack, depth):
        saved, saved_keys, saved_w = self.changes, self._keys, list(self.warnings)
        saved_counts = dict(self._site_counts)
        self.changes, self._keys = [], set()
        try:
            self.schema(o, n, side, "", "", stack, depth + 1)
            return not [c for c in self.changes if c["rule"] != "docs-changed"]
        finally:
            self.changes, self._keys, self.warnings = saved, saved_keys, saved_w
            self._site_counts = saved_counts

    def variants(self, ov, nv, kw, side, base, path, stack, depth):
        okeys = [self._variant_key(self.old, s, i) for i, s in enumerate(ov)]
        nkeys = [self._variant_key(self.new, s, i) for i, s in enumerate(nv)]
        pairs, o_left, n_left = [], [], list(range(len(nv)))
        for i, k in enumerate(okeys):   # 1) same $ref name or title
            j = None if k.startswith("#") else next((j for j in n_left if nkeys[j] == k), None)
            if j is None:
                o_left.append(i)
            else:
                pairs.append((i, j))
                n_left.remove(j)
        for i in list(o_left):   # 2) same shape (e.g. a renamed $ref, or an untitled inline schema that moved)
            j = next((j for j in n_left if self._silent_equal(ov[i], nv[j], side, stack, depth)), None)
            if j is not None:
                pairs.append((i, j))
                n_left.remove(j)
                o_left.remove(i)
        if o_left and len(o_left) == len(n_left):   # 3) as many left on both sides: compare them in order
            pairs += list(zip(o_left, n_left))
            o_left, n_left = [], []
        req = side == "request"
        for i in o_left:
            loc = self._loc(base, f"{path}({kw}:{okeys[i]})")
            self.add("request-variant-removed" if req else "response-variant-removed", loc,
                     f"{kw} alternative '{okeys[i]}' was removed from the {side}.")
        for j in n_left:
            loc = self._loc(base, f"{path}({kw}:{nkeys[j]})")
            self.add("request-variant-added" if req else "response-variant-added", loc,
                     f"{kw} alternative '{nkeys[j]}' was added to the {side}.")
        for i, j in pairs:
            self.schema(ov[i], nv[j], side, base, f"{path}({kw}:{nkeys[j]})", stack, depth + 1)

    # ----------------------------------------------------------------- operations
    def _params(self, doc, path_item, op):
        out = {}
        for p in list(path_item.get("parameters") or []) + list(op.get("parameters") or []):
            p, _ = self.resolve(doc, p)
            if not isinstance(p, dict) or "name" not in p:
                continue
            where = p.get("in", "query")
            name = str(p["name"])
            out[(where, name.lower() if where == "header" else name)] = p
        return out

    @staticmethod
    def _param_schema(p):
        if "schema" in p:
            return p["schema"]
        content = p.get("content")
        if isinstance(content, dict) and content:
            return (next(iter(content.values())) or {}).get("schema", {})
        return {}

    def parameters(self, opath, npath, oitem, nitem, oop, nop, opbase, rename):
        old = self._params(self.old, oitem, oop)
        new = self._params(self.new, nitem, nop)
        old = {(("path", rename.get(k[1], k[1])) if k[0] == "path" else k): v for k, v in old.items()}
        for key in list(old) + [k for k in new if k not in old]:
            where = key[0]
            if key not in new:
                p = old[key]
                loc = f"{opbase} parameter {where}.{p['name']}"
                self.add("request-parameter-removed", loc, f"{where.capitalize()} parameter '{p['name']}' was removed.")
                continue
            p = new[key]
            loc = f"{opbase} parameter {where}.{p['name']}"
            now = p.get("required") is True or where == "path"
            if key not in old:
                if now:
                    self.add("request-parameter-added-required", loc, f"New required {where} parameter '{p['name']}'.")
                else:
                    self.add("request-parameter-added-optional", loc, f"New optional {where} parameter '{p['name']}'.")
                continue
            q = old[key]
            was = q.get("required") is True or where == "path"
            if was != now:
                rule = "request-parameter-became-required" if now else "request-parameter-became-optional"
                self.add(rule, loc, f"{where.capitalize()} parameter '{p['name']}' became {'required' if now else 'optional'}.")
            self._docs(q, p, loc, f"parameter '{p['name']}'", ("description", "example", "examples", "deprecated"))
            self.schema(self._param_schema(q), self._param_schema(p), "request", loc)

    @staticmethod
    def _mt_base(base, mt):
        return base if mt == "application/json" else f"{base} [{mt}]"

    @staticmethod
    def _mt_norm(content):
        """Media types keyed without parameters, so 'application/json; charset=utf-8' == 'application/json'."""
        out = {}
        for mt, media in (content or {}).items():
            out.setdefault(mt.split(";")[0].strip().lower(), (mt, media if isinstance(media, dict) else {}))
        return out

    def _media(self, oc, nc, side, base):
        oc, nc = self._mt_norm(oc), self._mt_norm(nc)
        where = "Request" if side == "request" else "Response"
        for key, (mt, _) in oc.items():
            if key not in nc:
                self.add(f"{side}-media-type-removed", f"{base} [{mt}]",
                         f"{where} content type {mt} is no longer {'accepted' if side == 'request' else 'returned'}.")
        for key, (mt, media) in nc.items():
            if key not in oc:
                self.add(f"{side}-media-type-added", f"{base} [{mt}]",
                         f"{where} content type {mt} was added.")
                continue
            omedia = oc[key][1]
            mbase = self._mt_base(base, mt)
            self._docs(omedia, media, mbase, f"the {mt} example", ("example", "examples"))
            self.schema(omedia.get("schema", {}), media.get("schema", {}), side, mbase)

    def request_body(self, oop, nop, opbase):
        base = f"{opbase} request body"
        ob = self.resolve(self.old, oop["requestBody"])[0] if "requestBody" in oop else None
        nb = self.resolve(self.new, nop["requestBody"])[0] if "requestBody" in nop else None
        if ob is None and nb is None:
            return
        if ob is None:
            if nb.get("required") is True:
                self.add("request-body-added-required", base, "A required request body was added.")
            else:
                self.add("request-body-added-optional", base, "An optional request body was added.")
            return
        if nb is None:
            self.add("request-body-removed", base, "The request body was removed.")
            return
        was, now = ob.get("required") is True, nb.get("required") is True
        if was != now:
            self.add("request-body-became-required" if now else "request-body-became-optional", base,
                     f"The request body became {'required' if now else 'optional'}.")
        self._docs(ob, nb, base, "the request body", ("description",))
        self._media(ob.get("content"), nb.get("content"), "request", base)

    @staticmethod
    def _success(code):
        return code != "default" and code[:1] in "123"

    def responses(self, oop, nop, opbase):
        ors, nrs = oop.get("responses") or {}, nop.get("responses") or {}
        for code in list(ors) + [c for c in nrs if c not in ors]:
            base = f"{opbase} response {code}"
            ok = self._success(code)
            if code not in nrs:
                if ok:
                    self.add("response-status-removed", base, f"Success response {code} was removed.")
                else:
                    self.add("response-error-status-removed", base, f"Error response {code} is no longer documented.")
                continue
            if code not in ors:
                if ok:
                    self.add("response-success-status-added", base, f"New success response {code}.")
                else:
                    self.add("response-error-status-added", base, f"New error response {code}.")
                continue
            o = self.resolve(self.old, ors[code])[0]
            n = self.resolve(self.new, nrs[code])[0]
            self._docs(o, n, base, f"response {code}", ("description",))
            oh = {k.lower(): (k, v) for k, v in (o.get("headers") or {}).items()}
            nh = {k.lower(): (k, v) for k, v in (n.get("headers") or {}).items()}
            for h in list(oh) + [h for h in nh if h not in oh]:
                if h not in nh:
                    self.add("response-header-removed", f"{base} header {oh[h][0]}", f"Response header {oh[h][0]} was removed.")
                elif h not in oh:
                    self.add("response-header-added", f"{base} header {nh[h][0]}", f"New response header {nh[h][0]}.")
                else:
                    ohd = self.resolve(self.old, oh[h][1])[0]
                    nhd = self.resolve(self.new, nh[h][1])[0]
                    hloc = f"{base} header {nh[h][0]}"
                    self._docs(ohd, nhd, hloc, f"header {nh[h][0]}", ("description",))
                    self.schema(ohd.get("schema", {}), nhd.get("schema", {}), "response", hloc)
            self._media(o.get("content"), n.get("content"), "response", base)

    def _scheme_id(self, doc, name):
        """A scheme is identified by its name, unless it was renamed: a name defined in only one
        of the two specs is identified by its definition, so renaming bearerAuth -> BearerAuth with
        the same definition is not a change."""
        schemes = [((d.get("components") or {}).get("securitySchemes") or {}) for d in (self.old, self.new)]
        if all(name in s for s in schemes) or not any(name in s for s in schemes):
            return name
        own = ((doc.get("components") or {}).get("securitySchemes") or {}).get(name)
        d = self.resolve(doc, own)[0] if own is not None else {}
        return "def:" + _jkey({k: d.get(k) for k in ("type", "in", "name", "scheme", "openIdConnectUrl")})

    def _security(self, doc, op):
        req = op["security"] if "security" in op else doc.get("security", [])
        alts = []
        for alt in req or []:
            if isinstance(alt, dict):
                alts.append({self._scheme_id(doc, k): frozenset(v or []) for k, v in alt.items()})
        anonymous = not alts or any(not a for a in alts)
        return [a for a in alts if a], anonymous

    @staticmethod
    def _canon(alts):
        return {frozenset((s, tuple(sorted(sc))) for s, sc in a.items()) for a in alts}

    @staticmethod
    def _accepts(new_alt, old_alt):
        """Does a client holding old_alt's credentials satisfy new_alt?"""
        return all(s in old_alt and scopes <= old_alt[s] for s, scopes in new_alt.items())

    @staticmethod
    def _show_sec(alts, anon):
        if anon and not alts:
            return "none"
        parts = [" + ".join(f"{s if not s.startswith('def:') else 'scheme ' + s[4:]}{('[' + ','.join(sorted(sc)) + ']') if sc else ''}" for s, sc in sorted(a.items())) for a in alts]
        if anon:
            parts.append("anonymous")
        return " or ".join(parts)

    def security(self, oop, nop, opbase):
        oalts, oanon = self._security(self.old, oop)
        nalts, nanon = self._security(self.new, nop)
        loc = f"{opbase} security"
        desc = f"{self._show_sec(oalts, oanon)} -> {self._show_sec(nalts, nanon)}"
        if oanon and not nanon:
            self.add("security-added", loc, f"Authentication is now required ({desc}).")
        elif nanon and not oanon:
            self.add("security-removed", loc, f"Authentication is no longer required ({desc}).")
        elif not oanon and not nanon:
            if not all(any(self._accepts(b, a) for b in nalts) for a in oalts):
                self.add("security-changed", loc, f"Security requirements changed; some existing credentials no longer work ({desc}).")
            elif self._canon(oalts) != self._canon(nalts):
                self.add("security-relaxed", loc, f"Security requirements were relaxed ({desc}).")

    def operation(self, opath, npath, oitem, nitem, method, rename):
        oop, nop = oitem[method], nitem[method]
        if not isinstance(oop, dict) or not isinstance(nop, dict):
            return
        opbase = f"{method.upper()} {npath}"
        if rename:
            ren = ", ".join(f"{{{a}}} -> {{{b}}}" for a, b in rename.items())
            self.add("path-parameter-renamed", opbase, f"Path parameter renamed ({ren}); was {opath}.")
        if oop.get("operationId") and nop.get("operationId") and oop["operationId"] != nop["operationId"]:
            self.add("operation-id-changed", opbase, f"operationId changed from {oop['operationId']} to {nop['operationId']}.")
        if nop.get("deprecated") is True and oop.get("deprecated") is not True:
            self.add("operation-deprecated", opbase, "The operation is now deprecated.")
        self._docs(oop, nop, opbase, "the operation", ("summary", "description", "tags", "externalDocs"))
        self.parameters(opath, npath, oitem, nitem, oop, nop, opbase, rename)
        self.request_body(oop, nop, opbase)
        self.responses(oop, nop, opbase)
        self.security(oop, nop, opbase)

    # ----------------------------------------------------------------- whole spec
    def run(self):
        o, n = self.old, self.new
        self._docs(o.get("info") or {}, n.get("info") or {}, "info", "the API",
                   ("title", "description", "summary", "contact", "license", "termsOfService"))
        if _jkey(o.get("tags")) != _jkey(n.get("tags")) or _jkey(o.get("externalDocs")) != _jkey(n.get("externalDocs")):
            self.add("docs-changed", "tags", "Top-level tags or external docs changed.")
        ou = [str(s.get("url", "")).rstrip("/") for s in o.get("servers") or [] if isinstance(s, dict)]
        nu = [str(s.get("url", "")).rstrip("/") for s in n.get("servers") or [] if isinstance(s, dict)]
        if set(ou) != set(nu):
            self.add("servers-changed", "servers", f"Server URLs changed from {ou or 'none'} to {nu or 'none'}.")
        elif _jkey(o.get("servers")) != _jkey(n.get("servers")):
            self.add("docs-changed", "servers", "Server descriptions changed.")

        osch = ((o.get("components") or {}).get("securitySchemes")) or {}
        nsch = ((n.get("components") or {}).get("securitySchemes")) or {}
        for name in osch:
            if name in nsch:
                a = self.resolve(o, osch[name])[0]
                b = self.resolve(n, nsch[name])[0]
                keys = ("type", "in", "name", "scheme", "openIdConnectUrl")
                diff = [k for k in keys if a.get(k) != b.get(k)]
                af, bf = a.get("flows") or {}, b.get("flows") or {}
                for flow in set(af) | set(bf):
                    for url in ("authorizationUrl", "tokenUrl"):
                        if (af.get(flow) or {}).get(url) != (bf.get(flow) or {}).get(url):
                            diff.append(f"{flow}.{url}")
                if diff:
                    self.add("security-scheme-changed", f"securityScheme {name}",
                             f"Security scheme '{name}' changed ({', '.join(diff)}).")
                self._docs(a, b, f"securityScheme {name}", f"security scheme '{name}'", ("description",))

        opaths, npaths = o.get("paths") or {}, n.get("paths") or {}
        # match identical paths first, then paths that differ only in parameter names (renames)
        match = {p: p for p in npaths if p in opaths}
        onorm = {}
        for p in opaths:
            if p not in match:
                onorm.setdefault(_norm_path(p), p)
        for p in npaths:
            if p not in match:
                cand = onorm.pop(_norm_path(p), None)
                if cand is not None:
                    match[p] = cand
        matched_old = set()
        for npath, nitem in npaths.items():
            nitem = self.resolve(n, nitem)[0]
            opath = match.get(npath)
            if opath is None:
                for m in HTTP_METHODS:
                    if m in nitem:
                        self.add("operation-added", f"{m.upper()} {npath}", f"New operation {m.upper()} {npath}.")
                continue
            matched_old.add(opath)
            oitem = self.resolve(o, opaths[opath])[0]
            rename = {a: b for a, b in zip(_path_params(opath), _path_params(npath)) if a != b}
            for m in HTTP_METHODS:
                if m in oitem and m not in nitem:
                    self.add("operation-removed", f"{m.upper()} {opath}", f"Operation {m.upper()} {opath} was removed.")
                elif m in nitem and m not in oitem:
                    self.add("operation-added", f"{m.upper()} {npath}", f"New operation {m.upper()} {npath}.")
                elif m in nitem:
                    self.operation(opath, npath, oitem, nitem, m, rename)
        for opath, oitem in opaths.items():
            if opath not in matched_old:
                oitem = self.resolve(o, oitem)[0]
                for m in HTTP_METHODS:
                    if m in oitem:
                        self.add("operation-removed", f"{m.upper()} {opath}", f"Operation {m.upper()} {opath} was removed.")
        return self.changes


def diff_specs(old, new):
    """Return (changes, warnings) for two parsed OpenAPI documents."""
    d = Differ(old, new)
    changes = d.run()
    if d._skipped_repeats:
        d.warn(f"{d._skipped_repeats} nested places were not compared because a component was reached more than "
               f"{_MAX_REF_REPEATS} times inside one request/response (first: {d._skipped_example})")
    return changes, d.warnings


def compare(old, new, fail_on="breaking"):
    """Full result: changes, versions, counts and the build decision."""
    changes, warnings = diff_specs(old, new)
    ov = (old.get("info") or {}).get("version")
    nv = (new.get("info") or {}).get("version")
    decision = decide(changes, ov, nv, fail_on)
    if decision["warning"]:
        warnings = warnings + [decision["warning"]]
    return {
        "old_version": ov, "new_version": nv,
        "summary": decision["counts"],
        "major_bump": decision["major_bump"],
        "decision": {"fail": decision["fail"], "reason": decision["reason"], "fail_on": fail_on},
        "changes": changes,
        "warnings": warnings,
    }
