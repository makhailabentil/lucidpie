#!/usr/bin/env node
/** Synthetic envelope packs for layout stress (schematics / maps / stories). */
import fs from "fs";
import path from "path";
import vm from "vm";
import { fileURLToPath } from "url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const code = fs.readFileSync(path.join(root, "static/js/handwriting-engine.js"), "utf8");
const sandbox = { console, module: { exports: {} }, exports: {}, window: {} };
sandbox.window = sandbox;
sandbox.globalThis = sandbox;
vm.createContext(sandbox);
vm.runInContext(code, sandbox);
const LH = sandbox.LucidHandwriting || sandbox.module.exports;

const failures = [];
const report = (name, ok, detail) => {
  if (!ok) failures.push(`${name}: ${detail}`);
  console.log(ok ? "PASS" : "FAIL", name, detail || "");
};
const build = (steps) => LH.buildFromTutorSteps(steps, "neat", {});
const hard = (sc) => (sc.layoutIssues || []).filter((i) => i.kind !== "label_collision");
const soft = (sc) => (sc.layoutIssues || []).filter((i) => i.kind === "label_collision");
const okBuild = (sc) =>
  Number.isFinite(sc.contentHeight) && sc.contentHeight > 0 && sc.contentHeight < 20000 && hard(sc).length === 0;

const circuit = [
  {
    say: "RC low-pass",
    lines: ["_RC low-pass filter_"],
    diagram: { type: "flow", color: "blue", boxes: ["Vin", "R series", "C to GND", "Vout"] },
  },
  {
    say: "schematic",
    lines: [],
    diagram: {
      type: "sketch",
      box: [100, 90, 920, 380],
      items: [
        { t: "line", from: [8, 50], to: [28, 50] },
        { t: "rect", x: 28, y: 42, w: 16, h: 16 },
        { t: "line", from: [44, 50], to: [62, 50] },
        { t: "line", from: [62, 50], to: [62, 72] },
        { t: "line", from: [54, 72], to: [70, 72] },
        { t: "line", from: [62, 50], to: [88, 50] },
        { t: "label", text: "Vin", x: 8, y: 38, size: 3.6, pointer: [12, 50] },
        { t: "label", text: "R", x: 36, y: 28, size: 3.8, pointer: [36, 42] },
        { t: "label", text: "C", x: 72, y: 72, size: 3.8, pointer: [62, 72] },
        { t: "label", text: "Vout", x: 88, y: 38, size: 3.6, pointer: [84, 50] },
        { t: "label", text: "GND", x: 62, y: 90, size: 3.2, pointer: [62, 78] },
      ],
    },
  },
  {
    say: "bode",
    lines: ["Gain rolls off above fc"],
    diagram: {
      type: "axes_curve",
      label_x: "f",
      label_y: "dB",
      annotate: "tangent",
      annotate_label: "-20 dB/dec",
      labels: [{ text: "fc", x: 140, y: 40 }],
    },
  },
];

const french = [
  {
    say: "Act I",
    lines: ["_French Revolution_", "Crisis -> rupture -> remaking"],
    diagram: {
      type: "flow",
      color: "purple",
      boxes: ["Estates crisis", "Bastille", "Republic", "Terror", "Napoleon"],
    },
  },
  {
    say: "timeline",
    lines: [],
    diagram: {
      type: "sketch",
      box: [90, 100, 960, 220],
      items: [
        { t: "line", from: [5, 55], to: [95, 55] },
        { t: "dot", x: 12, y: 55, r: 1.2 },
        { t: "dot", x: 32, y: 55, r: 1.2 },
        { t: "dot", x: 52, y: 55, r: 1.2 },
        { t: "dot", x: 72, y: 55, r: 1.2 },
        { t: "dot", x: 90, y: 55, r: 1.2 },
        { t: "label", text: "1789", x: 12, y: 30, size: 3.2 },
        { t: "label", text: "1792", x: 32, y: 78, size: 3.2 },
        { t: "label", text: "1793", x: 52, y: 30, size: 3.2 },
        { t: "label", text: "1794", x: 72, y: 78, size: 3.2 },
        { t: "label", text: "1799", x: 90, y: 30, size: 3.2 },
        { t: "label", text: "Bastille", x: 12, y: 12, size: 3.0, pointer: [12, 55] },
        { t: "label", text: "Republic", x: 32, y: 95, size: 3.0, pointer: [32, 55] },
        { t: "label", text: "Terror", x: 52, y: 12, size: 3.0, pointer: [52, 55] },
      ],
    },
  },
  {
    say: "map page",
    lines: ["_Paris & provinces_"],
    new_page: true,
    diagram: {
      type: "sketch",
      box: [100, 80, 900, 460],
      items: [
        {
          t: "curve",
          closed: true,
          tint: "blue",
          pts: [
            [20, 40],
            [35, 25],
            [55, 22],
            [75, 30],
            [85, 50],
            [70, 75],
            [40, 80],
            [22, 60],
          ],
        },
        { t: "ellipse", x: 48, y: 48, rx: 4, ry: 4, tint: "red" },
        { t: "label", text: "Paris", x: 48, y: 18, size: 3.8, pointer: [48, 48] },
        { t: "label", text: "Versailles", x: 22, y: 28, size: 3.2, pointer: [30, 40] },
        { t: "label", text: "Lyon", x: 70, y: 70, size: 3.2, pointer: [65, 62] },
        { t: "label", text: "Vendee", x: 28, y: 88, size: 3.2, pointer: [35, 70] },
        { t: "arrow", from: [48, 48], to: [70, 62], bend: 12 },
      ],
    },
  },
  {
    say: "storyboard",
    lines: [],
    diagram: { type: "flow", boxes: ["Bread riots", "National Assembly", "King flees", "War abroad"] },
  },
];

