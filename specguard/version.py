"""The version-bump rule: breaking changes are allowed only with a new major version.

info.version is read as semver (MAJOR.MINOR.PATCH, an optional leading "v", optional
-prerelease/+build after a full MAJOR.MINOR.PATCH; "2" and "2.1" are read as 2.0.0 and 2.1.0). Following semver's rule that 0.y.z is for initial development,
for 0.x versions the MINOR number acts as the major number: 0.3.1 -> 0.4.0 counts as a
major bump, 0.3.1 -> 0.3.2 does not. If either version cannot be parsed, no bump is
assumed (the build fails closed) and a warning is returned.
"""

import re

_SEMVER = re.compile(r"^\s*[vV]?(\d+)(?:\.(\d+)(?:\.(\d+)(?:[-+][0-9A-Za-z.+-]+)?)?)?\s*$")


def parse_version(text):
    """'1.4.2' -> (1, 4, 2); 'v2' -> (2, 0, 0); unparseable -> None."""
    if text is None:
        return None
    m = _SEMVER.match(str(text))
    if not m:
        return None
    return tuple(int(g) if g is not None else 0 for g in m.groups())


def is_major_bump(old, new):
    """Return (bumped, explanation, warning_or_None)."""
    ov, nv = parse_version(old), parse_version(new)
    if ov is None or nv is None:
        bad = old if ov is None else new
        return False, f"info.version {bad!r} is not semver, so no major bump is assumed", \
            f"could not parse info.version {bad!r} as semver"
    if ov[0] == 0:
        if nv[0] > 0:
            return True, f"{old} -> {new} leaves 0.x (major bump)", None
        if nv[0] == 0 and nv[1] > ov[1]:
            return True, f"{old} -> {new} raises the minor number of a 0.x version, which counts as a major bump", None
        return False, f"{old} -> {new} is not a major bump (for 0.x versions the minor number must go up)", None
    if nv[0] > ov[0]:
        return True, f"{old} -> {new} is a major bump", None
    return False, f"{old} -> {new} is not a major bump", None


def decide(changes, old_version, new_version, fail_on="breaking"):
    """Should the build fail?

    fail_on: 'breaking' (default), 'possibly-breaking' (also fail on possibly-breaking
    changes) or 'never'. A major version bump excuses the changes in both cases.
    """
    counts = {"breaking": 0, "possibly-breaking": 0, "safe": 0}
    for c in changes:
        counts[c["severity"]] += 1
    bumped, why, warning = is_major_bump(old_version, new_version)
    blocking = counts["breaking"]
    if fail_on == "possibly-breaking":
        blocking += counts["possibly-breaking"]
    label = "breaking" if fail_on != "possibly-breaking" else "breaking or possibly-breaking"
    if fail_on == "never":
        fail, reason = False, "failing is disabled (fail-on: never)"
    elif blocking == 0:
        fail, reason = False, f"no {label} changes"
    elif bumped:
        fail, reason = False, f"{blocking} {label} change(s), allowed because {why}"
    else:
        fail, reason = True, f"{blocking} {label} change(s) and {why}"
    return {"fail": fail, "reason": reason, "major_bump": bumped, "warning": warning, "counts": counts}
