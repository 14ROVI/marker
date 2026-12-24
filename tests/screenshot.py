"""Screenshot the demo in Chromium: uv run tests/screenshot.py OUTDIR [class ...]"""

import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)
url = (Path(__file__).parent.parent / "demo" / "index.html").as_uri()
with sync_playwright() as p:
    browser = p.chromium.launch()
    page = browser.new_page(viewport={"width": 860, "height": 1130})
    page.on("console", lambda m: print("console:", m.text))
    for mode in sys.argv[2:] or ["default", "syntax", "raw", "wrap", "dark"]:
        page.goto(url)
        if mode != "default":
            page.check(f"[data-c={mode}]")
        if mode == "wrap":
            page.set_viewport_size({"width": 480, "height": 1130})
        page.evaluate("document.fonts.ready")
        page.wait_for_timeout(300)
        page.screenshot(path=out / f"{mode}.png")
        page.set_viewport_size({"width": 860, "height": 1130})
    browser.close()