const silk = [
  {
    say: "Silk Road",
    lines: ["_Silk Road_"],
    diagram: {
      type: "sketch",
      box: [80, 70, 980, 480],
      items: [
        { t: "curve", pts: [[8, 60], [22, 55], [38, 48], [52, 45], [68, 42], [82, 38], [92, 35]] },
        { t: "curve", pts: [[8, 65], [25, 70], [40, 68], [55, 62], [70, 55], [85, 48]] },
        { t: "label", text: "Changan", x: 10, y: 40, size: 3.2, pointer: [10, 60] },
        { t: "label", text: "Dunhuang", x: 28, y: 28, size: 3.2, pointer: [28, 52] },
        { t: "label", text: "Samarkand", x: 48, y: 22, size: 3.2, pointer: [48, 46] },
        { t: "label", text: "Baghdad", x: 66, y: 70, size: 3.2, pointer: [66, 52] },
        { t: "label", text: "Constantinople", x: 86, y: 18, size: 3.0, pointer: [88, 36] },
        { t: "label", text: "silk", x: 20, y: 80, size: 3.0 },
        { t: "label", text: "spices", x: 50, y: 88, size: 3.0 },
        { t: "label", text: "glass", x: 78, y: 82, size: 3.0 },
      ],
    },
  },
];

const water = [
  {
    say: "cycle",
    lines: ["_Water cycle_"],
    diagram: { type: "flow", boxes: ["Evaporation", "Condensation", "Precipitation", "Collection"] },
  },
  {
    say: "scene",
    lines: [],
    diagram: {
      type: "sketch",
      box: [100, 90, 920, 420],
      items: [
        { t: "curve", pts: [[5, 70], [30, 68], [55, 72], [80, 69], [95, 71]] },
        { t: "ellipse", x: 25, y: 28, rx: 14, ry: 8, tint: "blue" },
        { t: "ellipse", x: 55, y: 22, rx: 16, ry: 9, tint: "blue" },
        { t: "arrow", from: [30, 60], to: [30, 38], bend: -8 },
        { t: "arrow", from: [50, 32], to: [70, 55], bend: 10 },
        { t: "arrow", from: [72, 58], to: [72, 70], bend: 0 },
        { t: "label", text: "evaporation", x: 18, y: 48, size: 3.2, pointer: [30, 50] },
        { t: "label", text: "clouds", x: 55, y: 8, size: 3.4, pointer: [55, 22] },
        { t: "label", text: "rain", x: 80, y: 48, size: 3.2, pointer: [72, 60] },
        { t: "label", text: "ocean", x: 40, y: 88, size: 3.4, pointer: [40, 72] },
      ],
    },
  },
];

const fbd = [
  {
    say: "FBD",
    lines: ["_Block on ramp_"],
    diagram: {
      type: "sketch",
      box: [120, 90, 860, 400],
      items: [
        { t: "line", from: [15, 80], to: [85, 40] },
        { t: "rect", x: 42, y: 48, w: 14, h: 10 },
        { t: "arrow", from: [49, 53], to: [49, 78] },
        { t: "arrow", from: [49, 53], to: [49, 28] },
        { t: "arrow", from: [49, 53], to: [70, 45] },
        { t: "label", text: "mg", x: 49, y: 90, size: 3.6, pointer: [49, 75] },
        { t: "label", text: "N", x: 49, y: 16, size: 3.6, pointer: [49, 30] },
        { t: "label", text: "f", x: 78, y: 40, size: 3.6, pointer: [68, 46] },
        { t: "label", text: "theta", x: 28, y: 78, size: 3.4 },
      ],
    },
  },
];

