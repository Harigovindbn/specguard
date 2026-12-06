import pytest

from specguard.version import decide, is_major_bump, parse_version


@pytest.mark.parametrize("text,expected", [
    ("1.2.3", (1, 2, 3)), ("v2", (2, 0, 0)), ("2.1", (2, 1, 0)), ("1.0.0-rc.1", (1, 0, 0)),
    ("3.0.0+build.7", (3, 0, 0)), ("2026-11 release", None), ("latest", None), ("1.2.3.4", None), (None, None),
])
def test_parse_version(text, expected):
    assert parse_version(text) == expected


@pytest.mark.parametrize("old,new,bumped", [
    ("1.4.0", "2.0.0", True), ("1.4.0", "1.5.0", False), ("1.4.0", "1.4.1", False), ("2.0.0", "1.9.0", False),
    ("0.3.1", "0.4.0", True), ("0.3.1", "0.3.2", False), ("0.9.0", "1.0.0", True), ("0.3.0", "0.2.0", False),
    ("1.0.0", "v2.0.0", True), ("1.0", "not-a-version", False),
])
def test_major_bump(old, new, bumped):
    assert is_major_bump(old, new)[0] is bumped


def test_unparseable_version_fails_closed_with_warning():
    d = decide([{"severity": "breaking"}], "1.0.0", "next")
    assert d["fail"] and d["warning"]


B = [{"severity": "breaking"}]
PB = [{"severity": "possibly-breaking"}]


@pytest.mark.parametrize("changes,old,new,fail_on,fail", [
    (B, "1.0.0", "1.1.0", "breaking", True),
    (B, "1.0.0", "2.0.0", "breaking", False),
    (PB, "1.0.0", "1.1.0", "breaking", False),
    (PB, "1.0.0", "1.1.0", "possibly-breaking", True),
    (PB, "1.0.0", "2.0.0", "possibly-breaking", False),
    (B, "1.0.0", "1.1.0", "never", False),
    ([], "1.0.0", "1.0.0", "breaking", False),
])
def test_decide(changes, old, new, fail_on, fail):
    assert decide(changes, old, new, fail_on)["fail"] is fail
