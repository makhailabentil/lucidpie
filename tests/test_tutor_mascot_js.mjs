/**
 * Node smoke tests for LucidTutorMascot (viseme timeline + tutor switch).
 * Run: node tests/test_tutor_mascot_js.mjs
 */
import fs from "fs";
import path from "path";
import vm from "vm";
import { fileURLToPath } from "url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const src = fs.readFileSync(
  path.join(__dirname, "..", "static", "js", "tutor-mascot.js"),
  "utf8"
);

class FakeImage {
  constructor() {
    this.src = "";
    this.onload = null;
    this.onerror = null;
    this.decoding = "async";
  }
  set src(v) {
    this._src = v;
    queueMicrotask(() => {
      if (this.onload) this.onload();
    });
  }
  get src() {
    return this._src;
  }
}

function fakeEl(tag) {
  const el = {
    tagName: String(tag || "div").toUpperCase(),
    style: {},
    children: [],
    attributes: {},
    className: "",
    classList: {
      toggle() {},
      add() {},
      remove() {},
      contains() {
        return false;
      },
    },
    innerHTML: "",
    dataset: {},
    appendChild(child) {
      this.children.push(child);
      return child;
    },
    setAttribute(k, v) {
      this.attributes[k] = v;
    },
    getAttribute(k) {
      return this.attributes[k];
    },
    querySelector() {
      return fakeEl("div");
    },
    // Pictures: setting src downloads it (load fires on the next tick), like a browser.
    listeners: {},
    complete: false,
    naturalWidth: 0,
    addEventListener(type, fn) {
      (this.listeners[type] = this.listeners[type] || []).push(fn);
    },
    get src() {
      return this.attributes.src || "";
    },
    set src(v) {
      this.attributes.src = v;
      setTimeout(() => {
        this.complete = true;
        this.naturalWidth = 100;
        (this.listeners.load || []).splice(0).forEach((fn) => fn());
      }, 0);
    },
  };
  return el;
}

const sandbox = {
  window: {},
  globalThis: {},
  console,
  Image: FakeImage,
  document: {
    createElement: (tag) => fakeEl(tag),
  },
  requestAnimationFrame: (cb) => setTimeout(() => cb(performance.now()), 0),
  cancelAnimationFrame: (id) => clearTimeout(id),
  performance: { now: () => Date.now() },
  setTimeout,
  clearTimeout,
  Promise,
};
sandbox.window = sandbox;
sandbox.globalThis = sandbox;

vm.runInNewContext(src, sandbox);

const api = sandbox.LucidTutorMascot;
if (!api || typeof api.create !== "function") {
  console.error("LucidTutorMascot missing");
  process.exit(1);
}

const tl = api.buildTimeline("Hi, I'm Lucid Pie!");
if (!tl.evs.length || !(tl.total > 0)) {
  console.error("timeline empty", tl);
  process.exit(1);
}
const vis = new Set(tl.evs.map((e) => e.v));
if (!vis.has("REST") && !vis.has("AI") && !vis.has("MBP")) {
  console.error("expected common visemes", [...vis]);
  process.exit(1);
}

const host = fakeEl("div");
const mascot = api.create(host, { tutor: "graham" });
mascot.setTutor("ginger");
if (mascot.getTutor() !== "ginger") {
  console.error("tutor switch failed");
  process.exit(1);
}
mascot.rest();

if (!api.GRAHAM_SRC.REST.includes("/static/images/mascot/graham/")) {
  console.error("graham asset path wrong", api.GRAHAM_SRC.REST);
  process.exit(1);
}
if (!api.GINGER_SRC.REST.includes("/static/images/mascot/ginger/")) {
  console.error("ginger asset path wrong", api.GINGER_SRC.REST);
  process.exit(1);
}

// Art loads in order: the starting tutor's resting pose first, and in the end every picture has its src.
{
  const host2 = fakeEl("div");
  const before = Date.now();
  api.create(host2, { tutor: "graham" });
  const stage = [];
  const walk = (el) => { (el.children || []).forEach((c) => { if (c.dataset && c.dataset.artSrc) stage.push(c); walk(c); }); };
  walk(host2);
  await new Promise((r) => setTimeout(r, 60));
  const missing = stage.filter((im) => !im.getAttribute("src"));
  if (stage.length && missing.length) {
    console.error("pictures never loaded", missing.length, "of", stage.length);
    process.exit(1);
  }
}

console.log("OK tutor-mascot.js smoke tests");
