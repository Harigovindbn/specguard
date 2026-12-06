"""Command line: python -m specguard diff old.yaml new.yaml [--markdown f] [--json f]

Exit codes: 0 = pass, 1 = breaking changes without a major version bump, 2 = bad input.
"""

import argparse
import sys

from . import __version__
from .diff import compare
from .loader import SpecError, load_file
from .report import to_json, to_markdown, to_text


def _write(path, text):
    if path == "-":
        sys.stdout.write(text)
    else:
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)


def cmd_diff(args):
    try:
        old = load_file(args.old)
        new = load_file(args.new)
    except (OSError, SpecError) as exc:
        print(f"specguard: error: {exc}", file=sys.stderr)
        return 2
    result = compare(old, new, fail_on=args.fail_on)
    if args.markdown:
        _write(args.markdown, to_markdown(result, args.old, args.new))
    if args.json:
        _write(args.json, to_json(result, args.old, args.new))
    if args.format == "markdown":
        sys.stdout.write(to_markdown(result, args.old, args.new))
    elif args.format == "json":
        sys.stdout.write(to_json(result, args.old, args.new))
    elif args.format == "text":
        sys.stdout.write(to_text(result))
    return 1 if result["decision"]["fail"] else 0


def cmd_eval(args):
    from .evaluate import evaluate_file, format_report
    rep = evaluate_file(args.data)
    print(format_report(rep))
    if args.out:
        import json
        with open(args.out, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(rep, fh, indent=2)
            fh.write("\n")
    return 0


def cmd_rules(args):
    from .rules import RULES
    for rule, (sev, group, why) in RULES.items():
        print(f"{rule:38} {sev:18} {why}")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="specguard", description="Classify OpenAPI changes as breaking, possibly breaking or safe.")
    ap.add_argument("--version", action="version", version=f"specguard {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("diff", help="compare two OpenAPI 3.x files (JSON or YAML)")
    d.add_argument("old")
    d.add_argument("new")
    d.add_argument("--markdown", metavar="FILE", help="write a Markdown PR summary ('-' for stdout)")
    d.add_argument("--json", metavar="FILE", help="write JSON results ('-' for stdout)")
    d.add_argument("--format", choices=("text", "markdown", "json", "none"), default="text", help="what to print (default text)")
    d.add_argument("--fail-on", choices=("breaking", "possibly-breaking", "never"), default="breaking",
                   help="exit 1 on these changes unless info.version had a major bump (default breaking)")
    d.set_defaults(func=cmd_diff)
    e = sub.add_parser("eval", help="score the engine on a labelled JSONL dataset")
    e.add_argument("data")
    e.add_argument("--out", help="write the JSON report here")
    e.set_defaults(func=cmd_eval)
    r = sub.add_parser("rules", help="list every rule and its severity")
    r.set_defaults(func=cmd_rules)
    args = ap.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":   # pragma: no cover
    sys.exit(main())
