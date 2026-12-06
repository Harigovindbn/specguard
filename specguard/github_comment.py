"""Post or update one SpecGuard comment on a pull request (GitHub REST API, stdlib only).

Used by action.yml:  python -m specguard.github_comment summary.md
Needs GITHUB_TOKEN, GITHUB_REPOSITORY and GITHUB_EVENT_PATH (set by GitHub Actions).
The comment is found again by a hidden marker, so re-runs edit it instead of adding new ones.
"""

import json
import os
import sys
import urllib.error
import urllib.request

from .report import MARKER

MAX_BODY = 65000   # GitHub rejects comments over 65,536 characters


def _request(method, url, token, body=None):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "specguard-action",
    })
    if data is not None:
        req.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(req, timeout=30) as resp:
        raw = resp.read()
        return json.loads(raw) if raw else None


def upsert_comment(api, repo, pr, token, body, request=_request):
    """Edit the existing SpecGuard comment on the PR, or create one. Returns ('created'|'updated', id)."""
    existing, page = None, 1
    while True:
        batch = request("GET", f"{api}/repos/{repo}/issues/{pr}/comments?per_page=100&page={page}", token) or []
        for c in batch:
            if MARKER in (c.get("body") or ""):
                existing = c
        if len(batch) < 100:
            break
        page += 1
    if existing:
        request("PATCH", f"{api}/repos/{repo}/issues/comments/{existing['id']}", token, {"body": body})
        return "updated", existing["id"]
    created = request("POST", f"{api}/repos/{repo}/issues/{pr}/comments", token, {"body": body}) or {}
    return "created", created.get("id")


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if not argv:
        print("usage: python -m specguard.github_comment summary.md", file=sys.stderr)
        return 2
    token = os.environ.get("GITHUB_TOKEN")
    repo = os.environ.get("GITHUB_REPOSITORY")
    event_path = os.environ.get("GITHUB_EVENT_PATH")
    api = os.environ.get("GITHUB_API_URL", "https://api.github.com")
    if not (token and repo and event_path):
        print("::warning::SpecGuard: GITHUB_TOKEN, GITHUB_REPOSITORY or GITHUB_EVENT_PATH missing; not commenting")
        return 0
    with open(event_path, encoding="utf-8") as fh:
        pr = (json.load(fh).get("pull_request") or {}).get("number")
    if not pr:
        print("SpecGuard: not a pull request event; not commenting")
        return 0
    with open(argv[0], encoding="utf-8") as fh:
        body = fh.read()
    if len(body) > MAX_BODY:
        body = body[:MAX_BODY] + "\n\n_(truncated: see the job summary for the full report)_\n"
    try:
        action, cid = upsert_comment(api, repo, pr, token, body)
    except urllib.error.HTTPError as exc:
        print(f"::warning::SpecGuard could not post the PR comment (HTTP {exc.code}). "
              "Give the workflow 'pull-requests: write' permission, or set comment: false.")
        return 0
    except urllib.error.URLError as exc:
        print(f"::warning::SpecGuard could not reach the GitHub API: {exc.reason}")
        return 0
    print(f"SpecGuard: {action} PR comment {cid}")
    return 0


if __name__ == "__main__":   # pragma: no cover
    sys.exit(main())
