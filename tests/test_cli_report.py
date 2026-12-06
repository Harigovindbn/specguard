"""CLI exit codes, Markdown and JSON output, the PR comment helper and action.yml."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

from specguard.cli import main
from specguard.diff import compare
from specguard.loader import load_file
from specguard.report import MARKER, to_markdown

ROOT = Path(__file__).resolve().parents[1]
EX = ROOT / "data" / "examples"
V1, V2, V2MAJOR, SAFE = (str(EX / f) for f in ("orders-v1.yaml", "orders-v2.yaml", "orders-v2-major.yaml", "orders-v1.5-safe.yaml"))


def test_exit_1_on_breaking_without_major_bump(tmp_path, capsys):
    md, js = tmp_path / "s.md", tmp_path / "o.json"
    assert main(["diff", V1, V2, "--markdown", str(md), "--json", str(js)]) == 1
    out = json.loads(js.read_text())
    assert out["decision"]["fail"] is True and out["summary"]["breaking"] > 0
    assert "GET /orders/{orderId} response 200 .items[].price" in {c["location"] for c in out["changes"]}
    assert "FAIL" in capsys.readouterr().out


def test_exit_0_with_major_bump_and_on_safe_changes():
    assert main(["diff", V1, V2MAJOR, "--format", "none"]) == 0
    assert main(["diff", V1, SAFE, "--format", "none"]) == 0
    assert main(["diff", V1, V1, "--format", "none"]) == 0


def test_fail_on_options():
    assert main(["diff", V1, V2, "--fail-on", "never", "--format", "none"]) == 0
    assert main(["diff", V1, V2MAJOR, "--fail-on", "possibly-breaking", "--format", "none"]) == 0


def test_exit_2_on_bad_input(tmp_path):
    bad = tmp_path / "swagger.json"
    bad.write_text('{"swagger": "2.0", "paths": {}}')
    assert main(["diff", str(bad), V1, "--format", "none"]) == 2
    assert main(["diff", str(tmp_path / "missing.yaml"), V1, "--format", "none"]) == 2
    broken = tmp_path / "broken.yaml"
    broken.write_text("openapi: 3.0.0\npaths: [unclosed\n")
    assert main(["diff", str(broken), V1, "--format", "none"]) == 2


def test_json_and_yaml_inputs_give_same_result(tmp_path):
    j = tmp_path / "v1.json"
    j.write_text(json.dumps(load_file(V1)))
    a = compare(load_file(V1), load_file(V2))
    b = compare(load_file(str(j)), load_file(V2))
    assert a["changes"] == b["changes"]


def test_python_dash_m_entry_point():
    r = subprocess.run([sys.executable, "-m", "specguard", "diff", V1, V2, "--format", "json"], cwd=ROOT,
                       capture_output=True, text=True)
    assert r.returncode == 1
    assert json.loads(r.stdout)["tool"] == "specguard"


def test_markdown_grouped_by_severity():
    md = to_markdown(compare(load_file(V1), load_file(V2)), "old.yaml", "new.yaml")
    assert md.startswith(MARKER)
    assert "**FAIL**" in md
    assert md.index("### Breaking") < md.index("### Possibly breaking") < md.index("<summary><b>Safe")
    assert "| Severity | Changes |" in md
    assert "`GET /orders parameter query.region`" in md


def test_markdown_escapes_pipes_and_reports_no_changes():
    r = compare(load_file(V1), load_file(V1))
    md = to_markdown(r, "a|b.yaml", "c.yaml")
    assert "a\\|b.yaml" in md and "No changes to the API contract" in md and "**PASS**" in md


def test_pr_comment_updates_existing_comment():
    from specguard.github_comment import upsert_comment
    calls = []

    def fake(method, url, token, body=None):
        calls.append((method, url, body))
        if method == "GET":
            return [{"id": 1, "body": "hello"}, {"id": 7, "body": MARKER + " old report"}]
        return {"id": 99}

    assert upsert_comment("https://api.github.com", "o/r", 5, "t", "new", request=fake) == ("updated", 7)
    assert calls[-1] == ("PATCH", "https://api.github.com/repos/o/r/issues/comments/7", {"body": "new"})


def test_pr_comment_creates_when_missing_and_pages():
    from specguard.github_comment import upsert_comment
    pages = {1: [{"id": i, "body": "x"} for i in range(100)], 2: []}

    def fake(method, url, token, body=None):
        if method == "GET":
            return pages[int(url.rsplit("page=", 1)[1])]
        return {"id": 42}

    assert upsert_comment("https://api.github.com", "o/r", 5, "t", "new", request=fake) == ("created", 42)


def test_pr_comment_skips_outside_pull_requests(tmp_path, monkeypatch, capsys):
    from specguard.github_comment import main as comment_main
    ev = tmp_path / "event.json"
    ev.write_text(json.dumps({"push": {}}))
    md = tmp_path / "s.md"
    md.write_text("x")
    monkeypatch.setenv("GITHUB_TOKEN", "t")
    monkeypatch.setenv("GITHUB_REPOSITORY", "o/r")
    monkeypatch.setenv("GITHUB_EVENT_PATH", str(ev))
    assert comment_main([str(md)]) == 0
    assert "not a pull request" in capsys.readouterr().out


def test_action_yml_is_a_composite_action_with_the_documented_inputs():
    yaml = pytest.importorskip("yaml")
    a = yaml.safe_load((ROOT / "action.yml").read_text())
    assert a["runs"]["using"] == "composite"
    assert {"old-spec", "new-spec", "fail-on-breaking", "comment", "github-token"} <= set(a["inputs"])
    assert a["inputs"]["fail-on-breaking"]["default"] == "true"
    steps = " ".join(str(s.get("run", "")) for s in a["runs"]["steps"])
    assert "GITHUB_STEP_SUMMARY" in steps and "specguard.github_comment" in steps


def test_rules_command_lists_every_rule(capsys):
    from specguard.rules import RULES
    assert main(["rules"]) == 0
    out = capsys.readouterr().out
    assert all(r in out for r in RULES)
