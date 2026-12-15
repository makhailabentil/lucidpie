/**
 * Golden layout test: real-prompt lessons (tests/golden/model_responses, run through the
 * server board contract) laid out by the handwriting engine at desktop and iPhone settings.
 * Checks: text fits its box, nothing overlaps, everything inside margins and its page,
 * both parabola branches, superscripts kept, every glyph writable, fresh page per answer,
 * continuous ruling (pitch divides the page).
 * Run: node tests/test_board_golden_js.mjs
 */
import fs from "fs";
import path from "path";
import vm from "vm";
import { execFileSync } from "child_process";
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

const python = process.env.PYTHON || "python3";
const golden = JSON.parse(
  execFileSync(python, [path.join(__dirname, "golden", "build_engine_steps.py")], { encoding: "utf8", maxBuffer: 32 << 20 })
);

// Same options live-tutor.js uses (refreshBoardOptions).
const DEVICES = {
  desktop: { pitch: 80, marginX: 140, topY: 100, stepGap: 0 },
  iphone: { pitch: 80, marginX: 120, topY: 100, stepGap: 0, labelScale: 1.45 },
};

const MIN_LABEL = 2.9; // board units; ~16 px cap height on desktop, ~10 px on iPhone with the phone label scale
let failures = 0;
const fail = (msg) => {
  failures++;
  console.error("FAIL", msg);
};
const overlaps = (a, b, pad = 2) => a.x0 < b.x1 - pad && b.x0 < a.x1 - pad && a.y0 < b.y1 - pad && b.y0 < a.y1 - pad;

function checkScript(sc, label) {
  if (API.PAGE_H % sc.pitch !== 0) fail(`${label}: pitch ${sc.pitch} does not divide the page (ruling would restart / seam)`);
  const blocks = sc.blocks || [];
  if (!blocks.length) fail(`${label}: nothing was written`);
  // 1) Inside the margins and inside its own page.
  blocks.forEach((b) => {
    if (b.x0 < 20 || b.x1 > API.W - 16) fail(`${label}: ${b.kind} "${b.text}" leaves the margins (${Math.round(b.x0)}..${Math.round(b.x1)})`);
    const top = b.page * API.PAGE_H, bottom = (b.page + 1) * API.PAGE_H;
    if (b.y0 < top + 30 || b.y1 > bottom - 8) fail(`${label}: ${b.kind} "${b.text}" crosses page ${b.page + 1} edge (${Math.round(b.y0)}..${Math.round(b.y1)})`);
  });
  // 2) No two blocks of ink overlap.
  for (let i = 0; i < blocks.length; i++)
    for (let j = i + 1; j < blocks.length; j++)
      if (blocks[i].page === blocks[j].page && overlaps(blocks[i], blocks[j]))
        fail(`${label}: ${blocks[i].kind} "${blocks[i].text}" overlaps ${blocks[j].kind} "${blocks[j].text}"`);
  // 3) Every diagram label fits inside the box it was given.
  (sc.layout || [])
    .filter((l) => l.kind === "label" && l.boxX0 != null)
    .forEach((l) => {
      if (l.x0 < l.boxX0 - 2 || l.x1 > l.boxX1 + 2) fail(`${label}: label "${l.text}" overflows its box`);
    });
  // 3b) Readable: no label is shrunk below a minimum size to squeeze into a circle or box
  //     (the shape grows or the text wraps instead). Phone boards are ~3x smaller, so higher there.
  const minS = MIN_LABEL * (sc.labelScale || 1);
  // A table under the lesson title may be fitted down to desktop text size on a phone (3.6) rather than
  // flip and leave the title alone above an empty page (~3.5, desktop size). Picture labels keep the full floor.
  const isTable = /(^|\b)table\//.test(label);
  const floorFor = (l) => (isTable ? Math.min(minS, 3.45) : minS);
  (sc.layout || [])
    .filter((l) => l.kind === "label" && typeof l.s === "number")
    .forEach((l) => {
      const minS = floorFor(l);
      if (l.s < minS - 0.01) fail(`${label}: label "${l.text}" shrunk to ${l.s.toFixed(2)} (< ${minS.toFixed(2)}): unreadable`);
    });
  // 4) Labels inside one diagram never sit on top of each other.
  const labs = (sc.layout || []).filter((l) => l.kind === "label");
  for (let i = 0; i < labs.length; i++)
    for (let j = i + 1; j < labs.length; j++)
      if (overlaps(labs[i], labs[j], 3)) fail(`${label}: labels "${labs[i].text}" and "${labs[j].text}" overlap`);
}

