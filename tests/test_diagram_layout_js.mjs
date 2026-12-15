/**
 * Flow and fraction diagrams must keep labels inside their boxes, on the page,
 * and flip to a new page before ink runs off the bottom.
 * Run: node tests/test_diagram_layout_js.mjs
 */
import fs from "fs";
import path from "path";
import vm from "vm";
import { fileURLToPath } from "url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const src = fs.readFileSync(path.join(__dirname, "..", "static/js/handwriting-engine.js"), "utf8");
const sandbox = {
  window: {},
  console,
  document: {
    body: { classList: { contains: () => false, add() {}, remove() {} } },
    createElement: () => ({ getContext: () => ({}), width: 0, height: 0, style: {} }),
  },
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

function fail(msg) {
  console.error(msg);
  process.exit(1);
}

function overlaps(a, b) {
  return a.x0 < b.x1 - 1 && b.x0 < a.x1 - 1 && a.y0 < b.y1 - 1 && b.y0 < a.y1 - 1;
}

function assertFitted(script, label) {
  const boxes = (script.layout || []).filter((b) => b.kind === "box");
  const labels = (script.layout || []).filter((b) => b.kind === "label");
  if (!boxes.length) fail(label + ": no boxes");
  boxes.forEach((b) => {
    if (b.x0 < -2 || b.x1 > API.W + 2) fail(label + ": box leaves the page " + JSON.stringify(b));
    if (b.x1 - b.x0 < 8 || b.y1 - b.y0 < 8) fail(label + ": degenerate box");
  });
  for (let i = 0; i < boxes.length; i++) {
    for (let j = i + 1; j < boxes.length; j++) {
      if (overlaps(boxes[i], boxes[j])) {
        fail(label + ": boxes overlap " + boxes[i].text + " / " + boxes[j].text);
      }
    }
  }
  labels.forEach((lab) => {
    if (lab.x0 < lab.boxX0 - 2 || lab.x1 > lab.boxX1 + 2) {
      fail(label + ": text overflows its box: " + lab.text);
    }
    if (!(lab.x1 > lab.x0)) fail(label + ": mirrored label " + lab.text);
  });
  (script.strokes || []).forEach((st) => {
    st.x.forEach((x) => {
      if (x < -8 || x > API.W + 8) fail(label + ": stroke x " + x);
    });
  });
}

const flow = API.buildFromTutorSteps(
  [{
    say: "parts of a fraction",
    lines: ["Fraction = part/whole"],
    diagram: { type: "flow", color: "blue", boxes: ["Fraction", "Part", "Whole"] },
  }],
  "neat",
  { pitch: 64 }
);
assertFitted(flow, "fraction flow");

const long = API.buildFromTutorSteps(
  [{
    say: "names",
    diagram: { type: "flow", boxes: ["Numerator", "Denominator"] },
  }],
  "neat",
  { pitch: 64 }
);
assertFitted(long, "numerator");

const bars = API.buildFromTutorSteps(
  [{
    say: "visual model",
    diagram: {
      type: "fraction_bars",
      bars: [
        { whole: 4, shaded: 3, label: "3/4" },
        { whole: 2, shaded: 1, label: "1/2" },
      ],
      caption: "3/4 ÷ 1/2",
    },
  }],
  "neat",
  { pitch: 64 }
);
assertFitted(bars, "bars");
if (!bars.strokes.length) fail("bars drew nothing");

const rich = ["number_line", "area", "cycle", "table", "timeline", "geometry", "graph", "molecule"];
const samples = {
  number_line: { type: "number_line", min: 0, max: 1, ticks: [0, 0.5, 1], marks: [{ at: 0.75, label: "3/4" }] },
  area: { type: "area", rows: 2, cols: 4, shaded_count: 3, label: "3/8" },
  cycle: { type: "cycle", nodes: ["Glycolysis", "Pyruvate", "Krebs", "ETC"] },
  table: { type: "table", headers: ["", "Part", "Whole"], rows: [["A", "3", "4"], ["B", "1", "2"]] },
  timeline: { type: "timeline", events: [{ t: "1", label: "Ask" }, { t: "2", label: "Model" }, { t: "3", label: "Check" }] },
  geometry: { type: "geometry", shape: "triangle", labels: { A: "A", B: "B", C: "C" } },
  graph: { type: "graph", label_x: "x", label_y: "y", series: [{ points: [[-2, 4], [-1, 1], [0, 0], [1, 1], [2, 4]], label: "y=x^2" }] },
  molecule: { type: "molecule", atoms: [{ el: "O", x: 0, y: 0 }, { el: "H", x: -1, y: 0.6 }, { el: "H", x: 1, y: 0.6 }], bonds: [[0, 1], [0, 2]] },
};
rich.forEach((name) => {
  const script = API.buildFromTutorSteps([{ say: name, diagram: samples[name] }], "neat", { pitch: 64 });
  if (!script.strokes.length) fail(name + " drew nothing");
  script.strokes.forEach((st) => {
    st.x.forEach((x) => {
      if (x < -12 || x > API.W + 12) fail(name + " stroke leaves the page");
    });
  });
});

const lines = [];
for (let i = 0; i < 24; i++) lines.push("Line " + (i + 1) + " stays on the ruling");
const paged = API.buildFromTutorSteps([{ say: "long", lines: lines }], "neat", { pitch: 64 });
if (!(paged.pages >= 2)) fail("a full page must flip, pages=" + paged.pages);

console.log("OK diagram layout");
