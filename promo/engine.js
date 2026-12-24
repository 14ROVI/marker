// Draws VIDEO (script.js) at any moment: seek(t) is a pure function of time,
// so frames can be rendered in any order and always come out the same.

const NS = "http://www.w3.org/2000/svg";
const stage = document.getElementById("stage");
const clamp = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x));
const outCubic = x => 1 - (1 - clamp(x)) ** 3;
const inOut = x => (x = clamp(x), x < .5 ? 4 * x ** 3 : 1 - (2 - 2 * x) ** 3 / 2);
const spring = x => x <= 0 ? 0 : 1 - Math.exp(-7.5 * x) * Math.cos(11 * x);  // overshoots a little
const noise = n => { const s = Math.sin(n * 127.1 + 311.7) * 43758.5453; return s - Math.floor(s); };
const last = (list, t) => list.filter(e => e[0] <= t).at(-1);

const el = (parent, cls, css = {}) => {
  const e = parent.appendChild(document.createElement("div"));
  e.className = cls;
  Object.assign(e.style, css);
  return e;
};
const svg = (parent, tag, attrs = {}) => {
  const e = parent.appendChild(document.createElementNS(NS, tag));
  for (const k in attrs) e.setAttribute(k, attrs[k]);
  return e;
};

// --- typing ---------------------------------------------------------------

// Expand keyframes into one [time, text] step per keystroke.
function keystrokes(keys) {
  const steps = [keys[0]];
  for (let k = 1; k < keys.length; k++) {
    const [t0, a] = keys[k - 1], [t1, b, paste] = keys[k];
    const typing = b.startsWith(a), deleting = a.startsWith(b);
    const n = Math.abs(b.length - a.length);
    if (paste || (!typing && !deleting)) { steps.push([t1, b, "cut"]); continue; }
    for (let i = 1; i <= n; i++) {
      const jitter = i === n ? 0 : (noise(k * 53 + i) - .5) * .7;
      const text = typing ? b.slice(0, a.length + i) : a.slice(0, a.length - i);
      steps.push([t0 + (t1 - t0) * (i + jitter) / n, text, "key"]);
    }
  }
  return steps;
}

// --- items ----------------------------------------------------------------