const visualTypes = { fraction_bars: "fraction_bars", graph: "graph", cycle: "cycle", table: "table", timeline: "timeline", molecule: "molecule", steps: "flow",
  network: "network", tree: "tree", geometry: "geometry", forces: "forces", circuit: "circuit", lewis: "lewis", illustration: "notebook_sketch", sketch: "notebook_sketch" };

for (const [name, g] of Object.entries(golden)) {
  for (const [dev, opts] of Object.entries(DEVICES)) {
    const label = `${name}/${dev}`;
    const sc = API.buildFromTutorSteps(g.steps, "neat", opts);
    checkScript(sc, label);
    // Right visual type actually drawn early.
    const drawn = sc.blocks.filter((b) => b.kind === "diagram").map((b) => b.text);
    if (!drawn.includes(visualTypes[g.expect])) fail(`${label}: expected a ${g.expect} on the board, drew ${drawn.join(",")}`);
    // Every character on the board has a glyph (unknown glyphs are silently blank).
    g.steps.forEach((st) =>
      (st.lines || []).forEach((ln) => {
        const t = typeof ln === "string" ? ln : ln.text;
        const atoms = API._text.toAtoms(API._text.parseCues(t));
        const missing = atoms.filter((a) => a.g !== " " && !API._text.getGlyph(a.g)).map((a) => a.g);
        if (missing.length) fail(`${label}: "${t}" has unwritable glyphs ${JSON.stringify(missing)}`);
      })
    );
  }
}

// Parabola: both branches drawn, superscript kept.
{
  const sc = API.buildFromTutorSteps(golden.parabola.steps, "neat", DEVICES.desktop);
  const plot = sc.layout.find((l) => l.kind === "box" && l.text === "plot");
  if (!plot) fail("parabola: no plot box");
  else {
    const mid = (plot.x0 + plot.x1) / 2;
    const curve = sc.strokes.filter((st) => st.marker === "blue" && st.x.length >= 20 && Math.min(...st.y) >= plot.y0 - 4 && Math.max(...st.y) <= plot.y1 + 4);
    const xs = curve.flatMap((st) => st.x);
    if (!xs.length) fail("parabola: no curve stroke");
    else {
      if (!(Math.min(...xs) < mid - 120)) fail("parabola: left branch missing");
      if (!(Math.max(...xs) > mid + 120)) fail("parabola: right branch missing");
    }
  }
  const atoms = API._text.toAtoms(API._text.parseCues("y = x^2"));
  if (!atoms.some((a) => a.g === "2" && a.raise > 0)) fail("superscript lost in y = x^2");
  const uni = API._text.toAtoms(API._text.parseCues("y = x²"));
  if (!uni.some((a) => a.g === "2" && a.raise > 0)) fail("unicode x² does not become a raised 2");
}

// Fresh page per answer: answer 2 starts on a new page below every stroke of answer 1,
// even when answer 1 ends with a tall diagram.
{
  const a1 = golden.water_cycle.steps;
  const a2 = golden.parabola.steps.map((s, i) => Object.assign({}, s, { new_page: i === 0 }));
  const sc = API.buildFromTutorSteps(a1.concat(a2), "neat", DEVICES.iphone);
  checkScript(sc, "two answers");
  const firstOf2 = sc.blocks.filter((b) => b.step === a1.length);
  const lastPageOf1 = Math.max(...sc.blocks.filter((b) => b.step < a1.length).map((b) => b.page));
  const inkBottom1 = Math.max(...sc.blocks.filter((b) => b.step < a1.length).map((b) => b.y1));
  if (!firstOf2.length) fail("answer 2 wrote nothing");
  else {
    if (firstOf2[0].page <= lastPageOf1) fail("answer 2 did not start on a fresh page");
    if (Math.min(...firstOf2.map((b) => b.y0)) < inkBottom1) fail("answer 2 ink starts above answer 1 ink (written on top)");
  }
}

// Overflowing diagram: a step whose diagram cannot fit on the rest of the page flips the page
// instead of running past the bottom (the old cause of text written over text).
{
  const lines = Array.from({ length: 5 }, (_, i) => `line ${i + 1}`);
  const steps = [
    { lines: lines, say: "a" },
    { lines: [], say: "b", diagram: { type: "cycle", nodes: ["Evaporation", "Condensation", "Precipitation", "Collection"] } },
    { lines: ["after the cycle"], say: "c" },
  ];
  const sc = API.buildFromTutorSteps(steps, "neat", DEVICES.desktop);
  checkScript(sc, "overflow");
  const cyc = sc.blocks.find((b) => b.kind === "diagram");
  if (!cyc || cyc.page !== 1) fail("tall diagram near the page bottom did not flip to page 2");
}

if (failures) {
  console.error(`${failures} golden layout check(s) failed`);
  process.exit(1);
}
console.log("board golden layout: all checks passed (" + Object.keys(golden).length + " prompts x 2 devices)");