const bohr = [
  {
    say: "Bohr",
    lines: ["_Bohr model_"],
    diagram: {
      type: "sketch",
      box: [140, 80, 820, 440],
      items: [
        { t: "circle", x: 50, y: 50, r: 6, tint: "orange" },
        { t: "ellipse", x: 50, y: 50, rx: 16, ry: 16 },
        { t: "ellipse", x: 50, y: 50, rx: 26, ry: 26 },
        { t: "ellipse", x: 50, y: 50, rx: 36, ry: 36 },
        { t: "dot", x: 66, y: 50, r: 1.1 },
        { t: "dot", x: 76, y: 50, r: 1.1 },
        { t: "dot", x: 86, y: 50, r: 1.1 },
        { t: "label", text: "nucleus", x: 50, y: 50, size: 3.2, pointer: [50, 50] },
        { t: "label", text: "n=1", x: 68, y: 34, size: 3.0, pointer: [66, 50] },
        { t: "label", text: "n=2", x: 78, y: 28, size: 3.0, pointer: [76, 50] },
        { t: "label", text: "n=3", x: 90, y: 22, size: 3.0, pointer: [86, 50] },
      ],
    },
  },
];

const pacific = [
  {
    say: "setup",
    lines: ["_Pacific theater_", "Island hopping as logistics + air power"],
    diagram: {
      type: "flow",
      boxes: ["Pearl Harbor", "Midway", "Guadalcanal", "Philippines", "Okinawa"],
    },
  },
  {
    say: "map",
    new_page: true,
    lines: [],
    diagram: {
      type: "sketch",
      box: [90, 70, 960, 500],
      items: [
        {
          t: "curve",
          closed: true,
          tint: "teal",
          pts: [
            [10, 40],
            [25, 30],
            [40, 35],
            [35, 55],
            [18, 60],
          ],
        },
        {
          t: "curve",
          closed: true,
          tint: "blue",
          pts: [
            [55, 45],
            [70, 40],
            [85, 48],
            [80, 65],
            [60, 68],
          ],
        },
        { t: "dot", x: 22, y: 45, r: 1.3 },
        { t: "dot", x: 48, y: 52, r: 1.3 },
        { t: "dot", x: 72, y: 55, r: 1.3 },
        { t: "arrow", from: [22, 45], to: [48, 52], bend: -15 },
        { t: "arrow", from: [48, 52], to: [72, 55], bend: 12 },
        { t: "label", text: "Hawaii", x: 18, y: 22, size: 3.2, pointer: [22, 45] },
        { t: "label", text: "Midway", x: 48, y: 30, size: 3.2, pointer: [48, 52] },
        { t: "label", text: "Japan", x: 78, y: 28, size: 3.2, pointer: [72, 50] },
        { t: "label", text: "supply line", x: 40, y: 70, size: 3.0, pointer: [35, 55] },
      ],
    },
  },
];

const packs = [
  ["circuit-rc", circuit],
  ["history-french", french],
  ["map-silk", silk],
  ["schematic-water", water],
  ["physics-fbd", fbd],
  ["bohr-model", bohr],
  ["history-pacific", pacific],
];

try {
  const caches = fs.readdirSync(path.join(root, "data/sketch_cache")).filter((f) => f.endsWith(".json"));
  let heart = null;
  for (const f of caches) {
    const d = JSON.parse(fs.readFileSync(path.join(root, "data/sketch_cache", f), "utf8"));
    if (String(d.subject || "").toLowerCase().includes("heart")) {
      heart = d;
      break;
    }
  }
  if (heart) {
    packs.push([
      "notebook-heart",
      [
        {
          say: "heart",
          lines: ["_Heart chambers_"],
          draw: "draw_notebook_sketch",
          notebook_sketch: heart,
          new_page: true,
          diagram: {
            type: "sketch",
            box: [100, 70, 920, 480],
            items: [
              { t: "label", text: "RA", x: 35, y: 35, size: 3.6, pointer: [40, 45] },
              { t: "label", text: "LA", x: 62, y: 32, size: 3.6, pointer: [58, 45] },
              { t: "label", text: "RV", x: 38, y: 70, size: 3.6, pointer: [42, 60] },
              { t: "label", text: "LV", x: 60, y: 72, size: 3.6, pointer: [55, 60] },
              { t: "label", text: "aorta", x: 55, y: 12, size: 3.4, pointer: [52, 28] },
            ],
          },
        },
      ],
    ]);
  }
} catch (e) {
  console.log("heart cache skip", e.message);
}

for (const [name, steps] of packs) {
  try {
    const sc = build(steps);
    const detail = `h=${sc.contentHeight} hard=${hard(sc).length} soft=${soft(sc).length} strokes=${sc.strokes.length} pages=${sc.pages}`;
    const softOk = soft(sc).length <= (name.startsWith("map-") || name.startsWith("history-") ? 1 : 0);
    report(`envelope:${name}`, okBuild(sc) && softOk, `${detail} issues=${JSON.stringify(sc.layoutIssues || [])}`);
  } catch (e) {
    report(`envelope:${name}`, false, String(e));
  }
}

if (failures.length) {
  console.error("ENVELOPE_NODE_FAIL", failures.length);
  failures.forEach((f) => console.error(" -", f));
  process.exit(1);
}
console.log("ENVELOPE_NODE_OK");
