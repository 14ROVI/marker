"""Build Marker, a font that renders Markdown while you type it.

There is no code inside the font. The parser is a chain of ordinary OpenType
GSUB lookups under the `calt` feature, which text engines apply by default.

Every character exists once per *state* (bold, italic, link, H1, ...). Parsing
is a sequence of passes over the glyph run:

  1. block      line-start markers: headings, bullets, tasks, quotes, tables
  2. escapes    \\* and friends
  3. code       pair backticks, move everything between them to the code state
  4. links      pair [text](url), hide the url
  5. emphasis   classify * _ ~~ by CommonMark flanking rules, then pair them
  6. revert     delimiters that never found a partner become plain text again
  7. styles     walk each pair and switch the glyphs between to bold/italic/...
  8. autolinks  bare http(s):// urls
  9. block      apply the heading / table state to the rest of the line

Two OpenType mechanisms make this possible:

* State propagation. A lookup runs left to right and its backtrack sees glyphs
  it has already replaced, so "after a bold glyph, become bold" carries on for
  any distance.
* Unlimited lookahead. Delimiter tokens are classed as marks and text as bases.
  A lookup with IgnoreBaseGlyphs plus a mark filtering set sees only the
  delimiters it cares about, so "is there a closing ** ahead?" is a one-glyph
  lookahead however much text lies between.
"""

from __future__ import annotations

import itertools
import sys
import unicodedata
from collections import defaultdict
from pathlib import Path

import uharfbuzz as hb
from fontTools.colorLib.builder import buildCOLR, buildCPAL
from fontTools.fontBuilder import FontBuilder
from fontTools.otlLib import builder as otl
from fontTools.pens.recordingPen import DecomposingRecordingPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont, newTable
from fontTools.ttLib.scaleUpem import scale_upem
from fontTools.ttLib.tables import otTables as ot
from fontTools.ttLib.tables._g_l_y_f import Glyph, GlyphComponent
from fontTools.varLib import instancer

ROOT = Path(__file__).parent
SRC = ROOT / "sources"
OUT = ROOT / "dist"
FAMILY = "Marker"
VERSION = "1.000"

UPM = 1000
ASCENT, DESCENT = 1150, -450
MONO_SCALE = 0.87
MONO_ADVANCE = 600  # JetBrains Mono, at 1000 upm
# Width of a code cell: exactly half an em, a whole number of pixels at every
# even font size, so tables line up even where advances get rounded.
CELL = 500
HEADING_SCALE = {1: 1.8, 2: 1.5, 3: 1.25, 4: 1.1, 5: 1.0, 6: 0.9}
LINE_WIDTH = 32000  # rules and code-fence bands; 32em is the format's ceiling

# Palette entries: (light, dark), RGBA
COLORS = {
    "link": ((0x1F, 0x6F, 0xEB, 255), (0x58, 0xA6, 0xFF, 255)),
    "codebg": ((0x80, 0x88, 0x96, 51), (0x8C, 0x96, 0xA8, 77)),
    "muted": ((0x7D, 0x86, 0x90, 255), (0x8B, 0x94, 0x9E, 255)),
    "line": ((0xB4, 0xBC, 0xC6, 255), (0x4A, 0x52, 0x5C, 255)),
    "white": ((255, 255, 255, 255), (255, 255, 255, 255)),
}
COLOR_INDEX = {name: i for i, name in enumerate(COLORS)}
FOREGROUND = 0xFFFF

CHARSET = [
    *range(0x20, 0x7F),
    *range(0xA0, 0xAD),
    *range(0xAE, 0x180),  # Latin-1 Supplement and Latin Extended-A
    0x218, 0x219, 0x21A, 0x21B, 0x1E9E,
    0x2010, 0x2011, 0x2013, 0x2014, 0x2018, 0x2019, 0x201A, 0x201C, 0x201D,
    0x201E, 0x2020, 0x2021, 0x2022, 0x2026, 0x2030, 0x2032, 0x2033, 0x2039,
    0x203A, 0x20AC, 0x2122, 0x2190, 0x2191, 0x2192, 0x2193, 0x2212, 0x2248,
    0x2260, 0x2264, 0x2265, 0x221E, 0x2713, 0x2717,
]  # fmt: skip
ASCII_PUNCT = "!\"#$%&'()*+,-./:;<=>?@[\\]^_`{|}~"


# --------------------------------------------------------------------------
# Source outlines


def instance(path, **axes):
    """A static instance of a variable source, cached because it is slow."""
    tag = "-".join(f"{k}{v}" for k, v in axes.items())
    cached = ROOT / "build" / f"{Path(path).stem}-{tag}.ttf"
    if not cached.exists() or cached.stat().st_mtime < (SRC / path).stat().st_mtime:
        cached.parent.mkdir(exist_ok=True)
        font = instancer.instantiateVariableFont(TTFont(SRC / path), axes)
        if font["head"].unitsPerEm != UPM:
            scale_upem(font, UPM)
        font.save(cached)
    return TTFont(cached)


def load_faces():
    faces = {}
    for name, path, axes in [
        ("R", "Inter.ttf", dict(wght=400, opsz=14)),
        ("B", "Inter.ttf", dict(wght=700, opsz=14)),
        ("I", "Inter-Italic.ttf", dict(wght=400, opsz=14)),
        ("BI", "Inter-Italic.ttf", dict(wght=700, opsz=14)),
        ("H", "Inter.ttf", dict(wght=700, opsz=28)),
        ("HI", "Inter-Italic.ttf", dict(wght=700, opsz=28)),
        ("M", "JetBrainsMono.ttf", dict(wght=400)),
        ("MB", "JetBrainsMono.ttf", dict(wght=700)),
        ("MI", "JetBrainsMono-Italic.ttf", dict(wght=400)),
        ("MBI", "JetBrainsMono-Italic.ttf", dict(wght=700)),
    ]:
        faces[name] = instance(path, **axes)
    return faces


def kerning(font, chars):
    """Pair kerning, measured by shaping every pair with the source font."""
    tmp = ROOT / "build" / "kern.ttf"
    font.save(tmp)
    hbfont = hb.Font(hb.Face(hb.Blob.from_file_path(str(tmp))))
    cmap = font.getBestCmap()
    chars = [c for c in chars if c in cmap and unicodedata.category(chr(c))[0] != "Z"]
    features = {"calt": False, "liga": False, "clig": False, "ccmp": False}

    def width(text):
        buf = hb.Buffer()
        buf.add_str(text)
        buf.guess_segment_properties()
        hb.shape(hbfont, buf, features)
        return sum(p.x_advance for p in buf.glyph_positions)

    single = {c: width(chr(c)) for c in chars}
    return {
        (a, b): k
        for a in chars
        for b in chars
        if (k := width(chr(a) + chr(b)) - single[a] - single[b])
    }


