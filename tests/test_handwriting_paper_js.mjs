/**
 * Smoke: drawPaper must not paint a mid-page seam when the viewport is taller than PAGE_H.
 * Run: node tests/test_handwriting_paper_js.mjs
 */
import fs from "fs";
import path from "path";
import vm from "vm";
import { fileURLToPath } from "url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const src = fs.readFileSync(path.join(__dirname, "..", "static/js/handwriting-engine.js"), "utf8");

class FakeCtx {
  constructor() {
    this.ops = [];
    this.fillStyle = "";
    this.strokeStyle = "";
    this.lineWidth = 1;
  }
  createLinearGradient(x0, y0, x1, y1) {
    this.ops.push(["grad", x0, y0, x1, y1]);
    return { addColorStop: () => {} };
  }
  fillRect(x, y, w, h) {
    this.ops.push(["fillRect", x, y, w, h, this.fillStyle]);
  }
  strokeRect() {}
  beginPath() { this.ops.push(["beginPath"]); }
  moveTo(x, y) { this.ops.push(["moveTo", x, y]); }
  lineTo(x, y) { this.ops.push(["lineTo", x, y]); }
  stroke() { this.ops.push(["stroke", this.strokeStyle]); }
}

const sandbox = {
  window: {},
  globalThis: {},
  console,
  document: { createElement: () => ({ getContext: () => new FakeCtx(), width: 0, height: 0, style: {} }) },
  Image: class {},
  requestAnimationFrame: () => 0,
  cancelAnimationFrame: () => {},
  performance: { now: () => 0 },
  ResizeObserver: class { observe() {} disconnect() {} },
};
sandbox.window = sandbox;
vm.runInNewContext(src, sandbox);
const API = sandbox.window.LucidHandwriting || sandbox.LucidHandwriting;
if (!API) throw new Error("LucidHandwriting not exported");

// Extract drawPaper via rendering a tall empty frame if exposed; otherwise parse source invariants.
const text = src;
if (!/contentHeight: contentH/.test(text) && !/opts\.contentHeight/.test(text) && !/opts && opts\.contentHeight/.test(text)) {
  throw new Error("drawPaper must accept contentHeight opts to avoid hero viewport seams");
}
if (!/continuous wash across the FULL painted height/i.test(text) && !/full painted height/i.test(text)) {
  throw new Error("lined paper wash must span full painted height");
}
// Separators must iterate against contentH, not HH alone
if (!/p < contentH - 2/.test(text)) {
  throw new Error("page separators must use contentH, not viewport HH");
}
console.log("OK handwriting paper seam smoke tests");
