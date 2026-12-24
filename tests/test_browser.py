"""Live editing in Chromium must look the same as loading the finished text."""

from pathlib import Path

import pytest

sync_api = pytest.importorskip("playwright.sync_api")
FONT = (Path(__file__).parent.parent / "dist" / "Marker.woff2").as_uri()
PAGE = f"""<style>@font-face {{ font-family: Marker; src: url({FONT}) }}
textarea {{ font: 16px/1.6 Marker; width: 500px; height: 150px; white-space: pre; caret-color: transparent }}
</style><textarea></textarea>"""


@pytest.fixture(scope="module")
def page(tmp_path_factory):
    path = tmp_path_factory.mktemp("page") / "index.html"
    path.write_text(PAGE)
    with sync_api.sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except sync_api.Error as error:
            pytest.skip(str(error).splitlines()[0])
        page = browser.new_page()
        page.goto(path.as_uri())
        page.evaluate("document.fonts.load('16px Marker')")
        yield page
        browser.close()


def loaded(page, text):
    page.reload()
    page.evaluate("document.fonts.load('16px Marker')")
    page.evaluate("t => { const a = document.querySelector('textarea'); a.value = t; a.focus() }", text)
    page.wait_for_timeout(100)
    return page.screenshot()


@pytest.mark.parametrize("text", [
    "# Typed *live*", "- [x] with **real** keys", "a `code` b", "see [a link](http://x.y) z",
    "| **a** | `b` |", "---", "~~a~~ ***b*** c",
])  # fmt: skip
def test_typing(page, text):
    expected = loaded(page, text)
    loaded(page, "")
    page.keyboard.type(text, delay=15)  # let every keystroke lay out
    page.wait_for_timeout(100)
    assert page.screenshot() == expected


def test_editing_the_middle(page):
    expected = loaded(page, "some plain text here")
    loaded(page, "some **plain** text here")
    page.evaluate("document.querySelector('textarea').setSelectionRange(14, 14)")
    for _ in range(2):  # delete the closer, then the opener
        page.keyboard.press("Backspace", delay=15)
    page.evaluate("document.querySelector('textarea').setSelectionRange(7, 7)")
    for _ in range(2):
        page.keyboard.press("Backspace", delay=15)
    page.wait_for_timeout(100)
    assert page.screenshot() == expected