# --------------------------------------------------------------------------
# States


class State(tuple):
    """(block, code, bold, italic, link, strike)"""

    def __new__(cls, block="n", code=False, b=False, i=False, l=False, s=False):
        return super().__new__(cls, (block, code, b, i, l, s))

    block = property(lambda s: s[0])
    code = property(lambda s: s[1])
    bold = property(lambda s: s[2])
    italic = property(lambda s: s[3])
    link = property(lambda s: s[4])
    strike = property(lambda s: s[5])

    @property
    def name(self):
        flags = "".join(c for c, on in zip("cbils", self[1:]) if on)
        return f"{self.block}{flags}"

    def add(self, attr):
        """The state after switching an attribute on, or None if unchanged."""
        _, code, b, i, l, s = self
        if code and attr != "l":  # code is only ever plain or linked
            return None
        new = State(self.block, code, b or attr == "b", i or attr == "i",
                    l or attr == "l", s or attr == "s")  # fmt: skip
        return None if new == self else new

    def to_block(self, block):
        _, code, b, i, l, s = self
        # Headings are always bold, so strong adds nothing there.
        return State(block, code, b and block == "t", i, l, s)

    @property
    def face(self):
        if self.code:
            return "M"
        if self.block == "t":
            return "M" + "B" * self.bold + "I" * self.italic
        if self.block == "n":
            return ("B" * self.bold + "I" * self.italic) or "R"
        return "H" + "I" * self.italic

    @property
    def scale(self):
        s = HEADING_SCALE[int(self.block[1])] if self.block[0] == "h" else 1.0
        return s * MONO_SCALE if self.code or self.block == "t" else s


def make_states():
    states = []
    for block in ["n", "h1", "h2", "h3", "h4", "h5", "h6", "t"]:
        bolds = [False, True] if block in "nt" else [False]
        for l, s, i, b in itertools.product([False, True], [False, True], [False, True], bolds):
            states.append(State(block, False, b, i, l, s))
        states += [State(block, True), State(block, True, l=True)]
    return states


STATES = make_states()
PLAIN = State()
CODE = State(code=True)
NORMAL = [s for s in STATES if s.block == "n"]


def base_name(cp):
    return f"u{cp:04X}"


# Non-character glyphs that still need a version in every state.
EXTRA = ["capL", "capR", "img"]


def g(ch, state=PLAIN):
    """Glyph name for a character (or EXTRA name) in a state."""
    base = ch if ch in EXTRA else base_name(ord(ch))
    return f"{base}.{state.name}"


# --------------------------------------------------------------------------
# Glyphs


def rect(pen, x0, y0, x1, y1):
    pen.moveTo((x0, y0))
    pen.lineTo((x0, y1))
    pen.lineTo((x1, y1))
    pen.lineTo((x1, y0))
    pen.closePath()


def rrect(pen, x0, y0, x1, y1, r, left=True, right=True, hole=False):
    """Rounded rectangle; corners can be squared off on either side."""
    a, b = (r if left else 0), (r if right else 0)
    pts = [("m", (x0, y0 + a)), ("l", (x0, y1 - a)), ("q", (x0, y1), (x0 + a, y1)),
           ("l", (x1 - b, y1)), ("q", (x1, y1), (x1, y1 - b)), ("l", (x1, y0 + b)),
           ("q", (x1, y0), (x1 - b, y0)), ("l", (x0 + a, y0)),
           ("q", (x0, y0), (x0, y0 + a))]  # fmt: skip
    if hole:  # same shape, opposite direction
        pts = [("m", (x0, y0 + a)), ("q", (x0, y0), (x0 + a, y0)), ("l", (x1 - b, y0)),
               ("q", (x1, y0), (x1, y0 + b)), ("l", (x1, y1 - b)),
               ("q", (x1, y1), (x1 - b, y1)), ("l", (x0 + a, y1)),
               ("q", (x0, y1), (x0, y1 - a)), ("l", (x0, y0 + a))]  # fmt: skip
    for op, *p in pts:
        {"m": pen.moveTo, "l": pen.lineTo, "q": pen.qCurveTo}[op](*p)
    pen.closePath()


class Glyphs:
    """Collects outlines, metrics, colour layers and GDEF classes."""

    BASE, SKIP, MARK = 1, 2, 3  # SKIP is the "ligature" class: see the styles pass

    def __init__(self):
        self.order, self.glyf, self.adv = [], {}, {}
        self.colr, self.cls = {}, {}

    def add(self, name, adv=0, draw=None, cls=BASE, glyph=None, layers=None):
        assert name not in self.glyf, name
        if glyph is None:
            pen = TTGlyphPen(None)
            if draw:
                draw(pen)
            glyph = pen.glyph()
        self.order.append(name)
        self.glyf[name], self.adv[name] = glyph, round(adv)
        if cls:
            self.cls[name] = cls
        if layers:
            self.colr[name] = [(n, FOREGROUND if c is None else COLOR_INDEX[c]) for n, c in layers]
        return name

    def composite(self, parts):
        glyph = Glyph()
        glyph.numberOfContours = -1
        glyph.components = []
        for name, sx, sy, dx, dy in parts:
            comp = GlyphComponent()
            comp.glyphName, comp.x, comp.y = name, round(dx), round(dy)
            comp.flags = 0x0004 | 0x1000  # round to grid, unscaled offset
            if (sx, sy) != (1, 1):
                comp.transform = [[sx, 0], [0, sy]]
            glyph.components.append(comp)
        glyph.components[0].flags |= 0x0400  # overlapping contours
        return glyph


