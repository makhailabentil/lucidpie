/**
 * Graham's board intro must stay upright while the pen is moving and after it finishes.
 * The greeting is a sketch label in absolute board pixels through a 100-unit box.
 * A fit window that ended before the anchor used to drive the pen scale negative,
 * which mirrors every glyph and flips it upside down.
 *
 * Run: node tests/test_greeting_orientation_js.mjs
 */
import fs from "fs";
import path from "path";
import vm from "vm";
import { fileURLToPath } from "url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const src = fs.readFileSync(path.join(__dirname, "..", "static/js/handwriting-engine.js"), "utf8");

const sandbox = {
  window: {},
  globalThis: {},
  console,
  document: {
    body: { classList: { contains: () => false, add() {}, remove() {} } },
    createElement: () => ({ getContext: () => ({}), width: 0, height: 0, style: {} }),
  },
  Image: class {},
  requestAnimationFrame: () => 0,
  cancelAnimationFrame: () => {},
  performance: { now: () => 0 },
  devicePixelRatio: 1,
  addEventListener() {},
  removeEventListener() {},
  matchMedia: () => ({ matches: false, addEventListener() {}, addListener() {} }),
  setTimeout,
  clearTimeout,
  ResizeObserver: class { observe() {} disconnect() {} },
};
sandbox.window = sandbox;
sandbox.globalThis = sandbox;
vm.runInNewContext(src, sandbox);
const API = sandbox.window.LucidHandwriting || sandbox.LucidHandwriting;
if (!API) throw new Error("LucidHandwriting not exported");

function fail(msg) {
  console.error(msg);
  process.exit(1);
}

/** Same shape live-tutor-product greetSteps() writes on a first visit. */
function greetDiagram(dx, dy) {
  const shiftY = -40; // marks(page 0) subtracts 40 so the 100-unit box maps back to board y
  const lab = (text, x, y, size, color) => ({
    t: "label",
    text,
    x: x + dx,
    y: y + dy + shiftY,
    size,
    color,
  });
  return {
    type: "sketch",
    keep_cursor: true,
    box: [0, 40, 100, 100],
    items: [
      lab("Hi! I'm Graham.", 600, 260, 6.6, null),
      lab("What do you want", 600, 340, 6.6, null),
      lab("to learn?", 600, 420, 6.6, null),
      lab("type it or upload it", 600, 520, 4.0, "orange"),
    ],
  };
}

function buildGreeting(dx, dy) {
  return API.buildFromTutorSteps(
    [{ say: "Hi! I'm Graham. What do you want to learn?", id: "greet", diagram: greetDiagram(dx, dy) }],
    "neat",
    { pitch: 64 }
  );
}

/** Ink strokes only (not highlighter). */
function inkStrokes(script) {
  return (script.strokes || []).filter((st) => st && st.kind !== 2 && st.x && st.x.length > 1);
}

/**
 * Upright + left-to-right, including the stored point order the pen follows
 * mid-stroke (a finished glyph can look fine while the animation drew it backwards).
 */
function assertUprightLine(strokes, label) {
  if (!strokes.length) fail(label + ": no ink");
  // Tall strokes (stems, W/M valleys). The pen must start at the top of the
  // letter. A negative scale starts the nib at the baseline and draws upward.
  const tall = strokes.filter((st) => {
    let lo = Infinity;
    let hi = -Infinity;
    st.y.forEach((y) => {
      if (y < lo) lo = y;
      if (y > hi) hi = y;
    });
    return hi - lo > 18;
  });
  if (!tall.length) fail(label + ": no tall strokes");
  const stem = tall[0];
  let lo = Infinity;
  let hi = -Infinity;
  stem.y.forEach((y) => {
    if (y < lo) lo = y;
    if (y > hi) hi = y;
  });
  const start = stem.y[0];
  if (Math.abs(start - lo) > Math.abs(start - hi)) {
    fail(label + ": stroke starts at the baseline (upside down), start " + start.toFixed(1) + " top " + lo.toFixed(1) + " bottom " + hi.toFixed(1));
  }
  // Size 4 hint stems are ~26px; a negative-avail shrink collapses them under ~18.
  if (hi - lo < 22) fail(label + ": greeting was crushed (stem height " + (hi - lo).toFixed(1) + ")");
  // Mid-stroke: the first half the pen has already drawn must include the top,
  // not only the bottom of the letter.
  const mid = Math.max(2, Math.floor(stem.y.length / 2));
  let midLo = Infinity;
  for (let i = 0; i < mid; i++) if (stem.y[i] < midLo) midLo = stem.y[i];
  if (midLo > lo + 4) fail(label + ": mid-stroke prefix has not reached the top of the letter");
  let minX = Infinity;
  let maxX = -Infinity;
  strokes.forEach((st) => {
    st.x.forEach((x) => {
      if (x < minX) minX = x;
      if (x > maxX) maxX = x;
    });
  });
  if (!(maxX > minX + 40)) fail(label + ": line has no width");
  // First letter's ink is left of the last letter's ink.
  const firstX = Math.min.apply(null, strokes[0].x);
  const last = strokes[strokes.length - 1];
  const lastX = Math.min.apply(null, last.x);
  if (!(firstX < lastX - 8)) {
    fail(label + ": line is mirrored (first letter x " + firstX.toFixed(1) + " last letter x " + lastX.toFixed(1) + ")");
  }
  // Pen walks left to right: each new stroke starts at or to the right of the previous one
  // (a negative advance walks the nib backwards while the stroke is still being drawn).
  let prev = firstX;
  let backward = 0;
  strokes.forEach((st) => {
    const x = st.x[0];
    if (x < prev - 6) backward += 1;
    prev = x;
  });
  if (backward > Math.max(2, strokes.length * 0.15)) {
    fail(label + ": pen walks backwards through the line (" + backward + " steps)");
  }
}

function lineBand(strokes, y0, y1) {
  return strokes.filter((st) => {
    const mid = st.y[Math.floor(st.y.length / 2)];
    return mid >= y0 && mid <= y1;
  });
}

const script = buildGreeting(0, 0);
const ink = inkStrokes(script);
if (ink.length < 8) fail("greeting produced too little ink: " + ink.length);

// "Hi! I'm Graham." sits near board y 260. Cap is ~7.5*size above the baseline.
assertUprightLine(lineBand(ink, 180, 290), "Hi line");
assertUprightLine(lineBand(ink, 290, 380), "What line");
assertUprightLine(lineBand(ink, 380, 470), "learn line");
assertUprightLine(lineBand(ink, 470, 580), "hint line");

// A recenter shift must not flip the intro either.
const shifted = buildGreeting(40, -30);
assertUprightLine(lineBand(inkStrokes(shifted), 150, 270), "shifted Hi line");

// Ordinary board prose stays upright too (regression guard).
const prose = API.buildFromTutorSteps(
  [{ say: "hello", lines: ["Hello from Graham"] }],
  "neat",
  { pitch: 64 }
);
const proseInk = inkStrokes(prose);
if (!proseInk.length) fail("prose produced no ink");
const p0 = proseInk[0];
if (!(p0.y[0] < p0.y[p0.y.length - 1] - 4)) fail("prose stem is upside down");
const pFirst = Math.min.apply(null, proseInk[0].x);
const pLast = Math.min.apply(null, proseInk[proseInk.length - 1].x);
if (!(pFirst < pLast)) fail("prose line is mirrored");

console.log("OK greeting orientation");
