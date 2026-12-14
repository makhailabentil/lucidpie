/**
 * LucidPie Live Handwriting Engine
 * Ported from the interactive handwritten-tutor prototype (stroke-by-stroke canvas).
 */
(function (global) {
"use strict";

 function _nullishCoalesce(lhs, rhsFn) { if (lhs != null) { return lhs; } else { return rhsFn(); } }const W = 1200;
const H = 720;
const PAGE_H = 720;
/** House art: 9. Original Field ink on cream paper + Balanced Field watercolor. */
const PAPER = "#FCFBF7";
const ORIGINAL_INK = "#1E1B18";
const STYLES = {
  neat: { slant: 0.17, wob: 0.14, jit: 0.032, track: 0.75, drift: 0.85, wMul: 1.05, rate: 0.9 },
  fast: { slant: 0.22, wob: 0.28, jit: 0.09, track: 0.5, drift: 2.0, wMul: 1.22, rate: 1.3 },
};
const SPEED_F = {
  // Teacher pacing — synced with narration Slow / Natural / Fast
  slow: 0.78,
  natural: 0.9,
  fast: 1.08,
  // Legacy aliases (fixtures / older UI)
  "1x": 0.9,
  "1.5x": 1.08,
  "2x": 1.35,
};
const INKS = {
  blue: { c: "#1d3f9f", a: "#d92b3a", w: 0.95 },
  black: { c: ORIGINAL_INK, a: "#d92b3a", w: 1.1 },
  burgundy: { c: "#6b1030", a: "#17806a", w: 1.04 },
};
/** Named tutor markers (independent of the student's Ink selector). "ink" = use selector. */
const MARKERS = {
  blue: "#1d4ed8",
  red: "#dc2626",
  green: "#15803d",
  purple: "#7c3aed",
  orange: "#ea580c",
  teal: "#0f766e",
};
const HL_COLOR = "#ffe14a";
/** Balanced Field midpoint hues (Winsor & Newton–style translucent washes). */
const TINTS = {
  pink: "#f2ae6c",
  blue: "#7d9fe9",
  green: "#5d7e4f",
  yellow: "#fedc55",
  purple: "#4c6ba0",
  orange: "#bd7744",
  teal: "#4569ce",
  ochre: "#fedc55",
  slate: "#7e7378",
  olive: "#5d7e4f",
  terra: "#bd7744",
  charcoal: "#1b1715",
  cobalt: "#4569ce",
  amber: "#f2ae6c",
};
const WASH_A1 = 0.42;
const WASH_A2 = 0.58;


const resolveStrokeColor = (st, userInkId) => {
  const ink = INKS[userInkId] || INKS.blue;
  // Notebook-sketch / callout strokes may lock an absolute hex (iOS-safe path stroke only).
  if (st.fixedColor) return st.fixedColor;
  if (st.kind === 2) return st.tint || HL_COLOR;
  const m = st.marker;
  if (m && MARKERS[m]) return MARKERS[m];
  // Default: main ink for writing, accent for annotations (circle/underline/strike)
  return st.kind === 1 ? ink.a : ink.c;
};

const SAMPLE = [
  "Binary search: _halve_ the range each step",
  "It needs a *sorted* array",
  "~Linear scan~ is O(n), this one is ==O(log n)==",
  "Check the middle, too big? go left -> repeat",
].join("\n");

/* ------------------------------------------------------------------ */
/* Glyph table. Grid: cap top 0.5, x-height 3.5, baseline 8, desc 11.5 */
/* Duplicate consecutive points make a sharp corner.                   */
/* ------------------------------------------------------------------ */
const GLYPHS = {
  "a": [5.6, "3.9,4.3 2.6,3.5 1.2,4.3 0.7,5.8 1.2,7.4 2.5,8 3.9,7 | 4,3.6 4,6 4.1,7.6 4.8,8"],
  "b": [5.2, "0.8,0.5 0.8,5 0.8,8 | 0.8,4.8 2,3.6 3.4,4.2 4,5.8 3.4,7.5 2,8 0.8,7.3"],
  "c": [4.8, "4,4.5 3,3.6 1.6,3.9 0.8,5.5 1.2,7.3 2.5,8 4,7.4"],
  "d": [5.6, "3.9,4.4 2.6,3.5 1.2,4.2 0.7,5.8 1.2,7.4 2.6,8 3.9,7.2 | 3.9,0.5 3.9,5 4,7.6 4.7,8"],
  "e": [5, "0.9,5.9 4,5.7 4.1,4.5 3,3.5 1.6,3.8 0.8,5.5 1.2,7.4 2.5,8 3.9,7.4"],
  "f": [4.4, "4.2,1.2 3.4,0.5 2.5,0.8 2.1,2 2.1,8 | 0.8,3.7 3.7,3.7"],
  "g": [5.6, "3.9,4.3 2.6,3.5 1.2,4.3 0.7,5.8 1.2,7.4 2.5,8 3.9,7 | 4,3.6 4,8 3.9,10.3 2.8,11.5 1.2,11.3 0.8,10.4"],
  "h": [5, "0.8,0.5 0.8,8 | 0.8,5.5 1.8,3.8 3.2,3.6 4,4.8 4,8"],
  "i": [2.4, "1.2,3.7 1.2,8 | 1.2,1.8 1.3,2.1"],
  "j": [2.8, "1.6,3.7 1.6,10.3 1,11.5 0.2,11.3 | 1.6,1.8 1.7,2.1"],
  "k": [4.8, "0.8,0.5 0.8,8 | 3.8,3.6 1,6.2 1,6.2 4.2,8"],
  "l": [3, "1.2,0.5 1.2,7.4 1.9,8"],
  "m": [6.5, "0.8,3.7 0.8,8 | 0.8,5.3 1.6,3.8 2.7,3.7 3.2,5 3.2,8 | 3.2,5.3 4,3.8 5.2,3.7 5.7,5 5.7,8"],
  "n": [4.6, "0.8,3.7 0.8,8 | 0.8,5.3 1.7,3.8 3,3.7 3.6,5 3.6,8"],
  "o": [5, "2.5,3.5 1.2,4.1 0.7,5.8 1.2,7.5 2.5,8 3.8,7.5 4.3,5.8 3.8,4.1 2.5,3.6"],
  "p": [5, "0.8,3.7 0.8,11.5 | 0.8,4.8 2,3.6 3.4,4.2 4,5.8 3.4,7.5 2,8 0.8,7.3"],
  "q": [5.6, "3.9,4.3 2.6,3.5 1.2,4.3 0.7,5.8 1.2,7.4 2.5,8 3.9,7 | 4,3.6 4,11.5"],
  "r": [4, "0.8,3.7 0.8,8 | 0.8,5.5 1.5,4 2.5,3.6 3.4,3.9"],
  "s": [4.6, "3.8,4.4 3,3.6 1.7,3.6 1,4.4 1.5,5.5 2.6,5.9 3.7,6.6 3.8,7.5 3,8 1.7,8 0.8,7.3"],
  "t": [3.8, "1.8,1.5 1.8,6.8 2.3,7.8 3.3,7.9 | 0.5,3.7 3.4,3.7"],
  "u": [4.7, "0.8,3.7 0.8,6.3 1.5,7.8 2.7,8 3.9,6.9 | 3.9,3.7 3.9,8"],
  "v": [4.6, "0.6,3.7 2.3,8 2.3,8 4,3.7"],
  "w": [6, "0.5,3.7 1.6,8 1.6,8 3,4.5 3,4.5 4.4,8 4.4,8 5.5,3.7"],
  "x": [4.7, "0.7,3.7 4,8 | 4,3.7 0.7,8"],
  "y": [4.8, "0.7,3.7 2.3,7.8 | 4,3.7 2.3,8 1.7,10.2 0.7,11.3"],
  "z": [4.8, "0.7,3.7 3.9,3.7 3.9,3.7 0.7,8 0.7,8 4,8"],
  "A": [5.6, "0.5,8 2.7,0.5 2.7,0.5 4.9,8 | 1.3,5.5 4.1,5.5"],
  "B": [5.4, "0.8,0.5 0.8,8 | 0.8,0.6 3.2,0.7 4,1.9 3.2,3.9 0.8,4 | 0.8,4 3.6,4.1 4.5,5.8 3.6,7.7 0.8,8"],
  "C": [5.5, "4.8,2 3.8,0.8 2.4,0.5 1,1.5 0.5,4.2 1,6.8 2.4,7.9 3.9,7.7 4.8,6.5"],
  "D": [5.6, "0.8,0.5 0.8,8 | 0.8,0.6 3,0.7 4.6,2.5 4.8,4.3 4.4,6.4 3,7.8 0.8,8"],
  "E": [5, "4.4,0.5 0.8,0.5 0.8,0.5 0.8,8 0.8,8 4.4,8 | 0.8,4.2 3.6,4.2"],
  "F": [5, "4.4,0.5 0.8,0.5 0.8,0.5 0.8,8 | 0.8,4.2 3.6,4.2"],
  "G": [5.6, "4.8,2 3.8,0.8 2.4,0.5 1,1.5 0.5,4.2 1,6.8 2.4,7.9 3.9,7.7 4.8,6.3 4.8,4.8 4.8,4.8 2.9,4.8"],
  "H": [5.4, "0.8,0.5 0.8,8 | 4.4,0.5 4.4,8 | 0.8,4.2 4.4,4.2"],
  "I": [3, "0.5,0.5 2.5,0.5 | 1.5,0.5 1.5,8 | 0.5,8 2.5,8"],
  "J": [4.4, "3.6,0.5 3.6,6.2 3,7.7 1.8,8 0.7,7.3"],
  "K": [5.2, "0.8,0.5 0.8,8 | 4.4,0.5 0.9,4.8 | 2,3.8 4.6,8"],
  "L": [4.8, "0.8,0.5 0.8,8 0.8,8 4.2,8"],
  "M": [5.9, "0.7,8 0.7,0.5 0.7,0.5 2.9,6 2.9,6 5.1,0.5 5.1,0.5 5.1,8"],
  "N": [5.4, "0.8,8 0.8,0.5 0.8,0.5 4.6,8 4.6,8 4.6,0.5"],
  "O": [5.8, "2.8,0.5 1.3,1.2 0.6,3.5 0.7,5.7 1.5,7.5 2.9,8 4.3,7.4 5.1,5.4 5,2.9 4.2,1.1 2.8,0.6"],
  "P": [5, "0.8,0.5 0.8,8 | 0.8,0.6 3.2,0.6 4.3,1.8 3.6,3.8 0.8,4.2"],
  "Q": [5.8, "2.8,0.5 1.3,1.2 0.6,3.5 0.7,5.7 1.5,7.5 2.9,8 4.3,7.4 5.1,5.4 5,2.9 4.2,1.1 2.8,0.6 | 3.2,5.5 5,8.6"],
  "R": [5.2, "0.8,0.5 0.8,8 | 0.8,0.6 3.2,0.6 4.3,1.8 3.6,3.8 0.8,4.2 | 2.4,4.1 4.6,8"],
  "S": [5, "4.4,1.7 3.5,0.7 2.2,0.5 1,1.3 1.1,2.9 2.4,3.9 3.9,4.8 4.6,6 4,7.5 2.6,8 1.2,7.6 0.5,6.5"],
  "T": [5.2, "0.3,0.5 4.9,0.5 | 2.6,0.5 2.6,8"],
  "U": [5.3, "0.8,0.5 0.8,5.6 1.2,7.3 2.6,8 4,7.3 4.5,5.6 4.5,0.5"],
  "V": [5.4, "0.5,0.5 2.7,8 2.7,8 4.9,0.5"],
  "W": [6.6, "0.4,0.5 1.7,8 1.7,8 3.3,2.5 3.3,2.5 4.9,8 4.9,8 6.2,0.5"],
  "X": [5.2, "0.6,0.5 4.6,8 | 4.6,0.5 0.6,8"],
  "Y": [5.2, "0.4,0.5 2.6,4.2 2.6,4.2 4.8,0.5 | 2.6,4.2 2.6,8"],
  "Z": [5.2, "0.7,0.5 4.5,0.5 4.5,0.5 0.7,8 0.7,8 4.7,8"],
  "0": [5, "2.5,0.5 1.2,1.4 0.7,4.2 1.2,7 2.5,8 3.8,7 4.3,4.2 3.8,1.4 2.5,0.6"],
  "1": [3.6, "1.2,2.1 2.6,0.5 2.6,8"],
  "2": [5, "0.8,2 1.5,0.8 2.8,0.5 4,1.3 4,2.8 3,4.5 0.8,8 0.8,8 4.4,8"],
  "3": [5, "0.8,1.5 1.8,0.6 3.1,0.7 3.9,1.7 3.5,3.2 2.2,3.9 3.5,4.5 4.2,5.8 3.8,7.3 2.6,8 1.2,7.8 0.6,6.8"],
  "4": [5.2, "3.6,8 3.6,0.5 3.6,0.5 0.5,5.8 0.5,5.8 4.7,5.8"],
  "5": [5, "4.2,0.5 1.2,0.5 1.2,0.5 0.9,3.7 2.2,3.4 3.6,3.9 4.3,5.5 3.8,7.3 2.5,8 1.2,7.7 0.6,6.8"],
  "6": [5, "3.8,1 2.8,0.5 1.6,1.3 0.8,3.6 0.7,6.2 1.4,7.7 2.6,8 3.9,7.2 4.3,5.7 3.6,4.2 2.4,3.8 1.2,4.3 0.8,5.6"],
  "7": [5, "0.6,0.5 4.4,0.5 4.4,0.5 2,8"],
  "8": [5, "2.5,3.9 1.3,3.2 1,1.9 1.6,0.8 2.5,0.5 3.4,0.8 4,1.9 3.7,3.2 2.5,3.9 1,5 0.7,6.5 1.4,7.7 2.5,8 3.6,7.7 4.3,6.5 4,5 2.5,3.9"],
  "9": [5, "4.2,2.8 3.7,1.2 2.5,0.5 1.2,1 0.7,2.5 1.2,4 2.5,4.5 3.8,4 4.3,2.8 4.2,5 3.5,7 2.5,7.9 1.4,7.8 0.8,7.1"],
  "+": [4.8, "0.7,4.8 4.1,4.8 | 2.4,3.1 2.4,6.5"],
  "-": [4.6, "0.7,4.8 3.9,4.8"],
  "=": [4.8, "0.7,3.9 4.1,3.9 | 0.7,5.8 4.1,5.8"],
  "*": [4.8, "2.4,1.8 2.4,5 | 0.9,2.5 3.9,4.3 | 3.9,2.5 0.9,4.3"],
  "/": [4, "0.7,8.4 3.3,0.3"],
  "\\": [4, "0.7,0.3 3.3,8.4"],
  "(": [3.6, "3.1,0.1 1.7,2.2 1.2,4.8 1.7,7.5 3.1,9.5"],
  ")": [3.6, "0.5,0.1 1.9,2.2 2.4,4.8 1.9,7.5 0.5,9.5"],
  "[": [3.4, "2.8,0.2 1.2,0.2 1.2,0.2 1.2,9.5 1.2,9.5 2.8,9.5"],
  "]": [3.4, "0.6,0.2 2.2,0.2 2.2,0.2 2.2,9.5 2.2,9.5 0.6,9.5"],
  "{": [3.6, "3,0.2 2,0.6 1.8,2 1.8,3.8 1.2,4.8 1.8,5.8 1.8,7.6 2,9 3,9.5"],
  "}": [3.6, "0.6,0.2 1.6,0.6 1.8,2 1.8,3.8 2.4,4.8 1.8,5.8 1.8,7.6 1.6,9 0.6,9.5"],
  "^": [4.6, "0.8,2.5 2.4,0.6 2.4,0.6 4,2.5"],
  ".": [2, "1,7.4 1.1,7.9"],
  ",": [2, "1.2,7.4 1.3,8.2 0.8,9.4"],
  ":": [2, "1,3.9 1.1,4.3 | 1,7.4 1.1,7.9"],
  ";": [2, "1,3.9 1.1,4.3 | 1.2,7.4 1.3,8.2 0.8,9.4"],
  "!": [2.4, "1.2,0.5 1.2,5.8 | 1.2,7.5 1.3,7.9"],
  "?": [4.2, "0.7,1.8 1.4,0.7 2.6,0.5 3.6,1.3 3.5,2.8 2.4,4 2,5.2 2,5.8 | 2,7.5 2.1,7.9"],
  "'": [2, "1,0.5 0.9,2.5"],
  "\"": [3.6, "1,0.5 0.9,2.5 | 2.6,0.5 2.5,2.5"],
  "<": [4.6, "3.9,3.1 0.9,4.8 0.9,4.8 3.9,6.5"],
  ">": [4.6, "0.9,3.1 3.9,4.8 3.9,4.8 0.9,6.5"],
  "_": [4.4, "0,8.8 4.2,8.8"],
  "|": [2.4, "1.2,0.2 1.2,9.8"],
  "~": [4.4, "0.6,5 1.5,3.9 2.6,4.8 3.7,3.8"],
  "%": [5.2, "1.6,0.9 0.8,1.6 1.1,2.6 1.9,2.7 2.4,1.9 1.6,0.9 | 4,0.5 1,8 | 3.6,5.5 3,6.2 3.2,7.3 4,7.5 4.5,6.7 3.6,5.5"],
  "π": [5.2, "0.5,3.8 4.6,3.8 | 1.8,3.8 1.5,8 | 3.4,3.8 3.4,7.4 4,8"],
  "√": [5.4, "0.3,5.8 1.1,5.3 2.2,8.3 2.2,8.3 4.2,0.5 4.2,0.5 5.2,0.5"],
  "→": [6, "0.6,4.8 5.4,4.8 | 3.9,3.1 5.5,4.8 5.5,4.8 3.9,6.5"],
  "←": [6, "5.4,4.8 0.6,4.8 | 2.1,3.1 0.5,4.8 0.5,4.8 2.1,6.5"],
  "≤": [4.6, "3.9,2.3 0.9,3.9 0.9,3.9 3.9,5.5 | 0.9,7.2 3.9,7.2"],
  "≥": [4.6, "0.9,2.3 3.9,3.9 3.9,3.9 0.9,5.5 | 0.9,7.2 3.9,7.2"],
  "≠": [4.8, "0.7,3.9 4.1,3.9 | 0.7,5.8 4.1,5.8 | 3.5,2.5 1.3,7.2"],
  "≈": [4.8, "0.6,3.9 1.5,3 2.5,3.9 3.5,3 4.3,3.8 | 0.6,6 1.5,5.1 2.5,6 3.5,5.1 4.3,5.9"],
  "×": [4.8, "0.9,3.4 3.9,6.4 | 3.9,3.4 0.9,6.4"],
  "÷": [4.8, "0.7,4.8 4.1,4.8 | 2.4,2.7 2.45,3 | 2.4,6.6 2.45,6.9"],
  "∞": [5, "2.5,4.8 1.6,3.6 0.8,4.8 1.6,6 2.5,4.8 3.4,3.6 4.2,4.8 3.4,6 2.5,4.8"],
};





const glyphCache = {};
const getGlyph = (key) => {
  const cached = glyphCache[key];
  if (cached) return cached;
  const raw = GLYPHS[key];
  if (!raw) return null;
  const strokes = raw[1].split("|").map((s) =>
    s
      .trim()
      .split(/\s+/)
      .map((p) => {
        const a = p.split(",");
        return [parseFloat(a[0]), parseFloat(a[1])];
      })
  );
  const g = { w: raw[0], strokes };
  glyphCache[key] = g;
  return g;
};

/* ------------------------------------------------------------------ */
/* Seeded randomness                                                   */
/* ------------------------------------------------------------------ */
const hashStr = (s) => {
  let h = 2166136261;
  for (let i = 0; i < s.length; i++) {
    h ^= s.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return h >>> 0;
};
const rng = (seed) => {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
};

/* ------------------------------------------------------------------ */
/* Geometry: smoothing + stroke construction                           */
/* ------------------------------------------------------------------ */
const catmull = (c, step) => {
  const out = [c[0]];
  for (let i = 0; i < c.length - 1; i++) {
    const p0 = c[Math.max(0, i - 1)];
    const p1 = c[i];
    const p2 = c[i + 1];
    const p3 = c[Math.min(c.length - 1, i + 2)];
    const d = Math.hypot(p2[0] - p1[0], p2[1] - p1[1]);
    const n = Math.max(2, Math.ceil(d / step));
    for (let k = 1; k <= n; k++) {
      const t = k / n;
      const t2 = t * t;
      const t3 = t2 * t;
      const x =
        0.5 *
        (2 * p1[0] + (-p0[0] + p2[0]) * t + (2 * p0[0] - 5 * p1[0] + 4 * p2[0] - p3[0]) * t2 + (-p0[0] + 3 * p1[0] - 3 * p2[0] + p3[0]) * t3);
      const y =
        0.5 *
        (2 * p1[1] + (-p0[1] + p2[1]) * t + (2 * p0[1] - 5 * p1[1] + 4 * p2[1] - p3[1]) * t2 + (-p0[1] + 3 * p1[1] - 3 * p2[1] + p3[1]) * t3);
      out.push([x, y]);
    }
  }
  return out;
};

const smoothPts = (pts, step) => {
  if (pts.length === 1) return [pts[0], [pts[0][0] + 0.4, pts[0][1] + 0.4]];
  const chunks = [[pts[0]]];
  for (let i = 1; i < pts.length; i++) {
    const p = pts[i];
    const q = pts[i - 1];
    if (Math.abs(p[0] - q[0]) < 1e-6 && Math.abs(p[1] - q[1]) < 1e-6) chunks.push([p]);
    else chunks[chunks.length - 1].push(p);
  }
  const out = [];
  chunks.forEach((c, ci) => {
    if (c.length === 1) {
      if (ci === 0) out.push(c[0]);
      return;
    }
    const sm = catmull(c, step);
    sm.forEach((p, pi) => {
      if (pi === 0 && out.length > 0) return;
      out.push(p);
    });
  });
  if (out.length < 2) out.push([out[0][0] + 0.4, out[0][1] + 0.4]);
  return out;
};

const makeStroke = (raw, kind, w0, wob, rand) => {
  const sm = smoothPts(raw, 4);
  const n = sm.length;
  const ph1 = rand() * 6.283;
  const ph2 = rand() * 6.283;
  const l1 = 38 + rand() * 30;
  const l2 = 17 + rand() * 10;
  const xs = [];
  const ys = [];
  let acc = 0;
  for (let i = 0; i < n; i++) {
    if (i > 0) acc += Math.hypot(sm[i][0] - sm[i - 1][0], sm[i][1] - sm[i - 1][1]);
    const a = sm[Math.max(0, i - 1)];
    const b = sm[Math.min(n - 1, i + 1)];
    let tx = b[0] - a[0];
    let ty = b[1] - a[1];
    const tl = Math.hypot(tx, ty) || 1;
    tx /= tl;
    ty /= tl;
    const off = wob * (0.7 * Math.sin((acc * 6.283) / l1 + ph1) + 0.3 * Math.sin((acc * 6.283) / l2 + ph2));
    xs.push(sm[i][0] - ty * off);
    ys.push(sm[i][1] + tx * off);
  }
  const cum = [0];
  for (let i = 1; i < n; i++) cum.push(cum[i - 1] + Math.hypot(xs[i] - xs[i - 1], ys[i] - ys[i - 1]));
  const len = cum[n - 1];
  const ws = [];
  for (let i = 0; i < n; i++) {
    if (kind === 2) {
      ws.push(w0);
      continue;
    }
    const a = Math.max(0, i - 1);
    const b = Math.min(n - 1, i + 1);
    const dl = Math.hypot(xs[b] - xs[a], ys[b] - ys[a]) || 1;
    const down = (ys[b] - ys[a]) / dl;
    let m = 1 + 0.22 * down;
    const d0 = cum[i];
    const dEnd = len - cum[i];
    if (d0 < 7) m *= 0.62 + 0.38 * (d0 / 7);
    const tp = Math.min(22, len * 0.2);
    if (tp > 0 && dEnd < tp) m *= 0.4 + 0.6 * (dEnd / tp);
    m *= 1 + 0.05 * Math.sin(cum[i] / 8 + ph2);
    if (len < 9) m *= 1.6;
    ws.push(w0 * m);
  }
  return { x: xs, y: ys, w: ws, c: cum, len, kind, marker: null, t0: 0, tw: 0, t1: 0 };
};



const crPt = (p0, p1, p2, p3, t) => {
  const t2 = t * t;
  const t3 = t2 * t;
  return [
    0.5 * (2 * p1[0] + (-p0[0] + p2[0]) * t + (2 * p0[0] - 5 * p1[0] + 4 * p2[0] - p3[0]) * t2 + (-p0[0] + 3 * p1[0] - 3 * p2[0] + p3[0]) * t3),
    0.5 * (2 * p1[1] + (-p0[1] + p2[1]) * t + (2 * p0[1] - 5 * p1[1] + 4 * p2[1] - p3[1]) * t2 + (-p0[1] + 3 * p1[1] - 3 * p2[1] + p3[1]) * t3),
  ];
};

const closedDense = (c, step) => {
  const n = c.length;
  const out = [];
  for (let i = 0; i < n; i++) {
    const p0 = c[(i + n - 1) % n];
    const p1 = c[i];
    const p2 = c[(i + 1) % n];
    const p3 = c[(i + 2) % n];
    const m = Math.max(2, Math.ceil(Math.hypot(p2[0] - p1[0], p2[1] - p1[1]) / step));
    for (let k = 0; k < m; k++) out.push(crPt(p0, p1, p2, p3, k / m));
  }
  out.push([out[0][0], out[0][1]]);
  return out;
};

const hatchPath = (poly, rw) => {
  let y0 = 1e9;
  let y1 = -1e9;
  let x0 = 1e9;
  let x1 = -1e9;
  poly.forEach((p) => {
    y0 = Math.min(y0, p[1]);
    y1 = Math.max(y1, p[1]);
    x0 = Math.min(x0, p[0]);
    x1 = Math.max(x1, p[0]);
  });
  const out = [];
  const inset = rw * 0.3;
  let dir = 1;
  for (let y = y0 + rw * 0.5; y <= y1 - rw * 0.2 + 0.001; y += rw * 0.8) {
    let xa = 1e9;
    let xb = -1e9;
    for (let i = 0; i < poly.length; i++) {
      const a = poly[i];
      const b = poly[(i + 1) % poly.length];
      if ((a[1] <= y && b[1] > y) || (b[1] <= y && a[1] > y)) {
        const x = a[0] + ((y - a[1]) / (b[1] - a[1])) * (b[0] - a[0]);
        xa = Math.min(xa, x);
        xb = Math.max(xb, x);
      }
    }
    const l = xa + inset;
    const r = xb - inset;
    if (xa < xb && r > l) {
      if (dir > 0) {
        out.push([l, y]);
        out.push([r, y]);
      } else {
        out.push([r, y]);
        out.push([l, y]);
      }
      dir = -dir;
    }
  }
  if (out.length < 2) {
    const cy = (y0 + y1) / 2;
    return [
      [x0 + (x1 - x0) * 0.25, cy],
      [x0 + (x1 - x0) * 0.75, cy],
    ];
  }
  return out;
};
/* ------------------------------------------------------------------ */
/* Text parsing: inline cues, superscripts, math tokens                */
/* ------------------------------------------------------------------ */
const CUE_MARKS = [
  { m: "==", cue: "highlight" },
  { m: "*", cue: "circle" },
  { m: "_", cue: "underline" },
  { m: "~", cue: "strike" },
];

const parseCues = (line) => {
  const out = [];
  let i = 0;
  let spanId = 0;
  const openOk = (p) => p === "" || /[\s(\[{"']/.test(p);
  const closeOk = (n) => n === "" || /[\s.,;:!?)\]}"']/.test(n);
  while (i < line.length) {
    let matched = false;
    for (let mi = 0; mi < CUE_MARKS.length; mi++) {
      const m = CUE_MARKS[mi].m;
      if (!line.startsWith(m, i)) continue;
      const prev = i > 0 ? line.charAt(i - 1) : "";
      const nxt = i + m.length < line.length ? line.charAt(i + m.length) : "";
      if (!openOk(prev) || nxt === "" || /\s/.test(nxt) || nxt === m.charAt(0)) continue;
      let j = line.indexOf(m, i + m.length + 1);
      while (j !== -1) {
        const before = line.charAt(j - 1);
        const after = j + m.length < line.length ? line.charAt(j + m.length) : "";
        if (!/\s/.test(before) && closeOk(after)) break;
        j = line.indexOf(m, j + 1);
      }
      if (j === -1) continue;
      spanId++;
      for (let k = i + m.length; k < j; k++) out.push({ ch: line.charAt(k), cue: CUE_MARKS[mi].cue, span: spanId });
      i = j + m.length;
      matched = true;
      break;
    }
    if (!matched) {
      out.push({ ch: line.charAt(i), cue: null, span: 0 });
      i++;
    }
  }
  return out;
};

const toAtoms = (chs) => {
  const atoms = [];
  const isL = (c) => /[A-Za-z]/.test(c);
  const put = (g, k, raise, c) => {
    atoms.push({ g, k, raise, cue: c.cue, span: c.span });
  };
  let i = 0;
  while (i < chs.length) {
    const c = chs[i];
    const ch = c.ch;
    const at = (o) => (i + o >= 0 && i + o < chs.length ? chs[i + o].ch : "");
    const two = ch + at(1);
    if (two === "->") {
      put("→", 1, 0, c);
      i += 2;
      continue;
    }
    if (two === "<-") {
      put("←", 1, 0, c);
      i += 2;
      continue;
    }
    if (two === "<=") {
      put("≤", 1, 0, c);
      i += 2;
      continue;
    }
    if (two === ">=") {
      put("≥", 1, 0, c);
      i += 2;
      continue;
    }
    if (two === "!=") {
      put("≠", 1, 0, c);
      i += 2;
      continue;
    }
    if (ch === "p" && at(1) === "i" && !isL(at(-1)) && !isL(at(2))) {
      put("π", 1, 0, c);
      i += 2;
      continue;
    }
    if (ch === "s" && at(1) === "q" && at(2) === "r" && at(3) === "t" && !isL(at(-1)) && !isL(at(4))) {
      put("√", 1, 0, c);
      i += 4;
      continue;
    }
    if (ch === "^" || (ch === "_" && at(-1) !== "" && /[A-Za-z0-9)]/.test(at(-1)))) {
      const up = ch === "^";
      let grp = [];
      let j = i + 1;
      if (at(1) === "{") {
        let e = i + 2;
        while (e < chs.length && chs[e].ch !== "}") e++;
        if (e < chs.length) {
          grp = chs.slice(i + 2, e);
          j = e + 1;
        }
      } else if (up && (/[0-9]/.test(at(1)) || (at(1) === "-" && /[0-9]/.test(at(2))))) {
        let e = i + 1;
        if (chs[e].ch === "-") e++;
        while (e < chs.length && /[0-9]/.test(chs[e].ch)) e++;
        grp = chs.slice(i + 1, e);
        j = e;
      } else if (up && isL(at(1)) && !isL(at(2))) {
        grp = [chs[i + 1]];
        j = i + 2;
      } else if (!up && isL(at(-1)) && /[0-9]/.test(at(1))) {
        let e = i + 1;
        while (e < chs.length && /[0-9]/.test(chs[e].ch)) e++;
        if (!isL(e < chs.length ? chs[e].ch : "")) {
          grp = chs.slice(i + 1, e);
          j = e;
        }
      }
      if (grp.length > 0) {
        grp.forEach((gc) => {
          if (gc.ch !== " ") put(gc.ch, 0.62, up ? 3.3 : -2.2, gc);
        });
        i = j;
        continue;
      }
    }
    put(ch, 1, 0, c);
    i++;
  }
  return atoms;
};

const adv = (a, s, track) => {
  if (a.g === " ") return 2.7 * s;
  const g = getGlyph(a.g);
  const w = g ? g.w : 3.4;
  return (w + track) * a.k * s;
};
const lineWidth = (list, s, track) => {
  let w = 0;
  list.forEach((a) => {
    w += adv(a, s, track);
  });
  return w;
};
const breakLines = (atoms, s, track, avail, wrap) => {
  if (!wrap) return [atoms];
  // Keep parenthesized / math chunks together so expressions never split mid-formula.
  const words = [];
  let cur = [];
  let depth = 0;
  atoms.forEach((a) => {
    cur.push(a);
    if (a.g === "(" || a.g === "[" || a.g === "{") depth++;
    if (a.g === ")" || a.g === "]" || a.g === "}") depth = Math.max(0, depth - 1);
    if (a.g === " " && depth === 0) {
      words.push(cur);
      cur = [];
    }
  });
  if (cur.length > 0) words.push(cur);
  const lines = [];
  let line = [];
  let lw = 0;
  words.forEach((wd) => {
    const ww = lineWidth(wd, s, track);
    const chunk = wd.map((a) => a.g).join("");
    const unbreakable = /[=√^_]|lim|f'\(|\/\s*\(|→/.test(chunk);
    if (lw + ww > avail + 1 && line.length > 0 && !unbreakable) {
      lines.push(line);
      line = [];
      lw = 0;
    } else if (lw + ww > avail + 1 && line.length > 0 && unbreakable) {
      // Prefer starting a new line before an unbreakable math chunk rather than splitting it.
      lines.push(line);
      line = [];
      lw = 0;
    }
    line = line.concat(wd);
    lw += ww;
  });
  if (line.length > 0) lines.push(line);
  return lines.map((l) => {
    const out = l.slice();
    while (out.length > 0 && out[out.length - 1].g === " ") out.pop();
    return out;
  });
};

const looksLikeEquation = (str) => {
  const t = String(str || "");
  if (!t) return false;
  if (/[=∫∑√π≤≥≠]/.test(t)) return true;
  if (/\b(lim|sin|cos|tan|log|ln|dy|dx)\b|_\{|\^[0-9({]|f'\(|→|->/.test(t)) return true;
  if (/\([^)]*\)\s*\/\s*\(/.test(t)) return true;
  const opens = (t.match(/\(/g) || []).length;
  const closes = (t.match(/\)/g) || []).length;
  if (opens !== closes) return true;
  return false;
};

/* ------------------------------------------------------------------ */
/* Script builder: turns lesson description into timed strokes         */
/* ------------------------------------------------------------------ */
const TALL = /[A-Zbdfhklt0-9()[\]{}|/!?'"^]/;
const DESC = /[gjpqy(),;[\]{}|/]/;

const buildScript = (lesson, styleId, custom) => {
  const cfg = STYLES[styleId];
  const seedKey = lesson + "|" + styleId + "|" + custom.length;
  const seedBase = hashStr(seedKey);
  const strokes = [];
  const steps = [];
  let cur = 0;
  let penX = 150;
  let penY = 50;
  let pend = 0.4;
  let counter = 0;

  const addStroke = (st, pre, v) => {
    const p0 = pend + pre;
    pend = 0;
    const dist = Math.hypot(st.x[0] - penX, st.y[0] - penY);
    const travel = strokes.length === 0 ? 0.3 : 0.02 + Math.min(0.5, dist / 2400);
    st.t0 = cur + p0;
    st.tw = st.t0 + travel;
    st.t1 = st.tw + Math.max(0.05, st.len / v);
    cur = st.t1;
    const n = st.x.length;
    penX = st.x[n - 1];
    penY = st.y[n - 1];
    strokes.push(st);
    if (steps.length > 0) steps[steps.length - 1].end = cur;
  };

  const poly = (pts, o = {}) => {
    counter++;
    const rand = rng(seedBase + counter * 104729);
    const st = makeStroke(pts, _nullishCoalesce(o.kind, () => ( 0)), (_nullishCoalesce(o.w, () => ( 2.8))) * cfg.wMul, _nullishCoalesce(o.wob, () => ( 1.5 * (0.5 + cfg.wob * 2))), rand);
    addStroke(st, _nullishCoalesce(o.pre, () => ( 0.05)), _nullishCoalesce(o.v, () => ( 520)));
  };

  const ellipse = (cx, cy, rx, ry, o = {}) => {
    counter++;
    const rand = rng(seedBase + counter * 7717);
    const a0 = -Math.PI / 2 - 0.5 + (rand() - 0.5) * 0.8;
    const turns = 1.06 + rand() * 0.05;
    const tilt = (rand() - 0.5) * 0.08;
    const ph = rand() * 6;
    const pts = [];
    const N = 30;
    for (let i = 0; i <= N; i++) {
      const t = i / N;
      const a = a0 - t * turns * Math.PI * 2;
      const r = 1 + 0.03 * Math.sin(t * 9 + ph) + 0.04 * t;
      const ex = Math.cos(a) * rx * r;
      const ey = Math.sin(a) * ry * r;
      pts.push([cx + ex * Math.cos(tilt) - ey * Math.sin(tilt), cy + ex * Math.sin(tilt) + ey * Math.cos(tilt)]);
    }
    poly(pts, o);
  };

  const arrow = (x0, y0, x1, y1, bend, o = {}) => {
    const dx = x1 - x0;
    const dy = y1 - y0;
    const len = Math.hypot(dx, dy) || 1;
    const cx = (x0 + x1) / 2 + (dy / len) * bend * len;
    const cy = (y0 + y1) / 2 - (dx / len) * bend * len;
    const kind = _nullishCoalesce(o.kind, () => ( 1));
    const pts = [];
    for (let i = 0; i <= 14; i++) {
      const t = i / 14;
      const u = 1 - t;
      pts.push([u * u * x0 + 2 * u * t * cx + t * t * x1, u * u * y0 + 2 * u * t * cy + t * t * y1]);
    }
    poly(pts, { kind, w: o.w, wob: o.wob, pre: _nullishCoalesce(o.pre, () => ( 0.15)), v: o.v });
    const ang = Math.atan2(y1 - cy, x1 - cx);
    const hl = _nullishCoalesce(o.head, () => ( Math.min(22, 0.35 * len + 6)));
    const a1 = ang + Math.PI - 0.5;
    const a2 = ang + Math.PI + 0.5;
    poly(
      [
        [x1 + Math.cos(a1) * hl, y1 + Math.sin(a1) * hl],
        [x1, y1],
        [x1, y1],
        [x1 + Math.cos(a2) * hl, y1 + Math.sin(a2) * hl],
      ],
      { kind, w: o.w, wob: 0.4, pre: 0.02, v: 380 }
    );
  };

  const bracket = (x, y0, y1, dir, o = {}) => {
    const mid = (y0 + y1) / 2;
    poly(
      [
        [x - 4 * dir, y0],
        [x + 8 * dir, y0 + 10],
        [x + 10 * dir, mid - 22],
        [x + 14 * dir, mid - 4],
        [x + 28 * dir, mid],
        [x + 14 * dir, mid + 4],
        [x + 10 * dir, mid + 22],
        [x + 8 * dir, y1 - 10],
        [x - 4 * dir, y1],
      ],
      { kind: _nullishCoalesce(o.kind, () => ( 1)), w: _nullishCoalesce(o.w, () => ( 3.2)), wob: 1.2, pre: _nullishCoalesce(o.pre, () => ( 0.2)), v: _nullishCoalesce(o.v, () => ( 460)) }
    );
  };

  const mark = (sp, cueOverride) => {
    const cue = _nullishCoalesce(cueOverride, () => ( sp.cue));
    counter++;
    const rand = rng(seedBase + 99991 + Math.floor(sp.x0 * 7 + sp.top * 13) + counter);
    const cx = (sp.x0 + sp.x1) / 2;
    const cy = (sp.top + sp.bot) / 2;
    const wA = 3.1;
    if (cue === "circle") {
      ellipse(cx, cy, (sp.x1 - sp.x0) / 2 + 16 + sp.s * 0.5, (sp.bot - sp.top) / 2 + 8, { kind: 1, w: wA, wob: 1.4, pre: 0.25, v: 620 });
    } else if (cue === "underline") {
      const yb = sp.bot + 5;
      const len = sp.x1 - sp.x0 + 12;
      const n = Math.max(3, Math.round(len / 50) + 1);
      const ph = rand() * 6;
      const pts = [];
      for (let i = 0; i < n; i++) {
        const u = i / (n - 1);
        pts.push([sp.x0 - 6 + u * len, yb + (u - 0.5) * 3 + Math.sin(u * 7 + ph) * 2.2]);
      }
      poly(pts, { kind: 1, w: wA, wob: 1.0, pre: 0.2, v: 640 });
    } else if (cue === "strike") {
      poly(
        [
          [sp.x0 - 8, cy + 6],
          [cx, cy - 1],
          [sp.x1 + 8, cy - 7],
        ],
        { kind: 1, w: wA + 0.4, wob: 1.2, pre: 0.2, v: 700 }
      );
    } else {
      poly(
        [
          [sp.x0 - 8, cy + 1],
          [sp.x1 + 8, cy - 2],
        ],
        { kind: 2, w: (sp.bot - sp.top) * 0.9, wob: 0, pre: 0.2, v: 1100 }
      );
    }
  };

  const step = (cap, pause) => {
    steps.push({ cap, start: cur, end: cur });
    pend = _nullishCoalesce(pause, () => ( (steps.length === 1 ? 0.4 : 0.9)));
  };

  const measure = (str, s) => lineWidth(toAtoms(parseCues(str)), s, cfg.track);

  let lineCounter = 0;
  const text = (str, x, baseY, s0, o = {}) => {
    const atoms = toAtoms(parseCues(str));
    const avail = (_nullishCoalesce(o.maxX, () => ( W - 36))) - x;
    let s = s0;
    if (!o.wrap && o.align !== "center" && o.align !== "right") {
      const w0 = lineWidth(atoms, s, cfg.track);
      if (w0 > avail) s = (s0 * avail) / w0;
    }
    let lines = breakLines(atoms, s, cfg.track, avail, !!o.wrap);
    if (o.maxLines !== undefined && lines.length > o.maxLines) lines = lines.slice(0, Math.max(0, o.maxLines));
    const spansAll = [];
    let minX = 1e9;
    let maxX = -1e9;
    const kind = _nullishCoalesce(o.color, () => ( 0));
    lines.forEach((line, li) => {
      lineCounter++;
      const by = baseY + li * (_nullishCoalesce(o.step, () => ( 72)));
      const w = lineWidth(line, s, cfg.track);
      const ox = o.align === "center" ? x - w / 2 : o.align === "right" ? x - w : x;
      minX = Math.min(minX, ox);
      maxX = Math.max(maxX, ox + w);
      const rand = rng(seedBase + lineCounter * 7919 + li * 131);
      const slope = (rand() - 0.5) * 2 * cfg.drift * 0.004;
      const ph = rand() * 6;
      const sp = [];
      let pxc = ox;
      let wordStart = true;
      let first = true;
      line.forEach((a) => {
        const aw = adv(a, s, cfg.track);
        if (a.g === " ") {
          pxc += aw;
          wordStart = true;
          return;
        }
        const g = getGlyph(a.g);
        const jit = 1 + (rand() - 0.5) * 2 * cfg.jit;
        const sl = cfg.slant + (rand() - 0.5) * 0.06;
        const drift = (pxc - ox) * slope + Math.sin((pxc - ox) / 110 + ph) * cfg.drift * 0.6 + (rand() - 0.5) * cfg.drift;
        const gs = s * a.k * jit;
        const bl = by + drift - a.raise * s;
        if (g) {
          g.strokes.forEach((gst, si) => {
            const pts = gst.map((p) => [pxc + (p[0] + sl * (8 - p[1])) * gs, bl + (p[1] - 8) * gs]);
            const rr = rng(seedBase + lineCounter * 31337 + Math.floor(pxc * 3) + si * 17);
            const st = makeStroke(pts, kind, s * 0.4 * cfg.wMul * (a.k < 1 ? 0.85 : 1), cfg.wob * gs, rr);
            const pre = si === 0 ? (first ? 0.14 : wordStart ? 0.1 : 0.005) : 0.025;
            addStroke(st, pre, 480);
          });
        }
        if (a.cue) {
          let rec = sp.length > 0 && sp[sp.length - 1].id === a.span ? sp[sp.length - 1] : undefined;
          if (!rec) {
            rec = { id: a.span, cue: a.cue, x0: pxc, x1: pxc + aw, tall: false, desc: false };
            sp.push(rec);
          }
          rec.x1 = pxc + aw - cfg.track * s * 0.5;
          if (TALL.test(a.g) && a.k === 1) rec.tall = true;
          if (DESC.test(a.g) && a.k === 1) rec.desc = true;
        }
        pxc += aw;
        wordStart = false;
        first = false;
      });
      const made = sp.map(
        (r) => ({
          x0: r.x0,
          x1: r.x1,
          top: by - (r.tall ? 7.7 : 4.7) * s,
          bot: by + (r.desc ? 3.2 : 0.5) * s,
          cue: r.cue,
          s,
        })
      );
      made.forEach((m) => spansAll.push(m));
      if (!o.defer) made.forEach((m) => mark(m));
    });
    return { x0: minX, x1: maxX, spans: spansAll, s, lines: lines.length };
  };

  const b = { track: cfg.track, step, text, mark, poly, ellipse, arrow, bracket, measure };
  const pitch = LESSONS[lesson](b, custom);
  return { strokes, steps, total: cur + 0.8, pitch };
};

/* ------------------------------------------------------------------ */
/* Lessons                                                             */
/* ------------------------------------------------------------------ */
const BL = (k) => 100 + 72 * k;
const LX = 140;
const S0 = 6.3;

const lessonMerge = (b) => {
  b.step("Today's question: why does merge sort run in O(n log n) time? Let's work it out together.");
  b.text("_Merge Sort_: why O(n log n)?", LX, BL(0), S0);

  b.step("Merge sort sorts the left half, sorts the right half — that's the 2T(n/2) — and then merges them, which costs about n steps.");
  b.text("T(n) = 2T(n/2) + *n*", LX, BL(1), S0);

  const ns = 4.4;
  const node = (cx, cy, r, label, s) => {
    b.ellipse(cx, cy, r, r * 0.94, { kind: 0, w: 2.6, wob: 1.0, pre: 0.1 });
    b.text(label, cx, cy + 3.75 * s, s, { align: "center" });
  };
  const edge = (px, py, cx, cy, r) => {
    const dx = cx - px;
    const dy = cy - py;
    const l = Math.hypot(dx, dy);
    const ux = dx / l;
    const uy = dy / l;
    b.poly(
      [
        [px + ux * r * 0.97, py + uy * r * 0.94],
        [cx - ux * r * 0.97, cy - uy * r * 0.94],
      ],
      { kind: 0, w: 2.4, wob: 0.9, pre: 0.05 }
    );
  };
  const rootX = 380;
  const rootY = 282;
  const y1 = 382;
  const y2 = 482;
  const l1 = [255, 505];
  const l2 = [192, 318, 442, 568];

  b.step("Unroll it. The top call does n work to merge, and it spawns two sub-problems of size n/2.");
  node(rootX, rootY, 30, "n", 5);
  l1.forEach((x) => edge(rootX, rootY, x, y1, 32));
  l1.forEach((x) => node(x, y1, 34, "n/2", ns));

  b.step("Each of those spawns two more with size n/4, and the halving continues until we hit single elements.");
  l2.forEach((x, i) => edge(l1[Math.floor(i / 2)], y1, x, y2, 34));
  l2.forEach((x) => node(x, y2, 34, "n/4", ns));
  l2.forEach((x) => b.text("...", x, 548, 5, { align: "center" }));

  b.step("Now add up the work on each level. Level one is n. Level two is two halves, still n. Level three is four quarters: n again.");
  b.text("_work per level:_", 640, 236, 4.2, { color: 1 });
  b.text("n", 640, rootY + 3.75 * 5, 5);
  b.text("2 * n/2 = n", 640, y1 + 3.75 * 5, 5);
  b.text("4 * n/4 = n", 640, y2 + 3.75 * 5, 5);

  b.step("How many levels are there? We halve n until we reach 1, and that takes log base 2 of n halvings.");
  b.bracket(955, 252, 516, 1);
  b.text("log_{2}(n)", 995, 380, 4.8, { color: 1, maxX: 1180 });
  b.text("levels", 995, 440, 4.8, { color: 1, maxX: 1180 });

  b.step("So the total is n work on every level, times log n levels.");
  b.text("total = n * log_{2}(n)", LX, BL(7), S0);

  b.step("That's O(n log n). Circle it — that's the answer.");
  const fin = b.text("-> ==O(n log n)==", LX, BL(8), S0);
  if (fin.spans.length > 0) b.mark(fin.spans[0], "circle");
  return 72;
};

const lessonChain = (b) => {
  b.step("The chain rule peels a function from the outside in. Let's differentiate (3x² + 1) raised to the fourth power.");
  b.text("Chain Rule: peel the onion", LX, BL(0), S0);
  const prob = b.text("d/dx (_3x^2 + 1_)^4", LX, BL(1), S0, { defer: true });

  b.step("The inside function is u equals 3x² plus 1 — I'll underline it. The outside function is just y equals u to the fourth.");
  if (prob.spans.length > 0) b.mark(prob.spans[0]);
  b.text("inner: u = 3x^2 + 1", LX, BL(2), S0);
  b.text("outer: y = u^4", LX, BL(3), S0);

  b.step("Differentiate the outside and leave the inside alone: dy/du is four u cubed.");
  const r4 = b.text("dy/du = *4u^3*", LX, BL(4), S0);

  b.step("Now differentiate the inside: du/dx is six x.");
  const r5 = b.text("du/dx = *6x*", LX, BL(5), S0);

  b.step("The chain rule says: multiply the two pieces — outer derivative times inner derivative.");
  const a4 = r4.spans[0];
  const a5 = r5.spans[0];
  if (a4 && a5) {
    const ax = Math.max(a4.x1, a5.x1) + 34;
    b.arrow(ax, (a4.top + a4.bot) / 2, ax, (a5.top + a5.bot) / 2 - 6, 0.45, { head: 16 });
    b.text("multiply!", ax + 46, (a4.top + a5.bot) / 2 + 12, 5, { color: 1 });
  }

  b.step("So dy/dx is 4u³ times 6x. Now substitute u back in: 3x² plus 1.");
  b.text("dy/dx = 4u^3 * 6x", LX, BL(6), S0);
  b.text("= 4(3x^2 + 1)^3 * 6x", LX, BL(7), S0);

  b.step("Multiply 4 times 6x to get 24x. That's the derivative — circled.");
  b.text("= *24x(3x^2 + 1)^3*", LX, BL(8), S0);

  b.step("Geometrically, that expression is the slope of the tangent line to y = (3x² + 1)⁴ at each x.");
  const ox = 850;
  const oy = 668;
  b.arrow(ox, oy, 1140, oy, 0, { kind: 0, head: 12, w: 2.4, wob: 0.8 });
  b.arrow(ox, oy, ox, 440, 0, { kind: 0, head: 12, w: 2.4, wob: 0.8 });
  b.text("x", 1146, oy + 14, 3.6);
  b.text("y", ox - 6, 424, 3.6, { align: "center" });
  const curve = [];
  for (let i = 0; i <= 10; i++) {
    const t = i / 10;
    curve.push([ox + 6 + t * 270, oy - 4 - (20 * t + 180 * t * t * t)]);
  }
  b.poly(curve, { kind: 0, w: 3, wob: 1.2, pre: 0.2, v: 380 });
  const t0 = 0.6;
  const px = ox + 6 + t0 * 270;
  const py = oy - 4 - (20 * t0 + 180 * t0 * t0 * t0);
  const slope = -(20 + 540 * t0 * t0) / 270;
  b.poly(
    [
      [px - 85, py - slope * 85],
      [px + 85, py + slope * 85],
    ],
    { kind: 1, w: 3, wob: 0.8, pre: 0.2, v: 420 }
  );
  b.ellipse(px, py, 6, 6, { kind: 1, w: 2.6, wob: 0.4, pre: 0.1 });
  b.text("tangent", 872, 520, 4, { color: 1 });
  b.arrow(1015, 508, px + 38, py + slope * 38 - 10, 0.25, { head: 12 });
  return 72;
};

const lessonBayes = (b) => {
  b.step("Let's build some intuition for Bayes' theorem. We'll start with the rule itself.");
  b.text("Bayes' Theorem: intuition", LX, BL(0), S0);
  const f = b.text("P(A|B) = ==P(B|A)== * ==P(A)== / P(B)", LX, BL(1), S0, { defer: true });

  b.step("Two pieces matter most. I'll highlight the likelihood, P(B given A), and the prior, P(A).");
  f.spans.forEach((sp) => b.mark(sp));

  b.step("The likelihood asks: if my hypothesis were true, how likely is this evidence? The prior asks: how plausible was the hypothesis before I saw anything?");
  const names = ["likelihood", "prior"];
  f.spans.forEach((sp, i) => {
    const cx = (sp.x0 + sp.x1) / 2;
    b.text(_nullishCoalesce(names[i], () => ( "")), cx, BL(3), 4.6, { align: "center", color: 1 });
    b.arrow(cx, BL(3) - 4.6 * 7.7 - 10, cx, sp.bot + 12, 0.2, { head: 14 });
  });

  b.step("Careful — the classic mistake is treating P(A given B) as if it were P(B given A). They are not the same thing, so I'm crossing that out.");
  const m = b.text("~P(A|B) = P(B|A)~", LX, BL(4), S0);
  b.text("<- common mistake!", m.x1 + 40, BL(4), 5, { color: 1 });

  b.step("Quick example: 1% of people are sick, the test catches 90% of the sick, and about 9.8% of everyone tests positive.");
  b.text("prior 1%, hit rate 90%, P(+) ≈ 0.098", LX, BL(5), 5.6);

  b.step("Plug it into Bayes: 0.9 times 0.01, divided by 0.098, is about 0.09.");
  b.text("P(sick|+) = 0.9 * 0.01 / 0.098 ≈ 0.09", LX, BL(6), 5.6);

  b.step("Only about 9% — because the prior was so low. That's why base rates matter so much.");
  b.text("-> only *9%* even after a positive test!", LX, BL(7), 5.6);
  return 72;
};

const lessonCustom = (b, custom) => {
  const raw = custom.split("\n").map((l) => l.replace(/\s+$/, ""));
  while (raw.length > 0 && raw[raw.length - 1] === "") raw.pop();
  if (raw.length === 0) {
    b.step("Type some notes below, then press Write it.");
    b.text("Type your notes below, then press Write it", LX, BL(0), 5.6);
    return 72;
  }
  const rowsFor = (p) => Math.floor((H - 100 - 30) / p) + 1;
  const candidates = [72, 60, 50, 42, 36];
  let pitch = 36;
  for (let ci = 0; ci < candidates.length; ci++) {
    const p = candidates[ci];
    const s = p / 11.4;
    let count = 0;
    raw.forEach((l) => {
      count += l === "" ? 1 : breakLines(toAtoms(parseCues(l)), s, b.track, 1020, true).length;
    });
    if (count <= rowsFor(p)) {
      pitch = p;
      break;
    }
  }
  const rows = rowsFor(pitch);
  let k = 0;
  raw.forEach((l) => {
    if (l === "") {
      k++;
      return;
    }
    if (k >= rows) return;
    const plain = parseCues(l)
      .map((c) => c.ch)
      .join("")
      .slice(0, 110);
    b.step("Writing: \u201C" + plain + "\u201D", 0.6);
    const res = b.text(l, LX, 100 + k * pitch, pitch / 11.4, { wrap: true, step: pitch, maxX: 1160, maxLines: rows - k });
    k += res.lines;
  });
  return pitch;
};

const LESSONS = {
  merge: lessonMerge,
  chain: lessonChain,
  bayes: lessonBayes,
  custom: lessonCustom,
};

/* ------------------------------------------------------------------ */
/* Rendering                                                           */
/* ------------------------------------------------------------------ */
const drawPaper = (ctx, paper, pitch, pageH, opts) => {
  const HH = pageH || H;
  // contentHeight = written lesson height. Separators only belong between real pages —
  // never when the hero viewport is simply taller than one PAGE_H of cream paper.
  const contentH = Math.max(H, (opts && opts.contentHeight) || HH);
  // Always force cream paper inside the board (iPhone dark-mode safe).
  ctx.fillStyle = PAPER;
  ctx.fillRect(0, 0, W, HH);
  if (paper === "lined") {
    // Subtle continuous wash across the FULL painted height (never clipped to PAGE_H,
    // which used to leave a hard mid-board shade seam on tall hero stages).
    const g = ctx.createLinearGradient(0, 0, 0, HH);
    g.addColorStop(0, "rgba(255,255,255,0.12)");
    g.addColorStop(1, "rgba(190,160,110,0.05)");
    ctx.fillStyle = g;
    ctx.fillRect(0, 0, W, HH);
    ctx.strokeStyle = "rgba(110,130,160,0.18)";
    ctx.lineWidth = 1.2;
    // Rule each page from its own top so fresh-page text (cursor = page*PAGE_H + 100)
    // sits on the ruled lines instead of drifting off by a fraction of a pitch.
    for (let base = 0; base < HH; base += PAGE_H) {
      for (let y = base + 100; y < Math.min(HH - 6, base + PAGE_H - 24); y += pitch) {
        ctx.beginPath();
        ctx.moveTo(30, y);
        ctx.lineTo(W - 30, y);
        ctx.stroke();
      }
    }
    ctx.strokeStyle = "rgba(200,110,110,0.22)";
    ctx.lineWidth = 1.5;
    ctx.beginPath();
    ctx.moveTo(104, 20);
    ctx.lineTo(104, HH - 20);
    ctx.stroke();
  } else if (paper === "graph") {
    ctx.lineWidth = 1;
    ctx.strokeStyle = "rgba(150,170,185,0.28)";
    for (let x = 0; x <= W; x += 30) {
      if (x % 150 === 0) continue;
      ctx.beginPath();
      ctx.moveTo(x, 0);
      ctx.lineTo(x, HH);
      ctx.stroke();
    }
    for (let y = 0; y <= HH; y += 30) {
      if (y % 150 === 0) continue;
      ctx.beginPath();
      ctx.moveTo(0, y);
      ctx.lineTo(W, y);
      ctx.stroke();
    }
    ctx.strokeStyle = "rgba(120,150,165,0.38)";
    ctx.lineWidth = 1.2;
    for (let x = 0; x <= W; x += 150) {
      ctx.beginPath();
      ctx.moveTo(x, 0);
      ctx.lineTo(x, HH);
      ctx.stroke();
    }
    for (let y = 0; y <= HH; y += 150) {
      ctx.beginPath();
      ctx.moveTo(0, y);
      ctx.lineTo(W, y);
      ctx.stroke();
    }
  } else {
    // Clean cream Promethean board (no dark washes).
    ctx.strokeStyle = "rgba(120,100,70,0.18)";
    ctx.lineWidth = 3;
    ctx.strokeRect(8, 8, W - 16, HH - 16);
  }
  // Hairline only between real pages — never a shaded band. Pages flip as whole
  // viewports; a heavy seam must not read as two half-pages in view.
  for (let p = PAGE_H; p < contentH - 2; p += PAGE_H) {
    ctx.fillStyle = "rgba(120,100,70,0.10)";
    ctx.fillRect(0, p, W, 1);
  }
};

/** Hex / named tint → [r,g,b] for Balanced Field path fills (no ImageData). */
const tintRGB = (tint) => {
  const hex = (TINTS[tint] || tint || TINTS.blue || "#7d9fe9").replace("#", "");
  if (hex.length !== 6) return [125, 159, 233];
  return [parseInt(hex.slice(0, 2), 16), parseInt(hex.slice(2, 4), 16), parseInt(hex.slice(4, 6), 16)];
};

/** Brisk diagonal / curved painterly swipe polygons (~3.5–4.5s wash phase). */
const planWashSwipes = (box, seed, t0) => {
  const r = rng(seed >>> 0);
  const x0 = box[0], y0 = box[1], bw = box[2], bh = box[3];
  const cx = x0 + bw / 2, cy = y0 + bh / 2;
  const hx = bw / 2, hy = bh / 2;
  const out = [];
  const defs = [
    { n: 7, ang: 41, delay: 0, dur: 2.35, bow: 0.2, seed: seed + 11 },
    { n: 6, ang: 36, delay: 1.45, dur: 2.55, bow: 0.18, seed: seed + 29 },
  ];
  defs.forEach((d, g) => {
    const rr = rng((d.seed * 131 + 7) >>> 0);
    const th = (d.ang * Math.PI) / 180;
    const rn = hx * Math.sin(th) + hy * Math.cos(th);
    const ru = hx * Math.cos(th) + hy * Math.sin(th);
    const sp = (2 * rn) / d.n;
    const hw = sp * 0.9;
    for (let k = 0; k < d.n; k++) {
      const a2 = th + (rr() - 0.5) * 0.09;
      const u = [Math.cos(a2), -Math.sin(a2)];
      const nv = [Math.sin(a2), Math.cos(a2)];
      const nn = -rn + (k + 0.5) * sp + (rr() - 0.5) * sp * 0.12;
      const half = ru + hw * 1.15 + (rr() - 0.5) * 16;
      const m = [cx + nv[0] * nn, cy + nv[1] * nn];
      const dir = (k + g) % 2 === 0 ? 1 : -1;
      const bow = (k % 2 === 0 ? 1 : -1) * sp * d.bow * (0.45 + 0.55 * rr()) * (g ? -1 : 1);
      const A = [m[0] - u[0] * half * dir, m[1] - u[1] * half * dir];
      const B = [m[0] + u[0] * half * dir, m[1] + u[1] * half * dir];
      const C = [m[0] + nv[0] * bow * 2, m[1] + nv[1] * bow * 2];
      const iv = (d.dur / d.n) * 0.92;
      out.push({
        a: A, c: C, b: B, hw,
        start: t0 + d.delay + k * iv,
        dur: iv * 1.35,
        glaze: g,
        seed: d.seed * 17 + k,
      });
    }
  });
  void r;
  return out;
};

const swipePos = (s, f) => {
  const m = 1 - f;
  return [
    m * m * s.a[0] + 2 * m * f * s.c[0] + f * f * s.b[0],
    m * m * s.a[1] + 2 * m * f * s.c[1] + f * f * s.b[1],
  ];
};

const swipePoly = (s, e) => {
  const N = 16;
  const L = [], R = [];
  let lastT = [1, 0], lastP = s.a, lastW = s.hw;
  for (let i = 0; i <= N; i++) {
    const f = e * (i / N);
    const p = swipePos(s, f);
    const p1 = swipePos(s, Math.max(0, f - 0.012));
    const p2 = swipePos(s, Math.min(1, f + 0.012));
    let tx = p2[0] - p1[0], ty = p2[1] - p1[1];
    const ln = Math.hypot(tx, ty) || 1;
    tx /= ln; ty /= ln;
    const w = s.hw * (0.93 + 0.07 * Math.sin((Math.PI * i) / N)) * (1 + 0.05 * Math.sin(i * 1.9 + s.seed));
    L.push([p[0] - ty * w, p[1] + tx * w]);
    R.push([p[0] + ty * w, p[1] - tx * w]);
    lastT = [tx, ty]; lastP = p; lastW = w;
  }
  const poly = L.slice();
  for (let j = 1; j <= 6; j++) {
    const ph = (Math.PI * j) / 7;
    poly.push([
      lastP[0] - lastT[1] * lastW * Math.cos(ph) + lastT[0] * lastW * Math.sin(ph),
      lastP[1] + lastT[0] * lastW * Math.cos(ph) + lastT[1] * lastW * Math.sin(ph),
    ]);
  }
  for (let i = N; i >= 0; i--) poly.push(R[i]);
  return poly;
};

const fillWashPath = (ctx, pts, rgb, alpha) => {
  if (!pts || pts.length < 3) return;
  ctx.beginPath();
  const n = pts.length;
  ctx.moveTo((pts[n - 1][0] + pts[0][0]) / 2, (pts[n - 1][1] + pts[0][1]) / 2);
  for (let i = 0; i < n; i++) {
    const q = pts[(i + 1) % n];
    ctx.quadraticCurveTo(pts[i][0], pts[i][1], (pts[i][0] + q[0]) / 2, (pts[i][1] + q[1]) / 2);
  }
  ctx.closePath();
  ctx.fillStyle = "rgba(" + rgb[0] + "," + rgb[1] + "," + rgb[2] + "," + alpha + ")";
  ctx.fill("evenodd");
};

const drawWashes = (ctx, washes, t) => {
  if (!washes || !washes.length) return null;
  let tip = null;
  washes.forEach((w) => {
    if (!w || t < w.t0) return;
    const rgb = w.rgb || tintRGB(w.tint);
    const local = t - w.t0;
    // Two translucent glazes revealed by diagonal swipe clips (source-over path fills only).
    [0, 1].forEach((glaze) => {
      const swipes = (w.swipes || []).filter((s) => s.glaze === glaze);
      if (!swipes.length) {
        if (local >= 0.05) fillWashPath(ctx, w.pts, rgb, glaze ? WASH_A2 : WASH_A1);
        return;
      }
      ctx.save();
      ctx.beginPath();
      let any = false;
      swipes.forEach((s) => {
        if (t < s.start) return;
        const p = Math.max(0, Math.min(1, (t - s.start) / (s.dur || 1)));
        const e = p * p * (3 - 2 * p);
        if (e < 0.004) return;
        const poly = swipePoly(s, e);
        ctx.moveTo(poly[0][0], poly[0][1]);
        for (let i = 1; i < poly.length; i++) ctx.lineTo(poly[i][0], poly[i][1]);
        ctx.closePath();
        any = true;
        if (p < 1) tip = swipePos(s, e);
      });
      if (any) {
        ctx.clip();
        fillWashPath(ctx, w.pts, rgb, glaze ? WASH_A2 : WASH_A1);
      }
      ctx.restore();
    });
  });
  return tip;
};

const drawStroke = (ctx, st, frac, color, wMul) => {
  const n = st.x.length;
  const limit = st.len * frac;
  ctx.lineCap = "round";
  ctx.lineJoin = "round";
  if (st.kind === 2) {
    // Highlighter swipe OR notebook colored-pencil hatch (source-over only; no multiply/shadowBlur).
    ctx.save();
    ctx.globalAlpha = st.pencil ? 0.55 : (st.tint ? 0.38 : 0.42);
    ctx.strokeStyle = st.fixedColor || st.tint || HL_COLOR;
    ctx.lineWidth = st.w[0];
    ctx.beginPath();
    ctx.moveTo(st.x[0], st.y[0]);
    for (let i = 1; i < n; i++) {
      if (st.c[i] > limit) {
        const u = (limit - st.c[i - 1]) / (st.c[i] - st.c[i - 1] || 1);
        ctx.lineTo(st.x[i - 1] + (st.x[i] - st.x[i - 1]) * u, st.y[i - 1] + (st.y[i] - st.y[i - 1]) * u);
        break;
      }
      ctx.lineTo(st.x[i], st.y[i]);
    }
    ctx.stroke();
    ctx.restore();
    return;
  }
  ctx.strokeStyle = color;
  for (let i = 1; i < n; i++) {
    let x1 = st.x[i];
    let y1 = st.y[i];
    const last = st.c[i] > limit;
    if (last) {
      const u = (limit - st.c[i - 1]) / (st.c[i] - st.c[i - 1] || 1);
      x1 = st.x[i - 1] + (x1 - st.x[i - 1]) * u;
      y1 = st.y[i - 1] + (y1 - st.y[i - 1]) * u;
    }
    ctx.lineWidth = ((st.w[i - 1] + st.w[i]) / 2) * wMul;
    ctx.beginPath();
    ctx.moveTo(st.x[i - 1], st.y[i - 1]);
    ctx.lineTo(x1, y1);
    ctx.stroke();
    if (last) break;
  }
};

const drawNib = (ctx, x, y, lift, col) => {
  if (lift > 0.5) {
    ctx.fillStyle = "rgba(0,0,0,0.13)";
    ctx.beginPath();
    ctx.ellipse(x + 3, y + 4, 8 + lift * 0.3, 3.5, 0, 0, Math.PI * 2);
    ctx.fill();
  }
  ctx.save();
  ctx.translate(x, y - lift);
  ctx.rotate(-0.95);
  const L = 118;
  ctx.globalAlpha = 0.96;
  ctx.fillStyle = "#efece4";
  ctx.strokeStyle = "rgba(0,0,0,0.35)";
  ctx.lineWidth = 1.2;
  ctx.beginPath();
  ctx.moveTo(0, 0);
  ctx.lineTo(16, -4.5);
  ctx.lineTo(L, -7.5);
  ctx.lineTo(L, 7.5);
  ctx.lineTo(16, 4.5);
  ctx.closePath();
  ctx.fill();
  ctx.stroke();
  ctx.fillStyle = col;
  ctx.beginPath();
  ctx.moveTo(0, 0);
  ctx.lineTo(18, -4.8);
  ctx.lineTo(18, 4.8);
  ctx.closePath();
  ctx.fill();
  ctx.fillRect(L - 30, -7.5, 30, 15);
  ctx.restore();
};

const renderFrame = (E) => {
  const ctx = E.ctx;
  const cv = E.cv;
  const layer = E.layer;
  if (!ctx || !cv || !layer) return;
  const lctx = layer.getContext("2d");
  if (!lctx) return;
  const k = E.k;
  const sc = E.script;
  const t = E.t;
  const ink = INKS[E.ink];
  const wMul = ink.w * (E.paper === "board" ? 1.4 : 1);
  if (E.layerDirty || t < E.layerT - 1e-6) {
    lctx.setTransform(1, 0, 0, 1, 0, 0);
    lctx.clearRect(0, 0, layer.width, layer.height);
    E.committed = 0;
    E.layerDirty = false;
  }
  lctx.setTransform(k, 0, 0, k, 0, 0);
  while (E.committed < sc.strokes.length && sc.strokes[E.committed].t1 <= t) {
    const st = sc.strokes[E.committed];
    if (!(E.replay && E.replay.set[E.committed])) drawStroke(lctx, st, 1, resolveStrokeColor(st, E.ink), wMul);
    E.committed++;
  }
  E.layerT = t;

  ctx.setTransform(1, 0, 0, 1, 0, 0);
  ctx.clearRect(0, 0, cv.width, cv.height);
  ctx.setTransform(k, 0, 0, k, 0, 0);
  const contentH = Math.max(H, E.contentHeight || H);
  const paperH = Math.max(contentH, E.viewHeight || 0, H);
  drawPaper(ctx, E.paper, sc.pitch, paperH, { contentHeight: contentH, pages: sc.pages });
  // Balanced Field watercolor under ink (native path fills + diagonal swipe clips; iOS-safe).
  const washTip = drawWashes(ctx, sc.washes || [], t);
  ctx.setTransform(1, 0, 0, 1, 0, 0);
  ctx.globalCompositeOperation = "source-over";
  ctx.drawImage(layer, 0, 0);
  ctx.setTransform(k, 0, 0, k, 0, 0);
  if (E.replay) { renderReplay(E, ctx, wMul); return; }
  // Notebook / product: hide the pencil whenever we are not actively writing so a parked
  // diagonal nib cannot look like a stray stroke on top of equations.
  // Hide the parked pencil while idle, but KEEP nibY so tip-follow can still
  // scroll tall flow/tree boards during narration holds.
  if (E.hideIdleNib && !E.playing) {
    E._hideNibDraw = true;
  } else {
    E._hideNibDraw = false;
  }

  const n = sc.strokes.length;
  if (n === 0) {
    E.activeMarker = null;
    if (washTip) {
      E.nibY = washTip[1];
      drawNib(ctx, washTip[0], washTip[1], 2, "rgb(" + ((sc.washes[0] && sc.washes[0].rgb) || [125, 159, 233]).join(",") + ")");
    }
    return;
  }
  const i = E.committed;
  let nx = 150;
  let ny = 50;
  let lift = 6;
  let activeStroke = null;
  if (i >= n) {
    const ls = sc.strokes[n - 1];
    activeStroke = ls;
    nx = ls.x[ls.x.length - 1];
    ny = ls.y[ls.y.length - 1];
  } else {
    const st = sc.strokes[i];
    activeStroke = st;
    let sx = st.x[0] - 70;
    let sy = st.y[0] - 55;
    if (i > 0) {
      const ps = sc.strokes[i - 1];
      sx = ps.x[ps.x.length - 1];
      sy = ps.y[ps.y.length - 1];
    }
    if (t < st.t0) {
      nx = sx;
      ny = sy;
    } else if (t < st.tw) {
      const u = (t - st.t0) / (st.tw - st.t0 || 1);
      const e = u * u * (3 - 2 * u);
      nx = sx + (st.x[0] - sx) * e;
      ny = sy + (st.y[0] - sy) * e;
      lift = 4 + 10 * Math.sin(Math.PI * u);
    } else {
      const frac = Math.min(1, (t - st.tw) / (st.t1 - st.tw || 1));
      drawStroke(ctx, st, frac, resolveStrokeColor(st, E.ink), wMul);
      const limit = st.len * frac;
      let j = 1;
      while (j < st.c.length - 1 && st.c[j] < limit) j++;
      const u = (limit - st.c[j - 1]) / (st.c[j] - st.c[j - 1] || 1);
      nx = st.x[j - 1] + (st.x[j] - st.x[j - 1]) * u;
      ny = st.y[j - 1] + (st.y[j] - st.y[j - 1]) * u;
      lift = 0;
    }
  }
  if (lift > 0) {
    nx += Math.sin(t * 3) * 1.2;
    ny += Math.cos(t * 2.3) * 1.2;
  }
  const nibCol = activeStroke ? resolveStrokeColor(activeStroke, E.ink) : ink.c;
  const markerId = activeStroke && activeStroke.marker ? activeStroke.marker : null;
  if (markerId !== E.activeMarker) {
    E.activeMarker = markerId;
    if (typeof E.onActiveMarker === "function") {
      try { E.onActiveMarker(markerId); } catch (err) { console.error(err); }
    }
  }
  if (!E._hideNibDraw) drawNib(ctx, nx, ny, lift, nibCol);
  E.nibX = nx;
  E.nibY = ny;
};

// Pencil flipped to its eraser end (step replay: erase, then rewrite).
const drawEraser = (ctx, x, y) => {
  ctx.save();
  ctx.translate(x, y);
  ctx.rotate(-0.95);
  ctx.globalAlpha = 0.97;
  ctx.strokeStyle = "rgba(0,0,0,0.35)";
  ctx.lineWidth = 1.2;
  ctx.fillStyle = "#eab5ad";
  ctx.beginPath(); ctx.moveTo(4, -8); ctx.lineTo(18, -8); ctx.lineTo(18, 8); ctx.lineTo(4, 8); ctx.quadraticCurveTo(-2, 8, -2, 0); ctx.quadraticCurveTo(-2, -8, 4, -8); ctx.fill(); ctx.stroke();
  ctx.fillStyle = "#c9c3b6"; ctx.fillRect(18, -8, 12, 16); ctx.strokeRect(18, -8, 12, 16);
  ctx.fillStyle = "#efece4"; ctx.fillRect(30, -7.5, 96, 15); ctx.strokeRect(30, -7.5, 96, 15);
  ctx.restore();
};
/** Step replay: wipe one step's strokes with the eraser, then rewrite just those strokes. */
const renderReplay = (E, ctx, wMul) => {
  const R = E.replay;
  const sc = E.script;
  const ERASE = R.erase;
  const col = (st) => resolveStrokeColor(st, E.ink);
  if (R.lt < ERASE) {
    const u = R.lt / ERASE;
    const sweep = R.x0 - 30 + (R.x1 - R.x0 + 70) * u;
    ctx.save();
    ctx.beginPath(); ctx.rect(sweep, R.y0 - 400, 6000, R.y1 - R.y0 + 800); ctx.clip();
    R.idx.forEach((i) => drawStroke(ctx, sc.strokes[i], 1, col(sc.strokes[i]), wMul));
    ctx.restore();
    const ey = (R.y0 + R.y1) / 2 + Math.sin(R.lt * 38) * Math.min(18, (R.y1 - R.y0) / 3);
    drawEraser(ctx, sweep, ey);
    E.nibY = ey;
    return;
  }
  const tl = R.a + (R.lt - ERASE) * E.rate * R.speed;
  let nx = sc.strokes[R.idx[0]].x[0] - 70, ny = sc.strokes[R.idx[0]].y[0] - 55, lift = 8, active = sc.strokes[R.idx[0]];
  for (let j = 0; j < R.idx.length; j++) {
    const st = sc.strokes[R.idx[j]];
    if (tl >= st.t1) { drawStroke(ctx, st, 1, col(st), wMul); nx = st.x[st.x.length - 1]; ny = st.y[st.y.length - 1]; active = st; continue; }
    active = st;
    if (tl < st.t0) break;
    if (tl < st.tw) {
      const u = (tl - st.t0) / (st.tw - st.t0 || 1);
      const e = u * u * (3 - 2 * u);
      nx = nx + (st.x[0] - nx) * e; ny = ny + (st.y[0] - ny) * e; lift = 4 + 10 * Math.sin(Math.PI * u);
      break;
    }
    const frac = Math.min(1, (tl - st.tw) / (st.t1 - st.tw || 1));
    drawStroke(ctx, st, frac, col(st), wMul);
    const limit = st.len * frac;
    let q = 1;
    while (q < st.c.length - 1 && st.c[q] < limit) q++;
    const uu = (limit - st.c[q - 1]) / (st.c[q] - st.c[q - 1] || 1);
    nx = st.x[q - 1] + (st.x[q] - st.x[q - 1]) * uu; ny = st.y[q - 1] + (st.y[q] - st.y[q - 1]) * uu; lift = 0;
    break;
  }
  drawNib(ctx, nx, ny, lift, col(active));
  E.nibY = ny;
  if (tl >= R.b) {
    E.replay = null; E.layerDirty = true; E.dirty = true;
    try { R.resolve(); } catch (_) {}
  }
};

const EMPTY_SCRIPT = {
  strokes: [],
  washes: [],
  steps: [],
  total: 1,
  pitch: 72,
  contentHeight: H,
  pageHeight: PAGE_H,
  pages: 1,
  pageStarts: [0],
  pageOffsets: [0],
  sketchRegions: [],
  layoutIssues: [],
};


/* ------------------------------------------------------------------ */
/* Public API: streaming tutor steps -> script + playback engine       */
/* ------------------------------------------------------------------ */

function buildFromTutorSteps(steps, styleId, options) {
  options = options || {};
  const cfg = STYLES[styleId] || STYLES.neat;
  const seedKey = "live|" + styleId + "|" + JSON.stringify(steps || []).slice(0, 240);
  const seedBase = hashStr(seedKey);
  const strokes = [];
  const outSteps = [];
  let cur = 0;
  let penX = 150;
  let penY = 50;
  let pend = 0.4;
  let counter = 0;
  const Wlocal = options.width || W;
  const Hlocal = options.height || H;
  const marginX = options.marginX || 140;
  const maxX = options.maxX || (Wlocal - 40);
  let pitch = options.pitch || 64;
  const topY0 = options.topY != null ? options.topY : 100;
  const stepGapMul = options.stepGap != null ? options.stepGap : 0.55;
  let cursorY = topY0;
  let lineCounter = 0;
  let contentBottom = Hlocal;
  let lastWrittenNorm = "";
  let lastWasEquation = false;

  const normalizeBoardLine = (s) =>
    String(s || "")
      .toLowerCase()
      .replace(/\s+/g, " ")
      .replace(/[·•]/g, "")
      .trim();

  const addStroke = (st, pre, v) => {
    const p0 = pend + pre;
    pend = 0;
    const dist = Math.hypot(st.x[0] - penX, st.y[0] - penY);
    const travel = strokes.length === 0 ? 0.3 : 0.02 + Math.min(0.5, dist / 2400);
    st.t0 = cur + p0;
    st.tw = st.t0 + travel;
    st.t1 = st.tw + Math.max(0.05, st.len / v);
    cur = st.t1;
    const n = st.x.length;
    penX = st.x[n - 1];
    penY = st.y[n - 1];
    strokes.push(st);
    if (outSteps.length > 0) outSteps[outSteps.length - 1].end = cur;
    for (let i = 0; i < st.y.length; i++) if (st.y[i] > contentBottom) contentBottom = st.y[i];
  };

  const poly = (pts, o) => {
    o = o || {};
    counter++;
    const rand = rng(seedBase + counter * 104729);
    const st = makeStroke(pts, o.kind != null ? o.kind : 0, (o.w != null ? o.w : 2.8) * cfg.wMul, o.wob != null ? o.wob : 1.5 * (0.5 + cfg.wob * 2), rand);
    st.marker = o.marker || null;
    if (o.fixedColor) st.fixedColor = o.fixedColor;
    if (o.tint) st.tint = o.tint;
    if (o.pencil) st.pencil = true;
    addStroke(st, o.pre != null ? o.pre : 0.05, o.v != null ? o.v : 520);
  };

  const ellipse = (cx, cy, rx, ry, o) => {
    o = o || {};
    counter++;
    const rand = rng(seedBase + counter * 7717);
    const a0 = -Math.PI / 2 - 0.5 + (rand() - 0.5) * 0.8;
    const turns = 1.06 + rand() * 0.05;
    const tilt = (rand() - 0.5) * 0.08;
    const ph = rand() * 6;
    const pts = [];
    const N = 30;
    for (let i = 0; i <= N; i++) {
      const t = i / N;
      const a = a0 - t * turns * Math.PI * 2;
      const r = 1 + 0.03 * Math.sin(t * 9 + ph) + 0.04 * t;
      const ex = Math.cos(a) * rx * r;
      const ey = Math.sin(a) * ry * r;
      pts.push([cx + ex * Math.cos(tilt) - ey * Math.sin(tilt), cy + ex * Math.sin(tilt) + ey * Math.cos(tilt)]);
    }
    poly(pts, o);
  };

  const arrow = (x0, y0, x1, y1, bend, o) => {
    o = o || {};
    const dx = x1 - x0, dy = y1 - y0;
    const len = Math.hypot(dx, dy) || 1;
    const cx = (x0 + x1) / 2 + (dy / len) * bend * len;
    const cy = (y0 + y1) / 2 - (dx / len) * bend * len;
    const kind = o.kind != null ? o.kind : 1;
    const pts = [];
    for (let i = 0; i <= 14; i++) {
      const t = i / 14, u = 1 - t;
      pts.push([u * u * x0 + 2 * u * t * cx + t * t * x1, u * u * y0 + 2 * u * t * cy + t * t * y1]);
    }
    poly(pts, { kind: kind, w: o.w, wob: o.wob, pre: o.pre != null ? o.pre : 0.15, v: o.v, marker: o.marker });
    const ang = Math.atan2(y1 - cy, x1 - cx);
    const hl = o.head != null ? o.head : Math.min(22, 0.35 * len + 6);
    poly([[x1 + Math.cos(ang + Math.PI - 0.5) * hl, y1 + Math.sin(ang + Math.PI - 0.5) * hl], [x1, y1], [x1, y1], [x1 + Math.cos(ang + Math.PI + 0.5) * hl, y1 + Math.sin(ang + Math.PI + 0.5) * hl]], { kind: kind, w: o.w, wob: 0.4, pre: 0.02, v: 380, marker: o.marker });
  };

  const mark = (sp, cueOverride, marker) => {
    const cue = cueOverride || sp.cue;
    counter++;
    const rand = rng(seedBase + 99991 + Math.floor(sp.x0 * 7 + sp.top * 13) + counter);
    const cx = (sp.x0 + sp.x1) / 2, cy = (sp.top + sp.bot) / 2, wA = 3.1;
    const mo = { marker: marker || null };
    if (cue === "circle") ellipse(cx, cy, (sp.x1 - sp.x0) / 2 + 16 + sp.s * 0.5, (sp.bot - sp.top) / 2 + 8, Object.assign({ kind: 1, w: wA, wob: 1.4, pre: 0.25, v: 620 }, mo));
    else if (cue === "underline") {
      const yb = sp.bot + 5, len = sp.x1 - sp.x0 + 12, n = Math.max(3, Math.round(len / 50) + 1), ph = rand() * 6, pts = [];
      for (let i = 0; i < n; i++) { const u = i / (n - 1); pts.push([sp.x0 - 6 + u * len, yb + (u - 0.5) * 3 + Math.sin(u * 7 + ph) * 2.2]); }
      poly(pts, Object.assign({ kind: 1, w: wA, wob: 1.0, pre: 0.2, v: 640 }, mo));
    } else if (cue === "strike") poly([[sp.x0 - 8, cy + 6], [cx, cy - 1], [sp.x1 + 8, cy - 7]], Object.assign({ kind: 1, w: wA + 0.4, wob: 1.2, pre: 0.2, v: 700 }, mo));
    else poly([[sp.x0 - 8, cy + 1], [sp.x1 + 8, cy - 2]], Object.assign({ kind: 2, w: (sp.bot - sp.top) * 0.9, wob: 0, pre: 0.2, v: 1100 }, mo));
  };

  const stepCap = (cap, pause) => {
    outSteps.push({ cap: cap, start: cur, end: cur });
    pend = pause != null ? pause : (outSteps.length === 1 ? 0.4 : 0.9);
  };

  // Measured glyph width — the only honest way to size chips/circles/labels.
  const measure = (str, s) => lineWidth(toAtoms(parseCues(String(str || ""))), s, cfg.track);
  const fitScale = (str, maxW, s0, sMin) => {
    let s = s0 != null ? s0 : 3.6;
    const min = sMin != null ? sMin : 2.2;
    if (!(maxW > 0)) return Math.max(min, s);
    let w = measure(str, s);
    while (s > min + 0.01 && w > maxW) {
      s = Math.max(min, s * (maxW / w) * 0.98);
      w = measure(str, s);
    }
    return s;
  };
  // Axis-aligned pads used by collision-aware label placement.
  const occupied = [];
  const layoutIssues = [];
  const markOccupied = (x0, y0, x1, y1, pad) => {
    const p = pad != null ? pad : 8;
    occupied.push([x0 - p, y0 - p, x1 + p, y1 + p]);
  };
  const overlaps = (x0, y0, x1, y1) => {
    for (let i = 0; i < occupied.length; i++) {
      const b = occupied[i];
      if (x0 < b[2] && x1 > b[0] && y0 < b[3] && y1 > b[1]) return true;
    }
    return false;
  };
  /** Axis-aligned pad around any polyline/shape so later labels can dodge ink. */
  const markPtsOccupied = (pts, pad) => {
    if (!pts || !pts.length) return;
    let x0 = 1e9, y0 = 1e9, x1 = -1e9, y1 = -1e9;
    for (let i = 0; i < pts.length; i++) {
      const p = pts[i];
      if (!p) continue;
      x0 = Math.min(x0, p[0]); y0 = Math.min(y0, p[1]);
      x1 = Math.max(x1, p[0]); y1 = Math.max(y1, p[1]);
    }
    if (x1 < x0) return;
    markOccupied(x0, y0, x1, y1, pad != null ? pad : 12);
  };
  /** Place a label near (ax,ay); expand search until it clears occupied ink when possible. */
  const placeLabelClear = (str, ax, ay, s0, o) => {
    o = o || {};
    const tryPlace = (sTry) => {
      const w = measure(str, sTry);
      const h = sTry * 10;
      const prefs = o.prefs ? o.prefs.slice() : [
        [0, 0],
        [0, -h - 18], [0, h + 22], [w * 0.55 + 24, -8], [-(w * 0.55 + 24), -8],
        [w * 0.4 + 18, -h - 14], [-(w * 0.4 + 18), -h - 14], [w * 0.4 + 18, h + 18], [-(w * 0.4 + 18), h + 18],
        [0, -h - 40], [0, h + 44], [w * 0.7 + 36, 0], [-(w * 0.7 + 36), 0],
      ];
      // Edge bias: near the left/right margin, prefer drifting onto the board.
      if (ax < marginX + 140) {
        prefs.unshift([w * 0.55 + 28, -12], [w * 0.7 + 40, 8], [w * 0.5 + 24, 28], [w * 0.8 + 50, -28]);
      }
      if (ax > Wlocal - 180) {
        prefs.unshift([-(w * 0.55 + 28), -12], [-(w * 0.7 + 40), 8], [-(w * 0.5 + 24), 28]);
      }
      const rings = [0, 28, 52, 78, 110, 150, 200, 260];
      for (let ri = 1; ri < rings.length; ri++) {
        const r = rings[ri];
        prefs.push(
          [0, -r], [0, r], [r, 0], [-r, 0],
          [r * 0.75, -r * 0.75], [-r * 0.75, -r * 0.75], [r * 0.75, r * 0.75], [-r * 0.75, r * 0.75],
          [r * 0.4, -r], [-r * 0.4, -r], [r * 0.4, r], [-r * 0.4, r]
        );
      }
      let best = null;
      let bestClear = null;
      for (let i = 0; i < prefs.length; i++) {
        const cx = ax + prefs[i][0];
        const cy = ay + prefs[i][1];
        const x0 = cx - w / 2, x1 = cx + w / 2, y0 = cy - h * 0.75, y1 = cy + h * 0.35;
        // Allow a little past the ruled margin so left-edge callouts still land.
        if (x0 < marginX - 36 || x1 > Wlocal - 12) continue;
        if (y0 < 12) continue;
        const cand = { cx, cy, x0, y0, x1, y1, s: sTry, w, h };
        if (!best) best = cand;
        if (!overlaps(x0, y0, x1, y1)) {
          bestClear = cand;
          break;
        }
      }
      return { bestClear, best, w, h, s: sTry };
    };
    let s = fitScale(str, o.maxW != null ? o.maxW : 280, s0 != null ? s0 : 3.5, 2.3);
    let placed = tryPlace(s);
    // If the board is packed, shrink once and search again before declaring collision.
    if (!placed.bestClear && s > 2.4) {
      s = Math.max(2.2, s * 0.82);
      placed = tryPlace(s);
    }
    let best = placed.bestClear || placed.best;
    if (!best) {
      const w = measure(str, s);
      const h = s * 10;
      best = { cx: ax, cy: ay - h - 18, x0: ax - w / 2, y0: ay - h * 1.7, x1: ax + w / 2, y1: ay - h, s, w, h };
    }
    if (!placed.bestClear) {
      layoutIssues.push({ kind: "label_collision", text: String(str || "").slice(0, 48), x: best.cx, y: best.cy });
    }
    text(str, best.cx, best.cy, best.s, Object.assign({ align: "center", maxWidth: (best.w || measure(str, best.s)) + 4 }, o.mo || {}));
    markOccupied(best.x0, best.y0, best.x1, best.y1, 10);
    return best;
  };

  const text = (str, x, baseY, s0, o) => {
    o = o || {};
    const atoms = toAtoms(parseCues(str));
    // maxWidth = hard content width budget (works for left/center/right).
    // maxX = right edge for left-aligned lines (legacy).
    let avail =
      o.maxWidth != null
        ? o.maxWidth
        : o.align === "center" || o.align === "right"
          ? o.maxX != null
            ? Math.max(24, (o.maxX - x) * (o.align === "center" ? 2 : 1))
            : 1e9
          : (o.maxX != null ? o.maxX : maxX) - x;
    let s = s0;
    if (!o.wrap && avail < 1e8) {
      const w0 = lineWidth(atoms, s, cfg.track);
      if (w0 > avail) s = Math.max(o.minScale != null ? o.minScale : 2.0, (s0 * avail) / w0);
    }
    let lines = breakLines(atoms, s, cfg.track, avail < 1e8 ? avail : maxX - x, !!o.wrap);
    if (o.maxLines !== undefined) lines = lines.slice(0, Math.max(0, o.maxLines));
    const spansAll = [];
    let minX = 1e9, maxXv = -1e9;
    const kind = o.kind != null ? o.kind : 0;
    const marker = o.marker || null;
    lines.forEach((line, li) => {
      lineCounter++;
      const by = baseY + li * (o.step != null ? o.step : pitch);
      const w = lineWidth(line, s, cfg.track);
      const ox = o.align === "center" ? x - w / 2 : o.align === "right" ? x - w : x;
      minX = Math.min(minX, ox); maxXv = Math.max(maxXv, ox + w);
      const rand = rng(seedBase + lineCounter * 7919 + li * 131);
      const slope = (rand() - 0.5) * 2 * cfg.drift * 0.004;
      const ph = rand() * 6;
      const sp = [];
      let pxc = ox, wordStart = true, first = true;
      line.forEach((a) => {
        const aw = adv(a, s, cfg.track);
        if (a.g === " ") { pxc += aw; wordStart = true; return; }
        const g = getGlyph(a.g);
        const jit = 1 + (rand() - 0.5) * 2 * cfg.jit;
        const sl = cfg.slant + (rand() - 0.5) * 0.06;
        const drift = (pxc - ox) * slope + Math.sin((pxc - ox) / 110 + ph) * cfg.drift * 0.6 + (rand() - 0.5) * cfg.drift;
        const gs = s * a.k * jit;
        const bl = by + drift - a.raise * s;
        if (g) {
          g.strokes.forEach((gst, si) => {
            const pts = gst.map((p) => [pxc + (p[0] + sl * (8 - p[1])) * gs, bl + (p[1] - 8) * gs]);
            const rr = rng(seedBase + lineCounter * 31337 + Math.floor(pxc * 3) + si * 17);
            const st = makeStroke(pts, kind, s * 0.4 * cfg.wMul * (a.k < 1 ? 0.85 : 1), cfg.wob * gs, rr);
            st.marker = marker;
            addStroke(st, si === 0 ? (first ? 0.14 : wordStart ? 0.1 : 0.005) : 0.025, 480);
          });
        }
        if (a.cue) {
          let rec = sp.length && sp[sp.length - 1].id === a.span ? sp[sp.length - 1] : null;
          if (!rec) { rec = { id: a.span, cue: a.cue, x0: pxc, x1: pxc + aw, tall: false, desc: false }; sp.push(rec); }
          rec.x1 = pxc + aw - cfg.track * s * 0.5;
          if (TALL.test(a.g) && a.k === 1) rec.tall = true;
          if (DESC.test(a.g) && a.k === 1) rec.desc = true;
        }
        pxc += aw; wordStart = false; first = false;
      });
      const made = sp.map((r) => ({ x0: r.x0, x1: r.x1, top: by - (r.tall ? 7.7 : 4.7) * s, bot: by + (r.desc ? 3.2 : 0.5) * s, cue: r.cue, s: s }));
      made.forEach((m) => spansAll.push(m));
      if (!o.defer) made.forEach((m) => mark(m, null, marker));
    });
    return { x0: minX, x1: maxXv, spans: spansAll, s: s, lines: lines.length };
  };


  const washes = [];
  const fill = (pts, tint) => {
    // Balanced Field: translucent vector wash (2 glazes via diagonal swipes) — never hatch ImageData.
    if (!pts || pts.length < 3) return;
    counter++;
    let x0 = 1e9, y0 = 1e9, x1 = -1e9, y1 = -1e9;
    pts.forEach((p) => {
      x0 = Math.min(x0, p[0]); y0 = Math.min(y0, p[1]);
      x1 = Math.max(x1, p[0]); y1 = Math.max(y1, p[1]);
    });
    const pad = 8;
    const box = [x0 - pad, y0 - pad, Math.max(24, x1 - x0 + pad * 2), Math.max(24, y1 - y0 + pad * 2)];
    const tWash = cur + 0.05;
    const swipes = planWashSwipes(box, seedBase + counter * 97, tWash);
    washes.push({
      pts: pts.map((p) => [p[0], p[1]]),
      tint: tint,
      rgb: tintRGB(tint),
      t0: tWash,
      swipes: swipes,
      box: box,
    });
    // Advance timeline through the ~3.5–4.5s wash phase without blocking ink forever on tiny fills.
    const washEnd = swipes.reduce((m, s) => Math.max(m, s.start + s.dur), tWash) + 0.02;
    cur = Math.max(cur, Math.min(washEnd, tWash + 0.55));
  };

  const sketchColorToMarker = (c, color) => {
    if (color && MARKERS[color]) return color;
    if (!c) return null;
    if (MARKERS[c]) return c;
    if (c === "accent") return "red";
    if (c === "teal") return "teal";
    if (c === "ink") return null;
    return null;
  };

  /**
   * Play server-traced notebook sketch strokes (strict 1-pen-tip):
   * Stage 1 ink centerlines sequentially, then Stage 2 colored-pencil hatches.
   * Coords: normalized 0–100 inside box (coord_space normalized_0_100) OR pixel space scaled into box.
   */
  const playNotebookSketch = (box, sketchPayload) => {
    if (!sketchPayload || !Array.isArray(sketchPayload.strokes) || !sketchPayload.strokes.length) return;
    box = box || [100, 80, 1000, 520];
    const bx = box[0], by = box[1], bw = box[2], bh = box[3];
    const srcW = Number(sketchPayload.width) || 100;
    const srcH = Number(sketchPayload.height) || 100;
    const normalized = String(sketchPayload.coord_space || "").indexOf("normalized") === 0 || (srcW <= 100 && srcH <= 100);
    const mapX = (x) => (normalized ? bx + (Number(x) * bw) / 100 : bx + (Number(x) * bw) / srcW);
    const mapY = (y) => (normalized ? by + (Number(y) * bh) / 100 : by + (Number(y) * bh) / srcH);
    const ink = [];
    const color = [];
    sketchPayload.strokes.forEach((raw) => {
      if (!raw || !Array.isArray(raw.pts) || raw.pts.length < 2) return;
      const phase = raw.phase === "color" ? "color" : "ink";
      (phase === "color" ? color : ink).push(raw);
    });
    const emitPhase = (list, isColor) => {
      list.forEach((raw) => {
        const pts = raw.pts.map((p) => [mapX(p[0]), mapY(p[1])]);
        // Build engine stroke via poly() so timing / pen tip stay unified.
        const w0 = Number(raw.width) || (isColor ? 7 : 2.4);
        if (isColor) {
          poly(pts, {
            kind: 2,
            w: w0,
            wob: 0.35,
            pre: 0.04,
            v: 560,
            pencil: true,
            tint: raw.color || TINTS.blue,
            fixedColor: raw.color || TINTS.blue,
          });
        } else {
          poly(pts, {
            kind: 0,
            w: w0,
            wob: 0.55,
            pre: 0.06,
            v: 480,
            fixedColor: raw.color || ORIGINAL_INK,
          });
        }
        // Claim ink corridors so later vector callouts dodge the organic sketch.
        for (let i = 0; i < pts.length - 1; i += Math.max(1, Math.floor(pts.length / 12))) {
          markPtsOccupied([pts[i], pts[Math.min(pts.length - 1, i + 1)]], isColor ? 12 : 10);
        }
      });
    };
    emitPhase(ink, false);
    // Brief lift between ink and color (pen rises; no pixels elsewhere).
    pend = Math.max(pend, 0.18);
    emitPhase(color, true);
    // Lift / hide pen cleanly before any vector callouts on this beat.
    pend = Math.max(pend, 0.28);
    penX = bx + bw * 0.92;
    penY = by + bh * 0.08;
  };

  const sketch = (box, items, defaultMarker) => {
    box = box || [100, 100, 1000, 520];
    const bx = box[0], by = box[1], bw = box[2], bh = box[3];
    const X = (n) => bx + (n * bw) / 100;
    const Y = (n) => by + (n * bh) / 100;
    const mn = Math.min(bw, bh) / 100;
    const P = (p) => [X(p[0]), Y(p[1])];
    // Demo-clean labels: never stack identical/nearby text in the same sketch beat.
    const labelSlots = [];
    const seenLabelText = Object.create(null);
    let labelDrawn = 0;
    const shape = (v, tint, marker, rand) => {
      if (tint) fill(v, tint);
      const vj = v.map((p) => [p[0] + (rand() - 0.5) * 2.2, p[1] + (rand() - 0.5) * 2.2]);
      const seq = [vj[0]];
      for (let i = 0; i < vj.length; i++) {
        const a = vj[i];
        const c2 = vj[(i + 1) % vj.length];
        const dx = c2[0] - a[0], dy = c2[1] - a[1];
        const l = Math.hypot(dx, dy) || 1;
        const j = (rand() - 0.5) * 3;
        seq.push([(a[0] + c2[0]) / 2 - (dy / l) * j, (a[1] + c2[1]) / 2 + (dx / l) * j]);
        seq.push(c2);
        if (i < vj.length - 1) seq.push(c2);
      }
      seq.push([seq[0][0] + (seq[1][0] - seq[0][0]) * 0.18, seq[0][1] + (seq[1][1] - seq[0][1]) * 0.18]);
      poly(seq, { kind: 0, w: 2.8, wob: 0.8, pre: 0.12, marker: marker });
    };
    (items || []).forEach((it) => {
      if (!it || !it.t) return;
      counter++;
      const rand = rng(seedBase + 777 + counter * 131);
      const marker = sketchColorToMarker(it.c, it.color) || defaultMarker || null;
      const mo = { marker: marker };
      if (it.t === "dot") {
        const cx = X(it.x != null ? it.x : 50), cy = Y(it.y != null ? it.y : 50);
        const rr = (it.r != null ? it.r : 0.7) * mn;
        ellipse(cx, cy, rr * 0.5, rr * 0.5, Object.assign({ kind: 0, w: rr * 1.2, wob: 0, pre: 0.06, v: 240 }, mo));
        poly([[cx - rr * 0.2, cy - rr * 0.1], [cx + rr * 0.2, cy + rr * 0.1]], Object.assign({ kind: 0, w: rr * 1.1, wob: 0, pre: 0.01, v: 200 }, mo));
        markOccupied(cx - rr * 2, cy - rr * 2, cx + rr * 2, cy + rr * 2, 6);
      } else if (it.t === "ellipse" || it.t === "circle") {
        const cx = X(it.x != null ? it.x : 50), cy = Y(it.y != null ? it.y : 50);
        let rx = it.t === "circle" ? (it.r != null ? it.r : 5) * mn : ((it.rx != null ? it.rx : 10) * bw) / 100;
        let ry = it.t === "circle" ? (it.r != null ? it.r : 5) * mn : ((it.ry != null ? it.ry : 10) * bh) / 100;
        // Tinted callout ovals (bonding pairs, etc.) must stay modest so they don't swallow atom glyphs.
        if (it.tint) {
          rx = Math.min(rx, bw * 0.028);
          ry = Math.min(ry, bh * 0.035);
          const ideal = [];
          for (let i = 0; i < 36; i++) ideal.push([cx + Math.cos((i / 36) * 6.2832) * rx, cy + Math.sin((i / 36) * 6.2832) * ry]);
          fill(ideal, it.tint);
        }
        ellipse(cx, cy, rx, ry, Object.assign({ kind: 0, w: 2.8, wob: 1.0, pre: 0.1 }, mo));
        markOccupied(cx - rx, cy - ry, cx + rx, cy + ry, it.tint ? 16 : 12);
      } else if (it.t === "curve") {
        const pp = (it.pts || []).map((p) => P(p));
        if (pp.length < 2) return;
        if (it.closed) {
          const d = closedDense(pp, 5);
          if (it.tint) fill(d, it.tint);
          poly(d.concat(d.slice(1, 3)), Object.assign({ kind: 0, w: 2.8, wob: 1.0, pre: 0.12 }, mo));
          markPtsOccupied(d, it.tint ? 16 : 12);
        } else {
          poly(pp, Object.assign({ kind: 0, w: 2.8, wob: 1.0, pre: 0.1 }, mo));
          // Open cables/branches: pad the stroke corridor, not a giant empty AABB.
          for (let i = 0; i < pp.length - 1; i++) {
            markPtsOccupied([pp[i], pp[i + 1]], 10);
          }
        }
      } else if (it.t === "polygon" || it.t === "rect") {
        const rx0 = it.x != null ? it.x : 0, ry0 = it.y != null ? it.y : 0;
        const v = it.t === "rect"
          ? [P([rx0, ry0]), P([rx0 + (it.w != null ? it.w : 10), ry0]), P([rx0 + (it.w != null ? it.w : 10), ry0 + (it.h != null ? it.h : 10)]), P([rx0, ry0 + (it.h != null ? it.h : 10)])]
          : (it.pts || []).map((p) => P(p));
        if (v.length >= 3) {
          shape(v, it.tint, marker, rand);
          markPtsOccupied(v, 14);
        }
      } else if (it.t === "line" || it.t === "dashed") {
        const a = P(it.from || [0, 0]), c2 = P(it.to || [0, 0]);
        const dx = c2[0] - a[0], dy = c2[1] - a[1], l = Math.hypot(dx, dy) || 1;
        if (it.t === "line") {
          const j = (rand() - 0.5) * 3;
          const mid = [(a[0] + c2[0]) / 2 - (dy / l) * j, (a[1] + c2[1]) / 2 + (dx / l) * j];
          poly([a, mid, c2], Object.assign({ kind: 0, w: 2.6, wob: 0.8, pre: 0.1, v: 600 }, mo));
          markPtsOccupied([a, mid, c2], 12);
        } else {
          for (let d0 = 0; d0 < l; d0 += 24) {
            const d1 = Math.min(l, d0 + 14);
            const p0 = [a[0] + (dx / l) * d0, a[1] + (dy / l) * d0];
            const p1 = [a[0] + (dx / l) * d1, a[1] + (dy / l) * d1];
            poly([p0, p1], Object.assign({ kind: 0, w: 2.6, wob: 0.3, pre: 0.02, v: 700 }, mo));
            markPtsOccupied([p0, p1], 10);
          }
        }
      } else if (it.t === "arrow") {
        const a = P(it.from || [0, 0]), c2 = P(it.to || [0, 0]);
        arrow(a[0], a[1], c2[0], c2[1], it.bend != null ? it.bend : 0, Object.assign({ kind: 1, head: it.head }, mo));
        markPtsOccupied([a, c2], 12);
      } else if (it.t === "axes") {
        const ax = it.x != null ? it.x : 0, ay = it.y != null ? it.y : 0;
        const o = P([ax, ay + (it.h != null ? it.h : 60)]);
        const ends = [P([ax, ay]), P([ax + (it.w != null ? it.w : 80), ay + (it.h != null ? it.h : 60)])];
        ends.forEach((e) => {
          arrow(o[0], o[1], e[0], e[1], 0, Object.assign({ kind: 0, head: 11, w: 2.6, wob: 0.8, pre: 0.15 }, mo));
          markPtsOccupied([o, e], 10);
        });
      } else if (it.t === "bar") {
        const vals = it.values || [];
        if (!vals.length) return;
        const mx = it.max != null ? it.max : vals.reduce((m, v) => Math.max(m, v), 0.001);
        const g = it.group != null ? it.group : 1;
        const slot = (it.w != null ? it.w : 80) / (vals.length / g);
        const bwid = (slot * 0.7) / g;
        const tints = it.tints || ["blue"];
        const base = (it.y != null ? it.y : 0) + (it.h != null ? it.h : 60);
        vals.forEach((v, i) => {
          const gi = Math.floor(i / g), bi = i % g;
          const x0 = (it.x != null ? it.x : 0) + gi * slot + slot * 0.15 + bi * bwid;
          const hh = Math.max(0.8, (v / mx) * (it.h != null ? it.h : 60));
          const barPts = [P([x0, base - hh]), P([x0 + bwid, base - hh]), P([x0 + bwid, base]), P([x0, base])];
          shape(barPts, tints[i % tints.length], marker, rand);
          markPtsOccupied(barPts, 10);
        });
      } else if (it.t === "label") {
        if (labelDrawn >= 8) return;
        let rawText = String(it.text || "").trim();
        if (!rawText) return;
        if (rawText.length > 28) rawText = rawText.slice(0, 26).replace(/\s+\S*$/, "") + "…";
        const textKey = rawText.toLowerCase().replace(/\s+/g, " ");
        const s0 = it.size != null ? it.size : 4.2;
        let lx = X(it.x != null ? it.x : 0);
        let ly = Y(it.y != null ? it.y : 0);
        // Same atom text at distant spots is intentional (two H's). Only skip near dupes.
        const nearKey = textKey + "@" + Math.round(lx / 40) + "," + Math.round(ly / 40);
        if (seenLabelText[nearKey]) return;
        const isAtomGlyph = rawText.length <= 2 && !/[0-9]/.test(rawText);
        const labelMarker =
          marker ||
          (defaultMarker === "blue" || defaultMarker === "teal" ? null : defaultMarker);
        const moLabel = { marker: sketchColorToMarker(it.c, it.color) || labelMarker };
        let res;
        if (isAtomGlyph) {
          // Nucleus glyphs stay put; claim their footprint so callouts route around them.
          const s = Math.min(s0, 8);
          const w = measure(rawText, s);
          res = text(rawText, lx, ly, s, Object.assign({ align: it.align || "center", maxWidth: Math.max(w, 40) }, moLabel));
          markOccupied(lx - w * 0.7, ly - s * 8, lx + w * 0.7, ly + s * 3, 12);
        } else {
          // Callouts: measure-fit + collision-aware placement (any sketch, not just Lewis).
          const placed = placeLabelClear(rawText, lx, ly, Math.min(s0, 3.6), {
            maxW: Math.min(bw * 0.42, 300),
            mo: moLabel,
          });
          res = { x0: placed.x0, x1: placed.x1 };
          lx = placed.cx;
          ly = placed.cy;
        }
        seenLabelText[nearKey] = true;
        labelSlots.push({ x: lx, y: ly });
        labelDrawn += 1;
        const tip = it.pointer
          ? P(it.pointer)
          : it.anchor
            ? P(it.anchor)
            : null;
        if (tip && !isAtomGlyph) {
          const ym = ly - 4;
          const cxm = (res.x0 + res.x1) / 2;
          let st0;
          if (tip[0] > res.x1 + 10) st0 = [res.x1 + 8, ym];
          else if (tip[0] < res.x0 - 10) st0 = [res.x0 - 8, ym];
          else if (tip[1] > ly) st0 = [cxm, ly + 8];
          else st0 = [cxm, ly - 14];
          // Soft bend that prefers clearing occupied atom/oval rects.
          const mid = [(st0[0] + tip[0]) / 2, (st0[1] + tip[1]) / 2];
          if (overlaps(mid[0] - 6, mid[1] - 6, mid[0] + 6, mid[1] + 6)) {
            mid[1] = Math.min(mid[1], Math.min(st0[1], tip[1]) - 28);
          }
          poly([st0, mid, tip], Object.assign({ kind: 0, w: 1.9, wob: 0.6, pre: 0.1, v: 600 }, mo));
          ellipse(tip[0], tip[1], 3, 3, Object.assign({ kind: 0, w: 2, wob: 0.2, pre: 0.02, v: 300 }, mo));
        }
      }
    });
  };

  const drawDiagram = (diagram, topY, defaultMarker) => {
    if (!diagram || !diagram.type) return topY;
    const marker = diagram.color && MARKERS[diagram.color] ? diagram.color : (defaultMarker || null);
    const mo = { marker: marker };
    if (diagram.type === "sketch") {
      const placed = placeSketchBox(diagram, topY);
      sketch(placed, diagram.items || [], marker);
      // Keep the writing cursor at/below this shared sketch region (do not stack)
      return Math.max(topY, placed[1] + placed[3]) + 16;
    }
    if (diagram.type === "tree") {
      const levels = diagram.levels || [["root"], ["a", "b"]];
      // Measure-first ellipses: rx grows with the glyph so multi-word nodes stay inside.
      // Outside labels only for extreme phrases that still overflow the board budget.
      const STROKE_CLEAR = 22;
      const MAX_RX = 168;
      const MIN_RX = 34;
      const S0 = 3.2;
      const S_MIN = 2.0;
      const nodes = [];
      let levelGap = 0;
      const sized = levels.map((level) =>
        level.map((label) => {
          const lab = String(label);
          let s = S0;
          let w = measure(lab, s);
          let rx = Math.max(MIN_RX, w / 2 + STROKE_CLEAR);
          let ry = Math.max(30, s * 5.1 + STROKE_CLEAR * 0.55);
          if (rx > MAX_RX) {
            s = fitScale(lab, Math.max(56, (MAX_RX - STROKE_CLEAR) * 2), S0, S_MIN);
            w = measure(lab, s);
            rx = Math.max(MIN_RX, Math.min(MAX_RX, w / 2 + STROKE_CLEAR));
            ry = Math.max(30, s * 5.1 + STROKE_CLEAR * 0.55);
          }
          const inside = w + STROKE_CLEAR * 2 <= rx * 2 + 1;
          if (!inside) {
            s = fitScale(lab, 300, 3.4, 2.2);
            w = measure(lab, s);
            rx = MIN_RX;
            ry = MIN_RX * 0.9;
            layoutIssues.push({ kind: "tree_forced_outside", text: lab.slice(0, 48), w: w, r: rx });
          } else if (w > rx * 2 - STROKE_CLEAR * 2 + 1) {
            layoutIssues.push({ kind: "tree_overflow", text: lab.slice(0, 48), w: w, r: rx });
          }
          levelGap = Math.max(levelGap, inside ? ry * 2 + 64 : ry * 2 + s * 10 + 76);
          return { lab, s, w, rx, ry, r: Math.max(rx, ry), inside, h: s * 10, clear: STROKE_CLEAR };
        })
      );
      levelGap = Math.max(188, levelGap);
      const startY = topY + 56 + Math.max(24, (sized[0] && sized[0][0] && !sized[0][0].inside ? sized[0][0].h + 12 : 0));
      sized.forEach((level, li) => {
        const y = startY + li * levelGap;
        const n = level.length;
        const maxRx = level.reduce((m, it) => Math.max(m, it.rx), MIN_RX);
        const span = Math.min(1000, Math.max(240 * n, (maxRx * 2 + 48) * n));
        const left = 600 - span / 2;
        level.forEach((it, i) => {
          const x = left + (span * (i + 0.5)) / n;
          nodes.push(Object.assign({}, it, { x, y, level: li, i, isLeaf: li === levels.length - 1 }));
        });
      });
      // Ellipses → edges → labels (labels never under strokes).
      nodes.forEach((n) => {
        ellipse(n.x, n.y, n.rx, n.ry, Object.assign({ kind: 0, w: 2.6, wob: 1.0, pre: 0.1 }, mo));
        markOccupied(n.x - n.rx, n.y - n.ry, n.x + n.rx, n.y + n.ry, 10);
      });
      nodes.forEach((child) => {
        if (child.level === 0) return;
        const parents = nodes.filter((n) => n.level === child.level - 1);
        const parent =
          parents[Math.min(parents.length - 1, Math.floor(child.i / Math.max(1, Math.ceil(levels[child.level].length / Math.max(1, parents.length)))))] ||
          parents[0];
        if (!parent) return;
        const dx = child.x - parent.x, dy = child.y - parent.y, l = Math.hypot(dx, dy) || 1, ux = dx / l, uy = dy / l;
        // Leave the ellipse along the ray using the node radii.
        const pOut = Math.hypot(ux * parent.rx, uy * parent.ry) || parent.ry;
        const cIn = Math.hypot(ux * child.rx, uy * child.ry) || child.ry;
        poly(
          [
            [parent.x + ux * pOut * 0.98, parent.y + uy * pOut * 0.98],
            [child.x - ux * cIn * 0.98, child.y - uy * cIn * 0.98],
          ],
          Object.assign({ kind: 0, w: 2.4, wob: 0.9, pre: 0.05 }, mo)
        );
      });
      nodes.forEach((n) => {
        if (n.inside) {
          const budget = Math.max(40, n.rx * 2 - n.clear * 2);
          text(n.lab, n.x, n.y + n.s * 1.5, n.s, Object.assign({ align: "center", maxWidth: budget, minScale: S_MIN }, mo));
          markOccupied(n.x - n.w / 2, n.y - n.h * 0.7, n.x + n.w / 2, n.y + n.h * 0.35, 4);
        } else {
          const targetY = n.isLeaf ? n.y + n.ry + n.h * 0.85 + 14 : n.y - n.ry - 16;
          placeLabelClear(n.lab, n.x, targetY, n.s, {
            maxW: 300,
            prefs: n.isLeaf
              ? [[0, 0], [48, 8], [-48, 8], [0, 32]]
              : [[0, 0], [48, -6], [-48, -6], [0, -32]],
            mo: mo,
          });
        }
      });
      const endY = startY + levels.length * levelGap + 64;
      sketchRegions.push([marginX, topY, Math.min(1000, Wlocal - marginX * 2), Math.max(160, endY - topY)]);
      return endY;
    }
    if (diagram.type === "flow") {
      const boxes = diagram.boxes || ["A", "B", "C"];
      const PAD_X = 40;
      const PAD_Y = 30;
      const S0 = 3.5;
      const S_MIN = 2.2;
      const chipHalfH = (s) => Math.max(36, s * 5.2 + PAD_Y * 0.55);
      // Size every chip from measured glyph width — works for any label, not just known demos.
      const chips = boxes.map((label) => {
        const lab = String(label || "");
        let s = S0;
        let w = measure(lab, s);
        const maxChip = Math.min(560, Wlocal - marginX * 2 - 40);
        if (w + PAD_X * 2 > maxChip) {
          s = fitScale(lab, maxChip - PAD_X * 2, S0, S_MIN);
          w = measure(lab, s);
        }
        const boxW = Math.max(168, w + PAD_X * 2);
        if (w > boxW - PAD_X * 2 + 1) {
          layoutIssues.push({ kind: "flow_overflow", text: lab.slice(0, 48), w: w, boxW: boxW });
        }
        return { lab, s, w, boxW, halfH: chipHalfH(s) };
      });
      const hGap = 52;
      const maxW = Wlocal - marginX * 2 - 40;
      const drawChip = (chip, x, y) => {
        const { lab, s, boxW, halfH } = chip;
        poly(
          [
            [x, y - halfH], [x + boxW, y - halfH], [x + boxW, y - halfH], [x + boxW, y + halfH],
            [x + boxW, y + halfH], [x, y + halfH], [x, y + halfH], [x, y - halfH],
          ],
          Object.assign({ kind: 0, w: 2.6, wob: 1.0, pre: 0.1 }, mo)
        );
        const budget = Math.max(48, boxW - PAD_X * 2);
        const drawn = text(lab, x + boxW / 2, y + s * 1.5, s, Object.assign({ align: "center", maxWidth: budget, minScale: S_MIN }, mo));
        const used = measure(lab, drawn && drawn.s != null ? drawn.s : s);
        if (used > budget + 1) {
          layoutIssues.push({ kind: "flow_overflow", text: lab.slice(0, 48), w: used, boxW: boxW });
        }
        markOccupied(x, y - halfH, x + boxW, y + halfH, 12);
      };
      // Vertical stack when 3+ chips or a horizontal row would overflow the board.
      const rowW = chips.reduce((a, c) => a + c.boxW, 0) + Math.max(0, chips.length - 1) * hGap;
      if (boxes.length >= 3 || rowW > maxW) {
        const boxW = Math.min(maxW, Math.max(...chips.map((c) => c.boxW)));
        chips.forEach((c) => {
          c.boxW = boxW;
          c.s = fitScale(c.lab, Math.max(48, boxW - PAD_X * 2), c.s, S_MIN);
          c.w = measure(c.lab, c.s);
          c.halfH = chipHalfH(c.s);
          if (c.w > Math.max(48, boxW - PAD_X * 2) + 1) {
            layoutIssues.push({ kind: "flow_overflow", text: c.lab.slice(0, 48), w: c.w, boxW: boxW });
          }
        });
        let y = topY + 56;
        const x = Math.max(marginX, (Wlocal - boxW) / 2);
        chips.forEach((chip, i) => {
          drawChip(chip, x, y);
          if (i < chips.length - 1) {
            arrow(x + boxW / 2, y + chip.halfH + 10, x + boxW / 2, y + chip.halfH + 40, 0, Object.assign({ kind: 1, head: 14, w: 2.6 }, mo));
          }
          y += chip.halfH * 2 + 56;
        });
        const endY = y + 16;
        sketchRegions.push([x - 8, topY, boxW + 16, Math.max(120, endY - topY)]);
        return endY;
      }
      let x = Math.max(marginX, (Wlocal - rowW) / 2);
      const y = topY + 56;
      const flowLeft = x;
      chips.forEach((chip, i) => {
        drawChip(chip, x, y);
        if (i < chips.length - 1) arrow(x + chip.boxW + 8, y, x + chip.boxW + hGap - 8, y, 0, Object.assign({ kind: 1, head: 14, w: 2.6 }, mo));
        x += chip.boxW + hGap;
      });
      const endY = y + chips[0].halfH + 36;
      sketchRegions.push([flowLeft - 8, topY, Math.max(160, x - flowLeft + 8), Math.max(100, endY - topY)]);
      return endY;
    }
    if (diagram.type === "axes_curve") {
      const ox = marginX + 40, oy = topY + 220;
      const xLen = 280, yLen = 180;
      arrow(ox, oy, ox + xLen, oy, 0, Object.assign({ kind: 0, head: 12, w: 2.4, wob: 0.8 }, mo));
      arrow(ox, oy, ox, oy - yLen, 0, Object.assign({ kind: 0, head: 12, w: 2.4, wob: 0.8 }, mo));
      markPtsOccupied([[ox, oy], [ox + xLen, oy]], 10);
      markPtsOccupied([[ox, oy], [ox, oy - yLen]], 10);
      text(diagram.label_x || "x", ox + xLen + 6, oy + 14, 3.6, mo);
      text(diagram.label_y || "y", ox - 6, oy - yLen - 16, 3.6, Object.assign({ align: "center" }, mo));
      markOccupied(ox + xLen - 10, oy + 2, ox + xLen + 40, oy + 28, 4);
      markOccupied(ox - 24, oy - yLen - 28, ox + 24, oy - yLen + 4, 4);
      const curve = [];
      for (let i = 0; i <= 12; i++) { const t = i / 12; curve.push([ox + 10 + t * 240, oy - 8 - (18 * t + 140 * t * t)]); }
      poly(curve, Object.assign({ kind: 0, w: 3, wob: 1.2, pre: 0.2, v: 380 }, mo));
      markPtsOccupied(curve, 12);
      if (diagram.annotate === "tangent") {
        const t0 = 0.55, px = ox + 10 + t0 * 240, py = oy - 8 - (18 * t0 + 140 * t0 * t0), slope = -(18 + 280 * t0) / 240;
        const tan = [[px - 70, py - slope * 70], [px + 70, py + slope * 70]];
        poly(tan, Object.assign({ kind: 1, w: 3, wob: 0.8, pre: 0.2, v: 420 }, mo));
        ellipse(px, py, 6, 6, Object.assign({ kind: 1, w: 2.6, wob: 0.4, pre: 0.1 }, mo));
        markPtsOccupied(tan, 10);
        placeLabelClear(diagram.annotate_label || "slope", px + 36, py - 28, 3.2, { maxW: 160, mo: mo });
      }
      // Optional callouts (LLM/history/physics graphs).
      (diagram.labels || []).forEach((lab) => {
        if (!lab) return;
        const raw = typeof lab === "string" ? lab : String(lab.text || "");
        if (!raw) return;
        const lx = lab.x != null ? ox + Number(lab.x) : ox + 120;
        const ly = lab.y != null ? oy - Number(lab.y) : oy - 100;
        placeLabelClear(raw, lx, ly, lab.size != null ? lab.size : 3.2, { maxW: 220, mo: mo });
      });
      sketchRegions.push([ox - 40, oy - yLen - 40, xLen + 100, yLen + 90]);
      return oy + 48;
    }
    return topY;
  };

  const normalizeMarker = (c) => (c && MARKERS[c] ? c : null);

  // Progressive science sketches (neuron, Lewis, …) must share ONE board box so
  // later steps overlay axon/dendrites onto the same soma instead of stacking
  // detached fragments down the page.
  let sketchAnchor = null;
  const sketchRegions = [];

  const placeSketchBox = (diagram, topY) => {
    const fallback = [marginX, topY + 10, Math.min(1000, Wlocal - marginX - 40), 480];
    const box = Array.isArray(diagram.box) && diagram.box.length >= 4
      ? [Number(diagram.box[0]), Number(diagram.box[1]), Number(diagram.box[2]), Number(diagram.box[3])]
      : fallback;
    const relative = !(box[1] >= 40);
    const pageBase = pageOffsets[pageIndex] || 0;
    let placed;
    if (!relative) {
      // Authoring coords are page-local (y within one PAGE_H). Without this shift,
      // page-2 notebook sketches re-pin at y≈60 and stamp through page-1 titles
      // (envelope: circuit / heart / FBD freeform boards).
      let y = box[1];
      if (pageBase > 0 && y < PAGE_H) y = pageBase + y;
      else if (y < pageBase) y = pageBase + Math.min(y, PAGE_H - 80);
      placed = [box[0], y, box[2], box[3]];
      sketchAnchor = placed.slice();
      sketchAnchor._key = box[0] + "," + box[2] + "," + box[3] + "@" + pageIndex;
    } else {
      const key = box[0] + "," + box[2] + "," + box[3] + "@" + pageIndex;
      if (sketchAnchor && sketchAnchor._key === key) {
        placed = [sketchAnchor[0], sketchAnchor[1], sketchAnchor[2], sketchAnchor[3]];
      } else {
        // Tall/full-board relative boxes pin near the top of this page; otherwise under the pen.
        const pageTop = pageBase + 60;
        const y0 = box[3] >= Hlocal * 0.7 ? Math.min(Math.max(topY + 8, pageTop), pageBase + 80) : Math.max(topY + 10, pageTop);
        sketchAnchor = [box[0], y0, box[2], box[3]];
        sketchAnchor._key = key;
        placed = sketchAnchor.slice(0, 4);
      }
    }
    if (placed && placed.length >= 4) {
      sketchRegions.push([placed[0], placed[1], placed[2], placed[3]]);
    }
    return placed;
  };

  let pageIndex = 0;
  const pageStarts = [0]; // time markers when a fresh page begins
  const pageOffsets = [0]; // y offsets for each page

  (steps || []).forEach((st, idx) => {
    if (st && st.new_page) {
      // True Promethean page break: leave Page N intact, scroll onto a blank fresh page.
      const pageBottom = Math.max(contentBottom + 60, (pageIndex + 1) * PAGE_H);
      contentBottom = pageBottom;
      pageIndex += 1;
      pageOffsets.push(pageIndex * PAGE_H);
      cursorY = pageIndex * PAGE_H + topY0;
      sketchAnchor = null; // fresh page → allow a new shared sketch region
      pageStarts.push(cur + 0.15);
      lastWrittenNorm = "";
      lastWasEquation = false;
      // Never pre-stamp a duplicate title on the fresh page — only what this step writes.
    }
    // Breath between tutor steps so definitions / worked examples don't pack into a brick.
    if (idx > 0 && !(st && st.new_page)) {
      const hasInk =
        (Array.isArray(st && st.lines) && st.lines.length) ||
        (st && st.diagram) ||
        (st && st.notebook_sketch);
      if (hasInk) cursorY += pitch * stepGapMul;
    }
    const stepStart = cur;
    stepCap((st && (st.say || st.cap)) || "", idx === 0 ? 0.35 : 0.75);
    const stepMarker = normalizeMarker(st && st.color);
    const drawMode = String((st && (st.draw || st.draw_mode)) || "draw_vector").toLowerCase().replace(/-/g, "_");
    const isNotebook = drawMode === "draw_notebook_sketch" || (st && st.notebook_sketch && st.notebook_sketch.strokes);
    const wantsSketchFirst = !!(st && st.diagram && String(st.diagram.type || "").toLowerCase() === "sketch");

    const writeStepLines = () => {
      ((st && st.lines) || []).forEach((line) => {
        let textStr = "";
        let lineMarker = stepMarker;
        if (typeof line === "string") {
          textStr = line;
        } else if (line && typeof line === "object") {
          textStr = String(line.text || line.line || line.content || "");
          lineMarker = normalizeMarker(line.color) || stepMarker;
        } else {
          textStr = String(line);
        }
        textStr = String(textStr || "").replace(/\s+/g, " ").trim();
        if (!textStr) return;
        const norm = normalizeBoardLine(textStr);
        // Drop consecutive duplicate board lines (e.g. "c = hypotenuse" written twice).
        if (norm && norm === lastWrittenNorm) return;
        // Equations: shrink to fit one line inside the margins — never wrap mid-expression.
        const eq = looksLikeEquation(textStr);
        // Extra air when switching from prose/defs into a worked equation block.
        if (eq && !lastWasEquation && lastWrittenNorm) cursorY += pitch * 0.45;
        const sLine = pitch / 11.4;
        const approxH = sLine * 10;
        // Jump clear of any registered sketch/diagram region (do not test stroke
        // corridors — those are for in-figure labels and span too wide for prose).
        for (let ri = 0; ri < sketchRegions.length; ri++) {
          const r = sketchRegions[ri];
          if (!r || r.length < 4) continue;
          const top = r[1], bot = r[1] + r[3];
          if (cursorY + approxH * 0.2 > top && cursorY - approxH * 0.5 < bot) {
            cursorY = Math.max(cursorY, bot + pitch * 0.55);
          }
        }
        const res = text(textStr, marginX, cursorY, sLine, {
          wrap: !eq,
          step: pitch,
          maxX: maxX,
          marker: lineMarker,
          maxLines: eq ? 1 : undefined,
        });
        const usedH = Math.max(pitch, res.lines * pitch);
        markOccupied(res.x0 != null ? res.x0 : marginX, cursorY - approxH * 0.7, res.x1 != null ? res.x1 : maxX, cursorY + usedH * 0.35, 6);
        cursorY += usedH;
        lastWrittenNorm = norm;
        lastWasEquation = eq;
      });
    };

    // Sketch-only / layered: notebook base FIRST (ink→color), then vector overlays.
    // Leave room for the floating tutor PiP (bottom-right) — keep sketch box left/center.
    if (isNotebook && st.notebook_sketch) {
      const nbBox = (st.diagram && Array.isArray(st.diagram.box) && st.diagram.box.length >= 4)
        ? placeSketchBox(st.diagram, cursorY)
        : placeSketchBox({ box: (st.notebook_sketch && st.notebook_sketch.box) || [100, 60, 920, 500] }, cursorY);
      // Clamp width so callouts + mascot PiP are not clipped on the right edge.
      if (nbBox[0] + nbBox[2] > Wlocal - 160) nbBox[2] = Math.max(420, Wlocal - 160 - nbBox[0]);
      playNotebookSketch(nbBox, st.notebook_sketch);
      // Always park the pen BELOW the shared sketch box. Overlay-only beats used to
      // snap to 15% into the figure, which rewound cursorY and made later titles /
      // flows paint through the organic sketch (envelope stress: circuit/heart/FBD).
      const belowSketch = nbBox[1] + nbBox[3] + pitch * 0.55;
      cursorY = Math.max(cursorY, belowSketch);
      contentBottom = Math.max(contentBottom, nbBox[1] + nbBox[3]);
      lastWasEquation = false;
    }

    // Vector sketch diagrams first so progressive boards stay on the figure;
    // captions land under the shared box instead of stealing the camera upward.
    if (st && st.diagram && wantsSketchFirst) {
      let diagram = st.diagram;
      if (isNotebook && st.notebook_sketch && Array.isArray(diagram.items)) {
        const overlayTypes = { arrow: 1, label: 1, line: 1, dashed: 1, dot: 1 };
        const overlays = diagram.items.filter((it) => it && overlayTypes[it.t]);
        diagram = Object.assign({}, diagram, { items: overlays.length ? overlays : diagram.items });
      }
      const afterDiagram = drawDiagram(diagram, cursorY, stepMarker) + Math.round(pitch * 0.55);
      if (!diagram.keep_cursor) cursorY = afterDiagram;
      lastWasEquation = false;
    }

    writeStepLines();

    // Non-sketch vector diagrams (flow/tree/axes) after lines — lecture cadence.
    if (st && st.diagram && !wantsSketchFirst) {
      let diagram = st.diagram;
      if (isNotebook && st.notebook_sketch && diagram.type === "sketch" && Array.isArray(diagram.items)) {
        const overlayTypes = { arrow: 1, label: 1, line: 1, dashed: 1, dot: 1 };
        const overlays = diagram.items.filter((it) => it && overlayTypes[it.t]);
        diagram = Object.assign({}, diagram, { items: overlays.length ? overlays : diagram.items });
      }
      const afterDiagram = drawDiagram(diagram, cursorY, stepMarker) + Math.round(pitch * 0.55);
      // keep_cursor: margin notes / callouts placed at absolute board coords
      // must not push the next written line off the ruling.
      if (!diagram.keep_cursor) cursorY = afterDiagram;
      lastWasEquation = false;
    }
    if (st && Array.isArray(st.arrows)) {
      st.arrows.forEach((a) => {
        const am = normalizeMarker(a.color) || stepMarker;
        arrow(a.x0, a.y0, a.x1, a.y1, a.bend != null ? a.bend : 0.2, { head: a.head || 14, kind: 1, marker: am });
      });
    }
    if (outSteps.length) {
      outSteps[outSteps.length - 1].page = pageIndex;
      outSteps[outSteps.length - 1].check_in = (st && st.check_in) || null;
      outSteps[outSteps.length - 1].tier = (st && st.tier) || 1;
      outSteps[outSteps.length - 1].draw = drawMode === "draw_notebook_sketch" ? "draw_notebook_sketch" : "draw_vector";
      outSteps[outSteps.length - 1].narration = (st && (st.narration || st.speech || st.say)) || "";
      // Ensure step window covers washes started during this step
      outSteps[outSteps.length - 1].end = Math.max(outSteps[outSteps.length - 1].end || stepStart, cur);
    }
  });

  const pages = pageIndex + 1;
  // Extra pad so the last baseline + glyph extent is not clipped at the canvas floor.
  const contentHeight = Math.max(pages * PAGE_H, Math.ceil(contentBottom + Math.max(120, pitch * 2.2)));
  if (!(contentHeight > 0) || !Number.isFinite(contentHeight) || contentHeight > 24000) {
    layoutIssues.push({ kind: "content_height", h: contentHeight });
  }
  return {
    strokes: strokes,
    washes: washes,
    steps: outSteps,
    total: cur + 0.8,
    pitch: pitch,
    contentHeight: contentHeight,
    pageHeight: PAGE_H,
    pages: pages,
    pageStarts: pageStarts,
    pageOffsets: pageOffsets,
    sketchRegions: sketchRegions,
    layoutIssues: layoutIssues,
  };
}

function createEngine(canvas, wrap) {
  const E = {
    script: EMPTY_SCRIPT, t: 0, playing: false, stopAt: -1, rate: 1, paper: "lined", ink: "black",
    cv: null, ctx: null, layer: null, committed: 0, layerT: 0, dirty: true, layerDirty: true, k: 1,
    stepIdx: 0, prog: 0, listeners: {}, awaitingMore: false, contentHeight: H,
    activeMarker: null, onActiveMarker: null,
    checkInPaused: false, dismissedCheckIns: {},
    pageOverride: null,
  };
  const emit = (name, payload) => { (E.listeners[name] || []).forEach((fn) => { try { fn(payload); } catch (err) { console.error(err); } }); };
  const isCollapsedPhoneBoard = () => {
    try {
      if (typeof document === "undefined" || !document.body) return false;
      if (!document.body.classList.contains("lt-ob-chat-collapsed")) return false;
      if (document.body.classList.contains("lt-desk-lock") || document.body.classList.contains("lt-ob-desk")) {
        return false;
      }
      if (typeof window !== "undefined" && window.matchMedia) {
        return window.matchMedia("(max-width: 959px)").matches;
      }
    } catch (_) { /* ignore */ }
    return false;
  };
  const isPhonePageBoard = () => {
    try {
      if (typeof document !== "undefined" && document.body && document.body.classList.contains("lt-desk-lock")) {
        return false;
      }
    } catch (_) { /* ignore */ }
    // First-visit / collapsed hero: fill the wrap with continuous ruling (not a one-page phone snap).
    try {
      if (wrap && wrap.getAttribute("data-hero") === "1") return false;
    } catch (_) { /* ignore */ }
    // Collapsed phone lesson: product owns a tall scrollable wrap — do not crush to one PAGE_H.
    if (isCollapsedPhoneBoard()) return false;
    // Phone / narrow layout: one PAGE_H viewport + snap (not the desktop hero stage).
    try {
      if (typeof window !== "undefined" && window.matchMedia) {
        return window.matchMedia("(max-width: 959px)").matches;
      }
    } catch (_) { /* ignore */ }
    return !!(wrap && wrap.classList && wrap.classList.contains("lt-page-snap"));
  };
  const pageHeightCss = () => {
    if (!canvas || !canvas.clientHeight) return wrap ? wrap.clientHeight : PAGE_H;
    return (canvas.clientHeight / Math.max(H, E.contentHeight || H)) * PAGE_H;
  };
  let snapLock = false;
  const scrollToPage = (page, smooth) => {
    if (!wrap) return;
    // Tall collapsed phone board follows the pen tip instead of snapping to PAGE_H tops
    // (page snaps were resetting scrollTop to 0 and clipping later lines mid-glyph).
    if (isCollapsedPhoneBoard()) {
      const pages = Math.max(1, (E.script && E.script.pages) || 1);
      const p = Math.max(0, Math.min(pages - 1, page | 0));
      emit("page", { page: p, pages: pages });
      return;
    }
    const pages = Math.max(1, (E.script && E.script.pages) || 1);
    const p = Math.max(0, Math.min(pages - 1, page | 0));
    const y = p * pageHeightCss();
    snapLock = true;
    if (smooth && typeof wrap.scrollTo === "function") wrap.scrollTo({ top: y, behavior: "smooth" });
    else wrap.scrollTop = y;
    emit("page", { page: p, pages: pages });
    setTimeout(() => { snapLock = false; }, smooth ? 320 : 40);
  };
  const currentPageFromScroll = () => {
    if (!wrap) return 0;
    const ph = pageHeightCss() || 1;
    return Math.max(0, Math.min(((E.script && E.script.pages) || 1) - 1, Math.round(wrap.scrollTop / ph)));
  };
  const settleScrollToPage = () => {
    if (!wrap || snapLock) return;
    const ph = pageHeightCss();
    if (!(ph > 1)) return;
    const pages = Math.max(1, (E.script && E.script.pages) || 1);
    const p = Math.max(0, Math.min(pages - 1, Math.round(wrap.scrollTop / ph)));
    const target = p * ph;
    if (Math.abs(wrap.scrollTop - target) <= 1) {
      emit("page", { page: p, pages: pages });
      return;
    }
    snapLock = true;
    if (typeof wrap.scrollTo === "function") wrap.scrollTo({ top: target, behavior: "smooth" });
    else wrap.scrollTop = target;
    emit("page", { page: p, pages: pages });
    setTimeout(() => { snapLock = false; }, 280);
  };
  let scrollSettleTimer = null;
  const onWrapScroll = () => {
    if (!isPhonePageBoard() || snapLock) return;
    if (scrollSettleTimer) clearTimeout(scrollSettleTimer);
    scrollSettleTimer = setTimeout(settleScrollToPage, 90);
  };
  const resize = () => {
    if (!wrap || !canvas) return;
    const cssW = Math.max(240, wrap.clientWidth || 240);
    const dpr = Math.min(3, window.devicePixelRatio || 1);
    const contentH = Math.max(H, E.contentHeight || H);
    const naturalH = (cssW * contentH) / W;
    const onePageCss = (cssW * PAGE_H) / W;
    const phonePage = isPhonePageBoard();
    const collapsedPhone = isCollapsedPhoneBoard();
    if (phonePage) {
      // Viewport is exactly one board page tall so a page fills the visible board
      // (no split page / seam in view). Canvas stays naturalH so pages 2+ scroll.
      const h = Math.max(120, Math.round(onePageCss));
      wrap.style.height = h + "px";
      wrap.style.maxHeight = h + "px";
      wrap.classList.add("lt-page-snap");
    } else if (collapsedPhone) {
      // Product owns wrap height. Disable page-snap so tip-follow scrolling can work.
      wrap.classList.remove("lt-page-snap");
      try {
        wrap.style.scrollSnapType = "none";
      } catch (_) { /* ignore */ }
    } else if (wrap.classList.contains("lt-page-snap")) {
      // Only undo the phone one-page sizing when leaving the phone layout; on desktop the
      // notebook/onboarding code owns the wrap height, and clearing it on every resize made the
      // ResizeObserver re-fire forever (canvas kept being reset to opaque black).
      wrap.style.height = "";
      wrap.style.maxHeight = "";
      wrap.classList.remove("lt-page-snap");
    }
    // Hero / collapsed-phone fill when the wrap is a fixed-height stage taller than natural content.
    const wantFill =
      (wrap.getAttribute("data-hero") === "1" || collapsedPhone) &&
      wrap.clientHeight > 40 &&
      naturalH <= wrap.clientHeight + 1;
    const heroFill = !phonePage && wantFill;
    // Tall collapsed/hero stage: fill wrap with matching bitmap (continuous cream ruling).
    // Otherwise keep naturalH so multi-page ink can scroll inside the wrap.
    const cssH = phonePage ? naturalH : heroFill ? wrap.clientHeight : naturalH;
    canvas.width = Math.round(cssW * dpr);
    canvas.height = Math.round(cssH * dpr);
    canvas.style.width = cssW + "px";
    canvas.style.height = cssH + "px";
    // Force light color-scheme so iPhone dark mode never inverts cream paper / ink.
    canvas.style.background = PAPER;
    canvas.style.colorScheme = "light";
    if (wrap) {
      wrap.style.background = PAPER;
      wrap.style.colorScheme = "light";
    }
    const layer = document.createElement("canvas");
    layer.width = canvas.width; layer.height = canvas.height;
    E.cv = canvas; E.ctx = canvas.getContext("2d", { alpha: false }); E.layer = layer; E.k = canvas.width / W;
    E.viewHeight = canvas.height / E.k;
    // alpha:false bitmaps start black. Paint cream immediately so a resize that
    // lands after the last frame cannot leave a black board.
    if (E.ctx) {
      E.ctx.fillStyle = PAPER;
      E.ctx.fillRect(0, 0, canvas.width, canvas.height);
    }
    E.layerDirty = true; E.dirty = true;
    try { renderFrame(E); } catch (_) { /* ignore */ }
  };
  resize();
  window.addEventListener("resize", resize);
  let ro = null;
  if (typeof ResizeObserver !== "undefined" && wrap) { ro = new ResizeObserver(() => resize()); ro.observe(wrap); }
  if (wrap && typeof wrap.addEventListener === "function") {
    wrap.addEventListener("scroll", onWrapScroll, { passive: true });
  }
  let raf = 0, last = 0;
  const emitStepMeta = (idx) => {
    const step = E.script.steps[idx] || {};
    emit("step", {
      index: idx,
      cap: step.cap || "",
      narration: step.narration || step.cap || "",
      page: step.page || 0,
      start: typeof step.start === "number" ? step.start : 0,
      end: typeof step.end === "number" ? step.end : null,
      check_in: step.check_in || null,
      tier: step.tier || 1,
      step: step,
    });
    // Only page-snap when the step actually changes pages. Re-snapping to page 0
    // every step resets scrollTop and fights tip-follow on tall flow/tree boards.
    if (typeof step.page === "number" && E.pageOverride == null) {
      const cur = currentPageFromScroll();
      if (step.page !== cur) scrollToPage(step.page, true);
    }
  };
  /** Pause after a check-in step finishes writing (never skip when rate jumps ahead). */
  const scrollSketchIntoView = () => {
    if (!wrap || !canvas || canvas.clientHeight <= 0) return;
    const regions = (E.script && E.script.sketchRegions) || [];
    if (!regions.length) {
      wrap.scrollTop = 0;
      return;
    }
    const ri = Math.max(0, Math.min(regions.length - 1, E.stepIdx | 0));
    const b = regions[ri] || regions[regions.length - 1];
    if (!b || b.length < 4) {
      wrap.scrollTop = 0;
      return;
    }
    const scale = canvas.clientHeight / Math.max(H, E.contentHeight || H);
    const viewH = wrap.clientHeight || 1;
    const top = b[1] * scale;
    const bot = (b[1] + b[3]) * scale;
    // Tall flow/tree: prefer the latest bottom of the figure so Outcome / leaves aren't clipped.
    let prefer = Math.max(0, top - 16);
    if (bot - top > viewH * 0.9) prefer = Math.max(0, bot - viewH + 28);
    // Instant snap — smooth scroll was losing races to tip-follow / page settle.
    wrap.scrollTop = prefer;
    setTimeout(() => { if (wrap) wrap.scrollTop = prefer; }, 50);
    setTimeout(() => { if (wrap) wrap.scrollTop = prefer; }, 200);
  };
  const pauseForCheckIn = (idx) => {
    const step = E.script.steps[idx] || {};
    if (!step.check_in || E.dismissedCheckIns[idx]) return false;
    E.stepIdx = idx;
    E.checkInPaused = true;
    E.playing = false;
    emit("playing", false);
    // Demo parity: don't leave the student staring at caption lines under a scrolled-away figure.
    scrollSketchIntoView();
    emitStepMeta(idx);
    emit("checkin", { index: idx, check_in: step.check_in, step: step });
    return true;
  };
  const frame = (now) => {
    const dt = last === 0 ? 0 : Math.min(0.06, (now - last) / 1000);
    last = now;
    if (E.playing && !E.checkInPaused) {
      const prevT = E.t;
      let nextT = prevT + dt * E.rate;
      if (E.stopAt >= 0 && nextT >= E.stopAt) {
        nextT = E.stopAt;
        E.stopAt = -1;
        E.playing = false;
        // Pen waits for the narration queue. Emitting "playing" false pauses TTS and cuts Graham off.
      } else if (nextT >= E.script.total) {
        nextT = E.script.total;
        if (!E.awaitingMore) {
          E.playing = false;
          emit("playing", false);
          scrollSketchIntoView();
          emit("ended", true);
        }
      }
      // Clamp to the earliest undismissed check-in boundary in (prevT, nextT]
      const steps = E.script.steps || [];
      let paused = false;
      for (let i = 0; i < steps.length; i++) {
        const s = steps[i];
        if (!s || !s.check_in || E.dismissedCheckIns[i]) continue;
        const boundary = (typeof s.end === "number") ? s.end : (s.start || 0);
        if (boundary > prevT + 1e-6 && boundary <= nextT + 1e-6) {
          E.t = boundary;
          pauseForCheckIn(i);
          paused = true;
          break;
        }
      }
      if (!paused) E.t = nextT;
      E.dirty = true;
    } else if (E.dirty || (E.script.washes && E.script.washes.length)) {
      // Keep wash animation frames ticking even briefly after pause edges
      E.dirty = true;
    }
    if (E.replay) { E.replay.lt += dt; E.dirty = true; }
    if (E.dirty) {
      E.dirty = false;
      renderFrame(E);
      let idx = 0;
      E.script.steps.forEach((s, i) => { if (s.start < E.t - 1e-6) idx = i; });
      if (idx !== E.stepIdx && !E.checkInPaused) {
        E.stepIdx = idx;
        emitStepMeta(idx);
      }
      const p = Math.round((1000 * E.t) / (E.script.total || 1));
      if (p !== E.prog) { E.prog = p; emit("progress", p); }
    }
    // Camera follow runs every frame (not only when dirty) so narration holds and
    // check-in edges cannot leave the pen drawing below the fold.
    followCamera();
    raf = requestAnimationFrame(frame);
  };
  const followCamera = () => {
    if (!wrap || (wrap.dataset && wrap.dataset.noFollow === "1")) return;
    if (E.checkInPaused || E.pageOverride != null) return;
    if (!canvas || !(canvas.clientHeight > 0)) return;
    // Desk-lock CSS used overflow:hidden which made scrollTop a no-op — ensure we can scroll.
    try {
      if (canvas.clientHeight > wrap.clientHeight + 8) {
        const oy = getComputedStyle(wrap).overflowY;
        if (oy === "hidden" || oy === "clip") {
          wrap.style.setProperty("overflow-y", "auto", "important");
          wrap.style.setProperty("overflow-x", "hidden", "important");
        }
      }
    } catch (_) { /* ignore */ }
    const scale = canvas.clientHeight / Math.max(H, E.contentHeight || H);
    const viewH = wrap.clientHeight || 1;
    const pad = Math.min(140, viewH * 0.3);
    const regions = (E.script && E.script.sketchRegions) || [];
    // Prefer the region for the current step (not always the last compiled region),
    // so early flow chips aren't forced to the final tree's scroll target.
    let region = null;
    if (regions.length) {
      const ri = Math.max(0, Math.min(regions.length - 1, E.stepIdx | 0));
      region = regions[ri] || regions[regions.length - 1];
    }
    let targetBoardY = E.nibY;
    if (!(targetBoardY > 0) && region) targetBoardY = region[1] + region[3] * 0.6;
    if (!(targetBoardY > 0)) return;
    const tipCssY = targetBoardY * scale;
    if (region && region.length >= 4) {
      const sketchTop = region[1] * scale;
      const sketchBot = (region[1] + region[3]) * scale;
      const tall = sketchBot - sketchTop > viewH * 0.85;
      // Compact neuron/Lewis box: pin near top. Tall flow/tree: chase the tip/bottom.
      const prefer = tall
        ? Math.max(0, Math.min(tipCssY - viewH * 0.55, sketchBot - viewH + 28))
        : Math.max(0, sketchTop - 16);
      const maxScroll = Math.max(
        prefer,
        Math.max(0, sketchBot - viewH * 0.65)
      );
      let desired = prefer;
      const top = wrap.scrollTop;
      const bot = top + viewH;
      if (tipCssY < top + pad) desired = Math.max(0, tipCssY - pad);
      else if (tipCssY > bot - pad) desired = tipCssY - viewH + pad;
      if (!tall && (top > sketchBot - 40 || bot < sketchTop + 40)) desired = prefer;
      wrap.scrollTop = Math.min(Math.max(0, desired), Math.max(prefer, maxScroll));
    } else {
      const top = wrap.scrollTop;
      const bot = top + viewH;
      if (tipCssY < top + pad) wrap.scrollTop = Math.max(0, tipCssY - pad);
      else if (tipCssY > bot - pad) wrap.scrollTop = tipCssY - viewH + pad;
    }
  };
  raf = requestAnimationFrame(frame);
  return {
    on(name, fn) { (E.listeners[name] = E.listeners[name] || []).push(fn); },
    setScript(script, opts) {
      opts = opts || {};
      E.contentHeight = script.contentHeight || Math.max(H, (function () {
        let maxY = H; (script.strokes || []).forEach((st) => st.y.forEach((yy) => { if (yy > maxY) maxY = yy; })); return Math.ceil(maxY + 80);
      })());
      const keep = opts.preserveTime ? E.t : 0;
      E.script = Object.assign({}, EMPTY_SCRIPT, script || {});
      if (!opts.preserveTime) {
        E.t = 0; E.committed = 0; E.layerT = 0; E.stepIdx = -1; E.prog = 0;
        E.dismissedCheckIns = {}; E.checkInPaused = false; E.pageOverride = null;
      }
      else {
        E.t = Math.min(keep, script.total || 0);
        if (typeof opts.seekAtLeast === "number" && opts.seekAtLeast > E.t) {
          E.t = Math.min(opts.seekAtLeast, script.total || 0);
        }
        E.committed = 0; E.layerT = 0; E.layerDirty = true;
        // Keep stepIdx aligned to the playhead without re-firing past narrations.
        let idx = 0;
        (E.script.steps || []).forEach((s, i) => {
          if (s && typeof s.start === "number" && s.start < E.t - 1e-6) idx = i;
        });
        E.stepIdx = idx;
      }
      E.layerDirty = true; E.dirty = true; E.stopAt = -1;
      if (opts.autoplay !== false) { E.playing = true; emit("playing", true); }
      resize();
      // Fresh lesson / new script: pin the shared sketch (or page top) into view immediately
      // so mid-draw never starts on empty lined paper below an off-screen figure.
      if (!opts.preserveTime) {
        try {
          if (wrap) wrap.scrollTop = 0;
          scrollSketchIntoView();
        } catch (_) { /* ignore */ }
      }
      emit("page", { page: currentPageFromScroll(), pages: E.script.pages || 1 });
      // Fresh lesson: emit step 0 so chat + Graham start with the first board move.
      if (!opts.preserveTime && (E.script.steps || []).length) {
        E.stepIdx = 0;
        emitStepMeta(0);
      }
    },
    setAwaitingMore(v) { E.awaitingMore = !!v; if (!v && E.playing && E.t >= E.script.total - 0.01) { E.playing = false; emit("playing", false); emit("ended", true); } },
    setPaper(p) { E.paper = p; E.layerDirty = true; E.dirty = true; },
    setInk(i) { E.ink = i; E.layerDirty = true; E.dirty = true; },
    setRate(r) { E.rate = r; },
    setActiveMarkerHandler(fn) { E.onActiveMarker = fn; },
    getActiveMarker() { return E.activeMarker; },
    play() {
      if (E.checkInPaused) return;
      if (E.t >= E.script.total - 0.01 && !E.awaitingMore) E.t = 0;
      E.stopAt = -1; E.playing = true; emit("playing", true);
    },
    /** Continue from the current playhead — never rewind (collapse/expand, hold release). */
    resume() {
      if (E.checkInPaused) return;
      E.stopAt = -1;
      E.playing = true;
      emit("playing", true);
    },
    pause() { E.playing = false; emit("playing", false); },
    toggle() {
      if (E.checkInPaused) return;
      if (E.playing) this.pause(); else this.play();
    },
    step() {
      if (E.checkInPaused) return;
      const sc = E.script; let target = -1;
      for (let i = 0; i < sc.steps.length; i++) if (sc.steps[i].end > E.t + 0.02) { target = sc.steps[i].end; break; }
      if (target < 0 && sc.steps.length) { E.t = 0; target = sc.steps[0].end; }
      E.stopAt = target; E.playing = true; E.dirty = true; emit("playing", true);
    },
    replay() {
      E.t = 0; E.stopAt = -1; E.playing = true; E.dirty = true; E.layerDirty = true; E.committed = 0;
      E.dismissedCheckIns = {}; E.checkInPaused = false; E.pageOverride = null;
      emit("playing", true); scrollToPage(0, false);
    },
    scrub(frac) {
      E.t = Math.max(0, Math.min(1, frac)) * E.script.total; E.playing = false; E.stopAt = -1; E.dirty = true;
      E.checkInPaused = false; emit("playing", false);
    },
    /** Dismiss the current check-in and keep teaching (Skip or after an answer). */
    resumeAfterCheckIn(index) {
      const idx = index != null ? index : E.stepIdx;
      E.dismissedCheckIns[idx] = true;
      E.checkInPaused = false;
      E.playing = true;
      emit("playing", true);
      emit("checkin-done", { index: idx });
    },
    /** Mark every check-in up to (but not including) `endExclusive` as done — used on follow-up asks. */
    dismissCheckInsBefore(endExclusive) {
      const n = typeof endExclusive === "number" ? endExclusive : (E.script.steps || []).length;
      for (let i = 0; i < n; i++) E.dismissedCheckIns[i] = true;
      E.checkInPaused = false;
    },
    /**
     * Pace the board to narration: finish drawing through time `t`, then hold until
     * `promise` resolves. If narration finishes first, clear the hold so playback continues.
     * A newer holdUntil / cancelHold supersedes the previous one.
     */
    holdUntil(t, promise) {
      const gen = (E.holdGen = (E.holdGen || 0) + 1);
      if (typeof t === "number" && t >= 0) E.stopAt = t;
      const p = promise && typeof promise.then === "function" ? promise : Promise.resolve();
      p.then(
        () => {
          if (gen !== E.holdGen) return;
          if (typeof t === "number" && E.stopAt === t) E.stopAt = -1;
          if (!E.playing && !E.checkInPaused) {
            E.playing = true;
            emit("playing", true);
          }
        },
        () => {
          if (gen !== E.holdGen) return;
          if (typeof t === "number" && E.stopAt === t) E.stopAt = -1;
        }
      );
    },
    cancelHold() {
      E.holdGen = (E.holdGen || 0) + 1;
      E.stopAt = -1;
    },
    goToPage(page) {
      const pages = Math.max(1, (E.script && E.script.pages) || 1);
      const p = Math.max(0, Math.min(pages - 1, page | 0));
      E.pageOverride = p;
      scrollToPage(p, true);
      // If jumping back to notes while a check-in is open, keep it paused; clearing override on Page 2 sketch resume.
      if (p === pages - 1 || p > 0) {
        // allow auto-follow again after a beat
        setTimeout(() => { if (E.pageOverride === p) E.pageOverride = null; }, 900);
      }
    },
    /** Notebook mode: the built script (strokes + per-step windows), read-only. */
    getScript() { return E.script; },
    setHideIdleNib(v) { E.hideIdleNib = !!v; E.dirty = true; },
    isReplaying() { return !!E.replay; },
    /** Erase and rewrite one written step in place; resolves when the rewrite finishes. */
    replayStep(index, opts) {
      opts = opts || {};
      const sc = E.script;
      const s = sc.steps[index];
      if (!s || E.replay) return Promise.resolve(false);
      const next = sc.steps[index + 1];
      const a = s.start, b = next ? next.start : sc.total;
      const idx = [];
      sc.strokes.forEach((st, i) => { if (st.t0 >= a - 1e-6 && st.t0 < b - 1e-6 && st.t1 <= E.t + 1e-6) idx.push(i); });
      if (!idx.length) return Promise.resolve(false);
      let x0 = 1e9, y0 = 1e9, x1 = -1e9, y1 = -1e9;
      idx.forEach((i) => { const st = sc.strokes[i]; st.x.forEach((v) => { if (v < x0) x0 = v; if (v > x1) x1 = v; }); st.y.forEach((v) => { if (v < y0) y0 = v; if (v > y1) y1 = v; }); });
      const set = {}; idx.forEach((i) => { set[i] = true; });
      return new Promise((resolve) => {
        E.replay = { idx: idx, set: set, a: sc.strokes[idx[0]].t0, b: Math.max.apply(null, idx.map((i) => sc.strokes[i].t1)),
          x0: x0, x1: x1, y0: y0, y1: y1, lt: 0, erase: opts.erase || 0.6, speed: opts.speed || 1, resolve: () => resolve(true) };
        E.layerDirty = true; E.dirty = true;
        emit("replay", { index: index });
      });
    },
    getPage() { return { page: currentPageFromScroll(), pages: (E.script && E.script.pages) || 1 }; },
    getState() {
      return {
        playing: E.playing,
        t: E.t,
        total: E.script.total,
        stepIdx: E.stepIdx,
        steps: E.script.steps,
        progress: E.prog,
        pages: E.script.pages || 1,
        checkInPaused: E.checkInPaused,
        washes: (E.script.washes || []).length,
      };
    },
    /** Recompute canvas bitmap for the current wrap size (heroFill / collapse / desk fit). */
    resize() { resize(); },
    clear() { this.setScript(Object.assign({}, EMPTY_SCRIPT, { contentHeight: H }), { autoplay: false }); },
    destroy() {
      cancelAnimationFrame(raf);
      window.removeEventListener("resize", resize);
      if (ro) ro.disconnect();
      if (scrollSettleTimer) clearTimeout(scrollSettleTimer);
      if (wrap && typeof wrap.removeEventListener === "function") {
        wrap.removeEventListener("scroll", onWrapScroll);
      }
    },
  };
}

global.LucidHandwriting = {
  W: W, H: H, PAGE_H: PAGE_H, PAPER: PAPER, ORIGINAL_INK: ORIGINAL_INK,
  STYLES: STYLES, SPEED_F: SPEED_F, INKS: INKS, MARKERS: MARKERS, TINTS: TINTS,
  resolveStrokeColor: resolveStrokeColor,
  buildScript: buildScript, buildFromTutorSteps: buildFromTutorSteps,
  createEngine: createEngine, EMPTY_SCRIPT: EMPTY_SCRIPT,
};

})(typeof window !== "undefined" ? window : globalThis);
