# Marker

A font that renders Markdown. Set `font-family: Marker` on any text, even a
plain `<textarea>`, and the Markdown in it looks rendered. There is no
JavaScript, and the text itself never changes.

Open `demo/index.html` to try it.

## Use it

```css
@font-face { font-family: Marker; src: url(Marker.woff2) format("woff2"); }

.markdown {
  font: 16px/1.6 Marker, sans-serif;  /* 1.6 keeps table and quote lines joined */
  white-space: pre;                   /* the font needs the real line breaks */
  text-rendering: geometricPrecision; /* keeps tables aligned at odd font sizes */
}
```

| Setting                             | Effect                                          |
|-------------------------------------|-------------------------------------------------|
| `font-feature-settings: "calt" 0`   | Raw source, nothing rendered                    |
| `font-feature-settings: "ss01"`     | Rendered, with the syntax still visible in grey |
| `font-feature-settings: "ss02"`     | Better guesses for wrapped text, see Limits     |
| `font-palette: dark`                | Colours for dark backgrounds                    |

## What it supports

Headings 1-6, bold, italic, strikethrough, inline code, links, images (as an
icon and alt text), bare URLs, bullets with three nesting levels, task lists,
block quotes, rules, tables, code fence lines and backslash escapes. Emphasis
follows CommonMark's flanking rules, so `snake_case` and `5 * 3 * 2` are left
alone.

## Limits

A font sees one line at a time and can only swap glyphs. So:

- **Code blocks:** the ``` lines are styled, but the lines between them can't
  know they are inside a block and are treated as normal Markdown.
- **Wrapped lines in Chrome:** Chrome shapes each wrapped line separately, so a
  style that started on an earlier line is lost. `ss02` repairs emphasis that
  spans two lines, but not longer spans, wrapped headings, wrapped code or the
  first line of a wrapped link. Firefox has no such problem.
- **Tables:** columns line up only if they line up in the source.
- **Emoji and other scripts:** browsers split the text there, which can
  interrupt a style. The font covers Latin only.
- **Links** look like links but can't be clicked.
- Rules and code fence bands are always 32em wide.

## How it works

It is a parser made of OpenType substitution rules, run by the text engine
every app already has. The docstring in `build.py` walks through the passes.

## Build

```sh
uv run build.py                      # writes dist/Marker.ttf and .woff2
uv run pytest                        # shapes Markdown and checks the result
uv run tests/screenshot.py OUTDIR    # needs: uv run playwright install chromium
```

To add characters, extend `CHARSET` in `build.py`. Each one costs 98 glyphs out
of a maximum of 65,535; the font currently uses about 39,000.

## Promo video

`promo/` holds the launch video as code. `script.js` has every word, colour and
timing; open `promo/index.html` to preview it (space plays, the slider scrubs).

```sh
uv run promo/render.py               # writes promo/marker-promo.mp4, needs ffmpeg
uv run promo/render.py --stills 18.4 # just that moment, to build/promo/
```

## Licence

The font is built from [Inter](https://github.com/rsms/inter) and
[JetBrains Mono](https://github.com/JetBrains/JetBrainsMono), and like them is
under the SIL Open Font License (`dist/OFL.txt`).
