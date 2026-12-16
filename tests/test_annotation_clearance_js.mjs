/**
 * Clearance: a circled answer's ring never touches its writing (raised x², stacked fractions, units, long
 * lines), at desktop and phone sizes, in the preview layout.
 * Run: node tests/test_annotation_clearance_js.mjs
 */
import fs from "fs";
import path from "path";
import vm from "vm";
import { fileURLToPath } from "url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const src = fs.readFileSync(path.join(__dirname, "..", "static/js/handwriting-engine.js"), "utf8");
const sandbox = {
  console, document: { body: { classList: { contains: () => false, add() {}, remove() {} } }, createElement: () => ({ getContext: () => ({}), style: {} }) },
  requestAnimationFrame: () => 0, cancelAnimationFrame: () => {}, performance: { now: () => 0 }, devicePixelRatio: 1,
  addEventListener() {}, removeEventListener() {}, matchMedia: () => ({ matches: false, addEventListener() {}, addListener() {} }),
  setTimeout, clearTimeout, ResizeObserver: class { observe() {} disconnect() {} },
};
sandbox.window = sandbox;
vm.createContext(sandbox);
vm.runInContext(src, sandbox);
const API = sandbox.LucidHandwriting;

const inside = (pt, poly) => {
  let c = false;
  for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
    const [xi, yi] = poly[i], [xj, yj] = poly[j];
    if ((yi > pt[1]) !== (yj > pt[1]) && pt[0] < ((xj - xi) * (pt[1] - yi)) / (yj - yi) + xi) c = !c;
  }
  return c;
};
const segDist = (p, a, b) => {
  const dx = b[0] - a[0], dy = b[1] - a[1], l = dx * dx + dy * dy || 1;
  const t = Math.max(0, Math.min(1, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / l));
  return Math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy);
};

const ANSWERS = ["a = 4 m/s^2", "x^2 = 49", "E = mc^2", "c = 5", "v = 3 x 10^8 m/s", "y = x^(n+1)", "A = pi r^2",
  "x = 3/4", "F = 20 N", "t = 2.5 s", "P(A) = 1/6", "k = 6.02 x 10^23"];
const DEVICES = { desktop: { pitch: 80, marginX: 140, topY: 100, stepGap: 0, labelScale: 1, layoutV2: true },
  phone: { pitch: 56, marginX: 70, topY: 80, stepGap: 0, labelScale: 0.8, layoutV2: true, width: 620 } };
let fails = 0, checked = 0;
for (const [dev, opts] of Object.entries(DEVICES)) {
  for (const ans of ANSWERS) {
    const steps = [{ id: "a", say: "x", new_page: true, lines: ["*" + ans + "*"] }];
    const sc = API.buildFromTutorSteps(JSON.parse(JSON.stringify(steps)), "neat", opts);
    const strokes = sc.strokes;
    const ring = strokes[strokes.length - 1];
    const poly = ring.x.map((x, i) => [x, ring.y[i]]);
    const ys = ring.y, top = Math.min(...ys), bot = Math.max(...ys);
    // the circled line's own strokes: everything drawn before the ring
    const glyphs = strokes.slice(0, -1);
    let worst = 1e9, out = 0;
    glyphs.forEach((st) => st.x.forEach((x, i) => {
      const p = [x, st.y[i]];
      if (!inside(p, poly)) out++;
      for (let k = 1; k < poly.length; k++) worst = Math.min(worst, segDist(p, poly[k - 1], poly[k]));
    }));
    checked++;
    if (out > 0 || worst < 3) { fails++; console.error(`FAIL ${dev} "${ans}": ${out} points outside the ring, closest ${worst.toFixed(1)}`); }
  }
}
if (fails) { console.error(`${fails}/${checked} rings touch their writing`); process.exit(1); }
console.log(`ok: ${checked} circled answers, ring clears the writing every time`);
