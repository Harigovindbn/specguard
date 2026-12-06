"""Score the engine against a labelled dataset (JSON Lines, one spec pair per line).

Each line: {"id", "old", "new" (spec text), "expected": [{"location", "severity", "rule"}],
"expected_fail": bool, ...}. A predicted change is correct when its location AND
severity match a labelled change (multiset matching). Rule ids are scored separately.
"""

import json
import statistics
import time
from collections import Counter

from .diff import compare
from .loader import parse_text
from .rules import SEVERITIES

NONE = "none"


def load_jsonl(path):
    """Read a .jsonl or .jsonl.gz file."""
    path = str(path)
    if path.endswith(".gz"):
        import gzip
        with gzip.open(path, "rt", encoding="utf-8") as fh:
            return [json.loads(line) for line in fh if line.strip()]
    with open(path, encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def _prf(tp, fp, fn):
    p = tp / (tp + fp) if tp + fp else 1.0
    r = tp / (tp + fn) if tp + fn else 1.0
    f = 2 * p * r / (p + r) if p + r else 0.0
    return {"precision": round(p, 4), "recall": round(r, 4), "f1": round(f, 4),
            "tp": tp, "fp": fp, "fn": fn, "support": tp + fn}


def score_pair(expected, predicted):
    """Return (Counter of (exp_sev, pred_sev) cells, missed list, spurious list, wrong list)."""
    exp = Counter((e["location"], e["severity"]) for e in expected)
    pred = Counter((p["location"], p["severity"]) for p in predicted)
    both = exp & pred
    cells = Counter()
    for (loc, sev), k in both.items():
        cells[(sev, sev)] += k
    exp_left = exp - both
    pred_left = pred - both
    wrong = []
    # same location, different severity
    for (loc, esev), k in list(exp_left.items()):
        for _ in range(k):
            cand = next((key for key in pred_left if key[0] == loc and pred_left[key] > 0), None)
            if cand is None:
                break
            cells[(esev, cand[1])] += 1
            wrong.append({"location": loc, "expected": esev, "predicted": cand[1]})
            exp_left[(loc, esev)] -= 1
            pred_left[cand] -= 1
    exp_left = +exp_left
    pred_left = +pred_left
    missed = [{"location": l, "severity": s} for (l, s), k in exp_left.items() for _ in range(k)]
    spurious = [{"location": l, "severity": s} for (l, s), k in pred_left.items() for _ in range(k)]
    for m in missed:
        cells[(m["severity"], NONE)] += 1
    for s in spurious:
        cells[(NONE, s["severity"])] += 1
    return cells, missed, spurious, wrong


def evaluate(rows):
    cells = Counter()
    rule_exp = rule_pred = rule_tp = 0
    pairs_exact = 0
    decision_ok = false_blocks = missed_breaks = 0
    times = []
    errors = []
    for row in rows:
        t0 = time.perf_counter()
        old = parse_text(row["old"], "old")
        new = parse_text(row["new"], "new")
        result = compare(old, new)
        times.append((time.perf_counter() - t0) * 1000)
        predicted = result["changes"]
        c, missed, spurious, wrong = score_pair(row["expected"], predicted)
        cells.update(c)
        er = Counter((e["location"], e["rule"]) for e in row["expected"])
        pr = Counter((p["location"], p["rule"]) for p in predicted)
        rule_exp += sum(er.values())
        rule_pred += sum(pr.values())
        rule_tp += sum((er & pr).values())
        if not missed and not spurious and not wrong:
            pairs_exact += 1
        fail = result["decision"]["fail"]
        if fail == row["expected_fail"]:
            decision_ok += 1
        elif fail:
            false_blocks += 1
        else:
            missed_breaks += 1
        if missed or spurious or wrong or fail != row["expected_fail"]:
            errors.append({"id": row["id"], "missed": missed, "spurious": spurious, "wrong_severity": wrong,
                           "expected_fail": row["expected_fail"], "predicted_fail": fail})
    per_cat = {}
    for sev in SEVERITIES:
        tp = cells[(sev, sev)]
        fp = sum(v for (e, p), v in cells.items() if p == sev and e != sev)
        fn = sum(v for (e, p), v in cells.items() if e == sev and p != sev)
        per_cat[sev] = _prf(tp, fp, fn)
    tp = sum(cells[(s, s)] for s in SEVERITIES)
    fp = sum(v for (e, p), v in cells.items() if p != NONE and e != p)
    fn = sum(v for (e, p), v in cells.items() if e != NONE and e != p)
    labels = list(SEVERITIES) + [NONE]
    matrix = {e: {p: cells[(e, p)] for p in labels} for e in labels}
    n = len(rows)
    times_sorted = sorted(times)
    return {
        "pairs": n,
        "labelled_changes": sum(len(r["expected"]) for r in rows),
        "per_category": per_cat,
        "overall": _prf(tp, fp, fn),
        "rule_id": _prf(rule_tp, rule_pred - rule_tp, rule_exp - rule_tp),
        "confusion_matrix": {"rows_expected_cols_predicted": matrix},
        "pairs_exactly_right": pairs_exact,
        "build_decision": {
            "accuracy": round(decision_ok / n, 4) if n else 1.0,
            "correct": decision_ok,
            "false_blocks": false_blocks,
            "missed_breaks": missed_breaks,
            "pairs_expected_to_fail": sum(1 for r in rows if r["expected_fail"]),
        },
        "errors": errors,
        "runtime_ms": {   # machine-dependent: not part of the reproducibility check
            "median": round(statistics.median(times), 2) if times else 0,
            "p95": round(times_sorted[int(0.95 * (n - 1))], 2) if times else 0,
            "max": round(max(times), 2) if times else 0,
        },
    }


def evaluate_file(path):
    return evaluate(load_jsonl(path))


def format_report(rep):
    lines = [f"{rep['pairs']} pairs, {rep['labelled_changes']} labelled changes"]
    lines.append(f"{'category':20} {'P':>6} {'R':>6} {'F1':>6} {'support':>8}")
    for sev, m in list(rep["per_category"].items()) + [("overall", rep["overall"]), ("rule id (exact)", rep["rule_id"])]:
        lines.append(f"{sev:20} {m['precision']:6.3f} {m['recall']:6.3f} {m['f1']:6.3f} {m['support']:8d}")
    b = rep["build_decision"]
    lines.append(f"build decision accuracy {b['accuracy']:.3f} ({b['correct']}/{rep['pairs']}), "
                 f"false blocks {b['false_blocks']}, missed breaks {b['missed_breaks']}")
    lines.append(f"pairs exactly right {rep['pairs_exactly_right']}/{rep['pairs']}")
    m = rep["confusion_matrix"]["rows_expected_cols_predicted"]
    labels = list(m)
    lines.append("confusion (rows expected, cols predicted): " + " ".join(f"{l[:8]:>9}" for l in labels))
    for e in labels:
        lines.append(f"  {e:18}" + " ".join(f"{m[e][p]:9d}" for p in labels))
    r = rep["runtime_ms"]
    lines.append(f"runtime per pair: median {r['median']} ms, p95 {r['p95']} ms, max {r['max']} ms")
    return "\n".join(lines)