def build_glyphs(faces, chars):
    G = Glyphs()

    def notdef(pen):
        rect(pen, 60, 0, 540, 720)
        rrect(pen, 110, 50, 490, 670, 1, hole=True)

    # In the skipped class so that characters the font lacks (which a fallback
    # font will draw) don't interrupt a span of bold.
    G.add(".notdef", 600, notdef, cls=G.SKIP)
    G.add("bar", 0, lambda p: rect(p, 0, 0, 2000, 60))

    # -- source outlines, one set per face
    outlines = {}
    for face, font in faces.items():
        cmap, gs, hmtx = font.getBestCmap(), font.getGlyphSet(), font["hmtx"]
        for cp in chars:
            src, src_gs, shift, adv = cmap.get(cp), gs, 0, None
            if src is None and face.startswith("M"):  # borrow from Inter, centred
                inter = faces["R"]
                src, src_gs = inter.getBestCmap()[cp], inter.getGlyphSet()
                adv, shift = MONO_ADVANCE, (MONO_ADVANCE - inter["hmtx"][src][0]) / 2
            rec = DecomposingRecordingPen(src_gs)
            src_gs[src].draw(rec)
            pen = TTGlyphPen(None)
            for op, args in rec.value:
                getattr(pen, op)(*[p and (round(p[0] + shift), round(p[1])) for p in args])
            name = f"{base_name(cp)}:{face}"
            G.add(name, adv or hmtx[src][0], glyph=pen.glyph(), cls=None)
            outlines[cp, face] = name

    def icon(pen):  # small "picture" symbol that stands in for ![...]
        rrect(pen, 60, 20, 860, 700, 110)
        rrect(pen, 125, 85, 795, 635, 50, hole=True)
        pen.moveTo((170, 130)); pen.lineTo((390, 420)); pen.lineTo((530, 250))
        pen.lineTo((600, 330)); pen.lineTo((750, 130)); pen.closePath()  # fmt: skip
        rrect(pen, 560, 430, 680, 550, 60)

    G.add("img:R", 1080, icon, cls=None)

    # -- code backgrounds. Neighbouring cells abut exactly; the colour is
    # translucent so no seam shows where antialiased edges meet.
    def background(state):
        s = state.scale
        adv = round(CELL * s / MONO_SCALE)
        table = state.block == "t"
        cap = adv if table else round(180 * s)
        y0, y1, r = round(-250 * s), round(980 * s), round(150 * s)
        inset = round(adv * 0.45) if table else 0
        n = f"bg.{state.block}"
        G.add(n, adv, lambda p: rect(p, 0, y0, adv, y1), cls=None)
        G.add(n + "L", cap, lambda p: rrect(p, inset, y0, cap, y1, r, right=False), cls=None)
        G.add(n + "R", cap, lambda p: rrect(p, 0, y0, cap - inset, y1, r, left=False), cls=None)

    for state in STATES:
        if state.code and not state.link:
            background(state)

    # -- every character in every state, same order each time, so that switching
    # state is a constant glyph-ID delta and the lookups stay tiny.
    for state in STATES:
        scale, face = state.scale, state.face
        for item in [*chars, *EXTRA]:
            name = f"{item if item in EXTRA else base_name(item)}.{state.name}"
            cls = G.SKIP if state.code else G.BASE
            bg = f"bg.{state.block}"
            if item in ("capL", "capR"):
                if state.code:
                    layer = bg + item[-1]
                    G.add(name, G.adv[layer], cls=cls, layers=[(layer, "codebg")])
                else:
                    G.add(name, 0, cls=cls)
                continue
            src = "img:R" if item == "img" else outlines[item, face]
            size, adv = scale, round(G.adv[src] * scale)
            if face.startswith("M"):  # fit the cell
                adv = round(CELL * scale / MONO_SCALE)
                if item == "img":
                    size = adv / G.adv[src]
            dx = (adv - G.adv[src] * size) / 2
            ink = G.glyf[src].numberOfContours != 0
            parts = [(src, size, size, dx, 0)] if ink else []
            if state.link and not state.code:
                parts.append(("bar", (adv + 6) / 2000, scale, 0, -150 * scale))
            if state.strike:
                parts.append(("bar", (adv + 6) / 2000, scale, 0, 250 * scale))
            layers = [(bg, "codebg")] if state.code else []
            if parts and (state.link or layers):
                layers.append((name, "link" if state.link else None))
            G.add(name, adv, glyph=G.composite(parts) if parts else None, cls=cls, layers=layers)

    # -- hidden and muted copies
    for cp in chars:
        G.add(f"{base_name(cp)}.url", 0, cls=G.MARK)
    for cp in chars:
        src = outlines[cp, "R"]
        name = f"{base_name(cp)}.dim"
        ink = G.glyf[src].numberOfContours != 0
        G.add(name, G.adv[src], glyph=G.composite([(src, 1, 1, 0, 0)]) if ink else None,
              layers=[(name, "muted")] if ink else None)  # fmt: skip

    # -- block furniture
    top, bottom = ASCENT + 25, DESCENT - 25
    mid = round((ASCENT + DESCENT) / 2)

    def coloured(name, adv, draw, color):
        G.add(name, adv, draw)
        G.colr[name] = [(name, COLOR_INDEX[color])]

    def disc(pen, cx, cy, r, hole=False):
        rrect(pen, cx - r, cy - r, cx + r, cy + r, r, hole=hole)

    G.add("bullet.disc", 700, lambda p: disc(p, 400, 290, 125))
    G.add("bullet.ring", 700, lambda p: (disc(p, 400, 290, 125), disc(p, 400, 290, 65, True)))
    G.add("bullet.square", 700, lambda p: rect(p, 290, 180, 510, 400))
    coloured("quotebar", 420, lambda p: rect(p, 60, bottom, 140, top), "line")
    coloured("hr", 600, lambda p: rect(p, 0, mid - 35, LINE_WIDTH, mid + 35), "line")
    coloured("fence", 400, lambda p: rrect(p, 0, -250, LINE_WIDTH, 980, 150), "codebg")

    cell = CELL
    x0, x1 = cell // 2 - 25, cell // 2 + 25
    coloured("t.pipe", cell, lambda p: rect(p, x0, bottom, x1, top), "line")
    coloured("t.sepL", cell, lambda p: (rect(p, x0, bottom, x1, top), rect(p, x0, mid - 25, cell + 5, mid + 25)), "line")
    coloured("t.sepX", cell, lambda p: (rect(p, x0, bottom, x1, top), rect(p, 0, mid - 25, cell + 5, mid + 25)), "line")
    coloured("t.sepR", cell, lambda p: (rect(p, x0, bottom, x1, top), rect(p, 0, mid - 25, x1, mid + 25)), "line")
    coloured("t.sepH", cell, lambda p: rect(p, 0, mid - 25, cell + 5, mid + 25), "line")
    G.add("t.blank", cell)

    def frame(pen):
        rrect(pen, 70, -30, 850, 750, 170)
        rrect(pen, 135, 35, 785, 685, 110, hole=True)

    def tick(pen):
        pts = [(255, 355), (320, 420), (425, 312), (620, 520), (685, 455), (425, 180)]
        pen.moveTo(pts[0])
        for p in pts[1:]:
            pen.lineTo(p)
        pen.closePath()

    G.add("box.fill", 920, lambda p: rrect(p, 70, -30, 850, 750, 170), cls=None)
    G.add("box.tick", 920, tick, cls=None)
    coloured("box.off", 920, frame, "muted")
    G.add("box.on", 920, lambda p: (frame(p), tick(p)), layers=[("box.fill", "link"), ("box.tick", "white")])

    space = G.adv[g(" ")]
    G.add("space.mark", space)  # follows a bullet or quote: still at block start
    G.add("space.indent", 450)  # leading space, widened so nesting reads clearly
    return G


