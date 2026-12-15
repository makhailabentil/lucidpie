/**
 * Smoke: notebook sketch strokes play ink→color with fixedColor / single-pen path.
 * Run: node tests/test_notebook_sketch_js.mjs
 */
import fs from "fs";
import path from "path";
import vm from "vm";
import { fileURLToPath } from "url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const src = fs.readFileSync(path.join(__dirname, "..", "static/js/handwriting-engine.js"), "utf8");

if (!/playNotebookSketch/.test(src)) {
  throw new Error("handwriting engine must define playNotebookSketch");
}
if (!/fixedColor/.test(src)) {
  throw new Error("engine must support fixedColor for notebook ink/color strokes");
}
if (!/draw_notebook_sketch/.test(src)) {
  throw new Error("engine must route draw_notebook_sketch beats");
}
// iOS-hard constraints for the notebook path (ignore comments)
const codeNoComments = src.replace(/\/\*[\s\S]*?\*\//g, "").replace(/\/\/.*$/gm, "");
if (/getImageData\s*\(/.test(codeNoComments)) {
  throw new Error("notebook renderer must not call getImageData");
}
if (/shadowBlur/.test(codeNoComments)) {
  throw new Error("notebook renderer must not use shadowBlur");
}
// Stroke notebook path stays iOS-safe (no source-in). Multiply is allowed only for photo pixels
// blending onto the cream ruled page (drawPhotoStroke).
if (/globalCompositeOperation\s*=\s*["']source-in/.test(codeNoComments)) {
  throw new Error("notebook renderer must not use source-in");
}
const multiplyHits = [...codeNoComments.matchAll(/globalCompositeOperation\s*=\s*["']multiply["']/g)];
if (multiplyHits.length > 1) {
  throw new Error("multiply may only be used once (photo blend onto cream paper)");
}
if (multiplyHits.length === 1 && !/drawPhotoStroke/.test(src)) {
  throw new Error("multiply must live in drawPhotoStroke for photo paper blend");
}

class FakeCtx {
  constructor() {
    this.ops = [];
    this.fillStyle = "";
    this.strokeStyle = "";
    this.lineWidth = 1;
    this.globalAlpha = 1;
    this.globalCompositeOperation = "source-over";
  }
  createLinearGradient() {
    return { addColorStop: () => {} };
  }
  fillRect() {}
  strokeRect() {}
  clearRect() {}
  beginPath() {}
  moveTo() {}
  lineTo() {}
  stroke() {}
  fill() {}
  save() {}
  restore() {}
  setTransform() {}
  translate() {}
  rotate() {}
  ellipse() {}
  closePath() {}
  clip() {}
  quadraticCurveTo() {}
  drawImage() {}
}

const sandbox = {
  window: {},
  globalThis: {},
  console,
  document: {
    createElement: () => ({
      getContext: () => new FakeCtx(),
      width: 0,
      height: 0,
      style: {},
    }),
  },
  Image: class {},
  requestAnimationFrame: () => 0,
  cancelAnimationFrame: () => {},
  performance: { now: () => 0 },
  ResizeObserver: class {
    observe() {}
    disconnect() {}
  },
};
sandbox.window = sandbox;
vm.runInNewContext(src, sandbox);
const API = sandbox.window.LucidHandwriting || sandbox.LucidHandwriting;
if (!API) throw new Error("LucidHandwriting not exported");

const notebook = {
  coord_space: "normalized_0_100",
  width: 100,
  height: 100,
  box: [100, 60, 900, 500],
  strokes: [
    { phase: "ink", color: "#1E1B18", width: 2.4, pts: [[20, 20], [40, 25], [60, 20]] },
    { phase: "ink", color: "#1E1B18", width: 2.4, pts: [[30, 40], [50, 55], [70, 40]] },
    { phase: "color", color: "#7d9fe9", width: 7, pts: [[25, 30], [55, 35], [75, 30]] },
  ],
};

const script = API.buildFromTutorSteps(
  [
    {
      say: "Heart sketch",
      draw: "draw_notebook_sketch",
      sketch_subject: "human heart",
      notebook_sketch: notebook,
      lines: ["to lungs"],
      diagram: {
        type: "sketch",
        box: [100, 60, 900, 500],
        items: [
          { t: "arrow", from: [20, 40], to: [70, 20], c: "accent" },
          { t: "ellipse", x: 50, y: 50, rx: 20, ry: 15, tint: "blue" },
        ],
      },
      new_page: true,
    },
  ],
  "neat",
  {}
);

if (!script.strokes || script.strokes.length < 3) {
  throw new Error("expected notebook + overlay strokes in script");
}
const fixed = script.strokes.filter((s) => s.fixedColor);
if (fixed.length < 2) {
  throw new Error("notebook strokes should lock fixedColor for ink/color");
}
const pencil = script.strokes.filter((s) => s.pencil);
if (!pencil.length) {
  throw new Error("color phase should mark pencil hatch strokes");
}
// Timing must be strictly sequential
let prev = -1;
for (const st of script.strokes) {
  if (!(st.t1 > st.t0)) throw new Error("stroke timing invalid");
  if (st.t0 + 1e-9 < prev) throw new Error("overlapping stroke timing");
  prev = st.t1;
}
if (!script.steps[0] || script.steps[0].draw !== "draw_notebook_sketch") {
  throw new Error("step metadata must record draw_notebook_sketch");
}

// Vector-only still works
const vec = API.buildFromTutorSteps(
  [
    {
      say: "Tree",
      draw: "draw_vector",
      lines: ["T(n)"],
      diagram: { type: "tree", levels: [["n"], ["a", "b"]] },
    },
  ],
  "neat",
  {}
);
if (!vec.strokes.length) throw new Error("vector-only beat produced no strokes");

console.log("OK notebook sketch hybrid engine smoke tests");
