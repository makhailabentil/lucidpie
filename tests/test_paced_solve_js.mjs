/**
 * A worked problem written over several steps: each step inks only its own part, each part sits right
 * under the one before (equals signs lined up), and nothing overlaps. With something written in between,
 * the problem picks up again from its last line instead of drawing over it.
 * Run: node tests/test_paced_solve_js.mjs
 */
import fs from "fs";
import path from "path";
import vm from "vm";
import { fileURLToPath } from "url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const src = fs.readFileSync(path.join(__dirname, "..", "static/js/handwriting-engine.js"), "utf8");
const sandbox = {
  window: {}, console,
  document: { body: { classList: { contains: () => false, add() {}, remove() {} } }, createElement: () => ({ getContext: () => ({}), width: 0, height: 0, style: {} }) },
  requestAnimationFrame: () => 0, cancelAnimationFrame: () => {}, performance: { now: () => 0 }, devicePixelRatio: 1,
  addEventListener() {}, removeEventListener() {}, matchMedia: () => ({ matches: false, addEventListener() {}, addListener() {} }),
  setTimeout, clearTimeout, ResizeObserver: class { observe() {} disconnect() {} },
};
sandbox.window = sandbox; sandbox.globalThis = sandbox;
vm.runInNewContext(src, sandbox);
const API = sandbox.LucidHandwriting;
const fail = (m) => { console.error("FAIL: " + m); process.exit(1); };

const rows = [{ eq: "3x + 7 = 22" }, { move: "-7", eq: "3x = 15", note: "subtract 7" }, { move: "÷3", eq: "x = 5", answer: "1", note: "divide by 3" }];
const part = (o) => Object.assign({ type: "solve", rows: rows }, o);
const step = (n, d, lines) => ({ narration: n, say: n, lines: lines || [], diagram: d });

function inkBox(script, i) {
  const s = script.steps[i];
  let y0 = 1e9, y1 = -1e9, x0 = 1e9, x1 = -1e9, n = 0;
  script.strokes.forEach((k) => {
    if (k.t0 < s.start - 1e-6 || k.t0 >= s.end - 1e-6) return;
    n++;
    for (let j = 0; j < k.y.length; j++) { y0 = Math.min(y0, k.y[j]); y1 = Math.max(y1, k.y[j]); x0 = Math.min(x0, k.x[j]); x1 = Math.max(x1, k.x[j]); }
  });
  return n ? { n, x0, y0, x1, y1 } : null;
}

const paced = [
  step("We want to solve 3x + 7 = 22.", part({ id: "solve1", upto: 1 }), ["_Solve for x_"]),
  step("Subtract 7 from both sides.", part({ anchor: "solve1", from: 1, upto: 2 })),
  step("Simplify to find 3x = 15.", part({ anchor: "solve1", from: 2, upto: 3 })),
  step("Divide both sides by 3.", part({ anchor: "solve1", from: 3, upto: 4 })),
  step("So x = 5.", part({ anchor: "solve1", from: 4, upto: 5 })),
];
const whole = [step("We want to solve 3x + 7 = 22.", part({}), ["_Solve for x_"])];

const OPTS = { desk: { pitch: 80, marginX: 140, topY: 100, stepGap: 0, layoutV2: true },
  phone: { pitch: 80, marginX: 120, topY: 100, stepGap: 0, labelScale: 1.45, layoutV2: true },
  old: {} };
for (const w of Object.keys(OPTS)) {
  const opt = OPTS[w];
  const a = API.buildFromTutorSteps(paced, "default", opt);
  const b = API.buildFromTutorSteps(whole, "default", opt);
  if (a.steps.length !== 5) fail("steps " + a.steps.length);
  const boxes = [0, 1, 2, 3, 4].map((i) => inkBox(a, i));
  boxes.forEach((bx, i) => { if (!bx) fail(w + ": step " + i + " wrote nothing"); });
  for (let i = 1; i < 5; i++) {
    if (boxes[i].y0 < boxes[i - 1].y0 - 2) fail(w + ": step " + i + " is above step " + (i - 1));
    if (boxes[i].y0 - boxes[i - 1].y1 > a.pitch * 1.2) fail(w + ": step " + i + " is far below the part before it (" + (boxes[i].y0 - boxes[i - 1].y1) + ")");
  }
  // the parts together are exactly the whole problem drawn at once (same places)
  const total = a.strokes.length, totalB = b.strokes.length;
  if (total !== totalB) fail(w + ": paced strokes " + total + " vs whole " + totalB);
  const ys = (sc) => sc.strokes.map((k) => Math.round(k.y[0])).sort((p, q) => p - q).join(",");
  if (ys(a) !== ys(b)) fail(w + ": paced parts are not where the whole block would be");
  // something written between two parts: the problem picks up again below it, never on top of it
  const mixed = [paced[0], step("Remember: do the same to both sides.", null, ["Same move, both sides"]), paced[1], paced[2]];
  const c = API.buildFromTutorSteps(mixed, "default", opt);
  const bl = c.blocks;
  for (let i = 0; i < bl.length; i++) for (let j = i + 1; j < bl.length; j++) {
    const p = bl[i], q = bl[j];
    if (p.page === q.page && p.x0 < q.x1 - 1 && q.x0 < p.x1 - 1 && p.y0 < q.y1 - 1 && q.y0 < p.y1 - 1) fail(w + ": overlap " + JSON.stringify(p) + " / " + JSON.stringify(q));
  }
  const note = inkBox(c, 1), resumed = inkBox(c, 2);
  if (!resumed || resumed.y0 < note.y1 - 2) fail(w + ": resumed part drawn over the line between");
}
console.log("paced solve: ok");
