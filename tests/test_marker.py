"""Shape Markdown with HarfBuzz and check what the font decided.

`render` turns the output glyphs back into text: runs in a non-plain state are
wrapped as <state:text>, and hidden syntax disappears.
"""

import random
import re
from itertools import groupby
from pathlib import Path

import pytest
import uharfbuzz as hb

ROOT = Path(__file__).parent.parent
FONT = hb.Font(hb.Face(hb.Blob.from_file_path(str(ROOT / "dist" / "Marker.ttf"))))
NAMES = (ROOT / "build" / "glyphs.txt").read_text().split("\n")
SYMBOLS = {
    "bullet.disc": "•", "bullet.ring": "◦", "bullet.square": "▪",
    "box.off": "☐", "box.on": "☑", "quotebar": "▌", "hr": "―", "fence": "▒",
    "space.mark": " ", "space.indent": " ",
    "t.pipe": "│", "t.sepL": "├", "t.sepX": "┼", "t.sepR": "┤", "t.sepH": "─", "t.blank": "·",
    ".notdef": "?",
}  # fmt: skip


def shape(text, features=None):
    buf = hb.Buffer()
    buf.add_str(text)
    buf.guess_segment_properties()
    hb.shape(FONT, buf, features or {})
    return [(NAMES[i.codepoint], p.x_advance, i.cluster) for i, p in zip(buf.glyph_infos, buf.glyph_positions)]


def decode(name):
    if name in SYMBOLS:
        return "", SYMBOLS[name]
    if name.startswith("img."):
        return name[4:], "🖼"
    if m := re.fullmatch(r"u([0-9A-F]{4,})\.(\w+)", name):
        return ("", "") if m[2] == "url" else (m[2], chr(int(m[1], 16)))
    return "", ""


def render(text, features=None):
    parts = [d for n, _, _ in shape(text, features) if (d := decode(n))[1]]
    out = ""
    for state, run in groupby(parts, key=lambda p: p[0] if p[0] != "n" else ""):
        run = "".join(c for _, c in run)
        out += f"<{state}:{run}>" if state else run
    return out


CASES = {
    # emphasis
    "a **b c** d": "a <nb:b c> d",
    "a *b c* d": "a <ni:b c> d",
    "a __b__ _c_ d": "a <nb:b> <ni:c> d",
    "***both***": "<nbi:both>",
    "~~gone~~ here": "<ns:gone> here",
    "**a *b* c**": "<nb:a ><nbi:b><nb: c>",
    "***a** b*": "<nbi:a><ni: b>",
    "*a **b***": "<ni:a ><nbi:b>",
    "**_a_**": "<nbi:a>",
    "**~~a~~** b": "<nbs:a> b",
    "**a** and **b**": "<nb:a> and <nb:b>",
    "(**a**), *b*.": "(<nb:a>), <ni:b>.",
    "un*frigging*believable": "un<ni:frigging>believable",
    "**caf\u00e9 \u201cx\u201d**": "<nb:caf\u00e9 \u201cx\u201d>",
    # not emphasis
    "5 * 3 * 2": "5 * 3 * 2",
    "2*3 = 6": "2*3 = 6",
    "snake_case_name": "snake_case_name",
    "a ** b ** c": "a ** b ** c",
    "**open": "**open",
    "*open": "*open",
    "***open": "***open",
    "a * b* c": "a * b* c",
    "a ****": "a ****",
    "~one~": "~one~",
    "__init__.py": "<nb:init>.py",  # surprising, but what CommonMark says
    # escapes
    r"\*a\*": "*a*",
    r"\\*a*": r"\<ni:a>",
    r"\# no": "# no",
    r"**a \* b**": "<nb:a * b>",
    r"\[a](b)": "[a](b)",
    r"C:\dir": r"C:\dir",
    # code
    "run `ls -la` now": "run <nc:ls -la> now",
    "`**a** _b_`": "<nc:**a** _b_>",
    "``a ` b``": "<nc:a ` b>",
    "`a` b `c`": "<nc:a> b <nc:c>",
    "a ` b": "a ` b",
    "**see `x` now**": "<nb:see ><nc:x><nb: now>",
    r"`a\*b`": r"<nc:a\*b>",
    "*a `*` b*": "<ni:a ><nc:*><ni: b>",
    # links
    "[text](http://x.y/_a_b_) z": "<nl:text> z",
    "a [b](c) [d](e)": "a <nl:b> <nl:d>",
    "[**b** x](u)": "<nbl:b><nl: x>",
    "**[b](u)** c": "<nbl:b> c",
    "[`c`](u)": "<ncl:c>",
    "[a (b) c](u) d": "<nl:a (b) c> d",
    "[not] (a) b": "[not] (a) b",
    "[a][b]": "[a][b]",
    "f(x)[0]": "f(x)[0]",
    "![alt](p.png) x": "🖼<ni:alt> x",
    "[![alt](p.png)](u) x": "<nl:🖼><nil:alt> x",
    "see https://a.b/c_d. Ok": "see <nl:https://a.b/c_d>. Ok",
    "(https://a.b)": "(<nl:https://a.b>)",
    "<https://a.b> c": "<nl:https://a.b> c",
    "a < b > c": "a < b > c",
    # headings
    "# Title": "<h1:Title>",
    "## Two": "<h2:Two>",
    "###### Six": "<h6:Six>",
    "####### Seven": "####### Seven",
    "#tag": "#tag",
    "a # b": "a # b",
    "# A *b* `c` [d](u) **e**": "<h1:A ><h1i:b><h1: ><h1c:c><h1: ><h1l:d><h1: e>",
    # blocks
    "- item **b**": "• item <nb:b>",
    "* item *b*": "• item <ni:b>",
    "+ item": "• item",
    "  - nested": "  ◦ nested",
    "    - deeper": "    ▪ deeper",
    "-no": "-no",
    "a - b": "a - b",
    "- [ ] todo": "☐ todo",
    "- [x] done": "☑ done",
    "1. one": "1. one",
    "> quote *i*": "▌ quote <ni:i>",
    "> > deep": "▌ ▌ deep",
    "> - item": "▌ • item",
    "> ## H": "▌ <h2:H>",
    "- # H": "• <h1:H>",
    "---": "―",
    "**********": "―",
    "___": "―",
    "--": "--",
    "--- a": "--- a",
    "```js": "▒<dim:js>",
    "```": "▒",
    # tables keep every column in place
    "| a | b |": "│<t: a >│<t: b >│",
    "|---|:-:|": "├───┼───┤",
    "| **a** | `b` |": "│<t: >··<tb:a>··<t: >│<t: ><tc:b><t: >│",
    # spans continued from an earlier, wrapped line
    "end of bold** rest": "<nb:end of bold> rest",
    "end of link](http://x) rest": "<nl:end of link> rest",
    "footnote* rest": "footnote* rest",
    # characters missing from the font don't break a span
    "**a \u6f22 b**": "<nb:a >?<nb: b>",
    "[a \u6f22 b](u) c": "<nl:a >?<nl: b> c",
    "# a \u6f22 b": "<h1:a >?<h1: b>",
    "| \u6f22 | b |": "│<t: >?<t: >│<t: b >│",
}


