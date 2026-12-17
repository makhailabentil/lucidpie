/**
 * Margin glosses ("constant: just a number") sit in clean room next to what they explain, never on other ink,
 * and are rubbed out when the next step starts. With no clean room there is no gloss.
 * Run: node tests/test_gloss_js.mjs
 */
import fs from "fs";
import path from "path";
import vm from "vm";
import { fileURLToPath } from "url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const src = fs.readFileSync(path.join(__dirname, "..", "static/js/handwriting-engine.js"), "utf8");
const sb = { window: {}, console, document: { body: { classList: { contains: () => false, add() {}, remove() {} } }, createElement: () => ({ getContext: () => ({}), width: 0, height: 0, style: {} }) },
  requestAnimationFrame: () => 0, cancelAnimationFrame() {}, performance: { now: () => 0 }, devicePixelRatio: 1, addEventListener() {}, removeEventListener() {},
  matchMedia: () => ({ matches: false, addEventListener() {}, addListener() {} }), setTimeout, clearTimeout, ResizeObserver: class { observe() {} disconnect() {} } };
sb.window = sb; sb.globalThis = sb;
vm.runInNewContext(src, sb);
const API = sb.LucidHandwriting;
const fail = (m) => { console.error("FAIL: " + m); process.exit(1); };
const rows = [{ eq: "3x + 7 = 22" }, { move: "-7", eq: "3x = 15", note: "subtract 7" }, { move: "÷3", eq: "x = 5", answer: "1", note: "divide by 3" }];
const part = (o) => Object.assign({ type: "solve", rows: rows }, o);
const steps = [
  { narration: "Let's solve 3x + 7 = 22.", lines: [], diagram: part({ id: "s1", upto: 1 }) },
  { narration: "First we get rid of the constant. Subtract 7 from both sides.", lines: [], diagram: part({ anchor: "s1", from: 1, upto: 3 }), gloss: { text: "constant: just a number", to: "7" } },
  { narration: "Divide by the coefficient, 3.", lines: [], diagram: part({ anchor: "s1", from: 3, upto: 5 }), gloss: { text: "coefficient: the number in front", to: "3" } },
  { narration: "Done.", lines: ["Check: 3(5) + 7 = 22"] },
];
for (const opt of [{ pitch: 80, marginX: 140, topY: 100, stepGap: 0, layoutV2: true }, { pitch: 80, marginX: 120, topY: 100, stepGap: 0, labelScale: 1.45, layoutV2: true }]) {
  const sc = API.buildFromTutorSteps(steps, "default", opt);
  const gl = (sc.inkTimes || []).filter((it) => it.kind === "gloss");
  if (!gl.length) fail("no gloss drawn");
  if ((sc.erases || []).length !== gl.length) fail("every gloss is rubbed out when the next step starts");
  const box = (k) => { let x0 = 1e9, y0 = 1e9, x1 = -1e9, y1 = -1e9; k.x.forEach((v, j) => { x0 = Math.min(x0, v); x1 = Math.max(x1, v); y0 = Math.min(y0, k.y[j]); y1 = Math.max(y1, k.y[j]); }); return [x0, y0, x1, y1]; };
  (sc.erases || []).forEach((e) => {
    const mine = new Set(e.idx);
    e.idx.forEach((q) => { if (!(sc.strokes[q].gone >= e.t1 - 1e-6)) fail("gloss stroke not marked gone"); });
    // nothing else that is on the board while the gloss is there may touch its words
    const ring = box(sc.strokes[e.idx[0]]);  // the ring goes down first, then the words, then the arc back
    const textIdx = e.idx.filter((q) => box(sc.strokes[q])[0] > ring[2] + 20);
    sc.strokes.forEach((k, q) => {
      if (mine.has(q) || k.t1 > e.t1 || k.gone != null) return;
      const b = box(k);
      textIdx.forEach((t) => {
        const a = box(sc.strokes[t]);
        if (a[0] < b[2] - 1 && b[0] < a[2] - 1 && a[1] < b[3] - 1 && b[1] < a[3] - 1) fail("gloss words touch other ink at " + JSON.stringify(b.map(Math.round)));
      });
    });
  });
}
console.log("gloss: ok");

// A formula's parts are labelled under it (F: force, m: mass, a: acceleration) and rubbed out at the next step.
{
  const st2 = [
    { narration: "Newton's second law.", lines: [{ text: "F = m × a", parts: [{ to: "F", text: "force" }, { to: "m", text: "mass" }, { to: "a", text: "acceleration" }] }, "F = 20 N"] },
    { narration: "Plug in.", lines: ["a = 20 / 5 = 4"] },
  ];
  const sc = API.buildFromTutorSteps(st2, "default", { pitch: 80, marginX: 140, topY: 100, stepGap: 0, layoutV2: true });
  const g = (sc.inkTimes || []).filter((it) => it.kind === "gloss");
  if (g.length !== 1 || (sc.erases || []).length !== 1) fail("formula parts not labelled / not erased");
  const line2 = sc.layout.find((b) => b.kind === "line" && b.text === "F = 20 N");
  const e = sc.erases[0];
  if (line2 && line2.y0 < e.y1 - 2) fail("the next line was written over the labels");
}
console.log("formula parts: ok");
