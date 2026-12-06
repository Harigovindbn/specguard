"""The numbers in the README come from these files; these tests prove they reproduce."""
import gzip
import hashlib
import json
import re
from pathlib import Path

import pytest

from specguard.evaluate import evaluate_file

ROOT = Path(__file__).resolve().parents[1]


def _same_numbers(rep, stored):
    for key in ("pairs", "labelled_changes", "per_category", "overall", "rule_id", "confusion_matrix",
                "pairs_exactly_right", "build_decision", "errors"):
        assert rep[key] == stored[key], key


def _data_sha(rel):
    return hashlib.sha256(gzip.decompress((ROOT / rel).read_bytes())).hexdigest()


def test_frozen_files_unchanged():
    frozen = json.loads((ROOT / "eval/FROZEN.json").read_text())
    for f, h in frozen["sha256"].items():
        data = (ROOT / f).read_bytes().replace(b"\r\n", b"\n")   # Windows checkouts may use CRLF
        assert hashlib.sha256(data).hexdigest() == h, f"{f} changed after freezing"


def test_dev_numbers_reproduce():
    stored = json.loads((ROOT / "eval/dev_results.json").read_text())
    assert _data_sha("data/dev.jsonl.gz") == stored["data_sha256"]
    _same_numbers(evaluate_file(ROOT / "data/dev.jsonl.gz"), stored)


def test_dev_data_regenerates_byte_for_byte():
    import make_dev
    rows = make_dev.build_dev()
    text = "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)
    assert hashlib.sha256(text.encode("utf-8")).hexdigest() == json.loads((ROOT / "eval/FROZEN.json").read_text())["dev_data_sha256"]


SECRETISH = re.compile(r"(sk-[A-Za-z0-9]{20,}|ghp_[A-Za-z0-9]{30,}|AKIA[0-9A-Z]{16}|xox[baprs]-[A-Za-z0-9-]{10,}|"
                       r"-----BEGIN [A-Z ]*PRIVATE KEY-----|AIza[0-9A-Za-z_-]{35}|eyJ[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{20,})")


@pytest.mark.parametrize("rel", ["data/dev.jsonl.gz", "data/holdout.jsonl.gz"])
def test_committed_data_has_nothing_that_looks_like_a_secret(rel):
    if not (ROOT / rel).exists():
        pytest.skip(f"{rel} not generated yet")
    assert not SECRETISH.search(gzip.decompress((ROOT / rel).read_bytes()).decode("utf-8"))


def test_holdout_first_run_reproduces():
    stored = json.loads((ROOT / "eval/holdout_first_run.json").read_text())
    assert _data_sha("data/holdout.jsonl.gz") == stored["data_sha256"]
    frozen = json.loads((ROOT / "eval/FROZEN.json").read_text())["sha256"]
    assert stored["engine_sha256"] == frozen
    _same_numbers(evaluate_file(ROOT / "data/holdout.jsonl.gz"), stored)


def test_holdout_data_regenerates_byte_for_byte():
    import make_holdout
    rows = make_holdout.build_holdout()
    text = "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)
    stored = json.loads((ROOT / "eval/holdout_first_run.json").read_text())
    assert hashlib.sha256(text.encode("utf-8")).hexdigest() == stored["data_sha256"]