# --------------------------------------------------------------------------
# GSUB construction


class Lookups:
    """Thin layer over otTables: contextual rules, mark filters, single subs."""

    IGNORE_BASE, IGNORE_SKIP, IGNORE_MARKS, FILTER = 0x02, 0x04, 0x08, 0x10

    def __init__(self, order):
        self.order = order
        self.gid = {n: i for i, n in enumerate(order)}
        self.lookups, self.filters, self.cache = [], [], {}
        self.main = []  # indices of the lookups that belong to `calt`

    def _add(self, kind, subtables, flag=0, marks=None):
        lk = ot.Lookup()
        lk.LookupType, lk.LookupFlag, lk.SubTable = kind, flag, subtables
        if marks is not None:
            marks = frozenset(marks)
            if marks not in self.filters:
                self.filters.append(marks)
            lk.LookupFlag |= self.FILTER
            lk.MarkFilteringSet = self.filters.index(marks)
        lk.SubTableCount = len(subtables)
        self.lookups.append(lk)
        return len(self.lookups) - 1

    def coverage(self, glyphs):
        key = frozenset(glyphs)
        if key not in self.cache:
            assert key, "empty coverage"
            cov = ot.Coverage()
            cov.glyphs = sorted(key, key=self.gid.__getitem__)
            self.cache[key] = cov
        return self.cache[key]

    def single(self, mapping):
        """Single substitution, split by glyph-ID delta to stay compact."""
        key = ("single", frozenset(mapping.items()))
        if key in self.cache:
            return self.cache[key]
        groups = defaultdict(dict)
        for a, b in mapping.items():
            groups[self.gid[b] - self.gid[a]][a] = b
        subtables, misc = [], {}
        for group in groups.values():
            if len(group) < 8:
                misc |= group
            else:
                subtables.append(otl.buildSingleSubstSubtable(group))
        if misc:
            subtables.append(otl.buildSingleSubstSubtable(misc))
        self.cache[key] = self._add(1, subtables)
        return self.cache[key]

    def chain(self, rules, flag=0, marks=None):
        """Ordered rules; the first match wins. Each rule is

            (backtrack, input, lookahead, actions)

        where the first three are lists of glyph sets in reading order and
        actions maps an input position to a {from: to} mapping. A rule with no
        actions just consumes its input.
        """
        subtables = []
        for back, inp, ahead, actions in rules:
            st = ot.ChainContextSubst()
            st.Format = 3
            st.BacktrackCoverage = [self.coverage(s) for s in reversed(back)]
            st.InputCoverage = [self.coverage(s) for s in inp]
            st.LookAheadCoverage = [self.coverage(s) for s in ahead]
            st.BacktrackGlyphCount = len(back)
            st.InputGlyphCount = len(inp)
            st.LookAheadGlyphCount = len(ahead)
            st.SubstLookupRecord = []
            for pos, mapping in sorted(actions.items()):
                rec = ot.SubstLookupRecord()
                rec.SequenceIndex, rec.LookupListIndex = pos, self.single(mapping)
                st.SubstLookupRecord.append(rec)
            st.SubstCount = len(st.SubstLookupRecord)
            subtables.append(st)
        self.main.append(self._add(6, subtables, flag, marks))

    def reverse(self, mapping, ahead, flag=0, marks=None):
        """Right-to-left propagation: substitute when followed by `ahead`."""
        st = ot.ReverseChainSingleSubst()
        st.Format = 1
        st.Coverage = self.coverage(mapping)
        st.BacktrackCoverage, st.LookAheadCoverage = [], [self.coverage(ahead)]
        st.BacktrackGlyphCount, st.LookAheadGlyphCount = 0, 1
        st.Substitute = [mapping[n] for n in st.Coverage.glyphs]
        st.GlyphCount = len(st.Substitute)
        self.main.append(self._add(8, [st], flag, marks))

    def convert(self, mapping):
        self.main.append(self.single(mapping))


# Every token below is a zero-width mark. Suffixes on paired delimiters:
#   .o/.c/.b  can open / can close / both      .O/.C  resolved opener / closer
#   .X        closer whose opener is on a previous (re-shaped) line
EMPH = {"es": "*", "eu": "_", "ss": "*", "su": "_", "st": "~"}

TOKENS = {
    # name: the character it stands for
    "hash": "#", "hspace": " ", "hide.list": "-", "hide.sp": " ", "hide.lb": "[",
    "hide.x": "x", "hide.rb": "]", "hide.hr": "-", "fence.t": "`",
    **{f"h{n}.m": "#" for n in range(1, 7)},
    "esc.bs": "\\",
    **{f"esc.{base_name(ord(c))}": c for c in ASCII_PUNCT},
    "t1": "`", "t1.O": "`", "t1.C": "`",
    "t2": "`", "t2.O": "`", "t2.C": "`", "t2.t": "`", "t2.tO": "`", "t2.tC": "`",
    "bang": "!", "lb": "[", "rb": "]", "rbV": "]", "lp": "(", "rp": ")",
    "lb.O": "[", "lb.O2": "[", "lb.I": "[",
    "rb.O": "]", "rb.O2": "]", "rb.I": "]", "rb.X": "]",
    "lp.O": "(", "rp.C": ")",
    "lt": "<", "gt": ">", "lt.O": "<", "gt.C": ">",
    **{f"{k}.{x}": c for k, c in EMPH.items() for x in "ocbOCX"},
    "ss.t": "*", "su.t": "_", "st.t": "~", "ss.h": "*", "su.h": "_", "st.h": "~",
}  # fmt: skip

