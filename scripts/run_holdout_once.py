"""Score the frozen engine on the held-out set ONCE and store the result.
Refuses to overwrite an existing eval/holdout_first_run.json.

    python scripts/run_holdout_once.py
"""
import gzip
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main():
    out = ROOT / "eval/holdout_first_run.json"
    if out.exists():
        sys.exit("eval/holdout_first_run.json already exists: the held-out set is scored only once")
    frozen = json.loads((ROOT / "eval/FROZEN.json").read_text())
    for f, h in frozen["sha256"].items():
        assert hashlib.sha256((ROOT / f).read_bytes().replace(b"\r\n", b"\n")).hexdigest() == h, f"{f} changed since freezing"
    from specguard.evaluate import evaluate_file, format_report
    rep = evaluate_file(ROOT / "data/holdout.jsonl.gz")
    rep["data_sha256"] = hashlib.sha256(gzip.decompress((ROOT / "data/holdout.jsonl.gz").read_bytes())).hexdigest()
    rep["engine_sha256"] = frozen["sha256"]
    out.write_text(json.dumps(rep, indent=2) + "\n", encoding="utf-8")
    print(format_report(rep))


if __name__ == "__main__":
    main()