// A text block with a caret and highlighter marks. Returns update(t).
function textBlock(box, item) {
  const size = item.size;
  const t = el(box, "t" + (item.plain ? " plain" : ""), { fontSize: size + "px" });
  if (item.lineHeight) t.style.lineHeight = item.lineHeight;
  if (item.palette) t.style.fontPalette = item.palette;
  const fx = svg(t, "svg", { class: "fx" });
  const words = el(t, "words", { position: "relative" });
  const node = words.appendChild(document.createTextNode(""));
  const caret = item.keys && item.caret !== false ? el(t, "caret") : null;
  const steps = item.keys ? keystrokes(item.keys) : [[0, item.text]];
  const marks = (item.marks || []).map(m => ({
    ...m,
    stroke: svg(fx, "path", { fill: m.color }),
    sparks: m.sparks ? svg(fx, "path", { stroke: m.color, "stroke-width": size * .07, "stroke-linecap": "round", fill: "none" }) : null,
  }));

  // Bounds of characters [a, b) relative to the block, undoing any scaling.
  const range = document.createRange();
  const bounds = (a, b) => {
    range.setStart(node, a); range.setEnd(node, b);
    const o = t.getBoundingClientRect(), k = o.width / t.offsetWidth || 1;
    const r = [...range.getClientRects()].filter(r => r.width > 0);
    const q = r.length ? r : [range.getBoundingClientRect()];
    const x0 = Math.min(...q.map(r => r.left)), x1 = Math.max(...q.map(r => r.right));
    return { x: (x0 - o.left) / k, w: (x1 - x0) / k, y: (q[0].top - o.top) / k, h: q[0].height / k };
  };

  return time => {
    const step = last(steps, time);
    const text = step ? step[1] : "";
    if (node.data !== text) node.data = text;
    const heading = text.slice(text.lastIndexOf("\n") + 1).startsWith("# ");
    const lh = parseFloat(getComputedStyle(t).lineHeight);
    if (!text) t.style.minHeight = lh + "px";

    if (caret) {
      const lines = text.split("\n").length - 1;
      const line = text.slice(text.lastIndexOf("\n") + 1);
      const x = line ? (b => b.x + b.w)(bounds(text.length - line.length, text.length)) : 0;
      const h = size * (heading ? 1.5 : .98);
      const idle = time - (step ? step[0] : 0);
      Object.assign(caret.style, {
        left: x + size * .05 + "px", top: lh * lines + (lh - h) / 2 - (heading ? size * .26 : 0) + "px",
        width: size * .055 + "px", height: h + "px",
        background: "currentColor", opacity: idle > .4 && (idle - .4) % 1 > .5 ? 0 : 1,
      });
    }

    for (const m of marks) {
      const at = text.lastIndexOf(m.text), p = outCubic((time - m.at) / .32);
      const on = time >= m.at && at >= 0;
      m.stroke.style.display = on ? "" : "none";
      if (m.sparks) m.sparks.style.display = "none";
      const key = m.ink;
      if (!on) continue;
      const b = bounds(at, at + m.text.length);
      const inHeading = text.slice(text.lastIndexOf("\n", at) + 1).startsWith("# ");
      const big = inHeading ? 1.6 : 1;
      const pad = size * (m.pad ?? .13) * big, mid = b.y + b.h / 2 - (inHeading ? size * .22 : 0);
      const top = mid - size * .56 * big, bot = mid + size * .56 * big;
      const x0 = b.x - pad, x1 = b.x + b.w + pad, x = x0 + (x1 - x0) * p, s = size * .05 * big;
      // A chisel-tip stroke: slanted ends, slightly uneven edges.
      m.stroke.setAttribute("d",
        `M${x0 + s} ${top + s * .7} Q${(x0 + x) / 2} ${top - s * .5} ${x + s} ${top + s * .2}` +
        `L${x - s} ${bot - s * .5} Q${(x0 + x) / 2} ${bot + s * .6} ${x0 - s} ${bot}Z`);
      if (caret && text.endsWith(m.text) && p > .95) caret.style.background = m.ink;  // stay visible on the mark
      let n = 0;
      while (n < m.text.length && bounds(at, at + n + 1).w + b.x <= x) n++;
      if (n) {
        const r = new StaticRange({ startContainer: node, startOffset: at, endContainer: node, endOffset: at + n });
        (inks[key] ||= []).push(r);
      }
      const q = (time - m.at) / .5;
      if (m.sparks && q > .03 && q < 1) {
        const cx = (x0 + x1) / 2, cy = mid, rx = (x1 - x0) / 2, ry = (bot - top) / 2;
        let d = "";
        for (const a of [-160, -128, -96, -64, -32, 20, 48, 132, 160].map(a => a * Math.PI / 180)) {
          const ux = Math.cos(a), uy = Math.sin(a);
          const from = size * (.12 + .5 * outCubic(q)), to = size * (.12 + .62 * outCubic(q * 1.6));
          const ex = cx + rx * Math.sign(ux) * Math.min(1, Math.abs(ux) * 1.2), ey = cy + ry * Math.sign(uy);
          d += `M${ex + ux * from} ${ey + uy * from}L${ex + ux * Math.max(from, to)} ${ey + uy * Math.max(from, to)}`;
        }
        m.sparks.style.display = "";
        m.sparks.setAttribute("stroke-width", size * .07 * (1 - clamp((q - .55) / .45)));
        m.sparks.setAttribute("d", d);
      }
    }
  };
}

const hits = item => (item.marks || []).map(m => m.at);
const punch = (times, t, amount = .035) =>  // a quick scale kick on each hit
  1 + amount * times.reduce((s, a) => s + (t >= a ? Math.exp(-(t - a) * 11) : 0), 0);