# Tokens that are only ever working state and turn back into text if unresolved.
REVERT = [
    *(n for n in TOKENS if n.startswith("esc.u")),
    "t1", "t2", "t2.t", "bang", "lb", "rb", "rbV", "lp", "rp", "lt", "gt",
    *(f"{k}.{x}" for k in EMPH for x in "ocb"), "ss.t", "su.t", "st.t",
]  # fmt: skip


def build_gsub(G, chars):
    L = Lookups(G.order)
    every = set(G.order) - {"bar"} - {n for n in G.order if ":" in n or n.startswith("bg.")}
    items = [*(chr(c) for c in chars), *EXTRA]
    text = [chr(c) for c in chars]
    in_state = {s: {g(c, s) for c in items} for s in STATES}
    plain = in_state[PLAIN]
    sub = lambda *pairs: dict(pairs)
    P = lambda s: {g(c) for c in s}  # plain glyphs of some characters
    one = lambda c, to: {g(c): to}

    # 0. Keep the line in one piece ----------------------------------------
    # While you type, Chrome re-shapes only from the last position HarfBuzz
    # reports as safe to break, and an unclosed ** looks safe until its closer
    # arrives. Matching every pair of neighbours, with no effect, marks the
    # whole line as unsafe, so each edit re-shapes all of it.
    L.chain([([every], [every], [], {})])

    # 1. Block markers -----------------------------------------------------
    # A marker only counts at the start of the line, or after another marker.
    still = {"space.mark", "space.indent", "quotebar"}
    rules = [([every - still], [P("#-*+>|` _~")], [], {})]
    for c in "-*_":  # thematic breaks: three or more, alone on the line
        for n in range(40, 2, -1):
            run = [P(c)] * n
            rules.append(([], run, [every], {}))
            rules.append(([], run, [], {0: one(c, "hr"), **{i: one(c, "hide.hr") for i in range(1, n)}}))
    for c in "`~":
        rules.append(([], [P(c)] * 3, [], {0: one(c, "fence"), 1: one(c, "fence.t"), 2: one(c, "fence.t")}))
    rules.append(([{"space.indent"}] * 4, [P("#")], [], {}))
    for n in range(6, 0, -1):
        acts = {0: one("#", f"h{n}.m"), **{i: one("#", "hash") for i in range(1, n)}, n: one(" ", "hspace")}
        rules.append(([], [P("#")] * n + [P(" ")], [], acts))
    rules.append(([], [P(">"), P(" ")], [], {0: one(">", "quotebar"), 1: one(" ", "space.mark")}))
    rules.append(([], [P(">")], [], {0: one(">", "quotebar")}))
    hide_bullet = {g(c): "hide.list" for c in "-*+"}
    for mark, box in ((" ", "box.off"), ("xX", "box.on")):
        rules.append((
            [], [P("-*+"), P(" "), P("["), P(mark), P("]"), P(" ")], [],
            {0: hide_bullet, 1: one(" ", "hide.sp"), 2: one("[", box),
             3: {g(c): "hide.x" if c != " " else "hide.sp" for c in mark},
             4: one("]", "hide.rb"), 5: one(" ", "space.mark")},
        ))  # fmt: skip
    for depth, shape in ((4, "square"), (2, "ring"), (0, "disc")):
        rules.append((
            [{"space.indent"}] * depth, [P("-*+"), P(" ")], [],
            {0: {g(c): f"bullet.{shape}" for c in "-*+"}, 1: one(" ", "space.mark")},
        ))  # fmt: skip
    for ahead in ("--", " --", ":--", " :--", ":-", " :-"):
        rules.append(([], [P("|")], [P(c) for c in ahead], {0: one("|", "t.sepL")}))
    rules.append(([], [P("|")], [], {0: one("|", "t.pipe")}))
    rules.append(([], [P(" ")], [], {0: one(" ", "space.indent")}))
    L.chain(rules)

    sep = {"t.sepL", "t.sepX", "t.sepH"}
    L.chain([
        ([sep], [P("|")], [every], {0: one("|", "t.sepX")}),
        ([sep], [P("|")], [], {0: one("|", "t.sepR")}),
        ([sep], [P("-: ")], [], {0: {g(c): "t.sepH" for c in "-: "}}),
    ])  # fmt: skip

    # The info string after ``` is muted.
    dim = {g(c): f"{base_name(ord(c))}.dim" for c in text}
    L.chain([([{"fence.t"} | set(dim.values())], [set(dim)], [], {0: dim})])

    # 2. Escapes -----------------------------------------------------------
    esc = {g(c): f"esc.{base_name(ord(c))}" for c in ASCII_PUNCT}
    L.chain([([], [P("\\"), P(ASCII_PUNCT)], [], {0: one("\\", "esc.bs"), 1: esc})])

    # 3. Code spans --------------------------------------------------------
    rules = [([], [P("`")] * n, [], {}) for n in range(12, 2, -1)]
    rules.append(([], [P("`")] * 2, [], {0: one("`", "t2"), 1: one("`", "t2.t")}))
    rules.append(([], [P("`")], [], {0: one("`", "t1")}))
    L.chain(rules)

    only_marks = L.IGNORE_BASE | L.IGNORE_SKIP
    working = {n: TOKENS[n] for n in TOKENS if n.startswith("esc.") or n in ("t1", "t2", "t2.t")}
    to_code = {g(c): g(c, CODE) for c in items} | {n: g(c, CODE) for n, c in working.items()}
    for t in ("t2", "t1"):
        L.chain([
            ([{f"{t}.O"}], [{t}], [], {0: {t: f"{t}.C"}}),
            ([], [{t}], [{t}], {0: {t: f"{t}.O"}}),
        ], only_marks, {t, f"{t}.O", f"{t}.C"})  # fmt: skip
        if t == "t2":
            L.chain([
                ([{"t2.O"}], [{"t2.t"}], [], {0: {"t2.t": "t2.tO"}}),
                ([{"t2.C"}], [{"t2.t"}], [], {0: {"t2.t": "t2.tC"}}),
            ])  # fmt: skip
        L.chain([([{"t1.O", "t2.tO"} | in_state[CODE]], [set(to_code)], [], {0: to_code})])
    L.convert({"t1.O": g("capL", CODE), "t2.O": g("capL", CODE),
               "t1.C": g("capR", CODE), "t2.C": g("capR", CODE)})  # fmt: skip

    # 4. Links and images --------------------------------------------------
    L.chain([
        ([], [P("!"), P("[")], [], {0: one("!", "bang"), 1: one("[", "lb")}),
        ([], [P("[")], [], {0: one("[", "lb")}),
        ([], [P("]"), P("(")], [], {0: one("]", "rb"), 1: one("(", "lp")}),
        ([], [P(")")], [], {0: one(")", "rp")}),
        ([], [P("<")], [P("h"), P("t"), P("t"), P("p")], {0: one("<", "lt")}),
        ([], [P(">")], [], {0: one(">", "gt")}),
    ])  # fmt: skip
    # `](` only counts if a `)` follows.
    L.chain([([], [{"rb"}], [{"lp"}, {"rp"}], {0: sub(("rb", "rbV"))})], only_marks, {"rb", "lp", "rp"})
    # Twice, so that a badge -- [![alt](src)](url) -- resolves inside out.
    for o, r in (("lb.O", "rb.O"), ("lb.O2", "rb.O2")):
        L.chain([([], [{"lb"}], [{"rbV"}], {0: {"lb": o}})], only_marks, {"lb", "rbV"})
        if o == "lb.O":
            L.chain([([], [{"bang"}, {o}], [], {0: {"bang": g("img")}, 1: {o: "lb.I"}})])
        openers = {o, "lb.I"} if o == "lb.O" else {o}
        L.chain([
            ([{o}], [{"rbV"}], [], {0: {"rbV": r}}),
            *([([{"lb.I"}], [{"rbV"}], [], {0: {"rbV": "rb.I"}})] if o == "lb.O" else []),
        ], only_marks, openers | {"rbV", r, "rb.I"})  # fmt: skip
    # Still no opener: the link began on an earlier, wrapped line -- unless its
    # bracket is right there and escaped.
    L.chain([([{"esc.u005B"}], [{"rbV"}], [], {0: {"rbV": "rb"}})], only_marks, {"esc.u005B", "rbV"})
    L.convert({"rbV": "rb.X"})
    closers = {"rb.O", "rb.O2", "rb.I", "rb.X"}
    L.chain([([closers], [{"lp"}], [], {0: {"lp": "lp.O"}})])
    L.chain([([{"lp.O"}], [{"rp"}], [], {0: {"rp": "rp.C"}})], only_marks, {"lp.O", "rp", "rp.C"})
    L.chain([
        ([{"lt.O"}], [{"gt"}], [], {0: {"gt": "gt.C"}}),
        ([], [{"lt"}], [{"gt"}], {0: {"lt": "lt.O"}}),
    ], only_marks, {"lt", "gt", "lt.O", "gt.C"})  # fmt: skip

    # Hide everything from ( to ).
    url = {c: f"{base_name(ord(c))}.url" for c in text}
    to_url = {g(c): url[c] for c in text} | {g(c, CODE): url[c] for c in text}
    to_url |= {n: url[TOKENS[n]] for n in REVERT + ["esc.bs"]}
    L.chain([([{"lp.O"} | set(url.values())], [set(to_url)], [], {0: to_url})])

    # 5. Emphasis ----------------------------------------------------------
    # CommonMark flanking: what a run can do depends on its two neighbours.
    white = P(" \u00a0") | {"space.mark", "space.indent", "hspace"}
    punct = {g(c) for c in text if unicodedata.category(c)[0] in "PS"}
    punct |= set(TOKENS) - {"hspace"} | set(url.values()) | {g("capL", CODE), g("capR", CODE)}
    other = every - white - punct
    sides = {"W": white, "P": punct, "A": other}

    def flanking(char, before, after):
        before, after = before or "W", after or "W"  # line edges act as spaces
        left = after != "W" and (after != "P" or before != "A")
        right = before != "W" and (before != "P" or after != "A")
        if char == "_":  # no intraword emphasis: snake_case stays as typed
            left, right = left and (not right or before == "P"), right and (not left or after == "P")
        return {(1, 1): "b", (1, 0): "o", (0, 1): "c", (0, 0): None}[bool(left), bool(right)]

    def tokens_for(char, n, kind):
        if n == 1:
            return ["es" if char == "*" else "eu"], [f".{kind}"]
        strong = {"*": "ss", "_": "su", "~": "st"}[char]
        if n == 2:
            return [strong, strong], [f".{kind}", ".t"]
        em = "es" if char == "*" else "eu"
        if kind == "c":  # ***x*** closes in the opposite order
            return [strong, strong, em], [".c", ".t", ".c"]
        return [em, strong, strong], [f".{kind}", f".{kind}", ".t"]

    for char, lengths in (("*", (3, 2, 1)), ("_", (3, 2, 1)), ("~", (2,))):
        rules = [([], [P(char)] * n, [], {}) for n in range(20, max(lengths), -1)]
        for n in lengths:
            # Both neighbours present first; a missing one then means line edge.
            for before, after in [*itertools.product("WPA", "WPA"), *((b, None) for b in "WPA"),
                                  *((None, a) for a in "WPA"), (None, None)]:  # fmt: skip
                kind = flanking(char, before, after)
                acts = {}
                if kind:
                    names, suffixes = tokens_for(char, n, kind)
                    acts = {i: one(char, a + b) for i, (a, b) in enumerate(zip(names, suffixes))}
                rules.append((
                    [sides[before]] if before else [], [P(char)] * n, [sides[after]] if after else [], acts,
                ))  # fmt: skip
        L.chain(rules)

    for k in EMPH:
        o, c, b, O, C = (f"{k}.{x}" for x in "ocbOC")
        L.chain([
            ([{O}], [{c, b}], [], {0: {c: C, b: C}}),
            ([], [{o, b}], [{c, b}], {0: {o: O, b: O}}),
        ], only_marks, {o, c, b, O, C})  # fmt: skip
    # A closer with no opener means the span began on an earlier line: Chrome
    # shapes each wrapped line separately. Safe to assume only for ** and ~~;
    # a lone * is too often a footnote mark.
    L.convert({f"{k}.c": f"{k}.X" for k in ("ss", "st")})
    # ss02 assumes it for every delimiter, and that unclosed openers continue
    # on the next line. Too eager in general (think **kwargs), so it is opt-in.
    wrap = L.single({f"{k}.c": f"{k}.X" for k in ("es", "eu", "su")} | {f"{k}.o": f"{k}.O" for k in EMPH})
    for k in ("ss", "su", "st"):
        L.chain([([{f"{k}.{x}" for x in "OCX"}], [{f"{k}.t"}], [], {0: {f"{k}.t": f"{k}.h"}})])

    # 6. Revert ------------------------------------------------------------
    L.convert({n: g(TOKENS[n]) for n in REVERT})

    # 7. Styles ------------------------------------------------------------
    def switch(attr):
        return {g(c, s): g(c, t) for s in NORMAL if (t := s.add(attr)) for c in items}

    codes = set().union(*(in_state[s] for s in NORMAL if s.code))

    def having(i):
        return set().union(*(in_state[s] for s in NORMAL if s[i]))

    for attr, index, opens, closes, orphans in [
        ("b", 2, {"ss.O", "su.O"}, {"ss.C", "su.C"}, {"ss.X", "su.X"}),
        ("i", 3, {"es.O", "eu.O", "lb.I"}, {"es.C", "eu.C", "rb.I"}, {"es.X", "eu.X"}),
        ("s", 5, {"st.O"}, {"st.C"}, {"st.X"}),
        ("l", 4, {"lb.O", "lb.O2"}, {"rb.O", "rb.O2"}, {"rb.X"}),
    ]:
        # Code inside **bold** keeps the code style, but must not end the bold:
        # its glyphs are in the otherwise unused "ligature" class, skipped here.
        mapping, styled = switch(attr), having(index)
        marks = opens | closes | orphans
        text_only = {a: b for a, b in mapping.items() if a not in codes}
        code_only = {a: b for a, b in mapping.items() if a in codes}
        L.chain([([opens | styled], [set(text_only)], [], {0: text_only})], L.IGNORE_SKIP, marks)
        if orphans:
            L.reverse(text_only, orphans | styled, L.IGNORE_SKIP, marks)
        if code_only:  # links do restyle code, in a second pass that sees it
            L.chain([([opens | styled], [set(code_only)], [], {0: code_only})], 0, marks)
            L.reverse(code_only, orphans | styled, 0, marks)

    # 8. Bare URLs ---------------------------------------------------------
    link = {g(c, s): g(c, s.add("l")) for s in NORMAL if not s.code and not s.link for c in items}
    linkable = [s for s in NORMAL if not s.code and not s.link]
    anyof = lambda cs, ss: {g(c, s) for c in cs for s in ss}
    linked = set(link.values())
    solid = set(link) - anyof(" \u00a0", linkable)
    trailing = anyof(".,:;!?)'\"", linkable)  # not part of the url at its end
    rules = [([], [anyof("h", linkable)], [anyof(c, linkable) for c in rest], {0: link})
             for rest in ("ttp://", "ttps://")]  # fmt: skip
    rules.append(([linked], [trailing], [solid], {0: link}))
    rules.append(([linked], [solid - trailing], [], {0: link}))
    L.chain(rules)

    # 9. Headings and tables -----------------------------------------------
    # Text first, skipping code and missing characters; then the code.
    texts = set().union(*(in_state[s] for s in NORMAL if not s.code))
    for flag, source in ((L.IGNORE_SKIP, texts), (0, codes)):
        rules = []
        for n in range(1, 7):
            block = f"h{n}"
            mapping = {g(c, s): g(c, s.to_block(block)) for s in NORMAL for c in items}
            mapping = {a: b for a, b in mapping.items() if a in source}
            mine = set().union(*(in_state[s] for s in STATES if s.block == block))
            rules.append(([{f"{block}.m"} | mine], [source], [], {0: mapping}))
        L.chain(rules, flag, {f"h{n}.m" for n in range(1, 7)})

    # Table rows are monospaced and hidden syntax keeps its width, so columns
    # that line up in the source line up when rendered.
    pipes = {g("|", s): "t.pipe" for s in NORMAL}
    cells = {g(c, s): g(c, s.to_block("t")) for s in NORMAL for c in items} | pipes
    cells |= {n: "t.blank" for n in [*TOKENS, *url.values()] if n not in REVERT}
    row = {"t.pipe", "t.blank"}.union(*(in_state[s] for s in STATES if s.block == "t"))
    in_text = {a: b for a, b in cells.items() if a not in codes}
    in_code = {a: b for a, b in cells.items() if a in codes}
    L.chain([([row], [set(in_text)], [], {0: in_text})], L.IGNORE_SKIP)
    L.chain([([row], [set(in_code)], [], {0: in_code})])

    # ss01: show the hidden syntax, muted ----------------------------------
    shown = {u: f"{base_name(ord(c))}.dim" for c, u in url.items()}
    # Bullets, boxes, rules and fences stay drawn, so their leftovers stay hidden.
    shown |= {n: f"{base_name(ord(c))}.dim" for n, c in TOKENS.items()
              if n not in REVERT and not n.startswith(("hide.", "fence."))}
    shown |= {g(cap, s): f"{base_name(ord('`'))}.dim"
              for cap in ("capL", "capR") for s in STATES if s.code and s.block != "t"}
    reveal = L.single(shown)
    return L, reveal, wrap