@pytest.mark.parametrize("source", CASES)
def test_render(source):
    assert render(source) == CASES[source]


def test_calt_off_shows_source():
    text = "# A **b** [c](d) `e`"
    assert render(text, {"calt": False}) == text


def test_ss01_shows_syntax():
    text = "## a **b** [c](d) `e` ``f``"
    assert re.sub(r"<\w+:(.*?)>", r"\1", render(text, {"ss01": True})) == text
    assert render("- [x] a", {"ss01": True}) == "☑ a"
    assert render("---", {"ss01": True}) == "―"


def test_ss02_continues_across_lines():
    wrap = lambda text: render(text, {"ss02": True})
    assert wrap("a **b c") == "a <nb:b c>"
    assert wrap("a *b c") == "a <ni:b c>"
    assert wrap("b c* d") == "<ni:b c> d"
    assert wrap("a **b** c") == "a <nb:b> c"
    assert wrap("2 * 3 snake_case") == "2 * 3 snake_case"


def test_unbounded_span():
    body = "word " * 2000 + "end"
    assert render(f"**{body}** x") == f"<nb:{body}> x"


def test_table_columns_align():
    rows = ["| **a** | [x](y) | `c` |", "| aaaaa | bbbbbb | ccc |", "|-------|--------|-----|"]
    widths = set()
    for row in rows:
        x, pipes = 0, []
        for name, adv, _ in shape(row):
            if name in ("t.pipe", "t.sepL", "t.sepX", "t.sepR"):
                pipes.append(x)
            x += adv
        widths.add(tuple(pipes))
    assert len(widths) == 1


def test_one_glyph_per_character():
    """Carets and selection stay correct: nothing is merged or reordered."""
    rng = random.Random(1)
    for _ in range(2000):
        text = "".join(rng.choice("ab *_`~[]()!#->|<\\h1") for _ in range(rng.randint(1, 40)))
        assert [c for _, _, c in shape(text)] == list(range(len(text))), text


def test_no_internal_tokens_leak():
    """Whatever the input, unresolved delimiters must turn back into text."""
    unresolved = re.compile(r"(e[su]|s[sut])\.[ocbt]|t[12](\.t)?|bang|lb|rb|rbV|lp|rp|lt|gt|esc\.u.*")
    rng = random.Random(2)
    for _ in range(5000):
        text = "".join(rng.choice("ab **__``~~[]()!#->|<\\ ") for _ in range(rng.randint(1, 30)))
        for name, _, _ in shape(text):
            assert not unresolved.fullmatch(name), (text, name)
