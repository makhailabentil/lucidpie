/**
 * Paper must be ONE continuous ruled sheet: no seam, no unruled strip and no rule restart at
 * page boundaries, on any viewport height (desktop stage, tall collapsed iPhone board).
 * Run: node tests/test_handwriting_paper_js.mjs
 */
import fs from "fs";
import path from "path";
import vm from "vm";
import { fileURLToPath } from "url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const src = fs.readFileSync(path.join(__dirname, "..", "static/js/handwriting-engine.js"), "utf8");
const sandbox = {
  console,
  document: { body: { classList: { contains: () => false, add() {}, remove() {} } }, createElement: () => ({ getContext: () => ({}), style: {} }) },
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
const API = sandbox.LucidHandwriting;
if (!API || !API._drawPaper) throw new Error("LucidHandwriting._drawPaper not exported");

function recordPaper(pitch, height, pages) {
  const rules = [];
  const fills = [];
  let pending = null;
  const ctx = {
    set fillStyle(v) {}, set strokeStyle(v) {}, set lineWidth(v) {},
    createLinearGradient: () => ({ addColorStop() {} }),
    fillRect: (x, y, w, h) => fills.push({ x, y, w, h }),
    beginPath() {}, stroke() { if (pending) rules.push(pending); pending = null; },
    moveTo: (x, y) => { pending = { x0: x, y0: y }; },
    lineTo: (x, y) => { if (pending) { pending.x1 = x; pending.y1 = y; } },
    strokeRect() {},
  };
  API._drawPaper(ctx, "lined", pitch, height, { contentHeight: height, pages });
  const horiz = rules.filter((r) => r.y0 === r.y1 && r.x1 - r.x0 > API.W * 0.8).map((r) => r.y0).sort((a, b) => a - b);
  return { horiz, fills };
}

for (const pitch of [60, 72, 80, 90]) {
  for (const [height, pages] of [[API.PAGE_H * 3, 3], [2400, 1], [API.PAGE_H * 2 + 300, 3]]) {
    const { horiz, fills } = recordPaper(pitch, height, pages);
    if (!horiz.length) throw new Error("no ruling drawn");
    if (horiz[0] !== 100) throw new Error("first rule must be the first baseline (100), got " + horiz[0]);
    for (let i = 1; i < horiz.length; i++) {
      const gap = horiz[i] - horiz[i - 1];
      if (Math.abs(gap - pitch) > 1e-6) throw new Error(`rule gap ${gap} at y=${horiz[i]} (pitch ${pitch}, height ${height}): seam or restart`);
    }
    if (horiz[horiz.length - 1] < height - pitch - 6) throw new Error("ruling stops before the bottom of the sheet");
    // Every page's first baseline (p*PAGE_H + 100) is ON a rule.
    for (let p = 0; p * API.PAGE_H + 100 < height - 6; p++) {
      if (!horiz.includes(p * API.PAGE_H + 100)) throw new Error(`page ${p + 1} first baseline is not on a rule (pitch ${pitch})`);
    }
    // No shaded band / hairline painted between pages.
    const bands = fills.filter((f) => f.h <= 4 && f.w >= API.W * 0.8);
    if (bands.length) throw new Error("page separator band painted at y=" + bands[0].y);
  }
}

// buildFromTutorSteps snaps a pitch that does not divide the page (64 used to leave a seam).
const s64 = API.buildFromTutorSteps([{ lines: ["hello"] }], "neat", { pitch: 64 });
if (API.PAGE_H % s64.pitch !== 0) throw new Error("pitch 64 must be snapped to a divisor of the page, got " + s64.pitch);
const s80 = API.buildFromTutorSteps([{ lines: ["hello"] }], "neat", { pitch: 80, topY: 112 });
if (s80.pitch !== 80) throw new Error("pitch 80 must be honored");
const first = s80.strokes.reduce((m, st) => Math.max(m, ...st.y), 0);
if (Math.abs(first - 100) > 30) throw new Error("first baseline must be snapped onto the rule at 100");

// Multi-page lesson: contentHeight covers every page.
const many = Array.from({ length: 30 }, (_, i) => ({ lines: ["line " + i] }));
const multi = API.buildFromTutorSteps(many, "neat", { pitch: 80 });
if (multi.pages < 3) throw new Error("expected >= 3 pages, got " + multi.pages);
if (!(multi.contentHeight >= API.PAGE_H * multi.pages)) throw new Error("contentHeight must cover all pages");

// Resize fills a fixed-height (product) wrap instead of leaving a painted strip below it.
if (!/fixedH && wrap\.clientHeight > naturalH \+ 1/.test(src)) throw new Error("resize must fill a fixed-height wrap");

console.log("OK continuous paper (no seams) for pitches 60/72/80/90");
