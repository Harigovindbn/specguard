"""Freeze the engine: record SHA-256 hashes of the engine, scoring and dev-generator files,
score the dev set, and store the hash of the dev data. Run once, before the held-out set exists.

    python scripts/freeze.py
"""
import datetime
import gzip
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

FROZEN_FILES = [
    "specguard/diff.py", "specguard/rules.py", "specguard/version.py", "specguard/loader.py", "specguard/evaluate.py",
    "scripts/make_dev.py", "scripts/handwritten_dev.py", "scripts/yaml_emit.py",
]


def sha(path):
    return hashlib.sha256((ROOT / path).read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def data_sha(path):
    return hashlib.sha256(gzip.decompress((ROOT / path).read_bytes())).hexdigest()


def main():
    from specguard.evaluate import evaluate_file
    rep = evaluate_file(ROOT / "data/dev.jsonl.gz")
    rep["data_sha256"] = data_sha("data/dev.jsonl.gz")
    (ROOT / "eval/dev_results.json").write_text(json.dumps(rep, indent=2) + "\n", encoding="utf-8")
    frozen = {
        "frozen_on": datetime.date.today().isoformat(),
        "note": "Engine, scoring and dev-generator files as they were when the held-out set was written. "
                "Hashes are of the file bytes with CRLF normalised to LF. tests/test_eval.py checks them.",
        "sha256": {f: sha(f) for f in FROZEN_FILES},
        "dev_data_sha256": rep["data_sha256"],
    }
    (ROOT / "eval/FROZEN.json").write_text(json.dumps(frozen, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(frozen, indent=2))


if __name__ == "__main__":
    main()
