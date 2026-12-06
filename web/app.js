// SpecGuard browser demo: loads the real Python package into Pyodide and calls it.
// YAML is converted to JSON here with js-yaml; the Python engine receives JSON.
"use strict";

const PYODIDE_INDEX = "https://cdn.jsdelivr.net/pyodide/v0.26.4/full/";
const FILES = ["specguard/__init__.py", "specguard/rules.py", "specguard/version.py",
               "specguard/loader.py", "specguard/diff.py", "specguard/report.py"];
const EX = "data/examples/";
const SAMPLES = {
  breaking: [EX + "orders-v1.yaml", EX + "orders-v2.yaml"],
  major: [EX + "orders-v1.yaml", EX + "orders-v2-major.yaml"],
  safe: [EX + "orders-v1.yaml", EX + "orders-v1.5-safe.yaml"],
};
const LABEL = {"breaking": "Breaking", "possibly-breaking": "Possibly breaking", "safe": "Safe"};
const PILL = {"breaking": "pill-breaking", "possibly-breaking": "pill-possibly", "safe": "pill-safe"};
const $ = (id) => document.getElementById(id);

let py = null;
let runFn = null;
let last = null;
const hidden = new Set();

function setStatus(text, isError) {
  const s = $("status");
  s.textContent = text;
  s.className = "status" + (isError ? " error" : "");
  s.hidden = false;
}

function parseSpec(text, which) {
  const t = text.trim();
  if (!t) throw new Error(`The ${which} spec is empty.`);
  if (t.startsWith("{")) {
    try { return JSON.parse(t); } catch (e) { /* fall back to YAML, which also accepts JSON-like text */ }
  }
  try {
    return jsyaml.load(t);
  } catch (e) {
    throw new Error(`Could not parse the ${which} spec: ${e.message.split("\n")[0]}`);
  }
}

async function loadSample(key) {
  if (!SAMPLES[key]) return;
  const [a, b] = await Promise.all(SAMPLES[key].map((u) => fetch(u).then((r) => {
    if (!r.ok) throw new Error("could not load " + u);
    return r.text();
  })));
  $("old").value = a;
  $("new").value = b;
}

async function boot() {
  try {
    await loadSample("breaking");
    py = await loadPyodide({indexURL: PYODIDE_INDEX});
    py.FS.mkdirTree("/home/pyodide/specguard");
    for (const f of FILES) {
      const r = await fetch(f);
      if (!r.ok) throw new Error("could not load " + f);
      py.FS.writeFile("/home/pyodide/" + f, await r.text());
    }
    await py.runPythonAsync(`
import sys, json
sys.path.insert(0, "/home/pyodide")
from specguard.diff import compare
from specguard.loader import check_spec, _normalise, SpecError
from specguard.report import to_markdown, to_json

def specguard_run(old_json, new_json, fail_on):
    try:
        old = check_spec(_normalise(json.loads(old_json)), "old spec")
        new = check_spec(_normalise(json.loads(new_json)), "new spec")
    except SpecError as exc:
        return json.dumps({"error": str(exc)})
    r = compare(old, new, fail_on)
    return json.dumps({"result": json.loads(to_json(r, "old.yaml", "new.yaml")),
                       "markdown": to_markdown(r, "old.yaml", "new.yaml")})
`);
    runFn = py.globals.get("specguard_run");
    $("run").disabled = false;
    run();
  } catch (e) {
    setStatus("Could not start the Python engine: " + e.message, true);
  }
}

function run() {
  if (!runFn) return;
  let oldDoc, newDoc;
  try {
    oldDoc = parseSpec($("old").value, "old");
    newDoc = parseSpec($("new").value, "new");
  } catch (e) {
    $("out").hidden = true;
    setStatus(e.message, true);
    return;
  }
  const t0 = performance.now();
  const res = JSON.parse(runFn(JSON.stringify(oldDoc), JSON.stringify(newDoc), $("failon").value));
  const ms = performance.now() - t0;
  if (res.error) {
    $("out").hidden = true;
    setStatus(res.error, true);
    return;
  }
  last = res;
  $("status").hidden = true;
  $("out").hidden = false;
  render(ms);
}

function el(tag, cls, text) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text !== undefined) e.textContent = text;
  return e;
}

function render(ms) {
  const r = last.result;
  const d = $("decision");
  d.className = "decision " + (r.decision.fail ? "fail" : "pass");
  d.replaceChildren(
    el("span", "verdict", r.decision.fail ? "FAIL" : "PASS"),
    el("span", "reason", r.decision.reason.charAt(0).toUpperCase() + r.decision.reason.slice(1) + "."),
    el("span", "versions", `info.version ${r.old_version} → ${r.new_version} · ${r.changes.length} changes · ${ms.toFixed(0)} ms in Python`),
  );
  const counts = $("counts");
  counts.replaceChildren();
  for (const sev of ["breaking", "possibly-breaking", "safe"]) {
    const b = el("button", `count c-${sev}` + (hidden.has(sev) ? " off" : ""));
    b.type = "button";
    b.setAttribute("aria-pressed", String(!hidden.has(sev)));
    b.append(el("b", null, String(r.summary[sev])), document.createTextNode(LABEL[sev]));
    b.addEventListener("click", () => { hidden.has(sev) ? hidden.delete(sev) : hidden.add(sev); render(ms); });
    counts.append(b);
  }
  const list = $("changes");
  list.replaceChildren();
  const shown = r.changes.filter((c) => !hidden.has(c.severity));
  if (!r.changes.length) list.append(el("li", "empty", "No changes to the API contract."));
  else if (!shown.length) list.append(el("li", "empty", "All changes are filtered out."));
  for (const c of shown) {
    const li = el("li", "chg");
    li.append(el("span", "pill " + PILL[c.severity], LABEL[c.severity]), el("code", "loc", c.location));
    const why = el("div", "why", c.message + " ");
    why.append(el("span", "rule", c.rule));
    li.append(why);
    list.append(li);
  }
  for (const w of r.warnings || []) list.append(el("li", "empty", "Warning: " + w));
  $("md-text").textContent = last.markdown;
  $("json-text").textContent = JSON.stringify(r, null, 2);
}

for (const tab of document.querySelectorAll(".tab")) {
  tab.addEventListener("click", () => {
    for (const t of document.querySelectorAll(".tab")) {
      const on = t === tab;
      t.classList.toggle("active", on);
      t.setAttribute("aria-selected", String(on));
      $("tab-" + t.dataset.tab).hidden = !on;
    }
  });
}
for (const btn of document.querySelectorAll(".copy")) {
  btn.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText($(btn.dataset.copy).textContent);
      btn.textContent = "Copied";
    } catch (e) {
      btn.textContent = "Select and copy";
    }
    setTimeout(() => { btn.textContent = "Copy"; }, 1500);
  });
}
$("run").addEventListener("click", run);
$("failon").addEventListener("change", run);
$("sample").addEventListener("change", async (e) => {
  if (e.target.value === "custom") {
    $("old").value = "";
    $("new").value = "";
    $("old").focus();
    return;
  }
  await loadSample(e.target.value);
  run();
});
for (const [inputId, areaId] of [["oldfile", "old"], ["newfile", "new"]]) {
  $(inputId).addEventListener("change", async (e) => {
    const f = e.target.files[0];
    if (!f) return;
    $(areaId).value = await f.text();
    $("sample").value = "custom";
  });
}
for (const id of ["old", "new"]) {
  $(id).addEventListener("input", () => { $("sample").value = "custom"; });
}
boot();