const ITEMS = {
  text(scene, item) {
    const box = el(scene, "item", { top: item.y + "px", color: item.color });
    if (item.center) Object.assign(box.style, { left: 0, width: "1920px", display: "flex", justifyContent: "center" });
    else Object.assign(box.style, { left: item.x + "px", transformOrigin: "0 50%" });
    const update = textBlock(box, item);
    return t => {
      const k = item.at ? spring((t - item.at) * 1.3) : 1;
      box.style.opacity = item.at && t < item.at ? 0 : 1;
      box.style.transform = `translateY(${(1 - k) * 60}px) scale(${punch(hits(item), t)})`;
      const flip = last(item.colorFlips || [], t);
      box.style.color = flip ? flip[1] : item.color;
      update(t);
    };
  },
  label(scene, item) {
    const box = el(scene, "item label", { left: item.x + "px", top: item.y + "px", background: item.bg, color: item.color });
    box.textContent = item.text;
    return t => { box.style.transform = `rotate(-2deg) scale(${Math.max(0, spring((t - item.at) * 1.5))})`; };
  },
  bubble(scene, item) {
    const left = item.side === "left";
    const box = el(scene, "item bubble", {
      top: item.y + "px", [item.side]: "130px", background: item.bg, color: item.color, fontSize: item.size + "px",
      transformOrigin: left ? "0 100%" : "100% 100%", [left ? "borderBottomLeftRadius" : "borderBottomRightRadius"]: ".12em",
    });
    const update = textBlock(box, item);
    return t => {
      box.style.transform = `scale(${Math.max(0, spring((t - item.at) * 1.4)) * punch(hits(item), t)})`;
      update(t);
    };
  },
  sheet(scene, item) {
    const box = el(scene, "item sheet", {
      left: item.x + "px", top: item.y + "px", width: item.w + "px", height: item.h + "px",
      background: item.bg, color: item.color, transformOrigin: "50% 30%",
    });
    const update = textBlock(box, item), t0 = item.rendered[0][0];
    const text = box.querySelector(".t"), start = item.rendered[0][0] - 2;
    return t => {
      const on = last(item.rendered, t)?.[1];
      text.style.fontFamily = on ? "Marker" : "Plain";
      const squeeze = .012 * inOut((t - t0 + .5) / .5) * (t < t0);  // breathe in before the drop
      box.style.transform = `translateY(${(1 - spring((t - start) * 1.1)) * 500}px) ` +
        `scale(${punch([t0], t, .05) * punch(item.rendered.slice(1).map(r => r[0]), t, .012) - squeeze})`;
      update(t);
    };
  },
  card(scene, item) {
    const box = el(scene, "item card", {
      left: item.x + "px", top: item.y + "px", width: item.w + "px", height: item.h + "px", background: item.bg, color: item.color,
    });
    el(box, "title").textContent = item.title;
    const update = textBlock(box, item), node = box.querySelector(".words").firstChild;
    return t => {
      box.style.transform = `translateY(${(1 - spring((t - item.at) * 1.2)) * 720}px)`;
      update(t);
      if (!item.select) return;
      const n = Math.round(node.length * clamp((t - item.select[0]) / (item.select[1] - item.select[0])));
      if (n) selection = new StaticRange({ startContainer: node, startOffset: 0, endContainer: node, endOffset: n });
    };
  },
  cursor(scene, item) {
    const s = svg(scene, "svg", { class: "fx" });
    const arrow = svg(s, "path", { d: "M0 0 L0 74 L18 58 L31 88 L45 82 L32 53 L56 52 Z", fill: C.ink, stroke: C.cream, "stroke-width": 7, "stroke-linejoin": "round" });
    return t => {
      let [, x, y] = last(item.path, t) || item.path[0];
      const next = item.path.find(p => p[0] > t), prev = last(item.path, t);
      if (next && prev) {
        const p = inOut((t - prev[0]) / (next[0] - prev[0]));
        x += (next[1] - x) * p; y += (next[2] - y) * p;
      }
      arrow.setAttribute("transform", `translate(${x} ${y}) scale(${1.1 / punch(item.clicks, t, .3)})`);
    };
  },
  squiggle(scene, item) {  // a felt-tip wave along the top or bottom edge
    const s = svg(scene, "svg", { class: "fx" });
    const line = svg(s, "path", { stroke: item.color, "stroke-width": 64, "stroke-linecap": "round", "stroke-linejoin": "round", fill: "none" });
    return t => {
      const reach = 2100 * inOut((t - item.at) / .9), dir = Math.sign(item.speed);
      const points = [];
      for (let d = 0; d <= reach; d += 12) {
        const x = dir > 0 ? d - 90 : 2010 - d;
        points.push(`${x} ${(item.y + 62 * Math.sin(x / 92 + t * item.speed * 2.2) + (item.y ? -14 : 14)).toFixed(1)}`);
      }
      line.setAttribute("d", reach > 0 ? "M" + points.join("L") : "");
    };
  },
  pill(scene, item) {
    const final = item.keys.at(-1)[1];
    const wrap = el(scene, "item", { left: 0, width: "1920px", top: item.y + "px", display: "flex", justifyContent: "center" });
    const box = el(wrap, "pill", { background: item.bg, color: item.color, padding: `${item.size * .1}px ${item.size * .8}px` });
    const ghost = el(box, "t plain", { fontSize: item.size + "px", height: 0, visibility: "hidden" });
    ghost.textContent = final;  // holds the final width while the text is typed
    const update = textBlock(box, { ...item, plain: true });
    return t => {
      box.style.transform = `scale(${Math.max(0, spring((t - item.at) * 1.4))})`;
      update(t);
    };
  },
};