def make_layout_table(cls, tag, features, lookups):
    """GSUB/GPOS with the same features for every script."""
    table = getattr(ot, tag)()
    table.Version = 0x00010000
    records = []
    for ftag, indices, name_id in sorted(features, key=lambda f: f[0]):
        rec = ot.FeatureRecord()
        rec.FeatureTag, rec.Feature = ftag, ot.Feature()
        rec.Feature.FeatureParams = None
        if name_id:
            params = ot.FeatureParamsStylisticSet()
            params.Version, params.UINameID = 0, name_id
            rec.Feature.FeatureParams = params
        rec.Feature.LookupListIndex = sorted(set(indices))
        rec.Feature.LookupCount = len(rec.Feature.LookupListIndex)
        records.append(rec)
    table.FeatureList = ot.FeatureList()
    table.FeatureList.FeatureRecord = records
    table.FeatureList.FeatureCount = len(records)
    table.ScriptList = ot.ScriptList()
    table.ScriptList.ScriptRecord = []
    for script in ("DFLT", "latn"):
        lang = ot.DefaultLangSys()
        lang.ReqFeatureIndex, lang.LookupOrder = 0xFFFF, None
        lang.FeatureIndex = list(range(len(records)))
        lang.FeatureCount = len(records)
        rec = ot.ScriptRecord()
        rec.ScriptTag, rec.Script = script, ot.Script()
        rec.Script.DefaultLangSys = lang
        rec.Script.LangSysRecord, rec.Script.LangSysCount = [], 0
        table.ScriptList.ScriptRecord.append(rec)
    table.ScriptList.ScriptCount = 2
    table.LookupList = ot.LookupList()
    table.LookupList.Lookup, table.LookupList.LookupCount = lookups, len(lookups)
    wrapper = newTable(tag)
    wrapper.table = table
    return wrapper


