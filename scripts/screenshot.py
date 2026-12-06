"""Take the README screenshot with headless Chromium (Playwright) and check the mobile layout.

Pyodide is served from a local npm install (npm i pyodide@0.26.4) instead of the CDN:
    python scripts/screenshot.py --pyodide /path/to/node_modules/pyodide
"""
import argparse
import functools
import http.server
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
CDN = "https://cdn.jsdelivr.net/pyodide/v0.26.4/full/"
TYPES = {".js": "application/javascript", ".mjs": "application/javascript", ".wasm": "application/wasm",
         ".json": "application/json", ".zip": "application/zip", ".whl": "application/zip"}


def serve():
    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *args):
            pass
    handler = functools.partial(Quiet, directory=str(ROOT))
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pyodide", default="/tmp/pyo/node_modules/pyodide")
    ap.add_argument("--out", default=str(ROOT / "docs" / "screenshot.png"))
    ap.add_argument("--mobile-out", default=None)
    ap.add_argument("--sample", default="breaking")
    args = ap.parse_args()
    local = Path(args.pyodide)
    srv = serve()
    url = f"http://127.0.0.1:{srv.server_address[1]}/index.html"

    def route(r):
        f = local / r.request.url[len(CDN):].split("?")[0]
        if f.is_file():
            r.fulfill(status=200, body=f.read_bytes(), headers={"content-type": TYPES.get(f.suffix, "application/octet-stream"),
                                                               "access-control-allow-origin": "*"})
        else:
            r.fulfill(status=404, body="missing " + f.name)

    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
        errors = []
        for name, vp, dsf, out in [("desktop", {"width": 1280, "height": 900}, 2, args.out),
                                   ("mobile", {"width": 390, "height": 844}, 2, args.mobile_out)]:
            ctx = browser.new_context(viewport=vp, device_scale_factor=dsf)
            page = ctx.new_page()
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
            page.route(CDN + "**", route)
            page.goto(url)
            page.wait_for_selector("#out:not([hidden])", timeout=120000)
            if args.sample != "breaking":
                page.select_option("#sample", args.sample)
                page.wait_for_timeout(800)
            sw = page.evaluate("document.documentElement.scrollWidth")
            n = page.locator("#changes li").count()
            print(f"{name}: scrollWidth={sw} viewport={vp['width']} changes={n} decision={page.inner_text('#decision')!r}")
            if out:
                page.screenshot(path=out, full_page=(name == "mobile"))
            ctx.close()
        browser.close()
        print("errors:", errors or "none")
    srv.shutdown()


if __name__ == "__main__":
    main()