// --- scenes ---------------------------------------------------------------

const WIPE = .55;  // seconds; ends as the next scene starts
const scenes = VIDEO.scenes.map((s, i) => {
  const box = el(stage, "scene");
  return { ...s, end: VIDEO.scenes[i + 1]?.start ?? VIDEO.duration + 1, box, updates: s.items.map(item => ITEMS[item.type](box, item)) };
});

// The transition: one marker stroke scribbled over the whole frame.
const wipe = svg(stage, "svg", { id: "wipe", viewBox: "0 0 1920 1080", width: 1920, height: 1080 });
const scribble = svg(wipe, "path", {
  d: "M-260 40 L1810 30 L110 180 L1810 330 L110 480 L1810 630 L110 780 L1810 930 L110 1080 L2150 1150",
  fill: "none", "stroke-width": 420, "stroke-linecap": "round", "stroke-linejoin": "round", pathLength: 1,
});

let selection = null;  // text being selected with the cursor
let inks = {};  // text colour -> ranges sitting on a highlighter mark
const inkStyle = document.head.appendChild(document.createElement("style"));
const inkNames = Object.fromEntries(Object.values(C).map((c, i) => [c, `ink${i}`]));
inkStyle.textContent = Object.entries(inkNames).map(([c, n]) => `::highlight(${n}) { color: ${c}; }`).join("\n") +
  "::highlight(selection) { background-color: #5b2bff55; }";

function seek(t) {
  inks = {}; selection = null;
  for (const s of scenes) {
    const on = t >= s.start && t < s.end;
    s.box.style.display = on ? "" : "none";
    if (!on) continue;
    s.box.style.background = last(s.flips || [], t)?.[1] ?? s.bg;
    for (const update of s.updates) update(t);
  }
  CSS.highlights.clear();
  for (const [color, ranges] of Object.entries(inks)) CSS.highlights.set(inkNames[color], new Highlight(...ranges));

  if (selection) CSS.highlights.set("selection", new Highlight(selection));

  const next = scenes.find(s => s.start > t);
  const p = next ? (t - next.start + WIPE) / WIPE : 0;
  wipe.style.display = p > 0 ? "" : "none";
  if (p > 0) {
    scribble.setAttribute("stroke", next.bg);
    scribble.setAttribute("stroke-dasharray", `${.25 * p + .75 * inOut(p)} 2`);
  }
}

// Everything the soundtrack needs to hit.
function soundCues() {
  const cues = { duration: VIDEO.duration, keys: [], hits: [], cuts: [], pops: [], wipes: VIDEO.scenes.slice(1).map(s => s.start) };
  for (const item of VIDEO.scenes.flatMap(s => s.items)) {
    for (const [t, text, kind] of item.keys ? keystrokes(item.keys).slice(1) : [])
      cues[kind === "cut" ? "cuts" : "keys"].push([t, text.at(-1) ?? ""]);
    for (const m of item.marks || []) cues.hits.push([m.at, m.sparks ? 1 : .5]);
    if (item.at) cues.pops.push(item.at);
  }
  return cues;
}

const ready = Promise.all([document.fonts.load("40px Marker"), document.fonts.load("600 40px Plain"), document.fonts.load("40px Plain")]);

// --- preview in a browser: space plays, the slider scrubs -------------------
if (!location.hash.includes("render")) {
  const bar = document.getElementById("bar");
  const music = new Audio("../build/promo/music.wav");
  let playing = false, from = 0, began = 0;
  const now = () => playing ? from + (performance.now() - began) / 1000 : from;
  const play = on => {
    from = now() >= VIDEO.duration ? 0 : now();
    playing = on; began = performance.now();
    music.currentTime = from;
    on ? music.play().catch(() => {}) : music.pause();
  };
  bar.max = VIDEO.duration;
  bar.oninput = () => { play(false); from = +bar.value; };
  addEventListener("keydown", e => { if (e.code === "Space") { e.preventDefault(); play(!playing); } });
  const frame = () => {
    stage.style.transform = `scale(${Math.min(innerWidth / 1920, innerHeight / 1080)})`;
    const t = Math.min(now(), VIDEO.duration - .001);
    if (playing && now() >= VIDEO.duration) { play(false); from = VIDEO.duration; }
    bar.value = t; seek(t);
    requestAnimationFrame(frame);
  };
  ready.then(frame);
} else document.body.classList.add("render");
