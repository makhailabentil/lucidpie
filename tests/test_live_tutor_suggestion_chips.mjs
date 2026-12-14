/**
 * Smoke tests for Live Tutor empty-state suggestion chips.
 */
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import vm from "node:vm";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const src = fs.readFileSync(path.join(root, "static/js/live-tutor-product.js"), "utf8");

assert.match(src, /function chipsFromSessions/);
assert.match(src, /courseAwareStarters/);
assert.match(src, /rotatedStarters/);
assert.match(src, /looksLikeCourseLabel/);
assert.match(src, /STARTER_POOL/);
assert.match(src, /What do you want to dig into next/);

const poolStart = src.indexOf("  const DEFAULT_CHIPS = [");
const poolEnd = src.indexOf("  const $ = (id)");
const helpersStart = src.indexOf("  function chipKey(text)");
const helpersEnd = src.indexOf("  // ---------- chat empty state ----------");
assert.ok(poolStart > 0 && poolEnd > poolStart);
assert.ok(helpersStart > 0 && helpersEnd > helpersStart);

const excerpt =
  src.slice(poolStart, poolEnd) +
  "\n" +
  src.slice(helpersStart, helpersEnd) +
  `\nglobalThis.__chips = { chipsFromSessions, chipKey, looksLikeCourseLabel, courseAwareStarters, rotatedStarters, STARTER_POOL, DEFAULT_CHIPS };\n`;

const context = vm.createContext({
  console,
  Object,
  String,
  Array,
  Date,
  Math,
  JSON,
  localStorage: {
    store: {
      "lucidpie-lt-courses": JSON.stringify([
        { id: "c1", label: "Quantum Computing", where: "Saved · 1 page" },
        { id: "c2", label: "Calculus · Derivatives", where: "Just started" },
      ]),
    },
    getItem(k) {
      return this.store[k] || null;
    },
    setItem(k, v) {
      this.store[k] = String(v);
    },
  },
  document: {
    getElementById(id) {
      return id === "ltCourseLabel" ? { textContent: "Quantum Computing" } : null;
    },
  },
});

vm.runInContext(
  `
  function $(id) { return document.getElementById(id); }
  function firstName() { return "Developer"; }
  function loadCourses() {
    try { return JSON.parse(localStorage.getItem("lucidpie-lt-courses") || "[]"); }
    catch (_) { return []; }
  }
  ${excerpt}
  `,
  context
);

const {
  chipsFromSessions,
  looksLikeCourseLabel,
  courseAwareStarters,
  rotatedStarters,
} = context.__chips;

assert.equal(looksLikeCourseLabel("Quantum Computing", ["Quantum Computing"]), true);
assert.equal(looksLikeCourseLabel("Explain qubits with a diagram", ["Quantum Computing"]), false);

const starters = courseAwareStarters("Quantum Computing");
assert.ok(starters.length >= 3);

const dupSessions = [
  { title: "Quantum Computing" },
  { title: "Quantum Computing" },
  { title: "Quantum Computing" },
  { title: "What is superposition in simple words?" },
];
const chips = chipsFromSessions(dupSessions, "Quantum Computing");
assert.equal(chips.length, 3);
assert.equal(new Set(chips.map((c) => c.toLowerCase())).size, 3, "no duplicate chips");
assert.ok(!chips.some((c) => c.trim().toLowerCase() === "quantum computing"));
assert.ok(chips.some((c) => /superposition/i.test(c)));

assert.equal(rotatedStarters(3).length, 3);
assert.deepEqual(rotatedStarters(3), rotatedStarters(3), "same day rotation is stable");

console.log("suggestion chips ok");
