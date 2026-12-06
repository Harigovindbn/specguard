# SpecGuard

**Compares two versions of an OpenAPI 3.x spec and classifies every change as breaking, possibly breaking or safe, then fails the build on breaking changes unless the major version was bumped.** CLI + GitHub Action, written in Python (standard library + PyYAML).

[![CI](https://github.com/Harigovindbn/specguard/actions/workflows/ci.yml/badge.svg)](https://github.com/Harigovindbn/specguard/actions/workflows/ci.yml)

**Live demo: https://harigovindbn.github.io/specguard/** (runs the real Python engine in your browser with Pyodide; nothing is uploaded)

![SpecGuard demo: two versions of an Orders API spec on the left; on the right a FAIL verdict with 11 breaking, 6 possibly breaking and 5 safe changes, each with its location, rule id and reason](docs/screenshot.png)

## The problem

APIs change all the time, and a change that looks harmless in a pull request (renaming a field, adding a required parameter, removing an enum value, turning on authentication) silently breaks every client that depended on the old behaviour. Nobody notices until a mobile app or a partner integration fails in production.

- Postman's 2024 State of the API report calls API changes "a routine part of development" and says that without good change management "teams face challenges that lead to inconsistencies, breaking changes, and potential security risks". It also reports that over 63% of teams ship APIs in less than a week [1].
- A study of 3,075 open-source Web APIs and 506,273 changes in their OpenAPI descriptions found that 2,282 APIs released breaking changes as minor or even patch-level updates, and in the worst case only 768 (25%) consistently followed semantic versioning. The most common breaking change, removing paths, affected 1,211 APIs [2].

So the version number alone cannot be trusted, and a human reviewer reading a YAML diff will miss things. Contract-diff tools exist, but many are part of paid API platforms or are heavy to set up. SpecGuard is small enough to read in an afternoon: one engine file, a rule table, a CLI and a composite GitHub Action, with its accuracy measured on labelled data in this repository.

## What it does

1. **Walks both specs side by side**: every path and operation, parameter (including path-level and `$ref`'d ones), request body, response, header and security requirement, and every schema underneath them, resolving local `#/components/...` `$ref`s with cycle protection. `allOf` is merged; `oneOf`/`anyOf` alternatives are matched by `$ref` name, title or shape (a renamed `$ref` with the same shape is not a change); `anyOf: [X, {type: 'null'}]` and OpenAPI 3.1 type lists are read as nullable.
2. **Classifies every change** with one of 62 rules. The same change can be breaking on the request side and safe on the response side (or the other way round), so most schema rules exist twice:
   - **breaking**: existing clients will fail.
   - **possibly breaking**: some clients may fail (for example, a new enum value in a response, or a changed default).
   - **safe**: additions, relaxations and documentation-only changes.
3. **Reports each change** with a location such as `GET /orders/{id} response 200 .items[].price`, the rule id, the severity and a plain-English reason, as text, a Markdown PR summary (a table per severity) and JSON.
4. **Decides whether the build fails**: exit code 1 if there are breaking changes **and** `info.version` did not get a major bump. Versions are read as semver (`v` prefix, `-beta.1`, `2` and `2.1` are accepted). Following semver's rule that 0.y.z is initial development, **for 0.x versions the minor number counts as the major number**: `0.3.1 -> 0.4.0` allows breaking changes, `0.3.1 -> 0.3.2` does not. A version that cannot be parsed counts as "no bump" (the check fails closed) and a warning is printed.

<details><summary><b>The full rule table (62 rules)</b></summary>

| Group | Rule | Severity | Why |
| --- | --- | --- | --- |
| operations | `operation-removed` | breaking | An endpoint/method was removed; clients calling it will get 404/405. |
| operations | `operation-added` | safe | A new endpoint/method; existing clients are unaffected. |
| operations | `path-parameter-renamed` | possibly-breaking | A path parameter was renamed. The URL clients call is the same, but generated SDKs change their argument names. |
| operations | `operation-id-changed` | possibly-breaking | operationId changed; generated SDK method names change. |
| operations | `operation-deprecated` | safe | The operation was marked deprecated; it still works. |
| operations | `servers-changed` | possibly-breaking | The server URLs changed; clients that use the spec's base URL may call the wrong host. |
| parameters | `request-parameter-removed` | possibly-breaking | A parameter was removed; clients still sending it may be ignored or rejected. |
| parameters | `request-parameter-added-required` | breaking | A new required parameter; existing clients do not send it. |
| parameters | `request-parameter-added-optional` | safe | A new optional parameter. |
| parameters | `request-parameter-became-required` | breaking | An optional parameter became required. |
| parameters | `request-parameter-became-optional` | safe | A required parameter became optional. |
| request body | `request-body-added-required` | breaking | A required request body was added to an operation that had none. |
| request body | `request-body-added-optional` | safe | An optional request body was added. |
| request body | `request-body-became-required` | breaking | The request body became required. |
| request body | `request-body-became-optional` | safe | The request body became optional. |
| request body | `request-body-removed` | possibly-breaking | The request body was removed; clients still sending one may be rejected. |
| request body | `request-media-type-removed` | breaking | A request content type is no longer accepted. |
| request body | `request-media-type-added` | safe | A new request content type is accepted. |
| request schema | `request-property-removed` | possibly-breaking | A request property was removed; clients still sending it may be ignored or rejected. |
| request schema | `request-property-added-required` | breaking | A new required request property; existing clients do not send it. |
| request schema | `request-property-added-optional` | safe | A new optional request property. |
| request schema | `request-property-became-required` | breaking | An optional request property became required. |
| request schema | `request-property-became-optional` | safe | A required request property became optional. |
| request schema | `request-enum-value-removed` | breaking | An allowed request value was removed (enum narrowed); clients sending it will be rejected. |
| request schema | `request-enum-value-added` | safe | A new allowed request value (enum widened). |
| request schema | `request-format-changed` | breaking | A request value's format was added or changed (e.g. date -> date-time); values that were valid may now be rejected. |
| request schema | `request-format-removed` | safe | A request value's format restriction was removed. |
| request schema | `request-constraint-tightened` | breaking | A request validation rule got stricter (maxLength/maximum lowered, minLength/minimum raised, pattern/enum added...). |
| request schema | `request-constraint-relaxed` | safe | A request validation rule got looser. |
| request schema | `request-became-non-nullable` | breaking | A request value can no longer be null. |
| request schema | `request-became-nullable` | safe | A request value may now be null. |
| request schema | `request-variant-removed` | breaking | A oneOf/anyOf alternative was removed from a request schema. |
| request schema | `request-variant-added` | safe | A oneOf/anyOf alternative was added to a request schema. |
| schema | `type-changed` | breaking | The JSON type changed (e.g. number -> string). |
| schema | `default-changed` | possibly-breaking | The default value was added, removed or changed; clients that rely on the default get different behaviour. |
| response schema | `response-property-removed` | breaking | A response property was removed; clients reading it will break. |
| response schema | `response-property-added` | safe | A new response property; well-behaved clients ignore unknown fields. |
| response schema | `response-property-became-optional` | breaking | A response property is no longer guaranteed (removed from required). |
| response schema | `response-property-became-required` | safe | A response property is now always present. |
| response schema | `response-enum-value-added` | possibly-breaking | The response may contain a value clients have never seen (enum widened). |
| response schema | `response-enum-value-removed` | safe | A response value will no longer be sent (enum narrowed). |
| response schema | `response-format-changed` | possibly-breaking | A response value's format changed; client parsing may fail. |
| response schema | `response-constraint-relaxed` | possibly-breaking | A response value can be longer/larger/differently shaped than before. |
| response schema | `response-constraint-tightened` | safe | A response value is now more constrained. |
| response schema | `response-became-nullable` | breaking | A response value may now be null; clients that do not expect null will break. |
| response schema | `response-became-non-nullable` | safe | A response value is no longer null. |
| response schema | `response-variant-added` | possibly-breaking | A new oneOf/anyOf alternative in a response; clients may not handle it. |
| response schema | `response-variant-removed` | safe | A oneOf/anyOf alternative was removed from a response. |
| responses | `response-status-removed` | breaking | A success (non-error) response status was removed; clients expecting it will break. |
| responses | `response-success-status-added` | possibly-breaking | A new success status (e.g. 202); clients may not handle it. |
| responses | `response-error-status-added` | safe | A new documented error status. |
| responses | `response-error-status-removed` | safe | An error status is no longer documented. |
| responses | `response-media-type-removed` | breaking | A response content type is no longer returned. |
| responses | `response-media-type-added` | safe | A new response content type. |
| responses | `response-header-removed` | possibly-breaking | A response header was removed; clients reading it may break. |
| responses | `response-header-added` | safe | A new response header. |
| security | `security-added` | breaking | Authentication is now required where it was not. |
| security | `security-changed` | breaking | A way of authenticating that used to work is no longer accepted (scheme or scopes changed). |
| security | `security-scheme-changed` | breaking | A security scheme definition changed (type, header name, location, scheme or token URL). |
| security | `security-removed` | safe | Authentication is no longer required (not breaking for clients; review it for security). |
| security | `security-relaxed` | safe | New ways to authenticate were added or fewer scopes are required; old credentials still work. |
| docs | `docs-changed` | safe | Only documentation changed (summary, description, title, examples, tags). |

</details>

Location format: `<METHOD> <path>` (paths use the new spec's parameter names), then `parameter <in>.<name>`, `request body`, `response <code>` or `response <code> header <Name>`; non-JSON media types are added in brackets (`request body [multipart/form-data]`); `.name` is a property, `[]` array items, `.*` map values and `(oneOf:Card)` an alternative. When a type changes, nothing else is reported at that location. A recursive schema is reported where the cycle is first entered.

## How to use it

### CLI

```bash
pip install git+https://github.com/Harigovindbn/specguard     # or: git clone ... && pip install -e .
python -m specguard diff old.yaml new.yaml --markdown summary.md --json out.json
```

```text
[breaking] GET /orders parameter query.region  (request-parameter-added-required)
    New required query parameter 'region'.
[breaking] GET /orders/{orderId} response 200 .items[].price  (type-changed)
    Type changed from object to number in the response.
[possibly-breaking] GET /orders response 200 .data[].status  (response-enum-value-added)
    Enum value(s) "refunded" added to the response.
...
11 breaking, 6 possibly breaking, 5 safe (version 1.4.0 -> 1.5.0)
FAIL: 11 breaking change(s) and 1.4.0 -> 1.5.0 is not a major bump
```

| Option | Meaning |
| --- | --- |
| `--markdown FILE` / `--json FILE` | write the PR summary / machine-readable result (`-` for stdout) |
| `--format text\|markdown\|json\|none` | what to print (default `text`) |
| `--fail-on breaking\|possibly-breaking\|never` | which changes fail the build (default `breaking`); a major bump always allows them |
| exit code | `0` pass, `1` blocked by the version-bump rule, `2` a file could not be read or is not OpenAPI 3.x |

`python -m specguard rules` lists every rule; `python -m specguard eval data/holdout.jsonl.gz` scores the engine on a labelled dataset. JSON specs need only the standard library; YAML needs PyYAML (installed with the package).

### GitHub Action

```yaml
- uses: actions/checkout@v4
  with: { fetch-depth: 0 }
- run: git show "origin/${{ github.base_ref }}:openapi.yaml" > "$RUNNER_TEMP/base.yaml"
- uses: Harigovindbn/specguard@main
  with:
    old-spec: ${{ runner.temp }}/base.yaml
    new-spec: openapi.yaml
    fail-on-breaking: "true"   # default; "false" only reports
    comment: "true"            # default; posts or updates one PR comment (needs pull-requests: write)
```

The composite action installs SpecGuard, writes the Markdown report to the job summary (`$GITHUB_STEP_SUMMARY`), on `pull_request` events posts the same report as a PR comment through the GitHub REST API (using `GITHUB_TOKEN`, Python `urllib`; re-runs edit the same comment instead of adding new ones), and fails the job only if the version-bump rule says so. Outputs: `breaking`, `possibly-breaking`, `safe`, `should-fail`, `markdown-file`, `json-file`. A complete workflow, including the case where the spec is new in the PR, is in [`docs/example-workflow.yml`](docs/example-workflow.yml).

## How accurate is it?

**How it was measured.** There is no public dataset of OpenAPI spec pairs with labelled changes, so I built labelled data where the right answer is known:

- **Dev set** (211 pairs, 644 labelled changes): a seeded generator ([`scripts/make_dev.py`](scripts/make_dev.py)) builds five realistic APIs (e-commerce orders, retail banking with OAuth2 scopes, HR, logistics, support tickets) and applies 50 kinds of labelled mutation: each mutation knows the rule, severity and exact location of every change it causes, including every place a shared component is used. It includes multi-mutation pairs, docs-only pairs, reordered/reformatted no-op pairs, version bumps of every kind, and 12 hand-written pairs ($ref cycles, allOf, oneOf, 3.1 type lists, header parameters, 0.x versions). This is what I developed against.
- **Freeze.** Then the engine, scoring and dev-generator files were frozen: their SHA-256 hashes are in [`eval/FROZEN.json`](eval/FROZEN.json), and a test fails if any of them changes.
- **Held-out set** (120 pairs, 544 labelled changes), written **after** the freeze ([`scripts/make_holdout.py`](scripts/make_holdout.py), see the commit order): six **new** APIs written by hand as YAML (clinic appointments, airline booking, a campus LMS, IoT telemetry, real-estate listings, insurance claims) in styles the dev set never uses: YAML anchors and aliases, `allOf` composition, `oneOf` alternatives in requests and responses, OpenAPI 3.1 `type: [string, 'null']` and `anyOf: [X, {type: 'null'}]`, components/parameters, /responses, /headers and /requestBodies, path-level parameters, maps, arrays of arrays, integer enums, JSON+XML responses, multipart and merge-patch bodies, several changes on one operation, renamed components, anchors expanded, and new version styles (`v4.1.0`, `3.0.0-beta.1`, two-part `2.5`, non-semver). Each of its 120 mutations is a hand-written text patch with hand-written expected changes. It was **run once**; the result is in [`eval/holdout_first_run.json`](eval/holdout_first_run.json) and nothing was changed afterwards.

A predicted change counts as correct only if its **location and severity** both match a labelled change (multiset matching). The build decision is scored per pair (should this PR fail?), including version-bump cases.

| | Dev (developed on) | **Held-out (first and only run)** |
| --- | ---: | ---: |
| Spec pairs / labelled changes | 211 / 644 | **120 / 544** |
| Breaking: precision / recall / F1 | 1.000 / 1.000 / 1.000 (242) | **1.000 / 1.000 / 1.000 (207)** |
| Possibly breaking: P / R / F1 | 1.000 / 1.000 / 1.000 (115) | **1.000 / 1.000 / 1.000 (109)** |
| Safe: P / R / F1 | 1.000 / 1.000 / 1.000 (287) | **1.000 / 1.000 / 1.000 (228)** |
| Rule id also correct | 644 / 644 | **544 / 544** |
| Build decision accuracy | 211 / 211 (1.000) | **120 / 120 (1.000)** |
| False blocks / missed breaks | 0 / 0 | **0 / 0** |
| Pairs whose changes were all exactly right | 211 / 211 | **120 / 120** |
| Runtime per pair (parse + diff, median / p95 / max) | 42.4 / 73.7 / 91.8 ms | **23.0 / 34.1 / 42.5 ms** |

(Support in brackets. The confusion matrices in the JSON files are purely diagonal: no change was missed, invented or given the wrong severity. Runtime is machine-dependent and is the only number the tests do not check.)

**What these numbers do and do not mean.** A perfect score sounds too good, so to be precise about it: both sets were written by the same author as the engine, against the same written rule table. They show that the engine applies its own documented rules consistently across spec styles it was not tuned on (the held-out labels use 51 different rules, with deep nesting, anchors and composition). Before the freeze I had already hardened the engine for general cases (renamed security schemes, media-type parameters, untitled oneOf alternatives, 3.1 null unions), which is likely why the held-out run found no misses. They do **not** show that the rule table matches every team's idea of "breaking", and they are not measured on real-world spec histories. Before the freeze I also ran it on two large real specs: GitHub's REST API description (14 MB JSON) compared with itself reports 0 changes in about 0.3 s (this check found and fixed a real path-matching bug), and removing one field from a shared component reports 1,024 affected locations in about 0.5 s.

**Known misses and limitations (not fixed, because the engine is frozen; each one is pinned by a test in [`tests/test_known_limitations.py`](tests/test_known_limitations.py)):**

- **Any `pattern` change counts as stricter.** Regexes are not compared, so loosening `^[A-Z]{3}$` to `^[A-Z]{3,4}$` is reported as `request-constraint-tightened` (breaking): a false block a human would overrule.
- **`integer -> number` is a type change** (breaking), although every old request value still validates.
- **Renamed properties** show up as one removal plus one addition, not as a rename.
- **A property becoming `readOnly`** is not reported, although clients that send it may now be rejected.
- **Not compared at all:** webhooks and callbacks, external `$ref`s to other files or URLs (a warning is printed), parameter `style`/`explode`, discriminator mappings, `readOnly`/`writeOnly` toggles, response header `required` flags.
- **Huge, heavily cross-linked specs are capped.** On Stripe's 6.6 MB spec, where most schemas can reach most others through `anyOf` "expandable" fields, a single changed component is reachable along tens of thousands of paths. SpecGuard compares a component at most 10 times per request/response and stops after 1,000,000 schema nodes (about 7 s); both limits print a warning that results may be incomplete.

Reproduce every number:

```bash
python scripts/make_dev.py && python scripts/make_holdout.py   # rebuild both datasets byte for byte
python -m specguard eval data/dev.jsonl.gz
python -m specguard eval data/holdout.jsonl.gz
python -m pytest -q        # 124 tests, including the frozen-file hashes and that the stored numbers reproduce exactly
```

## Limitations

- OpenAPI 3.0 and 3.1 only; Swagger 2.0 is rejected with exit code 2.
- The severity of a change is a policy decision. The rule table treats requests and responses asymmetrically (what clients send vs. what they read), but your team may disagree, for example on whether removing an optional response field is breaking. `--fail-on` lets you choose how strict the build is, not change individual rules.
- The labelled data is synthetic; see the note above about what the scores mean.
- Only the spec is compared. If the implementation changes without the spec changing, SpecGuard cannot know. Pair it with contract tests.
- The PR comment needs `pull-requests: write`; on pull requests from forks GitHub gives a read-only token, so the comment step only prints a warning (the job summary still works).

## Project layout

```
specguard/
  diff.py           the engine: matching paths/operations, $ref resolution with cycle protection, schema comparison
  rules.py          the 62 rules: id, severity, explanation
  version.py        semver parsing and the version-bump decision (0.x: minor counts as major)
  loader.py         JSON / YAML loading (YAML via PyYAML, optional)
  report.py         Markdown, JSON and text output
  cli.py            python -m specguard diff | eval | rules
  evaluate.py       precision / recall / F1, confusion matrix, build-decision accuracy, runtime
  github_comment.py create or update the PR comment (REST API, urllib)
action.yml          composite GitHub Action
scripts/
  make_dev.py, handwritten_dev.py, yaml_emit.py   dev-set generator (frozen)
  freeze.py         writes eval/FROZEN.json and eval/dev_results.json
  holdout_apis.py, make_holdout.py                held-out set (written after the freeze)
  run_holdout_once.py   scores the held-out set once; refuses to overwrite the result
  screenshot.py     headless Playwright screenshot and mobile layout check
data/               dev.jsonl.gz, holdout.jsonl.gz (generated, committed), examples/*.yaml
eval/               FROZEN.json, dev_results.json, holdout_first_run.json
tests/              124 pytest tests: every rule, $ref cycles, versions, CLI, Markdown, PR comment, reproducibility
index.html, web/    browser demo: the same Python files under Pyodide 0.26.4, YAML parsed by js-yaml 4.1.0 (MIT, vendored)
docs/               screenshot.png, example-workflow.yml
.github/workflows/  ci.yml (pytest on Python 3.10 and 3.13 + CLI smoke test), action-selftest.yml
```

## How this was built

I designed and directed this project and built it with Claude (Anthropic's AI assistant) as a coding partner. Every number above comes from the code and data in this repository and can be reproduced with the tests.

Harigovind B Nair · [LinkedIn](https://www.linkedin.com/in/harigovind-balan-nair-7b99b0373)

## Sources

1. Postman, *2024 State of the API Report*. https://voyager.postman.com/doc/postman-state-of-the-api-report-2024.pdf
2. Souhaila Serbout and Cesare Pautasso (Software Institute, USI Lugano), "How Many Web APIs Evolve Following Semantic Versioning?" https://design.inf.usi.ch/sites/default/files/biblio/apiace-icwe2024.pdf

## License

MIT. The vendored `web/vendor/js-yaml.min.js` is MIT-licensed by its authors (see `web/vendor/js-yaml.LICENSE`).
