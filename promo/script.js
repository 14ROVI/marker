// The whole video, as data. Times are seconds; the stage is 1920x1080.
// Music runs at 120 bpm, so a beat is 0.5 s and scenes change on the bar.
//
// `keys` is a list of [time, text]. Between two entries the difference is typed
// (or deleted) one character at a time, landing exactly on the second time.
// Add "paste" as a third value to make it appear all at once.
// `marks` sweeps a highlighter behind a piece of text once it has rendered.

const C = {
  violet: "#5b2bff", lime: "#d8ff3e", orange: "#ff6433", cream: "#fff6e6", ink: "#16110d",
};

const VIDEO = {
  duration: 29.5,
  scenes: [
    { // ---------------------------------------------------------------- hook
      start: 0, bg: C.violet,
      items: [
        { type: "text", x: 130, y: 135, size: 208, color: C.cream, lineHeight: 1.28,
          keys: [
            [0, "My font"],
            [0.95, "My font renders"],
            [1.75, "My font renders\n**Markdown*"],
            [2.0, "My font renders\n**Markdown**"],
            [2.7, "My font renders\n**Markdown** as I\n*type"],
            [2.85, "My font renders\n**Markdown** as I\n*type*"],
            [3.05, "My font renders\n**Markdown** as I\n*type* it."],
          ],
          marks: [
            { text: "Markdown", at: 2.0, color: C.lime, ink: C.ink, sparks: true },
          ] },
      ],
    },
    { // --------------------------------------------------------------- notes
      start: 4, bg: C.lime,
      items: [
        { type: "label", x: 130, y: 96, text: "Notes", at: 4.0, bg: C.ink, color: C.lime },
        { type: "text", x: 130, y: 262, size: 128, color: C.ink, palette: "--on-lime",
          keys: [
            [4.15, ""],
            [4.9, "# Launch day"],
            [5.05, "# Launch day\n"],
            [5.5, "# Launch day\n- [x] "],
            [6.1, "# Launch day\n- [x] Make a **font*"],
            [6.25, "# Launch day\n- [x] Make a **font**"],
            [6.35, "# Launch day\n- [x] Make a **font**\n"],
            [6.75, "# Launch day\n- [x] Make a **font**\n- [ ] "],
            [7.25, "# Launch day\n- [x] Make a **font**\n- [ ] Get some *sleep*"],
          ],
          marks: [
            { text: "Launch day", at: 5.0, color: C.violet, ink: C.cream },
          ] },
      ],
    },
    { // ---------------------------------------------------------------- chat
      start: 8, bg: C.orange,
      items: [
        { type: "label", x: 130, y: 96, text: "Chats", at: 8.0, bg: C.ink, color: C.cream },
        { type: "bubble", side: "left", y: 232, size: 104, at: 8.15, bg: C.cream, color: C.ink,
          text: "wait, which editor is this?" },
        { type: "bubble", side: "right", y: 480, size: 104, at: 8.5, bg: C.ink, color: C.cream, palette: "--on-ink",
          keys: [
            [8.55, ""],
            [9.3, "it's ~~an editor~"],
            [9.5, "it's ~~an editor~~"],
            [9.85, "it's ~~an editor~~ a **font*"],
            [10.0, "it's ~~an editor~~ a **font**"],
          ],
          marks: [{ text: "font", at: 10.0, color: C.lime, ink: C.ink, sparks: true, pad: 0.1 }] },
        { type: "bubble", side: "left", y: 728, size: 104, at: 10.5, bg: C.cream, color: C.ink, palette: "--on-cream",
          text: "`a what`" },
      ],
    },
    { // -------------------------------------------------------------- tables
      start: 12, bg: C.cream,
      items: [
        { type: "label", x: 130, y: 96, text: "Tables", at: 12.0, bg: C.ink, color: C.cream },
        { type: "text", x: 80, y: 205, size: 98, color: C.ink, palette: "--on-cream",
          keys: (() => {
            const rows = [
              "| What you need      | How many |",
              "|--------------------|----------|",
              "| Plugins            |  **0**   |",
              "| Lines of code      |  **0**   |",
              "| Fonts              |  **1**   |",
            ];
            const upTo = (n, extra = "") => rows.slice(0, n).join("\n") + extra;
            return [
              [12.15, ""], [12.6, upTo(1)], [12.65, upTo(1, "\n")], [12.95, upTo(2)],
              [13.0, upTo(2, "\n")], [13.5, upTo(3)], [13.55, upTo(3, "\n")], [14.0, upTo(4)],
              [14.3, upTo(4, "\n")], [15.0, upTo(5)],
            ];
          })(),
          marks: [
            { text: "1", at: 15.0, color: C.orange, ink: C.ink, sparks: true, pad: 0.55 },
          ] },
      ],
    },
    { // ---------------------------------------------------- the font swap
      start: 16, bg: C.ink,
      // From the drop the background turns lime.
      flips: [[18.0, C.lime]],
      items: [
        { type: "text", x: 130, y: 62, size: 104, color: C.cream, plain: true, colorFlips: [[18.0, C.ink]],
          keys: [
            [16.0, "font-family: Inter"],
            [16.45, "font-family: Inter"],
            [16.8, "font-family: "],
            [17.5, "font-family: Marke"],
            [18.0, "font-family: Marker"],
            [20.0, "font-family: Inter"],
            [20.25, "font-family: Marker"],
            [20.5, "font-family: Inter"],
            [20.75, "font-family: Marker"],
          ],
          marks: [{ text: "Marker", at: 18.0, color: C.violet, ink: C.cream, sparks: true }] },
        { type: "sheet", x: 130, y: 246, w: 1660, h: 900, size: 70, bg: C.cream, color: C.ink, palette: "--on-cream",
          // The same text node throughout: only its font-family changes.
          rendered: [[18.0, true], [20.0, false], [20.25, true], [20.5, false], [20.75, true]],
          text: [
            "# It's all *plain text*",
            "Some **bold**, some *italic*, some `code()`.",
            "[Links](https://a.very/long/url) stay tidy.",
            "- [x] No plugins",
            "- [x] No preview pane",
            "> No **JavaScript** either.",
          ].join("\n") },
      ],
    },
    { // -------------------------------------------------------- copy, paste
      start: 22, bg: C.orange,
      items: [
        { type: "text", x: 130, y: 110, size: 108, color: C.ink,
          keys: [
            [22.1, ""],
            [22.5, "Copy it"],
            [24.05, "Copy it"],
            [24.45, "Copy it, it's **still Markdown*"],
            [24.5, "Copy it, it's **still Markdown**"],
          ],
          marks: [{ text: "still Markdown", at: 24.5, color: C.lime, ink: C.ink, sparks: true, pad: 0.1 }] },
        { type: "card", x: 130, y: 390, w: 800, h: 500, size: 68, at: 22.1, title: "In Marker",
          bg: C.cream, color: C.ink, palette: "--on-cream", select: [22.6, 23.25],
          text: "# To do\n- [x] Make a **font**\n- [ ] Tell *everyone*" },
        { type: "card", x: 990, y: 390, w: 800, h: 500, size: 68, at: 22.25, title: "Anywhere else",
          bg: C.ink, color: C.cream, plain: true,
          keys: [[22, ""], [24.0, "# To do\n- [x] Make a **font**\n- [ ] Tell *everyone*", "paste"]] },
        { type: "label", x: 420, y: 850, text: "Copied", at: 23.4, bg: C.ink, color: C.lime },
        { type: "cursor", clicks: [23.4, 24.0],
          path: [[22.2, 700, 1120], [22.6, 200, 510], [23.25, 720, 800], [23.5, 720, 800], [23.95, 1640, 790]] },
      ],
    },
    { // ------------------------------------------------------------ end card
      start: 26, bg: C.violet,
      items: [
        { type: "squiggle", y: 0, at: 26.1, color: C.lime, speed: 1.1 },
        { type: "squiggle", y: 1080, at: 26.3, color: C.orange, speed: -0.9 },
        { type: "text", center: true, y: 190, size: 190, color: C.cream, lineHeight: 1.7,
          keys: [[26.1, ""], [26.5, "# Marke"], [26.75, "# Marker"]] },
        { type: "text", center: true, y: 540, size: 76, color: C.cream, at: 27.0, caret: false,
          keys: [[27.0, "The font that renders **Markdown**."]],
          marks: [{ text: "Markdown", at: 27.25, color: C.lime, ink: C.ink, pad: 0.06 }] },
        // Swap this line for your link once there is one.
        { type: "pill", y: 720, size: 84, at: 27.5, bg: C.cream, color: C.ink,
          keys: [[27.6, ""], [28.5, "font-family: Marker;"]] },
      ],
    },
  ],
};
