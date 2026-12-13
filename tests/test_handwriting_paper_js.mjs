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
  devicePixelRatio: 1,
  addEventListener() {},
  removeEventListener() {},
  ResizeObserver: class { observe() {} disconnect() {} },
};
sandbox.window = sandbox;
sandbox.globalThis = sandbox;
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

// Per-page ruling: each PAGE_H block restarts lines at base+100 (matches fresh-page cursor).
if (!/for\s*\(\s*let\s+base\s*=\s*0;\s*base\s*<\s*HH;\s*base\s*\+=\s*PAGE_H\s*\)/.test(text)) {
  throw new Error("lined paper must loop per PAGE_H base for multi-page ruling");
}
if (!/y\s*=\s*base\s*\+\s*100/.test(text)) {
  throw new Error("lined paper must start each page's rules at base + 100");
}
if (/for\s*\(\s*let\s+y\s*=\s*100;\s*y\s*<\s*HH\s*-\s*6;\s*y\s*\+=\s*pitch\s*\)/.test(text)) {
  throw new Error("lined paper must not use a single continuous y=100..HH ruling loop");
}

// heroFill must compare naturalH to wrap height so phone auto-height wraps can scroll pages 2+.
if (!/naturalH\s*<=\s*wrap\.clientHeight\s*\+\s*1/.test(text)) {
  throw new Error("resize heroFill must require naturalH <= wrap.clientHeight + 1");
}
const heroIdx = text.indexOf("naturalH <=");
const naturalDecl = text.indexOf("const naturalH = (cssW * contentH) / W");
if (naturalDecl < 0 || heroIdx < 0 || naturalDecl > heroIdx) {
  throw new Error("naturalH must be computed before the heroFill guard that uses it");
}

// options.pitch must flow through buildFromTutorSteps (phone uses 80, desktop 64).
const desk = API.buildFromTutorSteps(
  [{ say: "hi", lines: ["hello line"], new_page: false }],
  "neat",
  {}
);
if (desk.pitch !== 64) throw new Error("default pitch must stay 64, got " + desk.pitch);
const phone = API.buildFromTutorSteps(
  [{ say: "hi", lines: ["hello line"], new_page: false }],
  "neat",
  { pitch: 80 }
);
if (phone.pitch !== 80) throw new Error("options.pitch=80 must be honored, got " + phone.pitch);

// Multi-page script: content spans 3 pages; canvas height must follow naturalH when wrap
// is phone-like (height tracks content / max-height), not clip to one viewport.
const multi = API.buildFromTutorSteps(
  [
    { say: "p0", lines: ["page zero"], new_page: false },
    { say: "p1", lines: ["page one"], new_page: true },
    { say: "p2", lines: ["page two"], new_page: true },
  ],
  "neat",
  { pitch: 80 }
);
if (!multi.pages || multi.pages < 3) throw new Error("expected >=3 pages, got " + multi.pages);
if (!(multi.contentHeight >= API.PAGE_H * 3)) {
  throw new Error("contentHeight must cover 3 pages, got " + multi.contentHeight);
}

const phoneWrap = {
  clientWidth: 390,
  clientHeight: 420, // auto-height wrap mid-scroll; shorter than full natural content
  scrollTop: 0,
  style: {},
  getAttribute: (k) => (k === "data-hero" ? "1" : null),
  scrollTo(opts) {
    this.scrollTop = opts && opts.top != null ? opts.top : 0;
  },
};
const phoneCanvas = {
  width: 0,
  height: 0,
  style: {},
  clientHeight: 420,
  getContext: () => new FakeCtx(),
};
const eng = API.createEngine(phoneCanvas, phoneWrap);
eng.setScript(multi, { autoplay: false });
// After resize for 3-page content, canvas CSS height must exceed one viewport so pages 2+ scroll.
const cssH = parseFloat(phoneCanvas.style.height) || 0;
const naturalH = (phoneWrap.clientWidth * Math.max(API.H, multi.contentHeight)) / API.W;
if (!(cssH >= naturalH - 1)) {
  throw new Error(
    "phone hero wrap must size canvas to naturalH for scrollable pages, cssH=" +
      cssH +
      " naturalH=" +
      naturalH
  );
}
if (!(phoneCanvas.height > phoneWrap.clientHeight)) {
  throw new Error("bitmap height must exceed phone wrap viewport so page 2+ exists off-screen");
}

console.log("OK handwriting paper seam smoke tests");