def build_kerning(G, faces, chars):
    """Class kerning for each proportional face, scaled for each heading size."""
    gid = {n: i for i, n in enumerate(G.order)}
    pairs = {f: kerning(faces[f], chars) for f in ("R", "B", "I", "BI", "H", "HI")}
    groups = defaultdict(list)
    for s in STATES:
        if not s.code and s.block != "t":
            groups[s.face, s.scale].append(s)
    subtables = []
    for (face, scale), states in groups.items():
        kern = pairs[face]
        firsts, seconds = sorted({a for a, _ in kern}), sorted({b for _, b in kern})
        rows, cols = defaultdict(list), defaultdict(list)
        for a in firsts:
            rows[tuple(kern.get((a, b), 0) for b in seconds)].append(a)
        for b in seconds:
            cols[tuple(kern.get((a, b), 0) for a in firsts)].append(b)
        expand = lambda cps: tuple(f"{base_name(c)}.{s.name}" for s in states for c in cps)
        classes = {}
        for left in rows.values():
            for right in cols.values():
                value = round(kern.get((left[0], right[0]), 0) * scale)
                if value:
                    classes[expand(left), expand(right)] = (otl.buildValue({"XAdvance": value}), None)
        subtables.append(otl.buildPairPosClassesSubtable(classes, gid))
    lookup = ot.Lookup()
    lookup.LookupType, lookup.LookupFlag = 2, Lookups.IGNORE_MARKS
    lookup.SubTable, lookup.SubTableCount = subtables, len(subtables)
    return lookup


# --------------------------------------------------------------------------


def main():
    log = lambda *a: print(*a, file=sys.stderr)
    log("loading sources")
    faces = load_faces()
    inter = faces["R"].getBestCmap()
    chars = [c for c in CHARSET if c in inter]
    log("drawing glyphs")
    G = build_glyphs(faces, chars)
    for name in TOKENS:
        G.add(name, 0, cls=G.MARK)
    log(f"  {len(G.order)} glyphs, {len(STATES)} states, {len(chars)} characters")
    assert len(G.order) < 65535

    fb = FontBuilder(UPM, isTTF=True)
    fb.setupGlyphOrder(G.order)
    fb.setupCharacterMap({c: g(chr(c)) for c in chars})
    fb.setupGlyf(G.glyf, calcGlyphBounds=True)
    glyf = fb.font["glyf"]
    fb.setupHorizontalMetrics({n: (G.adv[n], getattr(glyf[n], "xMin", 0)) for n in G.order})
    fb.setupHorizontalHeader(ascent=ASCENT, descent=DESCENT)
    copyright = " ".join(
        (SRC / f).read_text().splitlines()[0] + "." for f in ("Inter-OFL.txt", "JetBrainsMono-OFL.txt")
    )
    fb.setupNameTable({
        "copyright": copyright, "familyName": FAMILY, "styleName": "Regular",
        "uniqueFontIdentifier": f"{FAMILY}-{VERSION}", "fullName": FAMILY,
        "psName": f"{FAMILY}-Regular", "version": f"Version {VERSION}",
        "description": "Renders Markdown using OpenType substitution. Built from Inter and JetBrains Mono.",
        "licenseDescription": "Licensed under the SIL Open Font License, Version 1.1.",
        "licenseInfoURL": "https://openfontlicense.org",
    })  # fmt: skip
    src = faces["R"]["OS/2"]
    fb.setupOS2(
        sTypoAscender=ASCENT, sTypoDescender=DESCENT, sTypoLineGap=0,
        usWinAscent=ASCENT + 25, usWinDescent=-DESCENT + 25,
        version=4, sxHeight=src.sxHeight, sCapHeight=src.sCapHeight, fsSelection=0x40 | 0x80, fsType=0,
        usMaxContext=46, yStrikeoutPosition=280, yStrikeoutSize=60,
    )  # fmt: skip
    fb.setupPost(keepGlyphNames=False, underlinePosition=-120, underlineThickness=60)

    log("compiling the parser")
    L, reveal, wrap = build_gsub(G, chars)
    label = lambda text: fb.font["name"].addMultilingualName({"en": text}, ttFont=fb.font)
    features = [
        ("calt", L.main, None),
        ("ss01", [reveal], label("Show Markdown syntax")),
        ("ss02", [wrap], label("Styles continue across wrapped lines")),
    ]
    fb.font["GSUB"] = make_layout_table(ot, "GSUB", features, L.lookups)
    log(f"  {len(L.main)} passes, {len(L.lookups)} lookups")
    log("kerning")
    fb.font["GPOS"] = make_layout_table(ot, "GPOS", [("kern", [0], None)], [build_kerning(G, faces, chars)])

    gdef = ot.GDEF()
    gdef.Version = 0x00010002
    gdef.GlyphClassDef = ot.GlyphClassDef()
    gdef.GlyphClassDef.classDefs = G.cls
    gdef.AttachList = gdef.LigCaretList = gdef.MarkAttachClassDef = None
    sets = ot.MarkGlyphSetsDef()
    sets.MarkSetTableFormat = 1
    sets.Coverage = [L.coverage(s) for s in L.filters]
    sets.MarkSetCount = len(sets.Coverage)
    gdef.MarkGlyphSetsDef = sets
    fb.font["GDEF"] = newTable("GDEF")
    fb.font["GDEF"].table = gdef

    fb.font["COLR"] = buildCOLR(G.colr, version=0, glyphMap=fb.font.getReverseGlyphMap())
    unit = lambda rgba: tuple(v / 255 for v in rgba)
    fb.font["CPAL"] = buildCPAL(
        [[unit(c[0]) for c in COLORS.values()], [unit(c[1]) for c in COLORS.values()]],
        paletteTypes=[1, 2],  # usable on light / dark backgrounds
    )
    gasp = fb.font["gasp"] = newTable("gasp")
    gasp.version, gasp.gaspRange = 1, {0xFFFF: 0x000F}

    log("saving")
    OUT.mkdir(exist_ok=True)
    (ROOT / "build").mkdir(exist_ok=True)
    (ROOT / "build" / "glyphs.txt").write_text("\n".join(G.order))
    fb.save(OUT / "Marker.ttf")
    web = TTFont(OUT / "Marker.ttf")
    web.flavor = "woff2"
    web.save(OUT / "Marker.woff2")
    for f in ("Marker.ttf", "Marker.woff2"):
        log(f"  dist/{f}: {(OUT / f).stat().st_size / 1024:.0f} KB")


if __name__ == "__main__":
    main()
