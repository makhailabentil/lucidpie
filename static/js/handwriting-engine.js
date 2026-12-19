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
  rose: "#d9665e", // oxygen-rich blood, magma, lava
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
  "Σ": [6.6, "5.6,0.6 0.9,0.6 3.7,4.3 0.9,7.9 5.8,7.9"],
  "↳": [6.4, "0.9,1.2 0.9,5.6 5.6,5.6 | 4.0,4.0 5.7,5.6 5.7,5.6 4.0,7.2"],
  "≤": [4.6, "3.9,2.3 0.9,3.9 0.9,3.9 3.9,5.5 | 0.9,7.2 3.9,7.2"],
  "≥": [4.6, "0.9,2.3 3.9,3.9 3.9,3.9 0.9,5.5 | 0.9,7.2 3.9,7.2"],
  "≠": [4.8, "0.7,3.9 4.1,3.9 | 0.7,5.8 4.1,5.8 | 3.5,2.5 1.3,7.2"],
  "≈": [4.8, "0.6,3.9 1.5,3 2.5,3.9 3.5,3 4.3,3.8 | 0.6,6 1.5,5.1 2.5,6 3.5,5.1 4.3,5.9"],
  "×": [4.8, "0.9,3.4 3.9,6.4 | 3.9,3.4 0.9,6.4"],
  "÷": [4.8, "0.7,4.8 4.1,4.8 | 2.4,2.7 2.45,3 | 2.4,6.6 2.45,6.9"],
  "∞": [5, "2.5,4.8 1.6,3.6 0.8,4.8 1.6,6 2.5,4.8 3.4,3.6 4.2,4.8 3.4,6 2.5,4.8"],
  // Symbols real answers use that used to vanish (no glyph = blank gap on the board).
  "·": [2.4, "1.1,5.4 1.3,5.8 1.0,5.9"],
  "°": [3.2, "1.6,0.6 0.8,1.1 0.8,2.1 1.6,2.6 2.4,2.1 2.4,1.1 1.6,0.6"],
  "±": [5, "2.5,2 2.5,6 | 0.6,4 4.4,4 | 0.6,7.6 4.4,7.6"],
  "θ": [4.6, "2.3,0.6 1,1.8 0.6,4.3 1,6.8 2.3,8 3.6,6.8 4,4.3 3.6,1.8 2.3,0.6 | 0.7,4.3 3.9,4.3"],
  "Δ": [5.6, "2.8,0.6 0.4,8 5.2,8 2.8,0.6"],
  "α": [5.4, "4.6,3.6 3.4,7 2.2,8 1,7.3 0.7,5.6 1.3,4 2.4,3.5 3.4,4.4 4.2,7.2 5,8"],
  "β": [5, "1,11.5 1,2.4 1.6,0.9 2.8,0.6 3.8,1.4 3.6,3 2.2,4 | 2.2,4 3.8,4.8 4.2,6.4 3.4,7.7 2,8 1,7.3"],
  "γ": [4.8, "0.4,3.6 2.4,8 | 4.4,3.6 2.4,8 1.8,10.6 2.4,11.4"],
  "λ": [4.8, "0.8,0.6 1.8,1.2 4.4,8 | 2.6,3.8 0.4,8"],
  "μ": [5, "1,3.6 1,11.5 | 1,6.6 1.8,7.8 3,7.8 4,6.4 | 4,3.6 4,7.2 4.6,8"],
  "σ": [5.2, "5,3.6 2.6,3.6 1.2,4.3 0.7,5.8 1.2,7.4 2.5,8 3.8,7.4 4.2,5.8 3.6,4.1"],
  "ω": [6.4, "1.2,3.6 0.6,5.6 1.2,7.6 2.2,8 3.2,6.8 3.2,5.2 | 3.2,6.8 4.2,8 5.2,7.6 5.8,5.6 5.2,3.6"],
  "&": [5.4, "4.8,8 1.4,3.4 1.4,1.6 2.4,0.6 3.4,1.4 3.2,2.8 0.8,5.2 0.8,7 2,8 3.4,7.6 4.8,5.6"],
  "#": [5.4, "1.8,1.5 1.2,7.5 | 4,1.5 3.4,7.5 | 0.6,3.4 5,3.4 | 0.4,5.6 4.8,5.6"],
  "∫": [3.6, "3.2,0.8 2.6,0.4 2,0.9 1.8,4 1.6,10.9 1,11.4 0.4,11"],
  "∑": [5.2, "4.6,0.6 0.6,0.6 2.8,4.3 0.6,8 4.6,8"],
  "✓": [5.2, "0.5,4.8 1.9,7.8 4.9,0.8"],
  "Ω": [5.6, "0.6,8 2.0,8 2.0,7.2 0.9,5.6 0.8,3.4 1.6,1.4 2.8,0.6 4.0,1.4 4.8,3.4 4.7,5.6 3.6,7.2 3.6,8 5.0,8"],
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

/**
 * Rewrite characters the pen has no glyph for into ones it can write:
 * unicode super/subscripts -> ^{..} / _{..} (so x² keeps its raised 2), ½ -> 1/2,
 * dashes/quotes -> ASCII. Without this "y = x²" was written as "y = x".
 */
const SUP_MAP = { "⁰": "0", "¹": "1", "²": "2", "³": "3", "⁴": "4", "⁵": "5", "⁶": "6", "⁷": "7", "⁸": "8", "⁹": "9", "⁺": "+", "⁻": "-", "⁼": "=", "⁽": "(", "⁾": ")", "ⁿ": "n", "ⁱ": "i", "ˣ": "x" };
const SUB_MAP = { "₀": "0", "₁": "1", "₂": "2", "₃": "3", "₄": "4", "₅": "5", "₆": "6", "₇": "7", "₈": "8", "₉": "9", "₊": "+", "₋": "-", "ₐ": "a", "ₑ": "e", "ₓ": "x", "ᵢ": "i", "ₙ": "n" };
const VULGAR_MAP = { "½": "1/2", "⅓": "1/3", "⅔": "2/3", "¼": "1/4", "¾": "3/4", "⅕": "1/5", "⅛": "1/8" };
const PLAIN_MAP = { "–": "-", "—": "-", "−": "-", "“": '"', "”": '"', "‘": "'", "’": "'", "…": "...", "\u00a0": " ", "⋅": "·", "∙": "·", "⟶": "->", "➝": "->" };
const normalizeBoardText = (str) => {
  let s = String(str == null ? "" : str);
  if (!/[^\x00-\x7F]/.test(s)) return s;
  s = s.replace(/(\d)([½⅓⅔¼¾⅕⅛])/g, (m, d, v) => d + " " + VULGAR_MAP[v]);
  s = s.replace(/[½⅓⅔¼¾⅕⅛]/g, (v) => VULGAR_MAP[v]);
  s = s.replace(/[–—−“”‘’…\u00a0⋅∙⟶➝]/g, (c) => PLAIN_MAP[c]);
  const grp = (run, mark) => (run.length === 1 || /^\d+$/.test(run) ? mark + run : mark + "{" + run + "}");
  s = s.replace(/[⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ⁿⁱˣ]+/g, (run) => grp(run.split("").map((c) => SUP_MAP[c]).join(""), "^"));
  s = s.replace(/[₀₁₂₃₄₅₆₇₈₉₊₋ₐₑₓᵢₙ]+/g, (run) => grp(run.split("").map((c) => SUB_MAP[c]).join(""), "_"));
  return s;
};

const parseCues = (line) => {
  line = normalizeBoardText(line);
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
      } else if (up && at(1) === "(" && MATH_V2.on) {
        // x^(n+1): written raised and small, without the brackets, like on paper.
        let e = i + 2, depth = 1;
        while (e < chs.length && depth > 0) { if (chs[e].ch === "(") depth++; else if (chs[e].ch === ")") depth--; if (depth > 0) e++; }
        if (e < chs.length) { grp = chs.slice(i + 2, e); j = e + 1; }
      } else if (up && (/[0-9]/.test(at(1)) || (at(1) === "-" && /[0-9]/.test(at(2))))) {
        let e = i + 1;
        if (chs[e].ch === "-") e++;
        while (e < chs.length && /[0-9]/.test(chs[e].ch)) e++;
        grp = chs.slice(i + 1, e);
        j = e;
      } else if (up && /[+\-]/.test(at(1)) && !/[0-9A-Za-z(]/.test(at(2))) {
        grp = [chs[i + 1]]; // e^-, Na^+ (ion charges)
        j = i + 2;
      } else if (up && isL(at(1)) && !isL(at(2))) {
        grp = [chs[i + 1]];
        j = i + 2;
      } else if (!up && isL(at(-1)) && /[0-9]/.test(at(1))) {
        let e = i + 1;
        while (e < chs.length && /[0-9]/.test(chs[e].ch)) e++;
        // Chemical formulas (H_2O, CO_2) are followed by another element letter.
        if (!isL(e < chs.length ? chs[e].ch : "") || /[A-Z]/.test(at(-1))) {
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
    if (ch === "*" && MATH_V2.on && /[0-9A-Za-z)\s]/.test(at(-1) || " ") && /[0-9A-Za-z(\s]/.test(at(1) || " ")) {
      put("×", 1, 0, c); // a teacher writes ×, never *
      i++;
      continue;
    }
    put(ch, 1, 0, c);
    i++;
  }
  return MATH_V2.on ? stackFractions(atoms) : atoms;
};

// ---- Handwritten math (owner preview first): fractions stacked over a bar --------------------------
const MATH_V2 = { on: false };
const isDigitA = (a) => a && a.k === 1 && !a.raise && /[0-9.]/.test(a.g);
const isLetterA = (a) => a && a.k === 1 && !a.raise && /[A-Za-z]/.test(a.g);
// The operand ending just before index i (exclusive), as [start, end) with optional outer brackets.
const operandBefore = (atoms, i) => {
  let e = i;
  while (e > 0 && atoms[e - 1].g === " ") e--;
  if (e <= 0) return null;
  const last = atoms[e - 1];
  if (last.g === ")") {
    let d = 0, b = e - 1;
    for (; b >= 0; b--) { if (atoms[b].g === ")") d++; else if (atoms[b].g === "(") { d--; if (d === 0) break; } }
    if (b < 0) return null;
    return { s: b, e: e, inner: [b + 1, e - 1], kind: "group" };
  }
  if (isDigitA(last)) { let b = e - 1; while (b > 0 && isDigitA(atoms[b - 1])) b--; return { s: b, e: e, inner: [b, e], kind: "num" }; }
  if (isLetterA(last) && !(e - 2 >= 0 && isLetterA(atoms[e - 2]))) return { s: e - 1, e: e, inner: [e - 1, e], kind: "var" };
  return null;
};
const operandAfter = (atoms, i) => {
  let b = i;
  while (b < atoms.length && atoms[b].g === " ") b++;
  if (b >= atoms.length) return null;
  const first = atoms[b];
  if (first.g === "(") {
    let d = 0, e = b;
    for (; e < atoms.length; e++) { if (atoms[e].g === "(") d++; else if (atoms[e].g === ")") { d--; if (d === 0) break; } }
    if (e >= atoms.length) return null;
    return { s: b, e: e + 1, inner: [b + 1, e], kind: "group" };
  }
  if (isDigitA(first)) { let e = b + 1; while (e < atoms.length && isDigitA(atoms[e])) e++; return { s: b, e: e, inner: [b, e], kind: "num" }; }
  if (isLetterA(first) && !isLetterA(atoms[b + 1])) return { s: b, e: b + 1, inner: [b, b + 1], kind: "var" };
  return null;
};
const stackFractions = (atoms) => {
  const hasEq = atoms.some((a) => a.g === "=");
  for (let i = 0; i < atoms.length; i++) {
    const a = atoms[i];
    if (a.g !== "/" || a.k !== 1 || a.raise) continue;
    const L = operandBefore(atoms, i), R = operandAfter(atoms, i + 1);
    if (!L || !R) continue;
    const numeric = L.kind === "num" && R.kind === "num";
    const grouped = L.kind === "group" || R.kind === "group";
    const b1 = atoms[L.inner[0] - 1], b2 = atoms[L.inner[0] - 2];
    const unit = !!(b1 && b1.g === " " && b2 && /[0-9)]/.test(b2.g)); // "4 m/s^2": a unit after a number stays inline
    const letters = L.kind === "var" && R.kind === "var" && hasEq && !unit; // r/n in a formula; km/h stays inline
    const varNum = (L.kind === "var" && R.kind === "num") || (L.kind === "num" && R.kind === "var"); // x/2, 3/x
    if (!(numeric || grouped || letters || varNum)) continue;
    const num = atoms.slice(L.inner[0], L.inner[1]).filter((x) => x.g !== " ").map((x) => Object.assign({}, x, { k: x.k * 0.8, raise: (x.raise || 0) * 0.8 + 4.4 }));
    const den = atoms.slice(R.inner[0], R.inner[1]).filter((x) => x.g !== " ").map((x) => Object.assign({}, x, { k: x.k * 0.8, raise: (x.raise || 0) * 0.8 - 3.8 }));
    if (!num.length || !den.length) continue;
    const cue = a.cue, span = a.span;
    const repl = [].concat(
      [{ g: "\u0001pre", fr: { num: num, den: den }, k: 1, raise: 0, cue: cue, span: span }],
      num,
      [{ g: "\u0001back", fr: { num: num, den: den }, k: 1, raise: 0, cue: cue, span: span }],
      [{ g: "\u0001bar", fr: { num: num, den: den }, k: 1, raise: 2.9 + (num[0].raise - 4.4) * 0, cue: cue, span: span }],
      den,
      [{ g: "\u0001pad", fr: { num: num, den: den }, k: 1, raise: 0, cue: cue, span: span }]
    );
    atoms.splice(L.s, R.e - L.s, ...repl);
    i = L.s + repl.length - 1;
  }
  return sqrtBars(atoms);
};
// √(b² − 4ac): the bracket becomes the radical's bar drawn over everything under it.
const sqrtBars = (atoms) => {
  for (let i = 0; i < atoms.length - 1; i++) {
    if (atoms[i].g !== "√" || atoms[i + 1].g !== "(") continue;
    let d = 0, e = i + 1;
    for (; e < atoms.length; e++) { if (atoms[e].g === "(") d++; else if (atoms[e].g === ")") { d--; if (d === 0) break; } }
    if (e >= atoms.length) continue;
    const inner = atoms.slice(i + 2, e);
    if (!inner.length) continue;
    const r = atoms[i];
    const over = { g: "\u0001over", fr: { over: inner }, k: 1, raise: (r.raise || 0) + 8.4 * (r.k || 1), cue: r.cue, span: r.span };
    atoms.splice(i + 1, e - i, over, ...inner);
    i += inner.length;
  }
  return atoms;
};
const runW = (list, s, track) => list.reduce((w, x) => w + adv(x, s, track), 0);

const adv = (a, s, track) => {
  if (a.g === " ") return 2.7 * s;
  if (a.fr && a.fr.over) return 0;
  if (a.fr) {
    const nw = runW(a.fr.num, s, track), dw = runW(a.fr.den, s, track), wide = Math.max(nw, dw);
    if (a.g === "\u0001pre") return 2.0 * s + (wide - nw) / 2;   // room after "=", centre the numerator
    if (a.g === "\u0001back") return -(nw + (wide - nw) / 2) + (wide - dw) / 2; // back to the start, centre the denominator
    if (a.g === "\u0001bar") return 0;
    if (a.g === "\u0001pad") return (wide - dw) / 2 + 1.6 * s;
  }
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

  const addStroke = (st, pre, v, quick) => {
    const p0 = pend + pre;
    pend = 0;
    const dist = Math.hypot(st.x[0] - penX, st.y[0] - penY);
    // quick: a picture's many short outline strokes (hundreds): no pen-travel pause, tiny minimum, so the
    // whole outline is drawn in a couple of seconds instead of ~20.
    const travel = quick ? 0.002 : strokes.length === 0 ? 0.3 : 0.02 + Math.min(0.5, dist / 2400);
    st.t0 = cur + p0;
    st.tw = st.t0 + travel;
    st.t1 = st.tw + Math.max((quick ? 0.004 : 0.05) / Math.max(1, speedMul), st.len / v);  // a fast pen's short strokes are quick too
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
        if (a.fr) {
          if (a.g === "\u0001bar") {
            const nw = runW(a.fr.num, s, cfg.track), dw = runW(a.fr.den, s, cfg.track), wide = Math.max(nw, dw);
            const x0 = pxc - (wide - dw) / 2 - 0.5 * s, x1 = x0 + wide + 1.0 * s;
            const yb = by + (pxc - ox) * slope - a.raise * s;
            const rr = rng(seedBase + lineCounter * 4243 + Math.floor(pxc));
            addStroke(makeStroke([[x0, yb], [(x0 + x1) / 2, yb + (rr() - 0.5) * 0.6], [x1, yb]], kind, s * 0.4 * cfg.wMul, cfg.wob * s * 0.5, rr), 0.08, 480);
          }
          if (a.g === "\u0001over") {
            const ow = runW(a.fr.over, s, cfg.track);
            const yo = by + (pxc - ox) * slope - a.raise * s;
            const ro = rng(seedBase + lineCounter * 5297 + Math.floor(pxc));
            addStroke(makeStroke([[pxc - 0.6 * s, yo], [pxc + ow * 0.5, yo + (ro() - 0.5) * 0.5], [pxc + ow, yo]], kind, s * 0.4 * cfg.wMul, cfg.wob * s * 0.4, ro), 0.04, 480);
          }
          pxc += aw;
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
          if (a.raise > 0) rec.hi = Math.max(rec.hi || 0, a.raise + (TALL.test(a.g) ? 7.7 : 4.7) * a.k);  // x² sits above the line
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
    // A single-page lesson stretched to fill a tall stage must keep ONE phase.
    // Restarting every PAGE_H painted a blank unruled seam about 70% down the board.
    // ONE continuous ruling phase for the whole sheet: rows at 100 + k*pitch.
    // Every page top (p*PAGE_H + 100) lands on a row because the pitch divides PAGE_H,
    // so fresh-page text sits on the lines and there is never an unruled seam.
    const phaseOk = pitch > 0 && PAGE_H % pitch === 0;
    if (phaseOk) {
      for (let y = 100; y < HH - 6; y += pitch) {
        ctx.beginPath();
        ctx.moveTo(30, y);
        ctx.lineTo(W - 30, y);
        ctx.stroke();
      }
      // Rows above the first baseline (top margin of the very first page stays clear).
    } else {
      for (let base = 0; base < HH; base += PAGE_H) {
        for (let y = base + 100; y < Math.min(HH - 6, base + PAGE_H + 100); y += pitch) {
          if (y >= base + PAGE_H && base + PAGE_H < HH) break;
          ctx.beginPath();
          ctx.moveTo(30, y);
          ctx.lineTo(W - 30, y);
          ctx.stroke();
        }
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
  // No page hairlines: the paper is continuous; page dots / the label show the page.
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

/** Coloring a shape the pen colors in on purpose (e.g. a button): the same diagonal watercolor sweeps and two
 *  coats as every wash, but each sweep is narrower and they go down one after another (the default wash lays
 *  several wide sweeps at once, which read as big chunks appearing). */
const planBrushSwipes = (box, seed, t0, speed) => {
  const x0 = box[0], y0 = box[1], bw = box[2], bh = box[3];
  const cx = x0 + bw / 2, cy = y0 + bh / 2;
  const hx = bw / 2, hy = bh / 2;
  const sp0 = speed > 0 ? speed : 1;
  const out = [];
  const defs = [
    { n: 9, ang: 41, dur: 1.8, bow: 0.2, seed: seed + 11 },
    { n: 8, ang: 36, dur: 1.6, bow: 0.18, seed: seed + 29 },
  ];
  let at = t0;
  defs.forEach((d, g) => {
    const rr = rng((d.seed * 131 + 7) >>> 0);
    const th = (d.ang * Math.PI) / 180;
    const rn = hx * Math.sin(th) + hy * Math.cos(th);
    const ru = hx * Math.cos(th) + hy * Math.sin(th);
    const sp = (2 * rn) / d.n;
    const hw = sp * 0.8; // a bit narrower than the default (0.9); neighbours always overlap (no white streaks)
    const iv = d.dur / sp0 / d.n;
    for (let k = 0; k < d.n; k++) {
      const a2 = th + (rr() - 0.5) * 0.09;
      const u = [Math.cos(a2), -Math.sin(a2)];
      const nv = [Math.sin(a2), Math.cos(a2)];
      const nn = -rn + (k + 0.5) * sp + (rr() - 0.5) * sp * 0.08;
      const half = ru + hw * 1.15 + (rr() - 0.5) * 16;
      const m = [cx + nv[0] * nn, cy + nv[1] * nn];
      const dir = (k + g) % 2 === 0 ? 1 : -1;
      const bow = (k % 2 === 0 ? 1 : -1) * sp * d.bow * (0.45 + 0.55 * rr()) * (g ? -1 : 1);
      const A = [m[0] - u[0] * half * dir, m[1] - u[1] * half * dir];
      const B = [m[0] + u[0] * half * dir, m[1] + u[1] * half * dir];
      const C = [m[0] + nv[0] * bow * 2, m[1] + nv[1] * bow * 2];
      // One sweep at a time: the next starts as this one finishes (the second coat after the first).
      out.push({ a: A, c: C, b: B, hw, start: at, dur: iv * 1.05, glaze: g, seed: d.seed * 17 + k });
      at += iv;
    }
  });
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
        if (p < 1) {
          // The sweep runs a little past the shape; keep the pen tip over the shape it is coloring.
          const q = swipePos(s, e);
          const pad = 8, bx = w.box;
          // Middle band of the shape, at the front of the color (hugging an edge looked like it wasn't coloring).
          const yLo = bx ? bx[1] + bx[3] * 0.3 : 0, yHi = bx ? bx[1] + bx[3] * 0.7 : 0;
          tip = !bx ? q
            : w.brush
              ? [Math.min(bx[0] + bx[2] - pad * 1.6, Math.max(bx[0] + pad * 1.6, q[0])), Math.min(bx[1] + bx[3] - pad * 1.6, Math.max(bx[1] + pad * 1.6, q[1]))] // on the sweep, inside the shape
              : [Math.min(bx[0] + bx[2] - pad * 1.6, Math.max(bx[0] + pad * 1.6, q[0])), Math.min(yHi, Math.max(yLo, q[1]))];
        }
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

/* ---------- Real generated illustrations ("photo" items) ----------
 * The image's actual pixels are revealed on the board through a canvas pattern: the pen runs along the
 * image's own ink lines (a band of the picture appears under the nib), then broad diagonal brush swipes
 * reveal the colour, and a last pass leaves the full-quality image. Same-origin URL, no data URLs, no
 * getImageData (iOS-safe). */
const PHOTOS = Object.create(null);
const ENGINES = [];
const loadPhoto = (src) => {
  if (!src || PHOTOS[src] || typeof Image === "undefined") return;
  const entry = { ok: false, img: new Image() };
  PHOTOS[src] = entry;
  entry.img.decoding = "async";
  entry.img.onload = () => { entry.ok = true; ENGINES.forEach((E) => { E.layerDirty = true; E.dirty = true; }); };
  entry.tries = 0;
  entry.img.onerror = () => {
    // One retry (cold cache disk / deploy race), then report it so it shows up in the console.
    if (entry.tries++ < 1) { setTimeout(() => { entry.img.src = src + (src.indexOf("?") < 0 ? "?" : "&") + "r=" + Date.now(); }, 1500); return; }
    entry.failed = true;
    ENGINES.forEach((E) => { E.layerDirty = true; E.dirty = true; });
    if (typeof console !== "undefined") console.warn("[LucidPie] illustration failed to load:", src);
  };
  entry.img.src = src;
};
const drawPhotoStroke = (ctx, st, frac) => {
  let entry = PHOTOS[st.photo.src];
  // Ink layer missing or failed: fall back to revealing the colour image along the lines.
  if ((!entry || !entry.ok) && st.photo.fallback && entry && entry.failed) entry = PHOTOS[st.photo.fallback];
  if (!entry || !entry.ok) return;
  const img = entry.img;
  const d = st.photo.dest;
  const c = st.photo.crop && st.photo.crop.length === 4 ? st.photo.crop : [0, 0, img.naturalWidth, img.naturalHeight];
  const cw = Math.max(1, c[2] - c[0]), ch = Math.max(1, c[3] - c[1]);
  // Transparent layers (-ink / -cut) draw normally. Only the plain image (fallback) multiplies onto the
  // page, and only in its final frame, so repeated brush passes never darken the paper.
  const layered = /-(ink|cut)\./.test(String((entry && entry.img && entry.img.src) || st.photo.src || ""));
  ctx.save();
  ctx.beginPath();
  ctx.rect(d[0], d[1], d[2], d[3]);
  ctx.clip();
  if (!layered && st.photo.full) ctx.globalCompositeOperation = "multiply";
  if (st.photo.full) {
    if (frac >= 0.999) ctx.drawImage(img, c[0], c[1], cw, ch, d[0], d[1], d[2], d[3]);
    ctx.restore();
    return;
  }
  const pat = ctx.createPattern(img, "no-repeat");
  if (!pat) { ctx.restore(); return; }
  const sx = d[2] / cw, sy = d[3] / ch;
  if (pat.setTransform && typeof DOMMatrix !== "undefined") pat.setTransform(new DOMMatrix([sx, 0, 0, sy, d[0] - c[0] * sx, d[1] - c[1] * sy]));
  ctx.strokeStyle = pat;
  ctx.lineWidth = st.photoW || st.w[0];
  ctx.lineCap = "round";
  ctx.lineJoin = "round";
  const limit = st.len * frac;
  ctx.beginPath();
  ctx.moveTo(st.x[0], st.y[0]);
  for (let i = 1; i < st.x.length; i++) {
    if (st.c[i] > limit) {
      const u = (limit - st.c[i - 1]) / (st.c[i] - st.c[i - 1] || 1);
      ctx.lineTo(st.x[i - 1] + (st.x[i] - st.x[i - 1]) * u, st.y[i - 1] + (st.y[i] - st.y[i - 1]) * u);
      break;
    }
    ctx.lineTo(st.x[i], st.y[i]);
  }
  ctx.stroke();
  ctx.restore();
};

const drawStroke = (ctx, st, frac, color, wMul) => {
  if (st.photo) { drawPhotoStroke(ctx, st, frac); return; }
  const n = st.x.length;
  const limit = st.len * frac;
  ctx.lineCap = "round";
  ctx.lineJoin = "round";
  if (st.kind === 2) {
    // Highlighter swipe OR notebook colored-pencil hatch (source-over only; no multiply/shadowBlur).
    ctx.save();
    ctx.globalAlpha = st.opaque ? 1 : st.pencil ? 0.55 : (st.tint ? 0.38 : 0.42); // opaque: solid color, no overlap lines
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
    if (!(E.replay && E.replay.set[E.committed]) && st.gone == null) drawStroke(lctx, st, 1, resolveStrokeColor(st, E.ink), wMul);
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
  // Strokes that get rubbed out (margin glosses): drawn live until the eraser passes over them.
  let erasing = null;
  (sc.erases || []).forEach((e) => {
    if (t >= e.t1) return;
    const sweep = t >= e.t0 ? e.x0 - 30 + (e.x1 - e.x0 + 70) * ((t - e.t0) / Math.max(1e-3, e.t1 - e.t0)) : null;
    ctx.save();
    if (sweep != null) { ctx.beginPath(); ctx.rect(sweep, e.y0 - 400, 6000, e.y1 - e.y0 + 800); ctx.clip(); }
    e.idx.forEach((q) => { const s2 = sc.strokes[q]; if (s2 && s2.t1 <= t) drawStroke(ctx, s2, 1, resolveStrokeColor(s2, E.ink), wMul); });
    ctx.restore();
    if (sweep != null) erasing = { e: e, x: sweep };
  });
  if (E.replay) { renderReplay(E, ctx, wMul); return; }
  // Notebook / product: hide the pencil whenever we are not actively writing so a parked
  // diagonal nib cannot look like a stray stroke on top of equations.
  if (E.hideIdleNib && !E.playing) { E.nibY = null; return; }
  if (erasing) {
    const ey = (erasing.e.y0 + erasing.e.y1) / 2 + Math.sin(t * 38) * Math.min(14, (erasing.e.y1 - erasing.e.y0) / 3);
    drawEraser(ctx, erasing.x, ey);
    E.nibX = erasing.x;
    E.nibY = ey;
    return;
  }
  // Drawing finished (nothing more streaming in): put the pen away. A parked pen on a finished
  // drawing reads as part of the picture.
  if (sc.total > 0 && t >= sc.total - 1e-3 && !E.awaitingMore) { E.nibY = null; E.activeMarker = null; return; }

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
  let washNib = null; // the pen is coloring (riding the watercolor sweep) instead of drawing a line
  const washColor = () => "rgb(" + (((sc.washes || []).find((w) => t >= w.t0) || sc.washes[0] || {}).rgb || [125, 159, 233]).join(",") + ")";
  if (i >= n) {
    const ls = sc.strokes[n - 1];
    activeStroke = ls;
    nx = ls.x[ls.x.length - 1];
    ny = ls.y[ls.y.length - 1];
    if (washTip) { nx = washTip[0]; ny = washTip[1]; lift = 2; activeStroke = null; washNib = washColor(); }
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
    if (t < st.t0 && washTip) {
      // Color going down while the pen waits for its next line: the pen is the one coloring it.
      nx = washTip[0];
      ny = washTip[1];
      lift = 2;
      activeStroke = null;
      washNib = washColor();
    } else if (t < st.t0) {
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
  const nibCol = washNib || (activeStroke ? resolveStrokeColor(activeStroke, E.ink) : ink.c);
  const markerId = activeStroke && activeStroke.marker ? activeStroke.marker : null;
  if (markerId !== E.activeMarker) {
    E.activeMarker = markerId;
    if (typeof E.onActiveMarker === "function") {
      try { E.onActiveMarker(markerId); } catch (err) { console.error(err); }
    }
  }
  drawNib(ctx, nx, ny, lift, nibCol);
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
  let pitch = options.pitch || 80;
  // The ruling is one continuous phase (rows at 100 + k*pitch), so the pitch must divide
  // the page height; otherwise page 2's first baseline would float between two rules.
  if (PAGE_H % pitch !== 0) {
    pitch = [60, 72, 80, 90].reduce((best, p) => (Math.abs(p - pitch) < Math.abs(best - pitch) ? p : best), 80);
  }
  const topRaw = options.topY != null ? options.topY : 100;
  const topY0 = 100 + Math.max(0, Math.round((topRaw - 100) / pitch)) * pitch;
  const stepGapMul = options.stepGap != null ? options.stepGap : 0.55;
  // New page/spacing/diagram sizing rules, on for the owner preview until approved for everyone.
  const V2 = !!options.layoutV2;
  MATH_V2.on = !!(options.mathV2 || options.layoutV2);
  // Diagram text scale: a phone shows the 1200-unit board ~3x smaller, so labels go up.
  const LS0 = Math.max(1, Math.min(1.6, Number(options.labelScale) || 1));
  let LS = LS0;
  let cursorY = topY0;
  let lineCounter = 0;
  let contentBottom = Hlocal;
  let inkBottom = 0; // lowest real ink so far (contentBottom starts at one page tall)
  let lastWrittenNorm = "";
  let lastWasEquation = false;
  let lastDiagramKey = "";
  const layout = [];
  // When each line / drawing of each step is written (board time), so the pen can wait for the words that say it.
  const inkTimes = [];
  // Margin glosses ("constant: a plain number, no letter") are erased when the tutor moves on to the next step.
  const erases = [];
  let pendingErase = [];
  const glyphPool = [];  // where each written letter is, so a gloss can point at the "7" it explains

  const normalizeBoardLine = (s) =>
    String(s || "")
      .toLowerCase()
      .replace(/\s+/g, " ")
      .replace(/[·•]/g, "")
      .trim();

  // Per-item pen speed (it.fast): a sketch item can be drawn faster than the rest (a quick triangle, quick words).
  let speedMul = 1;
  // Pictures are drawn quicker than handwriting: shapes and arrows at SHAPE_FAST, words in a picture at
  // FIG_WORDS_FAST, colouring in at FILL_FAST (on top of the pen speed of the moment).
  const SHAPE_FAST = 3, FIG_WORDS_FAST = 1.8, FILL_FAST = 3;
  const addStroke = (st, pre, v, quick) => {
    v = v * speedMul;
    const p0 = (pend + pre) / speedMul;
    pend = 0;
    const dist = Math.hypot(st.x[0] - penX, st.y[0] - penY);
    // quick: a picture's many short outline strokes (hundreds): no pen-travel pause, tiny minimum, so the
    // whole outline is drawn in a couple of seconds instead of ~20.
    const travel = (quick ? 0.002 : strokes.length === 0 ? 0.3 : 0.02 + Math.min(0.5, dist / 2400)) / speedMul;
    st.t0 = cur + p0;
    st.tw = st.t0 + travel;
    st.t1 = st.tw + Math.max((quick ? 0.004 : 0.05) / Math.max(1, speedMul), st.len / v);  // a fast pen's short strokes are quick too
    cur = st.t1;
    const n = st.x.length;
    penX = st.x[n - 1];
    penY = st.y[n - 1];
    strokes.push(st);
    if (outSteps.length > 0) outSteps[outSteps.length - 1].end = cur;
    for (let i = 0; i < st.y.length; i++) {
      if (st.y[i] > contentBottom) contentBottom = st.y[i];
      if (st.y[i] > inkBottom) inkBottom = st.y[i];
    }
  };

  const poly = (pts, o) => {
    o = o || {};
    counter++;
    const rand = rng(seedBase + counter * 104729);
    const st = makeStroke(pts, o.kind != null ? o.kind : 0, (o.w != null ? o.w : 2.8) * cfg.wMul, o.wob != null ? o.wob : 1.5 * (0.5 + cfg.wob * 2), rand);
    st.marker = o.marker || null;
    if (o.fixedColor) st.fixedColor = o.fixedColor;
    if (o.tint) st.tint = o.tint;
    if (o.opaque) st.opaque = true;
    if (o.pencil) st.pencil = true;
    if (o.photo) { st.photo = o.photo; st.photoW = o.w; }
    addStroke(st, o.pre != null ? o.pre : 0.05, o.v != null ? o.v : 520, !!o.quick);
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
    if (cue === "circle" && V2) {
      // A ring that contains the whole box of real ink, corners included: the height gets a little air, and the
      // width is solved so the box corners sit inside the ellipse with room to spare (wobble included).
      const t = sp.inkTop != null ? Math.min(sp.top, sp.inkTop) : sp.top, b = sp.inkBot != null ? Math.max(sp.bot, sp.inkBot) : sp.bot;
      const hw = (sp.x1 - sp.x0) / 2 + 5, hh = (b - t) / 2 + 4, ccx = (sp.x0 + sp.x1) / 2, ccy = (t + b) / 2;
      // A rounded-rectangle loop (superellipse) hugs a long answer; an oval big enough for its corners
      // ran into the next line. Corners of the ink box sit well inside: (1/1.12)^n + (1/1.3)^n < 1.
      const n = 3.4, a = hw * 1.12 + 8, bb = hh * 1.3 + 4;
      counter++;
      const rand = rng(seedBase + 4409 + counter * 17);
      const a0 = -Math.PI / 2 - 0.4 + (rand() - 0.5) * 0.6, turns = 1.07, pts = [];
      for (let i = 0; i <= 40; i++) {
        const th = a0 - (i / 40) * turns * Math.PI * 2, c = Math.cos(th), sn = Math.sin(th);
        const g = 1 + 0.02 * Math.sin(i * 0.9 + rand()) + 0.03 * (i / 40);
        pts.push([ccx + a * g * Math.sign(c) * Math.pow(Math.abs(c), 2 / n), ccy + bb * g * Math.sign(sn) * Math.pow(Math.abs(sn), 2 / n)]);
      }
      poly(pts, Object.assign({ kind: 1, w: wA, wob: 1.2, pre: 0.25, v: 620 }, mo));
    } else if (cue === "circle") {
      ellipse(cx, cy, (sp.x1 - sp.x0) / 2 + 16 + sp.s * 0.5, (sp.bot - sp.top) / 2 + 8, Object.assign({ kind: 1, w: wA, wob: 1.4, pre: 0.25, v: 620 }, mo));
    }
    else if (cue === "underline") {
      // Underline just under the baseline (crossing descenders, like a real pen) so it never
      // drops onto the next ruled line's ascenders.
      const yb = sp.base != null ? sp.base + 0.5 * sp.s + 6 : sp.bot + 5, len = sp.x1 - sp.x0 + 12, n = Math.max(3, Math.round(len / 50) + 1), ph = rand() * 6, pts = [];
      for (let i = 0; i < n; i++) { const u = i / (n - 1); pts.push([sp.x0 - 6 + u * len, yb + (u - 0.5) * 3 + Math.sin(u * 7 + ph) * 2.2]); }
      poly(pts, Object.assign({ kind: 1, w: wA, wob: 1.0, pre: 0.2, v: 640 }, mo));
    } else if (cue === "strike") poly([[sp.x0 - 8, cy + 6], [cx, cy - 1], [sp.x1 + 8, cy - 7]], Object.assign({ kind: 1, w: wA + 0.4, wob: 1.2, pre: 0.2, v: 700 }, mo));
    else poly([[sp.x0 - 8, cy + 1], [sp.x1 + 8, cy - 2]], Object.assign({ kind: 2, w: (sp.bot - sp.top) * 0.9, wob: 0, pre: 0.2, v: 1100 }, mo));
  };

  const stepCap = (cap, pause) => {
    outSteps.push({ cap: cap, start: cur, end: cur });
    pend = pause != null ? pause : (outSteps.length === 1 ? 0.4 : 0.9);
  };

  const text = (str, x, baseY, s0, o) => {
    o = o || {};
    const atoms = toAtoms(parseCues(str));
    // Center/right anchors used to measure width as (maxX - x), which is only
    // half a box when x is the center — labels spilled out and collided.
    let avail;
    if (o.maxW != null && o.maxW > 8) {
      avail = o.maxW;
    } else if (o.align === "center") {
      const leftBound = o.minX != null ? o.minX : marginX;
      const rightBound = o.maxX != null ? o.maxX : maxX;
      avail = Math.max(8, Math.min(x - leftBound, rightBound - x) * 2);
    } else if (o.align === "right") {
      const leftBound = o.minX != null ? o.minX : marginX;
      avail = Math.max(8, x - leftBound);
    } else {
      avail = (o.maxX != null ? o.maxX : maxX) - x;
    }
    // A negative pen scale mirrors every glyph and flips it upside down
    // (greeting labels whose anchor sits past a tiny sketch-box maxX).
    let s = s0 > 0.4 ? s0 : 4;
    const w0 = lineWidth(atoms, s, cfg.track);
    if (!(avail > 8)) avail = Math.max(8, w0);
    const shrink = !o.wrap || o.fit || o.align === "center" || o.align === "right";
    if (shrink && avail > 8 && w0 > avail) {
      const fitted = (s * avail) / Math.max(1, w0);
      if (fitted > 0.5) s = Math.max(o.minSize || 2.35, fitted);
    }
    if (!(s > 0.4)) s = 4;
    let lines = breakLines(atoms, s, cfg.track, avail, !!o.wrap);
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
      const nLine = strokes.length;
      let pxc = ox, wordStart = true, first = true;
      line.forEach((a) => {
        const aw = adv(a, s, cfg.track);
        if (a.g === " ") { pxc += aw; wordStart = true; return; }
        if (a.fr) {
          if (a.g === "\u0001bar") {
            const nw = runW(a.fr.num, s, cfg.track), dw = runW(a.fr.den, s, cfg.track), wide = Math.max(nw, dw);
            const x0 = pxc - (wide - dw) / 2 - 0.5 * s, x1 = x0 + wide + 1.0 * s;
            const yb = by + (pxc - ox) * slope - a.raise * s;
            const rr = rng(seedBase + lineCounter * 4243 + Math.floor(pxc));
            const st = makeStroke([[x0, yb], [(x0 + x1) / 2, yb + (rr() - 0.5) * 0.6], [x1, yb]], kind, s * 0.4 * cfg.wMul, cfg.wob * s * 0.5, rr);
            st.marker = marker;
            addStroke(st, 0.08, 480);
          }
          if (a.g === "\u0001over") {
            const ow = runW(a.fr.over, s, cfg.track);
            const yo = by + (pxc - ox) * slope - a.raise * s;
            const ro = rng(seedBase + lineCounter * 5297 + Math.floor(pxc));
            addStroke(makeStroke([[pxc - 0.6 * s, yo], [pxc + ow * 0.5, yo + (ro() - 0.5) * 0.5], [pxc + ow, yo]], kind, s * 0.4 * cfg.wMul, cfg.wob * s * 0.4, ro), 0.04, 480);
          }
          pxc += aw;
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
            st.marker = marker;
            addStroke(st, si === 0 ? (first ? 0.14 : wordStart ? 0.1 : 0.005) : 0.025, 480);
          });
        }
        if (o.glyphs && String(a.g).charAt(0) !== "\u0001") {
          // Where each letter landed, so a margin note can point at exactly the words it explains.
          o.glyphs.push({ g: a.g, x0: pxc, x1: pxc + aw - cfg.track * s * 0.5, top: bl - (TALL.test(a.g) ? 7.7 : 4.7) * gs,
            bot: bl + (DESC.test(a.g) ? 3.2 : 0.5) * gs, base: by, li: li });
        }
        if (a.cue) {
          let rec = sp.length && sp[sp.length - 1].id === a.span ? sp[sp.length - 1] : null;
          if (!rec) { rec = { id: a.span, cue: a.cue, x0: pxc, x1: pxc + aw, tall: false, desc: false }; sp.push(rec); }
          rec.x1 = pxc + aw - cfg.track * s * 0.5;
          if (a.raise > 0) rec.hi = Math.max(rec.hi || 0, a.raise + (TALL.test(a.g) ? 7.7 : 4.7) * a.k);  // x² sits above the line
          if (TALL.test(a.g) && a.k === 1) rec.tall = true;
          if (DESC.test(a.g) && a.k === 1) rec.desc = true;
        }
        pxc += aw; wordStart = false; first = false;
      });
      if (V2) sp.forEach((r) => {
        // Measure where the span's ink really landed (raised x², stacked fractions, wobble), so a ring or
        // underline is sized to the writing itself, not to an estimate of it.
        let x0 = 1e9, x1 = -1e9, y0 = 1e9, y1 = -1e9;
        for (let i = nLine; i < strokes.length; i++) {
          const k = strokes[i];
          for (let j = 0; j < k.x.length; j++) {
            if (k.x[j] < r.x0 - 3 * s || k.x[j] > r.x1 + 3 * s) continue;
            if (k.x[j] < x0) x0 = k.x[j]; if (k.x[j] > x1) x1 = k.x[j];
            if (k.y[j] < y0) y0 = k.y[j]; if (k.y[j] > y1) y1 = k.y[j];
          }
        }
        if (x1 > x0) { r.ink = { x0: x0, x1: x1, y0: y0, y1: y1 }; }
      });
      const made = sp.map((r) => ({ x0: r.ink ? Math.min(r.x0, r.ink.x0) : r.x0, x1: r.ink ? Math.max(r.x1, r.ink.x1) : r.x1,
        inkTop: r.ink ? r.ink.y0 : null, inkBot: r.ink ? r.ink.y1 : null, top: by - Math.max(r.tall ? 7.7 : 4.7, r.hi || 0) * s, bot: by + (r.desc ? 3.2 : 0.5) * s, base: by, cue: r.cue, s: s }));
      made.forEach((m) => spansAll.push(m));
      if (!o.defer) made.forEach((m) => mark(m, null, marker));
    });
    return { x0: minX, x1: maxXv, spans: spansAll, s: s, lines: lines.length };
  };


  const washes = [];
  const densify = (pts) => {
    // The wash path is smoothed through edge midpoints; a bare 4-corner rectangle turned
    // into an oval (fraction cells looked like blobs). Extra points along each edge keep
    // the shape a rectangle with softly rounded watercolor corners.
    if (pts.length > 8) return pts;
    const out = [];
    for (let i = 0; i < pts.length; i++) {
      const a = pts[i], b = pts[(i + 1) % pts.length];
      const n = Math.max(2, Math.min(12, Math.round(Math.hypot(b[0] - a[0], b[1] - a[1]) / 10)));
      for (let k = 0; k < n; k++) out.push([a[0] + ((b[0] - a[0]) * k) / n, a[1] + ((b[1] - a[1]) * k) / n]);
    }
    return out;
  };
  const fill = (pts, tint, hold) => {
    // Balanced Field: translucent vector wash (2 glazes via diagonal swipes) — never hatch ImageData.
    // The pen always does the coloring: it stays over the shape until the color is down (a fill never keeps
    // spreading after the pen has gone somewhere else). Shapes without an explicit pace are colored in a
    // time that fits their size, so a row of small boxes doesn't take as long as one big region.
    if (!pts || pts.length < 3) return;
    const sized = hold == null;
    hold = true;
    pts = densify(pts);
    counter++;
    let x0 = 1e9, y0 = 1e9, x1 = -1e9, y1 = -1e9;
    pts.forEach((p) => {
      x0 = Math.min(x0, p[0]); y0 = Math.min(y0, p[1]);
      x1 = Math.max(x1, p[0]); y1 = Math.max(y1, p[1]);
    });
    const pad = 8;
    const box = [x0 - pad, y0 - pad, Math.max(24, x1 - x0 + pad * 2), Math.max(24, y1 - y0 + pad * 2)];
    const tWash = cur + 0.05;
    const sizeF = sized ? Math.max(0.22, Math.min(1, Math.sqrt(box[2] * box[3]) / 240)) : 1;
    // Colouring in goes quicker than writing (FILL_FAST): nobody should sit waiting for a box to be coloured.
    const swipes = hold ? planBrushSwipes(box, seedBase + counter * 97, tWash, (speedMul * FILL_FAST) / sizeF) : planWashSwipes(box, seedBase + counter * 97, tWash);
    washes.push({
      brush: !!hold,
      pts: pts.map((p) => [p[0], p[1]]),
      tint: tint,
      rgb: tintRGB(tint),
      t0: tWash,
      swipes: swipes,
      box: box,
    });
    // Advance timeline through the ~3.5–4.5s wash phase without blocking ink forever on tiny fills.
    const washEnd = swipes.reduce((m, s) => Math.max(m, s.start + s.dur), tWash) + 0.02;
    // hold: the pen colors the whole shape before its next line (otherwise lines start while color goes down).
    cur = Math.max(cur, hold ? washEnd : Math.min(washEnd, tWash + 0.55));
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
    const edge = [];
    const wash = [];
    sketchPayload.strokes.forEach((raw) => {
      if (!raw || !Array.isArray(raw.pts) || raw.pts.length < 2) return;
      if (raw.phase === "edge") edge.push(raw);
      else if (raw.phase === "wash") { if (raw.pts.length >= 3) wash.push(raw); }
      else (raw.phase === "color" ? color : ink).push(raw);
    });
    const emitPhase = (list, isColor) => {
      list.forEach((raw) => {
        const pts = raw.pts.map((p) => [mapX(p[0]), mapY(p[1])]);
        // Build engine stroke via poly() so timing / pen tip stay unified.
        const w0 = Number(raw.width) || (isColor ? 7 : 2.4);
        if (isColor === true) {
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
            wob: isColor === "edge" ? 0.25 : 0.55,
            pre: isColor === "edge" ? 0.01 : 0.06,
            v: isColor === "edge" ? 1400 : 480,
            fixedColor: raw.color || ORIGINAL_INK,
          });
        }
      });
    };
    emitPhase(ink, false);
    // Brief lift between ink and color (pen rises; no pixels elsewhere).
    pend = Math.max(pend, 0.18);
    // Traced illustrations: Balanced Field watercolor washes, two translucent glazes of diagonal / curved
    // swipes per region (largest first, so smaller washes glaze on top).
    wash.forEach((raw) => fill(raw.pts.map((p) => [mapX(p[0]), mapY(p[1])]), raw.color || TINTS.blue));
    emitPhase(color, true);
    // Hand-drawn starter sketches: a quick fine re-ink so the pencil never greys out the line work.
    if (edge.length) emitPhase(edge, "edge");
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
    const shape = (v, tint, marker, rand, colorAfter) => {
      // Usually the wash goes down first; colorAfter draws the outline first and colors it in after
      // (how a person draws a button: outline, then fill).
      if (tint && !colorAfter) fill(v, tint);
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
      if (tint && colorAfter) fill(v, tint, true);
    };
    (items || []).forEach((it) => {
      if (!it || !it.t) return;
      speedMul = it.fast > 0 ? Math.min(6, it.fast) : 1;
      counter++;
      const rand = rng(seedBase + 777 + counter * 131);
      const marker = sketchColorToMarker(it.c, it.color) || defaultMarker || null;
      const mo = { marker: marker };
      if (it.t === "dot") {
        const cx = X(it.x != null ? it.x : 50), cy = Y(it.y != null ? it.y : 50);
        const rr = (it.r != null ? it.r : 0.7) * mn;
        ellipse(cx, cy, rr * 0.5, rr * 0.5, Object.assign({ kind: 0, w: rr * 1.2, wob: 0, pre: 0.06, v: 240 }, mo));
        poly([[cx - rr * 0.2, cy - rr * 0.1], [cx + rr * 0.2, cy + rr * 0.1]], Object.assign({ kind: 0, w: rr * 1.1, wob: 0, pre: 0.01, v: 200 }, mo));
      } else if (it.t === "ellipse" || it.t === "circle") {
        const cx = X(it.x != null ? it.x : 50), cy = Y(it.y != null ? it.y : 50);
        const rx = it.t === "circle" ? (it.r != null ? it.r : 5) * mn : ((it.rx != null ? it.rx : 10) * bw) / 100;
        const ry = it.t === "circle" ? (it.r != null ? it.r : 5) * mn : ((it.ry != null ? it.ry : 10) * bh) / 100;
        if (it.tint) {
          const ideal = [];
          for (let i = 0; i < 36; i++) ideal.push([cx + Math.cos((i / 36) * 6.2832) * rx, cy + Math.sin((i / 36) * 6.2832) * ry]);
          fill(ideal, it.tint);
        }
        ellipse(cx, cy, rx, ry, Object.assign({ kind: 0, w: 2.8, wob: 1.0, pre: 0.1 }, mo));
      } else if (it.t === "curve") {
        const pp = (it.pts || []).map((p) => P(p));
        if (pp.length < 2) return;
        if (it.closed) {
          const d = closedDense(pp, 5);
          if (it.tint) fill(d, it.tint);
          poly(d.concat(d.slice(1, 3)), Object.assign({ kind: 0, w: 2.8, wob: 1.0, pre: 0.12 }, mo));
        } else {
          poly(pp, Object.assign({ kind: 0, w: 2.8, wob: 1.0, pre: 0.1 }, mo));
        }
      } else if (it.t === "polygon" || it.t === "rect") {
        const rx0 = it.x != null ? it.x : 0, ry0 = it.y != null ? it.y : 0;
        const v = it.t === "rect"
          ? [P([rx0, ry0]), P([rx0 + (it.w != null ? it.w : 10), ry0]), P([rx0 + (it.w != null ? it.w : 10), ry0 + (it.h != null ? it.h : 10)]), P([rx0, ry0 + (it.h != null ? it.h : 10)])]
          : (it.pts || []).map((p) => P(p));
        if (v.length >= 3) shape(v, it.tint, marker, rand, !!it.colorAfter);
      } else if (it.t === "poly") {
        // A free pen stroke: ink (kind 0) or a marker swipe (kind 2, colored with tint) that the pen visibly makes.
        // wu = stroke width in the same units as the points.
        const pts = (it.pts || []).map((p) => P(p));
        if (pts.length < 2) return;
        const o0 = P([0, 0]), o1 = P([it.wu != null ? it.wu : 0, 0]);
        // The pen scales every width by its style (cfg.wMul); a width given in units must come out exactly that wide.
        const wpx = it.wu != null ? Math.max(1, Math.hypot(o1[0] - o0[0], o1[1] - o0[1])) / ((cfg && cfg.wMul) || 1) : null;
        const kind = it.kind === 2 ? 2 : 0;
        poly(it.closed ? pts.concat([pts[0]]) : pts, Object.assign(
          { kind: kind, w: wpx != null ? wpx : 2.6, wob: kind === 2 ? 0.2 : 0.7, pre: kind === 2 ? 0.04 : 0.08, v: it.v || (kind === 2 ? 900 : 600) },
          kind === 2 ? { tint: it.tint || HL_COLOR, opaque: !!it.opaque } : mo));
      } else if (it.t === "line" || it.t === "dashed") {
        const a = P(it.from || [0, 0]), c2 = P(it.to || [0, 0]);
        const dx = c2[0] - a[0], dy = c2[1] - a[1], l = Math.hypot(dx, dy) || 1;
        if (it.t === "line") {
          const j = (rand() - 0.5) * 3;
          poly([a, [(a[0] + c2[0]) / 2 - (dy / l) * j, (a[1] + c2[1]) / 2 + (dx / l) * j], c2], Object.assign({ kind: 0, w: 2.6, wob: 0.8, pre: 0.1, v: 600 }, mo));
        } else {
          for (let d0 = 0; d0 < l; d0 += 24) {
            const d1 = Math.min(l, d0 + 14);
            poly([[a[0] + (dx / l) * d0, a[1] + (dy / l) * d0], [a[0] + (dx / l) * d1, a[1] + (dy / l) * d1]], Object.assign({ kind: 0, w: 2.6, wob: 0.3, pre: 0.02, v: 700 }, mo));
          }
        }
      } else if (it.t === "arrow") {
        const a = P(it.from || [0, 0]), c2 = P(it.to || [0, 0]);
        arrow(a[0], a[1], c2[0], c2[1], it.bend != null ? it.bend : 0, Object.assign({ kind: 1, head: it.head }, mo));
      } else if (it.t === "axes") {
        const ax = it.x != null ? it.x : 0, ay = it.y != null ? it.y : 0;
        const o = P([ax, ay + (it.h != null ? it.h : 60)]);
        const ends = [P([ax, ay]), P([ax + (it.w != null ? it.w : 80), ay + (it.h != null ? it.h : 60)])];
        ends.forEach((e) => arrow(o[0], o[1], e[0], e[1], 0, Object.assign({ kind: 0, head: 11, w: 2.6, wob: 0.8, pre: 0.15 }, mo)));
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
          shape([P([x0, base - hh]), P([x0 + bwid, base - hh]), P([x0 + bwid, base]), P([x0, base])], tints[i % tints.length], marker, rand);
        });
      } else if (it.t === "label") {
        if (labelDrawn >= 4) return;
        let rawText = String(it.text || "").trim();
        if (!rawText) return;
        if (rawText.length > 28) rawText = rawText.slice(0, 26).replace(/\s+\S*$/, "") + "…";
        const textKey = rawText.toLowerCase().replace(/\s+/g, " ");
        if (seenLabelText[textKey]) return;
        const s = it.size != null ? it.size : 4.2;
        let lx = X(it.x != null ? it.x : 0);
        let ly = Y(it.y != null ? it.y : 0);
        // Push colliding labels down instead of stacking unreadable blue ink.
        for (let g = 0; g < 6; g++) {
          const hit = labelSlots.some(
            (slot) => Math.abs(slot.x - lx) < Math.max(120, bw * 0.28) && Math.abs(slot.y - ly) < Math.max(26, s * 7)
          );
          if (!hit) break;
          ly += Math.max(28, s * 7.5);
        }
        // Prefer ink for labels when the diagram default is a loud blue wall.
        const labelMarker =
          marker ||
          (defaultMarker === "blue" || defaultMarker === "teal" ? null : defaultMarker);
        // Greeting / margin callouts pass absolute board pixels through a
        // 100-unit box (X(n) = n). Clamping maxX to that box puts the anchor
        // past the fit window and the old shrink math produced a negative
        // scale — the line was mirrored and upside down, mid-stroke and after.
        const boxRight = bx + bw - 8;
        const absoluteCallout = lx > boxRight + 4 || lx < bx - 4;
        const res = text(rawText, lx, ly, s > 0 ? s : 4.2, {
          align: it.align || "left",
          marker: sketchColorToMarker(it.c, it.color) || labelMarker,
          maxX: absoluteCallout ? W - 16 : Math.min(W - 10, boxRight),
          fit: !absoluteCallout,
        });
        seenLabelText[textKey] = true;
        labelSlots.push({ x: lx, y: ly });
        labelDrawn += 1;
        if (it.pointer) {
          const pt = P(it.pointer);
          const ym = ly - 3.7 * s, top = ly - 7.7 * s, bot = ly + 3.2 * s;
          const cxm = (res.x0 + res.x1) / 2;
          let st0;
          if (pt[0] > res.x1 + 10) st0 = [res.x1 + 8, ym];
          else if (pt[0] < res.x0 - 10) st0 = [res.x0 - 8, ym];
          else if (pt[1] > ly) st0 = [cxm, bot + 4];
          else st0 = [cxm, top - 6];
          poly([st0, [(st0[0] + pt[0]) / 2 + (rand() - 0.5) * 3, (st0[1] + pt[1]) / 2 + (rand() - 0.5) * 3], pt], Object.assign({ kind: 0, w: 1.9, wob: 0.6, pre: 0.1, v: 600 }, mo));
          ellipse(pt[0], pt[1], 3, 3, Object.assign({ kind: 0, w: 2, wob: 0.2, pre: 0.02, v: 300 }, mo));
        }
      }
    });
    speedMul = 1; // only the items that asked for it
  };

  // Readable floor for any label (board units, times the phone label scale). Shapes grow or text
  // wraps to stay at/above it; text is never squeezed below it to fit a circle or box.
  const minLabel = () => 2.9 * LS;
  const labelWidthOf = (str, size) => lineWidth(toAtoms(parseCues(String(str || ""))), size, cfg.track);

  /** Handwritten label centered in a box. Shrinks until the ink stays inside. */
  const placeLabel = (str, cx, baseY, size, box, mo) => {
    const maxW = Math.max(12, (box.x1 - box.x0) - 14);
    const res = text(String(str), cx, baseY, size, Object.assign({
      align: "center",
      maxW: maxW,
      minX: box.x0 + 4,
      maxX: box.x1 - 4,
      fit: true,
      minSize: minLabel(),
    }, mo || {}));
    const s = res.s || size;
    const y0 = baseY - 8.1 * s;
    const y1 = baseY + 3.6 * s;
    layout.push({
      kind: "label",
      s: s,
      text: String(str),
      x0: res.x0,
      y0: y0,
      x1: res.x1,
      y1: y1,
      boxX0: box.x0,
      boxY0: box.y0,
      boxX1: box.x1,
      boxY1: box.y1,
    });
    return res;
  };

  /**
   * Label that may take two lines before it shrinks: measure at the preferred size,
   * break at a word boundary, then shrink each line to the box. Never leaves the box.
   */
  const LABEL_H = 11.8; // a label's ink spans 8.1*s above and 3.6*s below its baseline
  const placeLabelWrapped = (str, cx, baseY, size, box, mo) => {
    const raw = String(str || "").trim();
    if (!raw) return null;
    const avail = Math.max(12, box.x1 - box.x0 - 12);
    // Equations and single words never wrap — they shrink to fit instead.
    if (labelWidthOf(raw, size) <= avail || raw.indexOf(" ") < 0 || /[=^]/.test(raw)) return [placeLabel(raw, cx, baseY, size, box, mo)];
    const words = raw.split(/\s+/);
    let best = null;
    for (let k = 1; k < words.length; k++) {
      const a = words.slice(0, k).join(" "), b = words.slice(k).join(" ");
      const w = Math.max(labelWidthOf(a, size), labelWidthOf(b, size));
      if (!best || w < best.w) best = { a: a, b: b, w: w };
    }
    // Two stacked lines must fit the box height without their ink touching.
    const s = Math.max(minLabel(), Math.min(size, (box.y1 - box.y0 - 4) / (2 * LABEL_H)));
    const cy = (box.y0 + box.y1) / 2;
    const b1 = cy - 3.7 * s, b2 = b1 + LABEL_H * s;
    const top = { x0: box.x0, y0: box.y0, x1: box.x1, y1: cy };
    const bot = { x0: box.x0, y0: cy, x1: box.x1, y1: box.y1 };
    return [placeLabel(best.a, cx, b1, s, top, mo), placeLabel(best.b, cx, b2, s, bot, mo)];
  };

  const recordBox = (x0, y0, x1, y1, textLabel) => {
    layout.push({ kind: "box", text: textLabel || "", x0: x0, y0: y0, x1: x1, y1: y1 });
  };

  const rectPoly = (x0, y0, x1, y1) => [
    [x0, y0], [x1, y0], [x1, y0], [x1, y1], [x1, y1], [x0, y1], [x0, y1], [x0, y0],
  ];

  /**
   * Server-compiled figure (tree, circuit, free-body, geometry, Lewis, network, illustration):
   * items in figure-local units, centred and scaled to the margins. Returns the transform so
   * later steps can add to the same drawing (progressive build, traces).
   */
  const figAnchors = Object.create(null);
  // Worked problems written a few lines at a time (one part per step): where each one is on the board.
  const solveAnchors = Object.create(null);
  let lastSolveTop = 0;
  const sketchPayloads = Object.create(null); // sketch_key -> notebook sketch strokes (sent once per drawing)
  const drawFigureItems = (items, T, mo) => {
    const X = (x) => T.x0 + x * T.sc, Y = (y) => T.y0 + y * T.sc;
    const mk = (c) => ({ marker: c && MARKERS[c] ? c : (mo && mo.marker) || null });
    // {"t": "unit", "u": k} splits a picture into parts: each part's ink is recorded so the pen can wait for the
    // words that name it (a card when its title is said, a stage of a cycle when the tutor gets to it).
    let unitNo = null, unitT0 = 0;
    const closeUnit = () => {
      if (unitNo !== null && cur > unitT0 && outSteps.length) inkTimes.push({ step: outSteps.length - 1, kind: "unit", unit: unitNo, t0: unitT0, t1: cur });
      unitNo = null;
    };
    // The lines of one name inside a shape (stacked at the same x, same size) are written at one size: the size
    // the longest line needs to stay inside the shape, so "Stock / Market Crash" never comes out big then small.
    const insideSize = new Map();
    {
      const lab = (items || []).filter((it) => it && it.t === "label" && it.inside);
      const s0Of = (it) => Math.max((it.size || 4) * T.sc, Math.min(it.size || 4, 2.9 * LS));
      const need = (it) => {
        const s0 = s0Of(it), w = (it.maxW || 120) * T.sc - 14, tw0 = labelWidthOf(String(it.text), s0);
        return tw0 > w && w > 8 ? Math.max(minLabel() * 0.78, (s0 * w) / tw0) : s0;
      };
      const groups = [];
      lab.forEach((it) => {
        const g = groups.find((gr) => gr.some((o) => Math.abs(o.x - it.x) < 1 && o.size === it.size && (o.align || "center") === (it.align || "center") && Math.abs(o.y - it.y) <= 70));
        if (g) g.push(it); else groups.push([it]);
      });
      groups.forEach((gr) => { if (gr.length > 1) { const sz = Math.min.apply(null, gr.map(need)); gr.forEach((it) => insideSize.set(it, sz)); } });
    }
    const sm0 = speedMul;
    (items || []).forEach((it) => {
      if (!it || !it.t) return;
      if (it.t === "unit") { closeUnit(); unitNo = Number(it.u) || 0; unitT0 = cur; return; }
      speedMul = sm0 * (it.t === "label" ? FIG_WORDS_FAST : it.t === "photo" || it.t === "sketch" ? 1 : SHAPE_FAST);
      const m = mk(it.color);
      if (it.t === "photo") {
        const dest = [X(it.box[0]), Y(it.box[1]), it.box[2] * T.sc, it.box[3] * T.sc];
        loadPhoto(it.src);
        // Colour comes from the paper-cut layer (transparent background: sits on the ruled page, and the
        // brush passes never stack up); the original image is the fallback.
        if (it.cut) loadPhoto(it.cut);
        const photo = it.cut ? { src: it.cut, dest: dest, crop: it.crop, fallback: it.src } : { src: it.src, dest: dest, crop: it.crop };
        // Sketch, then colour: the pen first reveals only the black line art (a transparent ink layer cut
        // from the same image), then the colour is brushed in, then the full image. Without the ink layer
        // (older payloads) the pen reveals the colour image as before.
        if (it.ink) loadPhoto(it.ink);
        const inkPhoto = it.ink ? { src: it.ink, dest: dest, crop: it.crop, fallback: photo.src } : photo;
        const P = (p) => [dest[0] + (p[0] / 100) * dest[2], dest[1] + (p[1] / 100) * dest[3]];
        const lines = ((it.reveal && it.reveal.ink) || []).map((l) => l.map(P)).filter((l) => l.length >= 2);
        const lenOf = (l) => l.reduce((a, p, i) => (i ? a + Math.hypot(p[0] - l[i - 1][0], p[1] - l[i - 1][1]) : 0), 0);
        // 1) the pen follows the image's ink lines (silhouette first), revealing a band of the real picture
        const inkLen = lines.reduce((a, l) => a + lenOf(l), 0);
        // Brisk: the whole outline takes at most ~2.5 s.
        const vInk = Math.max(900, inkLen / 2.5);
        const band = Math.max(14, dest[2] / 42);
        lines.forEach((l, i) => poly(l, { kind: 0, w: band, wob: 0, pre: i ? 0 : 0.05, v: vInk, photo: inkPhoto, quick: true }));
        // 2) colour. With colour layers (newer payloads): one colour at a time, lightest first, each brushed
        //    in with a quick pass of diagonal swipes (~0.6 s per colour), like colouring in a drawing.
        //    Without them: two quick glazes of the whole colour picture.
        const colorSrcs = Array.isArray(it.colors) ? it.colors.filter(Boolean) : [];
        colorSrcs.forEach((u) => loadPhoto(u));
        const passes = colorSrcs.length
          ? colorSrcs.map((u, i) => ({ deg: i % 2 ? -32 : 40, n: 6, g: i, photo: { src: u, dest: dest, crop: it.crop }, secs: 0.6 }))
          : [{ deg: 40, n: 8, g: 0, photo: photo, secs: 1.1 }, { deg: -32, n: 6, g: 1, photo: photo, secs: 0.9 }];
        passes.forEach((pass) => {
        const swipes = [];
        [[pass.deg, pass.n]].forEach(([deg, n]) => {
          const g = pass.g;
          const th = (deg * Math.PI) / 180, ux = Math.cos(th), uy = Math.sin(th), nx = -uy, ny = ux;
          const cx = dest[0] + dest[2] / 2, cy = dest[1] + dest[3] / 2;
          const half = Math.hypot(dest[2], dest[3]) / 2;
          const sp = (2 * half) / n;
          for (let k = 0; k < n; k++) {
            const off = -half + (k + 0.5) * sp;
            const dir = (k + g) % 2 ? -1 : 1;
            // the swipe's centre line, clipped to the illustration box inset by half the brush width
            // (the layout measures strokes, so nothing may overhang the picture)
            const w = sp * 1.7, ins = Math.min(w / 2, Math.min(dest[2], dest[3]) / 4);
            const bx0 = dest[0] + ins, by0 = dest[1] + ins, bx1 = dest[0] + dest[2] - ins, by1 = dest[1] + dest[3] - ins;
            const p0 = [cx + nx * off - ux * half, cy + ny * off - uy * half];
            const dx = 2 * half * ux, dy = 2 * half * uy;
            let t0 = 0, t1 = 1, ok = true;
            [[-dx, p0[0] - bx0], [dx, bx1 - p0[0]], [-dy, p0[1] - by0], [dy, by1 - p0[1]]].forEach(([pp, q]) => {
              if (!ok) return;
              if (Math.abs(pp) < 1e-9) { if (q < 0) ok = false; return; }
              const r = q / pp;
              if (pp < 0) t0 = Math.max(t0, r); else t1 = Math.min(t1, r);
              if (t0 > t1) ok = false;
            });
            if (!ok || t1 - t0 < 0.02) continue;
            let a = [p0[0] + dx * t0, p0[1] + dy * t0], b = [p0[0] + dx * t1, p0[1] + dy * t1];
            if (dir < 0) { const tmp = a; a = b; b = tmp; }
            const m = [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
            swipes.push({ pts: [a, m, b], w: w });
          }
        });
        const swLen = swipes.reduce((a, s) => a + lenOf(s.pts), 0);
        swipes.forEach((sw) => poly(sw.pts, { kind: 0, w: sw.w, wob: 0, pre: 0, v: Math.max(1400, swLen / pass.secs), photo: pass.photo, quick: true }));
        });
        // 3) the final frame is the full-quality image
        poly([[dest[0], dest[1]], [dest[0] + 2, dest[1] + 2]], { kind: 0, w: 1, wob: 0, pre: 0, v: 4000, photo: Object.assign({ full: true }, photo) });
      } else if (it.t === "sketch") {
        // A notebook sketch (starter set, AI strokes or a traced image): ink, then coloured pencil, then a
        // fine re-ink, in a fixed box. ref: the strokes ride on the step (notebook_sketch), once.
        const payload = it.payload || (it.key && sketchPayloads[it.key]) || null;
        if (payload) playNotebookSketch([X(it.box[0]), Y(it.box[1]), it.box[2] * T.sc, it.box[3] * T.sc], payload);
      } else if (it.t === "curve") {
        // Demo sketch stroke: a freehand curve. Closed ones are outlined first, then the pen colours them in (as a
        // person draws a shape: outline, then fill).
        const pp = (it.pts || []).map((p) => [X(p[0]), Y(p[1])]);
        if (pp.length < 2) return;
        if (it.closed && pp.length >= 3) {
          const d = closedDense(pp, 5);
          poly(d.concat(d.slice(1, 3)), Object.assign({ kind: 0, w: 2.8, wob: 1.0, pre: 0.12 }, m));
          if (it.tint) fill(d, it.tint);
        } else {
          poly(pp, Object.assign({ kind: 0, w: 2.8, wob: 1.0, pre: 0.1 }, m));
        }
      } else if (it.t === "shape") {
        // Demo sketch polygon: hand-jittered edges with a tint wash.
        const v = (it.pts || []).map((p) => [X(p[0]), Y(p[1])]);
        if (v.length < 3) return;
        counter++;
        const rand = rng(seedBase + 991 + counter * 131);
        const vj = v.map((p) => [p[0] + (rand() - 0.5) * 2.2, p[1] + (rand() - 0.5) * 2.2]);
        const seq = [vj[0]];
        for (let i = 0; i < vj.length; i++) {
          const a = vj[i], c2 = vj[(i + 1) % vj.length];
          const dx = c2[0] - a[0], dy = c2[1] - a[1], l = Math.hypot(dx, dy) || 1, j = (rand() - 0.5) * 3;
          seq.push([(a[0] + c2[0]) / 2 - (dy / l) * j, (a[1] + c2[1]) / 2 + (dx / l) * j]);
          seq.push(c2);
          if (i < vj.length - 1) seq.push(c2);
        }
        seq.push([seq[0][0] + (seq[1][0] - seq[0][0]) * 0.18, seq[0][1] + (seq[1][1] - seq[0][1]) * 0.18]);
        poly(seq, Object.assign({ kind: 0, w: 2.8, wob: 0.8, pre: 0.12 }, m));
        if (it.tint) fill(v, it.tint);  // outline first, then colour it in
      } else if (it.t === "dashed") {
        const a = [X(it.a[0]), Y(it.a[1])], c2 = [X(it.b[0]), Y(it.b[1])];
        const dx = c2[0] - a[0], dy = c2[1] - a[1], l = Math.hypot(dx, dy) || 1;
        for (let d0 = 0; d0 < l; d0 += 24) {
          const d1 = Math.min(l, d0 + 14);
          poly([[a[0] + (dx / l) * d0, a[1] + (dy / l) * d0], [a[0] + (dx / l) * d1, a[1] + (dy / l) * d1]], Object.assign({ kind: 0, w: 2.6, wob: 0.3, pre: 0.02, v: 700 }, m));
        }
      } else if (it.t === "line" && it.hand) {
        counter++;
        const rand = rng(seedBase + 997 + counter * 131);
        const a = [X(it.a[0]), Y(it.a[1])], c2 = [X(it.b[0]), Y(it.b[1])];
        const dx = c2[0] - a[0], dy = c2[1] - a[1], l = Math.hypot(dx, dy) || 1, j = (rand() - 0.5) * 3;
        poly([a, [(a[0] + c2[0]) / 2 - (dy / l) * j, (a[1] + c2[1]) / 2 + (dx / l) * j], c2], Object.assign({ kind: 0, w: it.w || 2.6, wob: 0.8, pre: 0.1, v: 600 }, m));
      } else if (it.t === "line") {
        poly([[X(it.a[0]), Y(it.a[1])], [X(it.b[0]), Y(it.b[1])]], Object.assign({ kind: 0, w: it.w || 2.4, wob: 0.5, pre: 0.05, v: 600 }, m));
      } else if (it.t === "arrow") {
        arrow(X(it.a[0]), Y(it.a[1]), X(it.b[0]), Y(it.b[1]), it.bend || 0, Object.assign({ kind: 0, head: (it.head || 12) * Math.max(0.7, T.sc), w: 2.4 }, m));
      } else if (it.t === "poly") {
        const pts = (it.pts || []).map((p) => [X(p[0]), Y(p[1])]);
        if (pts.length < 2) return;
        // Outline first, then the pen colors it in (a wash-only item colors the shape its edges just drew).
        if (it.stroke !== false) poly(it.closed ? pts.concat([pts[0]]) : pts, Object.assign({ kind: 0, w: 2.5, wob: 0.7, pre: 0.08 }, m));
        if (it.tint && pts.length >= 3) fill(pts, it.tint);
      } else if (it.t === "ellipse") {
        const cx = X(it.x), cy = Y(it.y), rx = it.rx * T.sc, ry = (it.ry || it.rx) * T.sc;
        ellipse(cx, cy, rx, ry, Object.assign(it.hand ? { kind: 0, w: 2.8, wob: 1.0, pre: 0.1 } : { kind: 0, w: 2.5, wob: 0.6, pre: 0.08 }, m));
        if (it.tint) {
          const w0 = [];
          for (let k = 0; k < 36; k++) w0.push([cx + Math.cos((k / 36) * 6.2832) * (rx - 2), cy + Math.sin((k / 36) * 6.2832) * (ry - 2)]);
          fill(w0, it.tint);
        }
      } else if (it.t === "dot") {
        const r = (it.r || 4) * Math.max(0.75, T.sc);
        ellipse(X(it.x), Y(it.y), r * 0.5, r * 0.5, Object.assign({ kind: 0, w: r * 1.3, wob: 0, pre: 0.03, v: 260 }, m));
      } else if (it.t === "label") {
        // Figure labels keep the compiler's size: spacing between a label and its note is
        // laid out for it (the phone label scale would push them into each other).
        const s0 = insideSize.has(it) ? insideSize.get(it) : Math.max((it.size || 4) * T.sc, Math.min(it.size || 4, 2.9 * LS));
        // A label lifted to the readable floor gets a box widened by the same factor.
        // Words inside a shape keep to the shape (they get smaller on a small screen instead of running over its lines).
        const w = (it.maxW || 120) * T.sc * (it.inside ? 1 : (s0 / Math.max(0.01, (it.size || 4) * T.sc)));
        const x = X(it.x), y = Y(it.y);
        const align = it.align || "center";
        const box = align === "left" ? { x0: x - 2, x1: x + w } : align === "right" ? { x0: x - w, x1: x + 2 } : { x0: x - w / 2, x1: x + w / 2 };
        box.y0 = y - 8.1 * s0; box.y1 = y + 3.6 * s0;
        const ax = align === "center" ? x : align === "left" ? box.x0 + 4 : box.x1 - 4;
        let res;
        // Words inside a shape may go a little under the usual smallest size so they never touch its lines.
        const lm = it.inside ? Object.assign({}, m, { minSize: minLabel() * 0.78 }) : m;
        if (align === "center") res = placeLabel(String(it.text), ax, y, s0, box, lm);
        else {
          res = text(String(it.text), ax, y, s0, Object.assign({ align: align, maxX: box.x1 - 2, minX: box.x0 + 2, fit: true, minSize: it.inside ? minLabel() * 0.78 : minLabel() }, m));
          layout.push({ kind: "label", s: res.s || s0, text: String(it.text), x0: res.x0, y0: y - 8.1 * (res.s || s0), x1: res.x1, y1: y + 3.6 * (res.s || s0), boxX0: box.x0, boxX1: box.x1, boxY0: box.y0, boxY1: box.y1 });
        }
        if (Array.isArray(it.pointer) && res) {
          // Demo-style leader: from the side of the written label to a small ring on the part.
          const s = res.s || s0, pt = [X(it.pointer[0]), Y(it.pointer[1])];
          const ym = y - 3.7 * s, top = y - 7.7 * s, bot = y + 3.2 * s, cxm = (res.x0 + res.x1) / 2;
          let st0;
          if (pt[0] > res.x1 + 10) st0 = [res.x1 + 8, ym];
          else if (pt[0] < res.x0 - 10) st0 = [res.x0 - 8, ym];
          else if (pt[1] > y) st0 = [cxm, bot + 4];
          else st0 = [cxm, top - 6];
          counter++;
          const rand = rng(seedBase + 983 + counter * 131);
          poly([st0, [(st0[0] + pt[0]) / 2 + (rand() - 0.5) * 3, (st0[1] + pt[1]) / 2 + (rand() - 0.5) * 3], pt], Object.assign({ kind: 0, w: 1.9, wob: 0.6, pre: 0.1, v: 600 }, m));
          ellipse(pt[0], pt[1], 3, 3, Object.assign({ kind: 0, w: 2, wob: 0.2, pre: 0.02, v: 300 }, m));
        }
      }
    });
    speedMul = sm0;
    closeUnit();
  };
  const drawFigure = (diagram, topY, mo) => {
    const avail = Math.max(200, maxX - marginX);
    const w = Math.max(40, Number(diagram.w) || 600);
    const h = Math.max(40, Number(diagram.h) || 300);
    // Never taller than a page body; never wider than the margins.
    // A picture shares its page with the writing about it: at most ~70% of a page body tall (a full-page
    // picture used to sit alone on page one with the teaching starting on page two).
    const capH = V2 && (diagram.sketch_key || diagram.kind === "notebook_sketch") ? 0.7 : 1; // pictures only; labelled maps keep full size
    let sc = Math.min(1, avail / w, ((PAGE_H - topY0 - 70) * capH) / h);
    if (diagram._fit > 0 && diagram._fit < 1) sc *= diagram._fit;  // shrunk a little to share a page with its heading
    // Shrink a little (down to 70%) to use the room left on this page instead of flipping.
    const room = pageFloor() - (topY + 12) - 8;
    // Shrink to use the room left on this page instead of flipping: down to 70% normally, and down to
    // 55% when the page so far holds only a heading (flipping would strand the title alone).
    const headingOnly = topY - pageIndex * PAGE_H < topY0 + pitch * 1.6;
    // Story pictures (cards, loop, side by side, chain, machine) keep their print at the readable floor, so their
    // shapes can't shrink far around it: at most to 85%, else they go to the next page (with their heading).
    // (A loop's names sit outside its circles and a chain's boxes are roomy: they can give a little more.)
    const story = { cards: 0.85, versus: 0.85, loop: 0.7, chain: 0.75, machine: 0.75, timeline_story: 0.75 }[diagram.kind];
    const minFrac = story ? story : headingOnly ? 0.55 : 0.7;
    if (h * sc > room && h * sc * minFrac <= room) sc = room / h;
    const T = { x0: marginX + (avail - w * sc) / 2, y0: topY + 12, sc: sc, page: pageIndex };
    const snFig = strokes.length;
    drawFigureItems(diagram.items, T, mo);
    if (diagram.id) figAnchors[diagram.id] = T;
    let bottom = T.y0 + h * sc + 8;
    let zoom = diagram.zoom;
    if (V2 && typeof zoom === "string" && zoom.trim()) {
      // A part's name: zoom in where that part's label points.
      const want = matchKey(zoom);
      const lab = (diagram.items || []).find((it) => it && it.t === "label" && Array.isArray(it.pointer) && matchKey(it.text) === want) ||
        (diagram.items || []).find((it) => it && it.t === "label" && Array.isArray(it.pointer) && matchKey(it.text).indexOf(want) >= 0);
      zoom = lab ? { pointer: lab.pointer, label: diagram.zoom_note || String(lab.text) } : null;
    }
    if (V2 && zoom && Array.isArray(zoom.pointer)) bottom = Math.max(bottom, drawZoom(zoom, T, w * sc, h * sc, snFig));
    return { bottom: bottom, T: T };
  };
  const drawZoom = (z, T, fw, fh, snFig) => {
    // A small circle on one part of the picture, a big circle beside it showing that part magnified,
    // dashed lines joining them, and the part's name under the big circle.
    const P = [T.x0 + z.pointer[0] * T.sc, T.y0 + z.pointer[1] * T.sc];
    const k = 2.6, figR = T.x0 + fw, figB = T.y0 + fh;
    const R = Math.max(58, Math.min(118, Math.min(fw, fh) * 0.32)), r = R / k;
    let C;
    if (maxX - figR >= 2 * R + 46) C = [figR + 30 + R, Math.min(Math.max(P[1], T.y0 + R), figB - R * 0.4)];
    else if (T.x0 - marginX >= 2 * R + 46) C = [T.x0 - 30 - R, Math.min(Math.max(P[1], T.y0 + R), figB - R * 0.4)];
    else C = [Math.min(Math.max(P[0], marginX + R + 8), maxX - R - 8), figB + 26 + R];
    const orange = { marker: "orange" };
    ellipse(P[0], P[1], r, r, Object.assign({ kind: 0, w: 2.2, wob: 0.4, pre: 0.25 }, orange));
    // what is inside the small circle, drawn again k times bigger inside the big one
    for (let i = snFig; i < strokes.length; i++) {
      const st0 = strokes[i];
      if (st0.photo && st0.photo.dest && st0.photo.crop && st0.photo.crop.length === 4 && !st0.photo.zoomed) {
        // crops are corners [x0, y0, x1, y1] in image pixels
        const d = st0.photo.dest, c = st0.photo.crop, cw = c[2] - c[0], ch = c[3] - c[1];
        const ix = c[0] + ((P[0] - d[0]) / d[2]) * cw, iy = c[1] + ((P[1] - d[1]) / d[3]) * ch;
        const rx = (r / d[2]) * cw, ry = (r / d[3]) * ch;
        const ph = { src: st0.photo.fallback || st0.photo.src, dest: [C[0] - R, C[1] - R, 2 * R, 2 * R], crop: [ix - rx, iy - ry, ix + rx, iy + ry], zoomed: true };
        for (let q = 1; q <= 3; q++) {
          const rr = (R * q) / 3.4, ring = [];
          for (let a = 0; a <= 24; a++) ring.push([C[0] + Math.cos((a / 24) * 6.2832) * rr, C[1] + Math.sin((a / 24) * 6.2832) * rr]);
          poly(ring, { kind: 0, w: R * 0.62, wob: 0, pre: q === 1 ? 0.15 : 0, v: 1400, photo: ph, quick: true });
        }
        break;
      }
      if (st0.photo) continue;
      let run = [];
      const flush = () => { if (run.length >= 2) poly(run, { kind: 0, w: 2.3, wob: 0.2, pre: 0.01, v: 900, marker: st0.marker }); run = []; };
      for (let j = 0; j < st0.x.length; j++) {
        const dx = st0.x[j] - P[0], dy = st0.y[j] - P[1];
        if (dx * dx + dy * dy <= r * r) run.push([C[0] + dx * k, C[1] + dy * k]); else flush();
      }
      flush();
    }
    ellipse(C[0], C[1], R, R, Object.assign({ kind: 0, w: 2.4, wob: 0.5, pre: 0.1 }, orange));
    // dashed lines from the small circle to the big one, along their outer sides
    const ang = Math.atan2(C[1] - P[1], C[0] - P[0]);
    [1, -1].forEach((sg) => {
      const a = ang + sg * Math.PI / 2, a0 = [P[0] + Math.cos(a) * r, P[1] + Math.sin(a) * r], a1 = [C[0] + Math.cos(a) * R, C[1] + Math.sin(a) * R];
      const L = Math.hypot(a1[0] - a0[0], a1[1] - a0[1]), n = Math.max(2, Math.floor(L / 16));
      for (let q = 0; q < n; q++) {
        const t0 = q / n, t1 = (q + 0.55) / n;
        poly([[a0[0] + (a1[0] - a0[0]) * t0, a0[1] + (a1[1] - a0[1]) * t0], [a0[0] + (a1[0] - a0[0]) * t1, a0[1] + (a1[1] - a0[1]) * t1]], Object.assign({ kind: 0, w: 1.6, wob: 0, pre: 0, v: 900 }, orange));
      }
    });
    const ls = Math.max(minLabel(), 3.4 * LS);
    if (z.label) text(String(z.label), C[0], C[1] + R + 9 * ls, ls, { align: "center", maxW: Math.max(2 * R + 60, 160), marker: "teal" });
    return C[1] + R + 12 * ls;
  };

  const drawDiagram = (diagram, topY, defaultMarker) => {
    if (!diagram || !diagram.type) return topY;
    const marker = diagram.color && MARKERS[diagram.color] ? diagram.color : (defaultMarker || null);
    const mo = { marker: marker };
    // Solving the way people do: = signs lined up, the same move written under both sides, answer circled.
    if (diagram.type === "solve" && Array.isArray(diagram.rows) && diagram.rows.length) {
      // Written in "units" so the pen can keep pace with the voice: unit 0 is the problem, unit 2i-1 the move
      // under row i-1 (with its side note), unit 2i row i's result. diagram.from / diagram.upto pick the units
      // this step writes; the others are laid out (so everything lines up) but not inked.
      lastSolveTop = topY;
      const sz = pitch / 11.4;
      const xEq = marginX + Math.min(460, (maxX - marginX) * 0.42);
      const from = Math.max(0, Number(diagram.from) || 0);
      const upto = diagram.upto != null ? Number(diagram.upto) : 1e9;
      const unit = (u, fn) => {
        if (u >= from && u < upto) {
          // When each part goes down, so the pen can wait for the words that say it (the move, then its result).
          const t0u = cur;
          const r = fn(true);
          if (cur > t0u && outSteps.length) inkTimes.push({ step: outSteps.length - 1, kind: "unit", unit: u, t0: t0u, t1: cur });
          return r;
        }
        const sn = snapshot();
        const r = fn(false);
        rollback(sn);
        return r;
      };
      let y = topY + pitch * 0.95;
      let lastL = null, lastR = null, endY = null;
      diagram.rows.forEach((r, ri) => {
        const parts = String(r.eq || "").split("=");
        if (parts.length !== 2) return;
        const mv = String(r.move || "");
        let noteY = null, noteX = 0;
        if (ri > 0 && lastR) { noteY = y - pitch * 0.42; noteX = Math.max(lastR.x1, xEq + 140) + 50; }
        if (ri > 0 && (mv === "expand" || mv === "combine")) { y += pitch * 0.4; noteY = y - pitch * 0.42; }
        if (ri > 0) {
          const hasMove = mv && mv !== "expand" && mv !== "combine" && lastL && lastR;
          const yMove = y;
          unit(2 * ri - 1, (ink) => {
            // The small marks (−7 under each side, the line, the side note) go down quickly, the way a hand does,
            // so the result is written while the tutor is still saying it.
            const sm0 = speedMul;
            speedMul = Math.max(sm0, 1.8);
            if (hasMove) {
              // the move, small and orange, under each side of the previous line, then a line across
              const ms = sz * 0.72;
              text(mv.replace(/^-/, "−"), lastL.x1, yMove - pitch * 0.42, ms, { align: "right", marker: "orange" });
              text(mv.replace(/^-/, "−"), lastR.x1, yMove - pitch * 0.42, ms, { align: "right", marker: "orange" });
              poly([[Math.min(lastL.x0, xEq - 40) - 6, yMove - pitch * 0.3], [Math.max(lastR.x1, xEq + 60) + 8, yMove - pitch * 0.3]], Object.assign({ kind: 0, w: 1.6, wob: 0.6, pre: 0.08 }, mo));
            }
            if (r.note && noteY != null) {
              // the move in words beside the step, with a little arrow, like a teacher's side note
              text("← " + String(r.note), noteX, noteY, sz * 0.62, { align: "left", maxX: maxX, marker: "teal" });
            }
            if (ink) endY = yMove - pitch * 0.2;
            speedMul = sm0;
          });
          if (hasMove) y += pitch * 0.55;
        }
        const yRow = y;
        unit(ri === 0 ? 0 : 2 * ri, (ink) => {
          const gL = [], gR = [];
          lastL = text(parts[0].trim(), xEq - 26, yRow, sz, Object.assign({ align: "right", glyphs: gL }, mo));
          text("=", xEq, yRow, sz, mo);
          lastR = text(parts[1].trim(), xEq + 48, yRow, sz, Object.assign({ align: "left", maxX: maxX, glyphs: gR }, mo));
          if (ink) glyphPool.push({ page: pageIndex, glyphs: gL.concat(gR) });
          if (r.answer) {
            const cx = (lastL.x0 + lastR.x1) / 2, rx = (lastR.x1 - lastL.x0) / 2 + 22;
            ellipse(cx, yRow - sz * 3.2, rx, sz * 5.2, Object.assign({ kind: 0, w: 2.2, wob: 1.2, pre: 0.1 }, { marker: "red" }));
          }
          if (ink) endY = yRow + pitch * (/\//.test(r.eq) ? 1.1 : 0.6);
        });
        y += pitch * (/\//.test(r.eq) ? 1.5 : 1);
      });
      return endY == null ? topY : endY;
    }
    // Column arithmetic: numbers right-aligned, the operation on the left, a line, the answer.
    if (diagram.type === "column" && Array.isArray(diagram.rows) && diagram.rows.length === 2) {
      const sz = pitch / 11.4;
      const xR = marginX + Math.min(520, (maxX - marginX) * 0.5);
      const digitW = adv({ g: "0", k: 1, raise: 0 }, sz, cfg.track);
      let y = topY + pitch * 0.95;
      const a = text(String(diagram.rows[0]), xR, y, sz, Object.assign({ align: "right" }, mo));
      y += pitch;
      const b = text(String(diagram.rows[1]), xR, y, sz, Object.assign({ align: "right" }, mo));
      const left = Math.min(a.x0, b.x0) - digitW * 2.2;
      text(String(diagram.op || "+"), left, y, sz, mo);
      const rule = (yy) => poly([[left - 6, yy], [xR + 8, yy]], Object.assign({ kind: 0, w: 1.8, wob: 0.5, pre: 0.08 }, mo));
      rule(y + pitch * 0.28);
      (diagram.partials || []).forEach((pp) => {
        y += pitch;
        text(String(pp.value), xR - (pp.shift || 0) * digitW, y, sz, Object.assign({ align: "right" }, mo));
      });
      if ((diagram.partials || []).length) rule(y + pitch * 0.28);
      y += pitch;
      const res = text(String(diagram.result), xR, y, sz, Object.assign({ align: "right" }, { marker: "red" }));
      ellipse((res.x0 + res.x1) / 2, y - sz * 3.2, (res.x1 - res.x0) / 2 + 18, sz * 5.0, Object.assign({ kind: 0, w: 2.2, wob: 1.2, pre: 0.1 }, { marker: "red" }));
      return y + pitch * 0.4;
    }
    if (diagram.type === "sketch") {
      const placed = placeSketchBox(diagram, topY);
      sketch(placed, diagram.items || [], marker);
      // Keep the writing cursor at/below this shared sketch region (do not stack)
      return Math.max(topY, placed[1] + placed[3]) + 16;
    }
    if (diagram.type === "tree") {
      const levels = diagram.levels || [["root"], ["a", "b"]];
      const startY = topY + 40, levelGap = 95, nodes = [];
      levels.forEach((level, li) => {
        const y = startY + li * levelGap, n = level.length, span = Math.min(900, 180 * n), left = 600 - span / 2;
        level.forEach((label, i) => {
          const raw = String(label);
          const slot = Math.max(72, span / n - 18);
          let size = 4.0 * LS;
          let wLab = labelWidthOf(raw, size);
          if (wLab > slot - 18) size = Math.max(2.35, size * (slot - 18) / Math.max(1, wLab));
          wLab = labelWidthOf(raw, size);
          const r = Math.max(24, Math.min(slot / 2 - 2, wLab / 2 + 16));
          const x = left + (span * (i + 0.5)) / n;
          ellipse(x, y, r, r * 0.86, Object.assign({ kind: 0, w: 2.6, wob: 1.0, pre: 0.1 }, mo));
          recordBox(x - r, y - r * 0.86, x + r, y + r * 0.86, raw);
          placeLabel(raw, x, y + size * 1.6, size, { x0: x - r + 6, y0: y - r, x1: x + r - 6, y1: y + r }, mo);
          nodes.push({ x: x, y: y, r: r, level: li, i: i });
        });
      });
      nodes.forEach((child) => {
        if (child.level === 0) return;
        const parents = nodes.filter((n) => n.level === child.level - 1);
        const parent = parents[Math.min(parents.length - 1, Math.floor(child.i / Math.max(1, Math.ceil(levels[child.level].length / Math.max(1, parents.length)))))] || parents[0];
        if (!parent) return;
        const dx = child.x - parent.x, dy = child.y - parent.y, l = Math.hypot(dx, dy) || 1, ux = dx / l, uy = dy / l;
        poly([[parent.x + ux * parent.r * 0.97, parent.y + uy * parent.r * 0.94], [child.x - ux * child.r * 0.97, child.y - uy * child.r * 0.94]], Object.assign({ kind: 0, w: 2.4, wob: 0.9, pre: 0.05 }, mo));
      });
      return startY + levels.length * levelGap + 20;
    }
    if (diagram.type === "flow" || diagram.type === "process") {
      // Measure each label, size the box around it, wrap rows so nothing
      // leaves the page or collides with the next box.
      const labels = (diagram.boxes || ["A", "B", "C"]).map((b) => String(b == null ? "" : b)).filter((b) => b.trim());
      if (!labels.length) return topY;
      const rowMax = Math.max(180, maxX - marginX);
      const gapX = 34;
      const gapY = 26;
      // Readable at a glance: flow labels are written close to the size of the board writing.
      const size0 = (V2 ? 5.0 : 4.1) * LS;
      const widths = labels.map((lab) => {
        const natural = labelWidthOf(lab, size0) + (V2 ? 34 : 28);
        return Math.max(V2 ? 110 : 78, Math.min(rowMax, natural));
      });
      // One row when everything fits with room for the arrows; otherwise a clean vertical
      // column with down-arrows (wrapped rows made arrows cut through neighbouring boxes).
      const arrowGap = 46;
      const oneRow = widths.reduce((t, w) => t + w, 0) + arrowGap * (labels.length - 1) <= rowMax;
      const bh = Math.max(54, Math.ceil(LABEL_H * size0 + 14));
      const am = Object.assign({ kind: 1, head: 12, w: 2.3 }, mo);
      if (oneRow) {
        const tw = widths.reduce((t, w) => t + w, 0) + arrowGap * (labels.length - 1);
        let x = marginX + Math.max(0, (rowMax - tw) / 2);
        const y = topY + 22 + bh / 2;
        const boxes = [];
        labels.forEach((lab, i) => {
          const x0 = x, x1 = x + widths[i];
          poly(rectPoly(x0, y - bh / 2, x1, y + bh / 2), Object.assign({ kind: 0, w: 2.6, wob: 1.0, pre: 0.1 }, mo));
          recordBox(x0, y - bh / 2, x1, y + bh / 2, lab);
          placeLabel(lab, (x0 + x1) / 2, y + size0 * 1.6, size0, { x0: x0, y0: y - bh / 2, x1: x1, y1: y + bh / 2 }, mo);
          boxes.push({ x0: x0, x1: x1 });
          x = x1 + arrowGap;
        });
        for (let i = 0; i < boxes.length - 1; i++) arrow(boxes[i].x1 + 7, y, boxes[i + 1].x0 - 7, y, 0, am);
        return y + bh / 2 + 10;
      }
      const colW = Math.min(rowMax, Math.max(V2 ? rowMax * 0.42 : 0, Math.max.apply(null, widths) + 10));
      const x0 = marginX + (rowMax - colW) / 2;
      const gapV = 30;
      let y = topY + 20;
      labels.forEach((lab, i) => {
        poly(rectPoly(x0, y, x0 + colW, y + bh), Object.assign({ kind: 0, w: 2.6, wob: 1.0, pre: 0.1 }, mo));
        recordBox(x0, y, x0 + colW, y + bh, lab);
        placeLabel(lab, x0 + colW / 2, y + bh / 2 + size0 * 1.6, size0, { x0: x0, y0: y, x1: x0 + colW, y1: y + bh }, mo);
        if (i < labels.length - 1) arrow(x0 + colW / 2, y + bh + 6, x0 + colW / 2, y + bh + gapV - 6, 0, am);
        y += bh + gapV;
      });
      return y - gapV + 10;
    }
    if (diagram.type === "fraction_bars" || diagram.type === "fraction_bar" || diagram.type === "bars") {
      const bars = (Array.isArray(diagram.bars) && diagram.bars.length ? diagram.bars : [{ whole: 4, shaded: 3, label: "3/4" }]).slice(0, 4);
      const n = bars.length;
      const gap = 26;
      const rowMax = Math.max(200, maxX - marginX);
      const bw = Math.max(120, Math.min(380, (rowMax - gap * (n - 1)) / n));
      const total = bw * n + gap * (n - 1);
      let x = marginX + Math.max(0, (rowMax - total) / 2);
      const y = topY + (diagram.caption ? 52 : 28);
      const bh = 48;
      if (diagram.caption) {
        const cap = String(diagram.caption).slice(0, 48);
        placeLabel(cap, marginX + rowMax / 2, topY + 22, 4.2 * LS, { x0: marginX, y0: topY, x1: marginX + rowMax, y1: topY + 40 }, mo);
      }
      bars.forEach((bar) => {
        const whole = Math.max(1, Math.min(16, (bar.whole | 0) || (bar.parts | 0) || 4));
        const shaded = Math.max(0, Math.min(whole, (bar.shaded | 0) || (bar.filled | 0) || 0));
        const x0 = x;
        const y0 = y;
        const x1 = x + bw;
        const y1 = y + bh;
        poly(rectPoly(x0, y0, x1, y1), Object.assign({ kind: 0, w: 2.4, wob: 0.7, pre: 0.08 }, mo));
        recordBox(x0, y0, x1, y1, bar.label || "");
        const slot = bw / whole;
        for (let p = 0; p < whole; p++) {
          const px0 = x0 + p * slot;
          const px1 = p === whole - 1 ? x1 : x0 + (p + 1) * slot;
          if (p < shaded) {
            fill([[px0 + 2, y0 + 2], [px1 - 2, y0 + 2], [px1 - 2, y1 - 2], [px0 + 2, y1 - 2]], bar.tint || "blue");
          }
          if (p > 0) {
            poly([[px0, y0], [px0, y1]], Object.assign({ kind: 0, w: 1.8, wob: 0.3, pre: 0.02 }, mo));
          }
        }
        const lab = bar.label || (shaded + "/" + whole);
        const ls = 4.0 * LS;
        placeLabel(lab, x + bw / 2, y1 + 8.1 * ls + 8, ls, { x0: x0, y0: y1 + 6, x1: x1, y1: y1 + LABEL_H * ls + 10 }, mo);
        x += bw + gap;
      });
      return y + bh + LABEL_H * 4.0 * LS + 16;
    }
    if (diagram.type === "area") {
      const rows = Math.max(1, Math.min(8, (diagram.rows | 0) || 2));
      const cols = Math.max(1, Math.min(12, (diagram.cols | 0) || 4));
      const rowMax = Math.max(200, maxX - marginX);
      const cell = Math.max(28, Math.min(64, Math.floor(Math.min(rowMax / cols, 280 / rows))));
      const gw = cell * cols;
      const gh = cell * rows;
      const x0 = marginX + Math.max(0, (rowMax - gw) / 2);
      const y0 = topY + 24;
      const shaded = new Set();
      const rawSh = diagram.shaded || diagram.cells || [];
      if (Array.isArray(rawSh)) {
        rawSh.forEach((c) => {
          if (Array.isArray(c) && c.length >= 2) shaded.add((c[0] | 0) + "," + (c[1] | 0));
          else if (typeof c === "number") shaded.add((Math.floor(c / cols)) + "," + (c % cols));
        });
      }
      const count = diagram.shaded_count != null ? (diagram.shaded_count | 0) : (diagram.filled | 0);
      if (!shaded.size && count > 0) {
        for (let i = 0; i < Math.min(rows * cols, count); i++) shaded.add(Math.floor(i / cols) + "," + (i % cols));
      }
      for (let r = 0; r < rows; r++) {
        for (let c = 0; c < cols; c++) {
          const cx0 = x0 + c * cell;
          const cy0 = y0 + r * cell;
          if (shaded.has(r + "," + c)) {
            fill([[cx0 + 1, cy0 + 1], [cx0 + cell - 1, cy0 + 1], [cx0 + cell - 1, cy0 + cell - 1], [cx0 + 1, cy0 + cell - 1]], diagram.tint || "orange");
          }
        }
      }
      poly(rectPoly(x0, y0, x0 + gw, y0 + gh), Object.assign({ kind: 0, w: 2.4, wob: 0.6, pre: 0.08 }, mo));
      for (let c = 1; c < cols; c++) poly([[x0 + c * cell, y0], [x0 + c * cell, y0 + gh]], Object.assign({ kind: 0, w: 1.6, wob: 0.25, pre: 0.02 }, mo));
      for (let r = 1; r < rows; r++) poly([[x0, y0 + r * cell], [x0 + gw, y0 + r * cell]], Object.assign({ kind: 0, w: 1.6, wob: 0.25, pre: 0.02 }, mo));
      recordBox(x0, y0, x0 + gw, y0 + gh, diagram.label || "area");
      const lab = diagram.label || (rows + "×" + cols);
      const als = 4.0 * LS;
      placeLabel(lab, x0 + gw / 2, y0 + gh + 8.1 * als + 8, als, { x0: x0, y0: y0 + gh + 4, x1: x0 + gw, y1: y0 + gh + LABEL_H * als + 10 }, mo);
      return y0 + gh + LABEL_H * als + 16;
    }
    if (diagram.type === "number_line") {
      const rowMax = Math.max(220, maxX - marginX);
      const x0 = marginX + 10;
      const x1 = marginX + rowMax - 10;
      const y = topY + 78;
      const minV = Number(diagram.min != null ? diagram.min : 0);
      const maxV = Number(diagram.max != null ? diagram.max : 1);
      const spanV = (maxV - minV) || 1;
      const mapX = (v) => x0 + ((Number(v) - minV) / spanV) * (x1 - x0);
      arrow(x0 - 8, y, x1 + 16, y, 0, Object.assign({ kind: 0, head: 12, w: 2.3, wob: 0.5 }, mo));
      let ticks = Array.isArray(diagram.ticks) ? diagram.ticks.map(Number).filter((v) => isFinite(v)) : [];
      if (ticks.length < 2) {
        ticks = [];
        const steps = Math.max(2, Math.min(8, (diagram.divisions | 0) || 4));
        for (let i = 0; i <= steps; i++) ticks.push(minV + (spanV * i) / steps);
      }
      ticks.forEach((v) => {
        const tx = mapX(v);
        poly([[tx, y - 10], [tx, y + 10]], Object.assign({ kind: 0, w: 1.8, wob: 0.2, pre: 0.02 }, mo));
        const lab = String(diagram.tick_labels && diagram.tick_labels[ticks.indexOf(v)] != null ? diagram.tick_labels[ticks.indexOf(v)] : (Math.abs(v - Math.round(v)) < 1e-6 ? String(Math.round(v)) : String(Math.round(v * 100) / 100)));
        placeLabel(lab, tx, y + 32, 3.2 * LS, { x0: tx - 36, y0: y + 12, x1: tx + 36, y1: y + 48 }, mo);
      });
      const marks = Array.isArray(diagram.marks) ? diagram.marks : [];
      marks.slice(0, 6).forEach((m) => {
        if (!m || m.at == null) return;
        const mx = mapX(m.at);
        ellipse(mx, y, 7, 7, Object.assign({ kind: 1, w: 2.4, wob: 0.3, pre: 0.04 }, mo));
        if (m.label) placeLabel(String(m.label), mx, y - 28, 3.6 * LS, { x0: mx - 50, y0: y - 52, x1: mx + 50, y1: y - 8 }, mo);
      });
      if (diagram.label) placeLabel(String(diagram.label), (x0 + x1) / 2, y - 58, 3.6 * LS, { x0: x0, y0: y - 80, x1: x1, y1: y - 40 }, mo);
      return y + 64;
    }
    if (diagram.type === "cycle") {
      const nodes = (diagram.nodes || diagram.boxes || ["A", "B", "C", "D"]).map((n) => String(n)).filter(Boolean).slice(0, 8);
      if (nodes.length < 2) return topY;
      const rowMax = Math.max(220, maxX - marginX);
      const size = Math.max(minLabel(), 3.6 * LS);
      // Each node is sized to its words at a readable size; long names take two lines.
      const sizes = nodes.map((lab) => {
        const one = labelWidthOf(lab, size);
        const words = lab.split(/\s+/);
        if (one <= 230 * LS || words.length < 2) return { rx: one / 2 + 26, ry: size * 7 + 8, two: false };
        let best = one;
        for (let k = 1; k < words.length; k++) best = Math.min(best, Math.max(labelWidthOf(words.slice(0, k).join(" "), size), labelWidthOf(words.slice(k).join(" "), size)));
        return { rx: best / 2 + 26, ry: size * 12 + 10, two: true };
      });
      const maxRx = Math.max.apply(null, sizes.map((z) => z.rx));
      const maxRy = Math.max.apply(null, sizes.map((z) => z.ry));
      const cx = marginX + rowMax / 2;
      const rx = Math.max(140, rowMax / 2 - maxRx - 8);
      const ry = Math.max(maxRy * 1.6, 70 + nodes.length * 10);
      const cy = topY + ry + maxRy + 10;
      const P = nodes.map((_, i) => {
        const ang = -Math.PI / 2 + (i / nodes.length) * Math.PI * 2;
        return [cx + Math.cos(ang) * rx, cy + Math.sin(ang) * ry];
      });
      nodes.forEach((lab, i) => {
        const z = sizes[i], nx = P[i][0], ny = P[i][1];
        ellipse(nx, ny, z.rx, z.ry, Object.assign({ kind: 0, w: 2.4, wob: 0.8, pre: 0.08 }, mo));
        recordBox(nx - z.rx, ny - z.ry, nx + z.rx, ny + z.ry, lab);
        const box = { x0: nx - z.rx + 8, y0: ny - z.ry + 2, x1: nx + z.rx - 8, y1: ny + z.ry - 2 };
        if (z.two) placeLabelWrapped(lab, nx, ny, size, box, mo);
        else placeLabel(lab, nx, ny + size * 2.2, size, box, mo);
      });
      nodes.forEach((_, i) => {
        const j = (i + 1) % nodes.length;
        const a0 = P[i], b0 = P[j], za = sizes[i], zb = sizes[j];
        const dx = b0[0] - a0[0], dy = b0[1] - a0[1], len = Math.hypot(dx, dy) || 1;
        const ux = dx / len, uy = dy / len;
        // leave each ellipse along the direction to the next one
        const ta = 1 / Math.sqrt((ux * ux) / (za.rx * za.rx) + (uy * uy) / (za.ry * za.ry));
        const tb = 1 / Math.sqrt((ux * ux) / (zb.rx * zb.rx) + (uy * uy) / (zb.ry * zb.ry));
        if (len > ta + tb + 24) arrow(a0[0] + ux * (ta + 6), a0[1] + uy * (ta + 6), b0[0] - ux * (tb + 6), b0[1] - uy * (tb + 6), 0.12, Object.assign({ kind: 1, head: 12, w: 2.2 }, mo));
      });
      return cy + ry + maxRy + 16;
    }
    if (diagram.type === "table") {
      const headers = (diagram.headers || diagram.cols || []).map((h) => String(h)).slice(0, 6);
      const LSt = Math.min(LS, 1.2);
      const body = (Array.isArray(diagram.rows) ? diagram.rows : []).slice(0, 6).map((r) => (Array.isArray(r) ? r : [r]).map((c) => String(c == null ? "" : c)).slice(0, 6));
      const cols = Math.max(headers.length, body.reduce((m, r) => Math.max(m, r.length), 0), 1);
      const rowMax = Math.max(200, maxX - marginX);
      const all = [headers.length ? headers : []].concat(body);
      let size = Math.max(minLabel(), (V2 ? 4.3 : 3.5) * LSt); // V2: readable table text
      const colW = [];
      for (let c = 0; c < cols; c++) {
        let w = 48;
        all.forEach((r) => {
          // Wrappable cells may take two lines; equations and single words need their full width.
          const wrappable = r[c].indexOf(" ") > 0 && !/[=^]/.test(r[c]);
          if (r[c]) w = Math.max(w, Math.min(labelWidthOf(r[c], size) + 18, (wrappable ? labelWidthOf(r[c], size) * 0.58 : 1e9) + 24));
        });
        colW.push(w);
      }
      // Room to spare: each cell on one line (a narrow table of two-line cells took a whole page for 5 rows).
      const natural = [];
      for (let c = 0; c < cols; c++) {
        let w = 48;
        all.forEach((r) => { if (r[c]) w = Math.max(w, labelWidthOf(r[c], size) + 24); });
        natural.push(w);
      }
      if (V2 && natural.reduce((s, w) => s + w, 0) <= rowMax) for (let c = 0; c < cols; c++) colW[c] = natural[c];
      let sum = colW.reduce((s, w) => s + w, 0);
      if (sum > rowMax) {
        const scale = rowMax / sum;
        for (let c = 0; c < cols; c++) colW[c] = Math.max(36, colW[c] * scale);
        size = Math.max(minLabel(), size * scale);
        sum = colW.reduce((s, w) => s + w, 0);
      }
      const x0 = marginX + Math.max(0, (rowMax - sum) / 2);
      const needsTwo = all.some((r) => r.some((c, ci) => c && c.indexOf(" ") > 0 && !/[=^]/.test(c) && labelWidthOf(c, size) > (colW[ci] || 48) - 12));
      const rh = needsTwo ? Math.ceil(2 * LABEL_H * size + 10) : Math.max(V2 ? 50 : 40, Math.ceil(size * LABEL_H + (V2 ? 20 : 8)));
      let y = topY + 16;
      const paintRow = (cells, head) => {
        let x = x0;
        for (let c = 0; c < cols; c++) {
          const cw = colW[c];
          poly(rectPoly(x, y, x + cw, y + rh), Object.assign({ kind: 0, w: head ? 2.3 : 1.7, wob: 0.4, pre: 0.04 }, mo));
          const cell = cells[c] || "";
          if (cell) placeLabelWrapped(cell, x + cw / 2, y + rh * 0.62, size, { x0: x + 2, y0: y + 2, x1: x + cw - 2, y1: y + rh - 2 }, mo);
          recordBox(x, y, x + cw, y + rh, cell);
          x += cw;
        }
        y += rh;
      };
      if (headers.length) paintRow(headers, true);
      body.forEach((r) => paintRow(r, false));
      return y + 16;
    }
    if (diagram.type === "timeline") {
      const events = (diagram.events || []).slice(0, 6);
      if (!events.length) return topY;
      const rowMax = Math.max(220, maxX - marginX);
      const x0 = marginX + 16;
      const x1 = marginX + rowMax - 16;
      const ls = Math.max(minLabel(), 3.3 * LS);
      const ds = Math.max(minLabel(), 3.6 * LS);
      const slot = (x1 - x0 - 20) / Math.max(1, events.length);
      // Alternate labels below / above the line so each label can use two slots of width.
      const alt = events.length > 3;
      const span = alt ? slot * 2 - 12 : slot - 8;
      const labH = 2 * LABEL_H * ls + 8;
      const dateH = 8.1 * ds + 3.6 * ds;
      const y = topY + (alt ? labH + 16 : 0) + dateH + 24;
      arrow(x0, y, x1, y, 0, Object.assign({ kind: 0, head: 12, w: 2.3, wob: 0.4 }, mo));
      events.forEach((ev, i) => {
        const t = x0 + slot * (i + 0.5);
        const up = alt && i % 2 === 1;
        ellipse(t, y, 6, 6, Object.assign({ kind: 1, w: 2.2, wob: 0.2, pre: 0.03 }, mo));
        recordBox(t - 6, y - 6, t + 6, y + 6, "tick");
        const lab = String((ev && (ev.label || ev.text)) || "");
        // Dates in one row just above the line; labels alternate above the dates / below the line.
        const dateY = y - 14 - 3.6 * ds;
        if (ev && ev.t) placeLabel(String(ev.t), t, dateY, ds, { x0: t - slot / 2 + 2, y0: dateY - 8.1 * ds, x1: t + slot / 2 - 2, y1: dateY + 3.6 * ds }, Object.assign({}, mo, { marker: "red" }));
        const by0 = up ? y - 14 - dateH - 10 - labH : y + 18;
        poly([[t, y + 8], [t, y + 16]], Object.assign({ kind: 0, w: 1.5, wob: 0.3, pre: 0.02 }, mo));
        const lx0 = Math.max(marginX, t - span / 2), lx1 = Math.min(maxX, t + span / 2);
        placeLabelWrapped(lab, (lx0 + lx1) / 2, by0 + labH / 2, ls, { x0: lx0, y0: by0, x1: lx1, y1: by0 + labH }, mo);
      });
      return y + 18 + labH + 8;
    }
    if (diagram.type === "geometry") {
      const shape = String(diagram.shape || "triangle").toLowerCase();
      const rowMax = Math.max(220, maxX - marginX);
      const x0 = marginX + 30;
      const y0 = topY + 20;
      const w = Math.min(360, rowMax - 40);
      const h = 200;
      const labels = diagram.labels || {};
      if (shape === "circle") {
        const cx = x0 + w / 2;
        const cy = y0 + h / 2;
        const r = Math.min(w, h) * 0.38;
        ellipse(cx, cy, r, r, Object.assign({ kind: 0, w: 2.6, wob: 0.8, pre: 0.1 }, mo));
        recordBox(cx - r, cy - r, cx + r, cy + r, "circle");
        if (labels.r || diagram.label) placeLabel(String(labels.r || diagram.label), cx, cy - r - 16, 3.6 * LS, { x0: cx - 60, y0: cy - r - 36, x1: cx + 60, y1: cy - r + 4 }, mo);
        if (labels.center) placeLabel(String(labels.center), cx, cy + 6, 3.4 * LS, { x0: cx - r + 8, y0: cy - 16, x1: cx + r - 8, y1: cy + 20 }, mo);
      } else if (shape === "rect" || shape === "rectangle" || shape === "square") {
        poly(rectPoly(x0 + 20, y0 + 20, x0 + w - 20, y0 + h - 20), Object.assign({ kind: 0, w: 2.6, wob: 0.7, pre: 0.08 }, mo));
        recordBox(x0 + 20, y0 + 20, x0 + w - 20, y0 + h - 20, shape);
        const pairs = [
          ["top", (x0 + w) / 2, y0 + 8],
          ["bottom", (x0 + w) / 2, y0 + h - 6],
          ["left", x0 + 8, y0 + h / 2],
          ["right", x0 + w - 8, y0 + h / 2],
        ];
        pairs.forEach(([key, lx, ly]) => {
          if (labels[key]) placeLabel(String(labels[key]), lx, ly, 3.4 * LS, { x0: lx - 40, y0: ly - 16, x1: lx + 40, y1: ly + 16 }, mo);
        });
      } else {
        const A = [x0 + 16, y0 + h - 10];
        const B = [x0 + w - 16, y0 + h - 10];
        const C = [x0 + w * 0.42, y0 + 16];
        poly([A, B, B, C, C, A], Object.assign({ kind: 0, w: 2.6, wob: 0.8, pre: 0.1 }, mo));
        recordBox(x0, y0, x0 + w, y0 + h, "triangle");
        const verts = { A: A, B: B, C: C, a: A, b: B, c: C };
        Object.keys(verts).forEach((key) => {
          if (!labels[key]) return;
          const p = verts[key];
          const ox = key === "A" || key === "a" ? -28 : key === "B" || key === "b" ? 28 : 0;
          const oy = key === "C" || key === "c" ? -16 : 22;
          placeLabel(String(labels[key]), p[0] + ox, p[1] + oy, 3.6 * LS, { x0: p[0] + ox - 36, y0: p[1] + oy - 18, x1: p[0] + ox + 36, y1: p[1] + oy + 14 }, mo);
        });
      }
      return y0 + h + 28;
    }
    if (diagram.type === "graph") {
      // Axes through the origin when 0 is in range, both branches of the curve, the
      // equation written with its superscript, a few integer ticks. Data comes from the
      // server (sampled from the equation), never from a freehand model sketch.
      const rowMax = Math.max(240, maxX - marginX);
      const gw = Math.min(560, rowMax - 160);
      const gh = 250;
      const left = marginX + Math.max(20, (rowMax - gw) / 2 - 60);
      const top = topY + 34;
      const plotL = left, plotR = left + gw, plotT = top, plotB = top + gh;
      const series = Array.isArray(diagram.series) ? diagram.series : (diagram.points ? [{ points: diagram.points, label: diagram.label }] : []);
      const prepared = series.slice(0, 3).map((ser) => {
        const pts = (ser.points || []).map((p) => (Array.isArray(p) ? [Number(p[0]), Number(p[1])] : null)).filter((p) => p && isFinite(p[0]) && isFinite(p[1]));
        return { label: ser.label, pts: pts };
      }).filter((ser) => ser.pts.length >= 2);
      let minX = Infinity, maxXp = -Infinity, minY = Infinity, maxY = -Infinity;
      prepared.forEach((ser) => ser.pts.forEach((p) => {
        minX = Math.min(minX, p[0]); maxXp = Math.max(maxXp, p[0]);
        minY = Math.min(minY, p[1]); maxY = Math.max(maxY, p[1]);
      }));
      if (!isFinite(minX)) { minX = -3; maxXp = 3; minY = -1; maxY = 9; }
      if (diagram.xmin != null) minX = Number(diagram.xmin);
      if (diagram.xmax != null) maxXp = Number(diagram.xmax);
      if (diagram.ymin != null) minY = Number(diagram.ymin);
      if (diagram.ymax != null) maxY = Number(diagram.ymax);
      const dx = (maxXp - minX) || 1;
      const dy = (maxY - minY) || 1;
      const xAt = (x) => plotL + ((x - minX) / dx) * (plotR - plotL);
      const yAt = (y) => plotB - ((y - minY) / dy) * (plotB - plotT);
      const axisY = minY <= 0 && maxY >= 0 ? yAt(0) : plotB;
      const axisX = minX <= 0 && maxXp >= 0 ? xAt(0) : plotL;
      const am = Object.assign({ kind: 0, head: 12, w: 2.2, wob: 0.4 }, mo);
      arrow(plotL - 14, axisY, plotR + 18, axisY, 0, am);
      arrow(axisX, plotB + 14, axisX, plotT - 18, 0, am);
      recordBox(plotL - 14, plotT - 18, plotR + 18, plotB + 14, "plot");
      placeLabel(String(diagram.label_x || "x"), plotR + 50, axisY + 10, 3.4 * LS, { x0: plotR + 22, y0: axisY - 30, x1: plotR + 120, y1: axisY + 24 }, mo);
      placeLabel(String(diagram.label_y || "y"), axisX + 40, plotT - 14, 3.4 * LS, { x0: axisX + 8, y0: plotT - 48, x1: axisX + 110, y1: plotT + 4 }, mo);
      // Integer ticks on the x-axis (at most 7), labelled under the axis.
      const stepX = Math.max(1, Math.ceil(dx / 6));
      for (let v = Math.ceil(minX / stepX) * stepX; v <= maxXp + 1e-9; v += stepX) {
        if (Math.abs(v) < 1e-9) continue;
        const tx = xAt(v);
        poly([[tx, axisY - 6], [tx, axisY + 6]], Object.assign({ kind: 0, w: 1.6, wob: 0.15, pre: 0.02 }, mo));
        const ts = Math.max(minLabel(), 3.0 * LS);
        placeLabel(String(v), tx, axisY + 10 + 8.1 * ts, ts, { x0: tx - Math.min(dx > 0 ? (plotR - plotL) / dx * stepX / 2 : 30, 60), y0: axisY + 8, x1: tx + Math.min(dx > 0 ? (plotR - plotL) / dx * stepX / 2 : 30, 60), y1: axisY + 12 + 11.7 * ts }, mo);
      }
      prepared.forEach((ser, si) => {
        // Split into on-screen runs so a curve never draws a vertical jump across an asymptote.
        const runs = [];
        let run = [];
        ser.pts.forEach((p) => {
          const inY = p[1] >= minY - 1e-9 && p[1] <= maxY + 1e-9;
          if (inY) run.push([xAt(p[0]), yAt(p[1])]);
          else if (run.length) { runs.push(run); run = []; }
        });
        if (run.length) runs.push(run);
        runs.forEach((r) => { if (r.length >= 2) poly(r, Object.assign({ kind: si === 0 ? 0 : 1, w: 2.9, wob: 0.5, pre: 0.08, v: 420 }, si === 0 ? { marker: "blue" } : mo)); });
      });
      // Shaded region under the first curve between two x values (area / integral lessons).
      if (diagram.shade && prepared[0] && isFinite(diagram.shade.x0) && isFinite(diagram.shade.x1)) {
        const s0 = Math.max(minX, Math.min(diagram.shade.x0, diagram.shade.x1));
        const s1 = Math.min(maxXp, Math.max(diagram.shade.x0, diagram.shade.x1));
        const under = prepared[0].pts.filter((p) => p[0] >= s0 - 1e-9 && p[0] <= s1 + 1e-9 && p[1] >= minY && p[1] <= maxY);
        if (under.length >= 2) {
          const base = Math.max(minY, Math.min(maxY, 0));
          const pts = under.map((p) => [xAt(p[0]), yAt(p[1])]);
          pts.push([xAt(under[under.length - 1][0]), yAt(base)], [xAt(under[0][0]), yAt(base)]);
          fill(pts, "orange");
        }
      }
      (Array.isArray(diagram.points) ? diagram.points : []).slice(0, 4).forEach((pt) => {
        if (!pt || !isFinite(pt.x) || !isFinite(pt.y) || pt.y < minY || pt.y > maxY) return;
        const px = xAt(pt.x), py = yAt(pt.y);
        ellipse(px, py, 6, 6, Object.assign({ kind: 0, w: 3, wob: 0.1, pre: 0.04 }, { marker: "red" }));
        if (pt.label) placeLabel(String(pt.label), px + 80, py - 14, 3.2 * LS, { x0: px + 10, y0: py - 14 - 8.1 * 3.2 * LS, x1: px + 170, y1: py - 14 + 3.6 * 3.2 * LS }, { marker: "red" });
      });
      const eq = diagram.equation || (prepared[0] && prepared[0].label) || "";
      if (eq) {
        const es = 4.0 * LS;
        const ex0 = Math.max(plotL + gw * 0.4, plotR - 260);
        placeLabel(String(eq), (ex0 + maxX) / 2, plotT + 26, es, { x0: ex0, y0: plotT + 26 - 8.1 * es, x1: maxX, y1: plotT + 26 + 3.6 * es }, Object.assign({}, mo, { marker: "blue" }));
      }
      return plotB + 44;
    }
    if (diagram.type === "labeled_diagram") {
      // A named structure: the whole in the middle, its parts around it with leader lines.
      const parts = (diagram.parts || []).slice(0, 6).filter((p) => p && p.label);
      const center = String(diagram.center || "");
      if (!center || parts.length < 2) return topY;
      const rowMax = Math.max(260, maxX - marginX);
      const cx = marginX + rowMax / 2;
      let size = 4.4 * LS;
      let cw = labelWidthOf(center, size);
      while (cw > 260 && size > 2.6) { size *= 0.92; cw = labelWidthOf(center, size); }
      const rx = Math.max(90, cw / 2 + 30), ry = 46;
      const slotsL = Math.ceil(parts.length / 2), slotsR = Math.floor(parts.length / 2);
      const sL = 3.7 * LS, sN = 2.9 * LS;
      const colW = Math.min(300, (rowMax - rx * 2) / 2 - 26);
      // A note wider than its slot (already at the smallest print) wraps to two lines instead of running into
      // the oval or off the board ("No unreasonable searches" on a phone); rows make room for that.
      const noteTwo = V2 && parts.some((p) => p.note && labelWidthOf(String(p.note), sN) > colW - 14);
      const rowStep = Math.max(96, LABEL_H * (sL + sN * (noteTwo ? 2 : 1)) + 18);
      // The top row of labels starts below topY (it reached up into the heading when rows grew).
      const cy = topY + Math.max(150, ((Math.max(slotsL, slotsR) - 1) * rowStep) / 2 + 8.1 * sL + 16);
      const wash = [];
      for (let a = 0; a < 36; a++) wash.push([cx + Math.cos((a / 36) * 6.2832) * (rx - 3), cy + Math.sin((a / 36) * 6.2832) * (ry - 3)]);
      fill(wash, "blue");
      ellipse(cx, cy, rx, ry, Object.assign({ kind: 0, w: 2.7, wob: 0.8, pre: 0.1 }, mo));
      recordBox(cx - rx, cy - ry, cx + rx, cy + ry, center);
      placeLabel(center, cx, cy + size * 1.5, size, { x0: cx - rx + 10, y0: cy - ry, x1: cx + rx - 10, y1: cy + ry }, mo);
      parts.forEach((p, i) => {
        const right = i % 2 === 1;
        const k = Math.floor(i / 2);
        const n = right ? slotsR : slotsL;
        const ly = cy - ((n - 1) * rowStep) / 2 + k * rowStep;
        const bx0 = right ? cx + rx + 40 : cx - rx - 40 - colW;
        const bx1 = bx0 + colW;
        const tx = (bx0 + bx1) / 2;
        const lab = placeLabel(String(p.label), tx, ly - 4, sL, { x0: bx0, y0: ly - 4 - 8.1 * sL, x1: bx1, y1: ly - 4 + 3.6 * sL }, Object.assign({}, mo, { marker: "purple" }));
        const nb = ly - 4 + 3.6 * sL + 8.1 * sN + 4;
        if (p.note && noteTwo && labelWidthOf(String(p.note), sN) > colW - 14) {
          placeLabelWrapped(String(p.note), tx, nb, sN, { x0: bx0, y0: nb - 8.1 * sN, x1: bx1, y1: nb + 3.6 * sN + LABEL_H * sN }, mo);
        } else if (p.note) placeLabel(String(p.note), tx, nb, sN, { x0: bx0, y0: nb - 8.1 * sN, x1: bx1, y1: nb + 3.6 * sN }, mo);
        // Leader line from the label edge to the ellipse rim.
        const ex = right ? lab.x0 - 8 : lab.x1 + 8;
        const ang = Math.atan2(ly - 14 - cy, (right ? bx0 : bx1) - cx);
        const rimX = cx + Math.cos(ang) * rx, rimY = cy + Math.sin(ang) * ry;
        poly([[ex, ly - 14], [rimX, rimY]], Object.assign({ kind: 0, w: 1.9, wob: 0.4, pre: 0.08 }, mo));
        ellipse(rimX, rimY, 3, 3, Object.assign({ kind: 0, w: 2, wob: 0.1, pre: 0.02 }, mo));
      });
      const half = Math.max(slotsL, slotsR);
      return Math.max(cy + ry + 30, cy + ((half - 1) * rowStep) / 2 + LABEL_H * (sL + sN * (noteTwo ? 2 : 1)));
    }
    if (diagram.type === "molecule") {
      const atoms = (diagram.atoms || []).slice(0, 12).map((a, i) => ({
        el: String((a && (a.el || a.element || a.label)) || "C"),
        x: Number(a && a.x != null ? a.x : Math.cos((i / 6) * 6.28)),
        y: Number(a && a.y != null ? a.y : Math.sin((i / 6) * 6.28)),
      }));
      if (!atoms.length) return topY;
      let minX = Infinity, maxXp = -Infinity, minY = Infinity, maxY = -Infinity;
      atoms.forEach((a) => { minX = Math.min(minX, a.x); maxXp = Math.max(maxXp, a.x); minY = Math.min(minY, a.y); maxY = Math.max(maxY, a.y); });
      const dx = Math.max(0.6, maxXp - minX);
      const dy = Math.max(0.6, maxY - minY);
      const rowMax = Math.max(220, maxX - marginX);
      const bw = Math.min(460, rowMax - 20);
      const bh = Math.max(2 * (34 * Math.min(1.3, LS) + 8) + 50, Math.min(260, bw * (dy / dx)));
      const x0 = marginX + Math.max(0, (rowMax - bw) / 2);
      const y0 = topY + 20;
      // Keep every atom circle (radius up to ~42) fully inside the molecule box.
      const pad = 34 * Math.min(1.3, LS) + 8;
      const P = (a) => [x0 + pad + ((a.x - minX) / dx) * (bw - 2 * pad), y0 + pad + ((a.y - minY) / dy) * Math.max(0, bh - 2 * pad)];
      const atomR = (a) => (a.el.length > 1 ? 32 : 27) * Math.min(1.3, LS);
      const bonds = Array.isArray(diagram.bonds) ? diagram.bonds : [];
      bonds.slice(0, 16).forEach((b) => {
        const i = Array.isArray(b) ? b[0] : b.from;
        const j = Array.isArray(b) ? b[1] : b.to;
        if (atoms[i] == null || atoms[j] == null) return;
        const Ac = P(atoms[i]);
        const Bc = P(atoms[j]);
        const order = Array.isArray(b) ? (b[2] | 0) : (b.order | 0);
        // Bonds stop at the atom circles so they never cross the element letters.
        const ddx = Bc[0] - Ac[0], ddy = Bc[1] - Ac[1], dl = Math.hypot(ddx, ddy) || 1;
        const rA = atomR(atoms[i]) + 4, rB = atomR(atoms[j]) + 4;
        const A = [Ac[0] + (ddx / dl) * rA, Ac[1] + (ddy / dl) * rA * 0.86];
        const B = [Bc[0] - (ddx / dl) * rB, Bc[1] - (ddy / dl) * rB * 0.86];
        const nx = -ddy / dl, ny = ddx / dl;
        const offs = order >= 3 ? [-7, 0, 7] : order === 2 ? [-4.5, 4.5] : [0];
        offs.forEach((o) => poly([[A[0] + nx * o, A[1] + ny * o], [B[0] + nx * o, B[1] + ny * o]], Object.assign({ kind: 0, w: 2.3, wob: 0.35, pre: 0.04 }, mo)));
      });
      atoms.forEach((a) => {
        const p = P(a);
        const rr = atomR(a);
        ellipse(p[0], p[1], rr, rr * 0.86, Object.assign({ kind: 0, w: 2.2, wob: 0.5, pre: 0.05 }, mo));
        recordBox(p[0] - rr, p[1] - rr, p[0] + rr, p[1] + rr, a.el);
        // The letter is sized from its own circle (the circle's size is capped, the text scale isn't: on a phone the
        // H and O outgrew their circles) and centred in it, with a clear gap to the outline.
        const es = V2 ? Math.min(4.8 * LS, rr * (a.el.length > 1 ? 0.118 : 0.136)) : 4.8 * LS;
        const eb = V2 ? p[1] + 3.3 * es : p[1] + 2.4 * 4.8 * LS;
        placeLabel(a.el, p[0], eb, es, { x0: p[0] - rr + 5, y0: p[1] - rr, x1: p[0] + rr - 5, y1: p[1] + rr }, mo);
      });
      if (diagram.caption) {
        placeLabel(String(diagram.caption), x0 + bw / 2, y0 + bh + 34, 3.6 * LS, { x0: x0, y0: y0 + bh + 8, x1: x0 + bw, y1: y0 + bh + 48 }, Object.assign({}, mo, { marker: "red" }));
        return y0 + bh + 58;
      }
      return y0 + bh + 24;
    }
    if (diagram.type === "axes_curve") {
      const ox = marginX + 40, oy = topY + 220;
      arrow(ox, oy, ox + 280, oy, 0, Object.assign({ kind: 0, head: 12, w: 2.4, wob: 0.8 }, mo));
      arrow(ox, oy, ox, oy - 180, 0, Object.assign({ kind: 0, head: 12, w: 2.4, wob: 0.8 }, mo));
      text(diagram.label_x || "x", ox + 286, oy + 14, 3.6, mo);
      text(diagram.label_y || "y", ox - 6, oy - 196, 3.6, Object.assign({ align: "center" }, mo));
      const curve = [];
      for (let i = 0; i <= 12; i++) { const t = i / 12; curve.push([ox + 10 + t * 240, oy - 8 - (18 * t + 140 * t * t)]); }
      poly(curve, Object.assign({ kind: 0, w: 3, wob: 1.2, pre: 0.2, v: 380 }, mo));
      if (diagram.annotate === "tangent") {
        const t0 = 0.55, px = ox + 10 + t0 * 240, py = oy - 8 - (18 * t0 + 140 * t0 * t0), slope = -(18 + 280 * t0) / 240;
        poly([[px - 70, py - slope * 70], [px + 70, py + slope * 70]], Object.assign({ kind: 1, w: 3, wob: 0.8, pre: 0.2, v: 420 }, mo));
        ellipse(px, py, 6, 6, Object.assign({ kind: 1, w: 2.6, wob: 0.4, pre: 0.1 }, mo));
      }
      return oy + 40;
    }
    if (diagram.type === "figure") {
      return drawFigure(diagram, topY, mo).bottom;
    }
    return topY;
  };

  const normalizeMarker = (c) => (c && MARKERS[c] ? c : null);

  // Progressive science sketches (neuron, Lewis, …) must share ONE board box so
  // later steps overlay axon/dendrites onto the same soma instead of stacking
  // detached fragments down the page.
  let sketchAnchor = null;

  const placeSketchBox = (diagram, topY) => {
    const fallback = [marginX, topY + 10, Math.min(1000, Wlocal - marginX - 40), 480];
    const box = Array.isArray(diagram.box) && diagram.box.length >= 4
      ? [Number(diagram.box[0]), Number(diagram.box[1]), Number(diagram.box[2]), Number(diagram.box[3])]
      : fallback;
    const relative = !(box[1] >= 40);
    if (!relative) {
      sketchAnchor = box.slice();
      return box;
    }
    const key = box[0] + "," + box[2] + "," + box[3];
    if (sketchAnchor && sketchAnchor._key === key) {
      return [sketchAnchor[0], sketchAnchor[1], sketchAnchor[2], sketchAnchor[3]];
    }
    // Tall/full-board relative boxes pin near the top; otherwise sit under the pen.
    const y0 = box[3] >= Hlocal * 0.7 ? Math.min(topY + 8, 60) : Math.max(topY + 10, 90);
    sketchAnchor = [box[0], y0, box[2], box[3]];
    sketchAnchor._key = key;
    return sketchAnchor.slice(0, 4);
  };

  let pageIndex = 0;
  const pageStarts = [0]; // time markers when a fresh page begins
  const pageOffsets = [0]; // y offsets for each page

  const openFreshPage = () => {
    // True Promethean page break: leave Page N intact, scroll onto a blank fresh page.
    // The new page must start below ALL existing ink. A diagram that ran past the page
    // floor used to put the "fresh" page on top of it, so new text wrote over old text.
    const next = Math.max(pageIndex + 1, Math.floor(Math.max(0, inkBottom - 1) / PAGE_H) + 1);
    while (pageIndex < next) {
      pageIndex += 1;
      pageOffsets.push(pageIndex * PAGE_H);
    }
    contentBottom = Math.max(contentBottom, pageIndex * PAGE_H);
    cursorY = pageIndex * PAGE_H + topY0;
    sketchAnchor = null; // fresh page → allow a new shared sketch region
    pageStarts.push(cur + 0.15);
    lastWrittenNorm = "";
    lastWasEquation = false;
    lastDiagramKey = "";
  };
  const pageFloor = () => (pageIndex + 1) * PAGE_H - 36;
  const atPageTop = () => cursorY <= pageIndex * PAGE_H + topY0 + pitch * 0.35;
  // Flip before ink would run off the bottom of the current page.
  const ensureRoom = (need) => {
    if (atPageTop()) return;
    if (cursorY + Math.max(pitch, need || 0) <= pageFloor()) return;
    openFreshPage();
  };
  // Baselines always sit on a ruled line (rows at 100 + k*pitch).
  const onRule = (y) => 100 + Math.max(0, Math.ceil((y - 100 - 0.5) / pitch)) * pitch;
  // Measure-then-place: draw, look at the real ink, and roll back if it does not fit.
  const snapshot = () => ({
    n: strokes.length, w: washes.length, l: layout.length, cur: cur, pend: pend, penX: penX, penY: penY,
    counter: counter, lineCounter: lineCounter, contentBottom: contentBottom, inkBottom: inkBottom,
    sketchAnchor: sketchAnchor, stepEnd: outSteps.length ? outSteps[outSteps.length - 1].end : null, it: inkTimes.length,
  });
  const rollback = (sn) => {
    strokes.length = sn.n; washes.length = sn.w; layout.length = sn.l;
    if (sn.it != null) inkTimes.length = sn.it;  // a measured-then-undone drawing leaves no timing behind
    cur = sn.cur; pend = sn.pend; penX = sn.penX; penY = sn.penY; counter = sn.counter; lineCounter = sn.lineCounter;
    contentBottom = sn.contentBottom; inkBottom = sn.inkBottom; sketchAnchor = sn.sketchAnchor;
    if (outSteps.length && sn.stepEnd != null) outSteps[outSteps.length - 1].end = sn.stepEnd;
  };
  const inkBoxSince = (sn) => {
    let x0 = 1e9, y0 = 1e9, x1 = -1e9, y1 = -1e9;
    for (let i = sn.n; i < strokes.length; i++) {
      const st = strokes[i];
      for (let j = 0; j < st.y.length; j++) {
        if (st.x[j] < x0) x0 = st.x[j]; if (st.x[j] > x1) x1 = st.x[j];
        if (st.y[j] < y0) y0 = st.y[j]; if (st.y[j] > y1) y1 = st.y[j];
      }
    }
    for (let i = sn.w; i < washes.length; i++) {
      const b = washes[i].box;
      if (b) { x0 = Math.min(x0, b[0]); y0 = Math.min(y0, b[1]); x1 = Math.max(x1, b[0] + b[2]); y1 = Math.max(y1, b[1] + b[3]); }
    }
    return x1 < x0 ? null : { x0: x0, y0: y0, x1: x1, y1: y1 };
  };
  // Every block of ink (a line, a diagram) is recorded so tests can prove nothing overlaps.
  const blocks = [];
  const recordBlock = (kind, box, stepIdx, label) => {
    if (!box) return;
    blocks.push({ kind: kind, step: stepIdx, page: pageIndex, x0: box.x0, y0: box.y0, x1: box.x1, y1: box.y1, text: label || "" });
  };
  const placeBlock = (draw) => {
    // draw(top) -> declared bottom. Returns { bottom, box } after flipping the page if needed.
    let sn = snapshot();
    let declared = draw();
    let box = inkBoxSince(sn);
    let bottom = Math.max(declared || 0, box ? box.y1 : 0);
    if (bottom > pageFloor() && !atPageTop()) {
      rollback(sn);
      openFreshPage();
      sn = snapshot();
      declared = draw();
      box = inkBoxSince(sn);
      bottom = Math.max(declared || 0, box ? box.y1 : 0);
    }
    return { bottom: bottom, box: box, sn: sn };
  };
  const diagramNeed = (d) => {
    if (!d || !d.type || d.keep_cursor) return 0;
    const t = d.type;
    if (t === "sketch") return Math.min(520, (d.box && d.box[3]) || 420);
    if (t === "flow" || t === "process") return 90 + Math.ceil(((d.boxes || []).length || 3) / 3) * 84;
    if (t === "tree") return 70 + ((d.levels || []).length || 2) * 95;
    if (t === "fraction_bars" || t === "fraction_bar" || t === "bars" || t === "number_line" || t === "timeline") return 180;
    if (t === "area" || t === "table") return 250;
    if (t === "solve") {
      const n = (d.rows || []).length, u0 = Number(d.from) || 0, u1 = d.upto != null ? Math.min(Number(d.upto), 2 * n - 1) : 2 * n - 1;
      // A first guess only (placeBlock measures the real ink and flips if it truly doesn't fit): a high guess
      // flipped "Your turn" working away from its heading by a few units.
      return 20 + Math.max(1, Math.ceil((u1 - u0) / 2)) * 92;
    }
    if (t === "column") return 40 + (3 + ((d.partials || []).length)) * 80;
    if (t === "graph") return 360;
    if (t === "labeled_diagram") return 320;
    if (t === "cycle" || t === "geometry" || t === "molecule" || t === "axes_curve") return 300;
    return 180;
  };

  // ---- Margin notes that point at exactly what they explain (preview) ----
  const matchKey = (str) => String(str || "").replace(/[_*~=]{1,2}/g, "").replace(/->/g, "→").replace(/\s+/g, "").toLowerCase();
  const findTarget = (glyphs, target) => {
    // The target's letters, made the same way the line's were, matched in order; null when the words are not there.
    const want = toAtoms(parseCues(String(target || ""))).filter((a) => a.g !== " " && String(a.g).charAt(0) !== "\u0001").map((a) => String(a.g).toLowerCase());
    if (!want.length || !glyphs.length) return null;
    const have = glyphs.map((gl) => String(gl.g).toLowerCase());
    for (let i = 0; i + want.length <= have.length; i++) {
      let ok = true;
      for (let k = 0; k < want.length && ok; k++) ok = have[i + k] === want[k];
      if (!ok) continue;
      const part = glyphs.slice(i, i + want.length);
      if (part.some((gl) => gl.li !== part[0].li)) continue;  // split across two rows: no single place to point at
      return {
        x0: Math.min.apply(null, part.map((gl) => gl.x0)), x1: Math.max.apply(null, part.map((gl) => gl.x1)),
        top: Math.min.apply(null, part.map((gl) => gl.top)), bot: Math.max.apply(null, part.map((gl) => gl.bot)),
        base: part[0].base, li: part[0].li, last: i + want.length === glyphs.length,
      };
    }
    return null;
  };
  const drawBrace = (x, y0, y1, marker) => {
    // A hand-drawn } from y0 to y1: rounded ends, a straight run, and a small point in the middle.
    const w = 9, mid = (y0 + y1) / 2, r = Math.min(10, (y1 - y0) / 6);
    const q = (p0, p1, p2, n, out) => { for (let i = 1; i <= n; i++) { const t = i / n, u = 1 - t; out.push([u * u * p0[0] + 2 * u * t * p1[0] + t * t * p2[0], u * u * p0[1] + 2 * u * t * p1[1] + t * t * p2[1]]); } };
    const half = (ya, sgn) => {
      const pts = [[x, ya]];
      q([x, ya], [x + w, ya], [x + w, ya + sgn * r], 5, pts);
      pts.push([x + w, mid - sgn * r]);
      q([x + w, mid - sgn * r], [x + w, mid], [x + w * 2, mid], 5, pts);
      return pts;
    };
    poly(half(y0, 1), { kind: 1, w: 2.3, wob: 0.35, pre: 0.2, v: 560, marker: marker });
    poly(half(y1, -1), { kind: 1, w: 2.3, wob: 0.35, pre: 0.01, v: 560, marker: marker });
    return x + w * 2;
  };

  // Circles pointing at parts of a picture already drawn are rubbed out when the tutor moves on, so only the
  // parts being talked about now are circled.
  const pointCircles = (sn, box) => {
    if (!box) return;
    const ids = [];
    for (let k = sn.n; k < strokes.length; k++) ids.push(k);
    if (ids.length) pendingErase.push({ idx: ids, x0: box.x0, y0: box.y0, x1: box.x1, y1: box.y1 });
  };
  let lastInkBottom = null;
  (steps || []).forEach((st, idx) => {
    if (st && st.new_page && !(idx === 0 && atPageTop() && pageIndex === 0 && !lastWrittenNorm)) {
      // A new answer / explicit break flips. Don't insert a blank page before the first stroke, and don't
      // turn a page that is still mostly empty: fill a page before starting the next one (pages were often
      // a third full because every section asked for a fresh page).
      const used = (cursorY - pageIndex * PAGE_H) / PAGE_H;
      const firstOfAnswer = idx === 0;
      if (!(pageIndex === 0 && atPageTop() && idx === 0) && (!V2 || firstOfAnswer || used > 0.55)) openFreshPage();
    }
    // Steps continue on the next ruled line (like the notebook demos). An optional
    // stepGap >= 1 skips whole rules; fractional gaps would push baselines off the lines.
    if (idx > 0 && !(st && st.new_page)) {
      const hasInk =
        (Array.isArray(st && st.lines) && st.lines.length) ||
        (st && st.diagram) ||
        (st && st.notebook_sketch);
      if (hasInk && stepGapMul >= 1) cursorY += pitch * Math.floor(stepGapMul);
    }
    cursorY = onRule(cursorY);
    const stepStart = cur;
    stepCap((st && (st.say || st.cap)) || "", idx === 0 ? 0.35 : 0.75);
    // The tutor moves on: last step's margin gloss is rubbed out first (pencil flipped to its eraser).
    if (pendingErase.length && st && ((Array.isArray(st.lines) && st.lines.length) || st.diagram || st.gloss)) {
      const e0 = cur;
      cur += 0.6;
      pendingErase.forEach((pe) => {
        erases.push({ t0: e0, t1: cur, x0: pe.x0, y0: pe.y0, x1: pe.x1, y1: pe.y1, idx: pe.idx });
        pe.idx.forEach((k) => { if (strokes[k]) strokes[k].gone = cur; });
      });
      pendingErase = [];
    }
    const glossTarget = (to) => {
      if (!to) return null;
      for (let q = glyphPool.length - 1; q >= 0; q--) {
        if (glyphPool[q].page !== pageIndex) continue;
        const hit = findTarget(glyphPool[q].glyphs, to);
        if (hit) return hit;
      }
      return null;
    };
    const drawGloss = (g) => {
      const label = String(g.text || "").trim();
      if (!label && !(Array.isArray(g.parts) && g.parts.length)) return;
      const noteS = (pitch / 11.4) * 0.62;
      const tgt = glossTarget(g.to);
      const cut = label.indexOf(": ");
      const two = cut > 0 ? [label.slice(0, cut + 1), label.slice(cut + 2)] : [label];
      const w1 = labelWidthOf(label, noteS) + 10;
      const w2 = Math.max.apply(null, two.map((l) => labelWidthOf(l, noteS))) + 10;
      // Never on top of anything: a spot is used only if no ink is there (ink still to come in this step goes
      // below the row, so the spots sit on or above the row).
      const boxes = [];
      const pageTop = pageIndex * PAGE_H, pageBot = pageTop + PAGE_H;
      for (let k = 0; k < strokes.length; k++) {
        const sk = strokes[k];
        if (sk.gone != null) continue;
        let y0 = Infinity, y1 = -Infinity, x0 = Infinity, x1 = -Infinity;
        for (let j = 0; j < sk.y.length; j++) { if (sk.y[j] < y0) y0 = sk.y[j]; if (sk.y[j] > y1) y1 = sk.y[j]; if (sk.x[j] < x0) x0 = sk.x[j]; if (sk.x[j] > x1) x1 = sk.x[j]; }
        if (y1 >= pageTop && y0 <= pageBot) boxes.push([x0, y0, x1, y1]);
      }
      const free = (x0, y0, x1, y1) => x1 <= maxX + 4 && x0 >= marginX + 4 && y0 >= pageTop + 60 &&
        !boxes.some((bx) => bx[0] < x1 + 10 && bx[2] > x0 - 10 && bx[1] < y1 + 10 && bx[3] > y0 - 10);
      const H1 = 7 * noteS, D1 = 2.2 * noteS;  // a note line's height above / below its baseline
      if (Array.isArray(g.parts) && g.parts.length) {
        // Labels under the parts of a formula or equation (coefficient / variable / constant; F: force ...),
        // each with a short arrow up to its symbol.
        const tg = g.parts.map((pt) => ({ pt: pt, b: g.glyphs ? findTarget(g.glyphs, pt.to) : glossTarget(pt.to) })).filter((q) => q.b);
        if (tg.length < 2) return;
        tg.sort((a, b) => a.b.x0 - b.b.x0);
        const rowBot = Math.max.apply(null, tg.map((q) => q.b.bot));
        // Each label starts centred under its symbol; overlapping neighbours are pushed apart evenly (not all to
        // the right), so every label stays as close to its symbol as it can and the leaders stay short.
        const placed = tg.map((q) => {
          const w = labelWidthOf(q.pt.text, noteS) + 6;
          const cx = (q.b.x0 + q.b.x1) / 2;
          return { x: cx - w / 2, w: w, cx: cx, top: q.b.bot, text: q.pt.text };
        });
        const GAP = 16;
        for (let it = 0; it < 40; it++) {
          let moved = false;
          for (let k = 1; k < placed.length; k++) {
            const a = placed[k - 1], b = placed[k], ov = a.x + a.w + GAP - b.x;
            if (ov > 0.5) { a.x -= ov / 2; b.x += ov / 2; moved = true; }
          }
          const lo = marginX + 8 - placed[0].x, last = placed[placed.length - 1], hi = last.x + last.w - (maxX + 4);
          if (lo > 0) { placed.forEach((pl) => { pl.x += lo; }); moved = true; }
          else if (hi > 0) { placed.forEach((pl) => { pl.x -= hi; }); moved = true; }
          if (!moved) break;
        }
        const prevRight = placed[placed.length - 1].x + placed[placed.length - 1].w;
        if (placed[0].x < marginX + 7) return;  // too many labels for the width: no labels
        // Deep enough under the line that each leader rises steeply to its symbol instead of running sideways.
        const spread = Math.max.apply(null, placed.map((pl) => Math.abs(pl.x + pl.w / 2 - pl.cx)));
        let ly = null;
        for (const dy of spread > 40 ? [1.35, 1.7] : [0.95, 1.3]) {
          const yy = rowBot + pitch * dy;
          if (placed.every((pl) => free(pl.x, yy - H1, pl.x + pl.w, yy + D1))) { ly = yy; break; }
        }
        if (ly == null || prevRight > maxX + 4) return;  // no clean room under the line: no labels
        const sn2 = snapshot();
        speedMul = 4;
        placed.forEach((pl) => {
          // Leave the label from the point nearest its symbol, so the leader is as short and upright as it can be.
          const sx = Math.max(pl.x + 10, Math.min(pl.x + pl.w - 10, pl.cx));
          arrow(sx, ly - H1 - 3, pl.cx, pl.top + 5, 0, { head: 6, kind: 1, w: 1.6, marker: "teal" });
          text(pl.text, pl.x, ly, noteS, { align: "left", maxX: maxX, fit: true, minSize: 2.4, marker: "teal" });
        });
        speedMul = 1;
        const box2 = inkBoxSince(sn2);
        if (!box2) return;
        const ids = [];
        for (let k = sn2.n; k < strokes.length; k++) ids.push(k);
        pendingErase.push({ idx: ids, x0: box2.x0, y0: box2.y0, x1: box2.x1, y1: box2.y1 });
        inkTimes.push({ step: idx, kind: "gloss", text: "parts", t0: sn2.cur, t1: cur });
        return;
      }
      let spot = null;
      if (tgt) {
        let rowRight = tgt.x1;
        glyphPool.forEach((gp) => {
          if (gp.page !== pageIndex) return;
          gp.glyphs.forEach((gl) => { if (Math.abs(gl.base - tgt.base) < pitch * 0.3) rowRight = Math.max(rowRight, gl.x1); });
        });
        const b = tgt.base, x = rowRight + 56, lh = pitch * 0.42;
        const cands = [
          { lines: [label], ys: [b], w: w1 },
          { lines: two, ys: [b - lh, b], w: w2 },
          { lines: two, ys: [b - 2 * lh, b - lh], w: w2 },
        ];
        for (const c of cands) {
          if (c.lines.length !== c.ys.length) continue;
          if (free(x, c.ys[0] - H1, x + c.w, c.ys[c.ys.length - 1] + D1)) { spot = Object.assign({ x: x }, c); break; }
        }
      } else {
        const y = Math.max(pageTop + 90, cursorY - pitch * 1.2);
        const x = maxX - w2;
        if (two.length === 2 && free(x, y - pitch * 0.42 - H1, x + w2, y + D1)) spot = { x: x, lines: two, ys: [y - pitch * 0.42, y], w: w2 };
      }
      if (!spot) return;  // no clean room for it: better no note than a crowded board
      const sn = snapshot();
      speedMul = 4;  // a quick margin note: written briskly, like a teacher's aside
      if (tgt) {
        const cx = (tgt.x0 + tgt.x1) / 2, cy = (tgt.top + tgt.bot) / 2;
        ellipse(cx, cy, (tgt.x1 - tgt.x0) / 2 + 9, (tgt.bot - tgt.top) / 2 + 7, { kind: 0, w: 1.8, wob: 0.8, pre: 0.05, marker: "teal" });
      }
      spot.lines.forEach((l, q) => text(l, spot.x, spot.ys[q], noteS, { align: "left", maxX: maxX, fit: true, minSize: 2.4, marker: "teal" }));
      if (tgt) {
        const cx = (tgt.x0 + tgt.x1) / 2;
        arrow(spot.x - 8, spot.ys[0] - H1 * 0.55, cx + 6, tgt.top - 10, -0.42, { head: 8, kind: 1, w: 1.9, marker: "teal" });
      }
      speedMul = 1;
      const box = inkBoxSince(sn);
      if (!box) return;
      const idxs = [];
      for (let k = sn.n; k < strokes.length; k++) idxs.push(k);
      pendingErase.push({ idx: idxs, x0: box.x0, y0: box.y0, x1: box.x1, y1: box.y1 });
      inkTimes.push({ step: idx, kind: "gloss", text: label, t0: sn.cur, t1: cur });
    };
    // A gloss about something already on the board goes down first (the tutor says the word early); one
    // about this step's own writing goes down after it.
    const glossLater = [];
    if (st && st.gloss && (st.gloss.text || st.gloss.parts)) {
      if (st.gloss.to && glossTarget(st.gloss.to)) drawGloss(st.gloss);
      else glossLater.push(st.gloss);
    }
    const stepMarker = normalizeMarker(st && st.color);
    const drawMode = String((st && (st.draw || st.draw_mode)) || "draw_vector").toLowerCase().replace(/-/g, "_");
    const figSketch = !!(st && st.diagram && st.diagram.type === "figure" && st.diagram.sketch_key);
    if (figSketch && st.notebook_sketch && Array.isArray(st.notebook_sketch.strokes)) sketchPayloads[st.diagram.sketch_key] = st.notebook_sketch;
    // A notebook sketch laid out as a figure goes through the measured figure path below (fit, page flip,
    // overlap records); the legacy fixed-box path is only for older steps.
    const isNotebook = !figSketch && (drawMode === "draw_notebook_sketch" || (st && st.notebook_sketch && st.notebook_sketch.strokes));
    // Sketch-only / layered: notebook base FIRST (ink→color), then vector overlays.
    // Leave room for the floating tutor PiP (bottom-right) — keep sketch box left/center.
    if (isNotebook && st.notebook_sketch) {
      const nbBox = (st.diagram && Array.isArray(st.diagram.box) && st.diagram.box.length >= 4)
        ? placeSketchBox(st.diagram, cursorY)
        : placeSketchBox({ box: (st.notebook_sketch && st.notebook_sketch.box) || [100, 60, 920, 500] }, cursorY);
      // Clamp width so callouts + mascot PiP are not clipped on the right edge.
      if (nbBox[0] + nbBox[2] > Wlocal - 160) nbBox[2] = Math.max(420, Wlocal - 160 - nbBox[0]);
      playNotebookSketch(nbBox, st.notebook_sketch);
      const hasLines = Array.isArray(st.lines) && st.lines.length > 0;
      // If this step also writes lines, park the cursor BELOW the sketch so ink does not
      // cross through the diagram (thick diagonals landing on equations).
      // Sketch-only steps still keep the old tight follow-on for overlays.
      cursorY = Math.max(
        cursorY,
        hasLines ? nbBox[1] + nbBox[3] + pitch * 0.55 : nbBox[1] + nbBox[3] * 0.15
      );
      contentBottom = Math.max(contentBottom, nbBox[1] + nbBox[3]);
      lastWasEquation = false;
    }
    const stepLines = (st && st.lines) || [];
    // A small figure goes on the left with the step's equations beside it (a free-body diagram next to ΣF = ma),
    // instead of the equations above and the figure below.
    let lineX = marginX, besideBottom = null, besideSkip = -1;
    const BESIDE = { figure: 1, geometry: 1, molecule: 1, axes_curve: 1 };
    // Story pictures (cards, a loop, side by side, a chain, a machine) are made to be read across the page.
    const STORY = { cards: 1, loop: 1, versus: 1, chain: 1, machine: 1, timeline_story: 1 };
    const sd = st && st.diagram;
    if (V2 && sd && BESIDE[sd.type] && !(sd.type === "figure" && STORY[sd.kind]) && !sd.keep_cursor && !sd.id && !sd.anchor && !isNotebook &&
        stepLines.filter((l) => !/^_[^_].*_$/.test(String((l && typeof l === "object" ? l.text : l) || "").trim())).length >= 1 &&
        stepLines.length <= 4 && !(st && st.brace)) {
      const colW = (maxX - marginX) * 0.42;
      const drawBeside = () => {
        const sn = snapshot();
        const top = Math.max(pageIndex * PAGE_H + 70, cursorY - pitch * 0.45);
        drawDiagram(sd, top, stepMarker);
        const box = inkBoxSince(sn);
        if (!box) { rollback(sn); return null; }
        const f = Math.min(1, colW / Math.max(1, box.x1 - box.x0));
        if (f < 0.45) { rollback(sn); return null; }
        for (let i = sn.n; i < strokes.length; i++) {
          const k = strokes[i];
          for (let j = 0; j < k.x.length; j++) { k.x[j] = marginX + (k.x[j] - box.x0) * f; k.y[j] = top + (k.y[j] - box.y0) * f; }
        }
        const mv = (p) => [marginX + (p[0] - box.x0) * f, top + (p[1] - box.y0) * f];
        for (let i = sn.w; i < washes.length; i++) {
          // colour fills move with the drawing: outline, box and every brush swipe
          const wsh = washes[i];
          wsh.pts = wsh.pts.map(mv);
          if (wsh.box) { const p0 = mv([wsh.box[0], wsh.box[1]]); wsh.box = [p0[0], p0[1], wsh.box[2] * f, wsh.box[3] * f]; }
          (wsh.swipes || []).forEach((sw) => { sw.a = mv(sw.a); sw.b = mv(sw.b); sw.c = mv(sw.c); if (sw.hw != null) sw.hw *= f; });
        }
        return { sn: sn, top: top, bottom: top + (box.y1 - box.y0) * f, right: marginX + (box.x1 - box.x0) * f };
      };
      const h0 = stepLines[0];
      const h0t = String((h0 && typeof h0 === "object" ? h0.text : h0) || "").trim();
      if (/^_[^_].*_$/.test(h0t)) {
        // The step's title stays full width above the figure.
        if (lastWrittenNorm && !atPageTop()) cursorY += pitch;
        cursorY = onRule(cursorY);
        ensureRoom(pitch);
        const ph = placeBlock(() => { text(h0t, marginX, cursorY, pitch / 11.4, { wrap: true, step: pitch, maxX: maxX, marker: stepMarker }); return cursorY; });
        recordBlock("line", ph.box, idx, h0t);
        cursorY = Math.max(cursorY + pitch, onRule(ph.bottom + pitch * 0.6));
        lastWrittenNorm = normalizeBoardLine(h0t);
        besideSkip = 0;
      }
      let fig = drawBeside();
      if (fig && fig.bottom > pageFloor() && !atPageTop()) { rollback(fig.sn); openFreshPage(); fig = drawBeside(); }
      if (fig && fig.bottom <= pageFloor()) {
        recordBlock("diagram", inkBoxSince(fig.sn), idx, sd.type === "figure" ? (sd.kind || "figure") : sd.type);
        lineX = fig.right + 80;  // clear air between the picture's labels and the writing
        besideBottom = fig.bottom;
        cursorY = onRule(fig.top + pitch * 0.9);
        lastDiagramKey = JSON.stringify(sd);
      } else if (fig) rollback(fig.sn);
    }
    const brace = V2 && st && st.brace && st.brace.note && st.brace.last > st.brace.first && st.brace.last < stepLines.length ? st.brace : null;
    const braceS = (pitch / 11.4) * 0.66;
    const braceW = brace ? Math.min((maxX - marginX) * 0.4, labelWidthOf(brace.note, braceS) + 10) : 0;
    const lineBoxes = {};
    ((st && st.lines) || []).forEach((line, lineIdx) => {
      if (lineIdx === besideSkip) return;  // the title, already written above the figure
      let textStr = "";
      let lineMarker = stepMarker;
      let note = "", noteMarker = "orange", check = false, noteTo = "", lead = "";
      if (typeof line === "string") {
        textStr = line;
      } else if (line && typeof line === "object") {
        textStr = String(line.text || line.line || line.content || "");
        lineMarker = normalizeMarker(line.color) || stepMarker;
        note = String(line.note || "").trim();
        noteMarker = normalizeMarker(line.note_color) || "orange";
        check = !!line.check;
        noteTo = V2 ? String(line.note_to || "").trim() : "";
        lead = V2 ? String(line.lead || "").trim() : "";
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
      // A heading mid-page gets one empty rule above it.
      // Only a real heading (the short first line of a step) gets the gap: underlined key terms and
      // sentences used to each add an empty rule, which left pages a third full.
      const heading = /^_[^_].*_$/.test(textStr) && (!V2 || (lineIdx === 0 && textStr.length <= 36));
      if (heading && lastWrittenNorm && !atPageTop()) cursorY += pitch;
      const dHead = st && st.diagram;
      const nLines = ((st && st.lines) || []).length;
      if (lineIdx === 0 && V2 && !atPageTop() && nLines <= 3 && dHead && !dHead.keep_cursor && !dHead.anchor && !dHead.delta) {
        // Keep a step's opening lines with the picture under them. Measure the real picture (draw, look, undo); if
        // it won't fit under the lines here but lines + picture fit on a fresh page, turn the page first (a
        // "Summary" title was left alone at the foot of a page with its table on the next).
        const sn = snapshot();
        const top0 = onRule(cursorY) + pitch * (nLines - 1 + 0.55);
        let h = 0;
        try {
          const declared = drawDiagram(dHead, top0, stepMarker);
          const box = inkBoxSince(sn);
          h = Math.max(declared || 0, box ? box.y1 : 0) - top0;
        } catch (_) { h = 0; }
        rollback(sn);
        const usable = pageFloor() - (pageIndex * PAGE_H + topY0);
        // On a fresh page the lines start at the top rule and the picture just under them (same spacing as here).
        // A drawn figure a little too tall for that may shrink (to 85%) so it still goes with its heading.
        const room = usable - pitch * (nLines - 0.45);
        if (h > 0 && top0 + h > pageFloor()) {
          if (h <= room) openFreshPage();
          else if (dHead.type === "figure" && { cards: 1, loop: 1, versus: 1, chain: 1, machine: 1, timeline_story: 1 }[dHead.kind] && h * 0.85 <= room) { dHead._fit = room / h; openFreshPage(); }
        }
      }
      // A stacked fraction is taller than a line of writing: give it room above and below.
      const tallMath = MATH_V2.on && /(\d|\))\s*\/\s*(\d|\()|=.*\b[a-z]\s*\/\s*[a-z]\b/i.test(textStr);
      if (tallMath && lastWrittenNorm && !atPageTop()) cursorY += pitch * 0.5;
      cursorY = onRule(cursorY);
      // A ring, bracket or note below the line above reaches into this rule: write one rule lower.
      const ringHere = /(^|[\s(])\*[^*\s][^*]*\*/.test(textStr);  // this line gets a ring too: its top reaches higher
      if (V2 && lastInkBottom != null && cursorY - pitch * (ringHere ? 0.98 : 0.6) < lastInkBottom + 3) cursorY += pitch;
      ensureRoom(pitch);
      let res = null;
      const inBrace = !!(brace && lineIdx >= brace.first && lineIdx <= brace.last);
      if (inBrace) note = "";  // one brace note for the group instead of a note per line
      // Where a note goes: beside the line (about the whole line, or about its last words), or on the
      // rule below with a bracket under the words it explains (about something in the middle).
      const noteBelow = V2 && !!note && !!noteTo && !matchKey(textStr).endsWith(matchKey(noteTo)) && matchKey(textStr).indexOf(matchKey(noteTo)) >= 0;
      let extraRow = false;
      const chain = V2 && /-\([^()]{1,28}\)->/.test(textStr) ? textStr.split(/-\(([^()]{1,28})\)->/) : null;
      const tLine0 = cur;
      let lineGlyphs = null;
      const placed = V2 && chain ? placeBlock(() => {
        // A chain with the operation written ON each arrow: grams -(÷ molar mass)-> moles.
        let s1 = pitch / 11.4;
        const segs = chain.filter((_, k) => k % 2 === 0).map((t) => t.trim());
        const labs = chain.filter((_, k) => k % 2 === 1).map((t) => t.trim());
        const arrowW = (ls) => labs.map((l) => Math.max(64, labelWidthOf(l, ls) + 26));
        const total = (sz) => segs.reduce((a, t) => a + labelWidthOf(t, sz), 0) + arrowW(sz * 0.62).reduce((a, w) => a + w + 26, 0);
        const room = maxX - lineX - 10;
        if (total(s1) > room) s1 = Math.max(s1 * 0.6, s1 * room / total(s1));
        const ls = s1 * 0.62, aws = arrowW(ls), ay = cursorY - 3.3 * s1;
        let x = lineX;
        res = { lines: 1, x1: lineX };
        segs.forEach((t, k) => {
          if (t) { const r = text(t, x, cursorY, s1, { marker: lineMarker }); x = r.x1; }
          if (k < labs.length) {
            const x0 = x + 12, x1 = x0 + aws[k];
            arrow(x0, ay, x1, ay, 0.02, { head: 10, kind: 0, w: 2.2, marker: lineMarker });
            text(labs[k], (x0 + x1) / 2, ay - 13, ls, { align: "center", maxW: aws[k] + 20, marker: "orange" });
            x = x1 + 14;
          }
        });
        res.x1 = x;
        return cursorY;
      }) : V2 ? placeBlock(() => {
        extraRow = false;
        const s1 = pitch / 11.4, noteS = s1 * 0.66;
        const side = note ? "← " + note : "";  // a side note points back at its line with a short ←, like card 1
        const noteW = note ? Math.min((maxX - marginX) * 0.42, labelWidthOf(noteBelow ? note : side, noteS) + 10) : 0;
        let reserve = inBrace ? braceW + 64 : (note && !noteBelow ? noteW + 30 : 0);
        // No room for the line and its note side by side: the note goes on the next rule as "↳ note".
        const noteUnder = !!(note && !noteBelow && !inBrace && labelWidthOf(textStr, s1) > maxX - lineX - reserve - (check ? 64 : 0));
        if (noteUnder) reserve = 0;
        const glyphs = (lineGlyphs = []);
        res = text(textStr, lineX, cursorY, s1, {
          wrap: !eq, step: pitch, maxX: maxX - reserve - (check ? 64 : 0), marker: lineMarker, maxLines: eq ? 1 : 3, glyphs: glyphs,
        });
        const lastBase = cursorY + (res.lines - 1) * pitch;
        let endX = res.x1;
        if (lead) text(lead, lineX - 18, cursorY, s1 * 0.8, { align: "right", minX: 12, marker: "orange" });
        if (check) {
          const cx = res.x1 + 26, cy = lastBase - 0.25 * pitch;
          poly([[cx, cy], [cx + 12, cy + 14], [cx + 34, cy - 20]], { kind: 0, w: 3, wob: 0.3, pre: 0.15, v: 520, marker: "green" });
          endX = cx + 34;
        }
        if (!note) return lastBase;
        const tgt = noteTo ? findTarget(glyphs, noteTo) : null;
        if (noteBelow && tgt) {
          // Bracket under the exact words (below every descender on the line, so it never touches a letter),
          // the note on the next rule, and an arrow from the note that stops short of the bracket.
          const rowBot = Math.max.apply(null, glyphs.filter((gl) => gl.li === tgt.li).map((gl) => gl.bot));
          const yb = Math.max(tgt.bot, rowBot) + 5;
          poly([[tgt.x0, yb], [tgt.x0 + 4, yb + 5], [tgt.x1 - 4, yb + 5], [tgt.x1, yb]], { kind: 1, w: 2.2, wob: 0.3, pre: 0.15, v: 520, marker: noteMarker });
          const cx = (tgt.x0 + tgt.x1) / 2;
          const nb = tgt.base + pitch;
          const midY = nb - 3.4 * noteS;
          let nx;
          if (noteW <= (tgt.x1 - tgt.x0) + 70 && cx - noteW / 2 >= marginX - 10 && cx + noteW / 2 <= maxX) {
            nx = cx - noteW / 2;  // short note: written straight under its bracket, no arrow needed
          } else if (tgt.x1 + 46 + noteW <= maxX) {
            nx = tgt.x1 + 46;  // beside the bracket's right end, an arrow back to it
            arrow(nx - 10, midY, tgt.x1 + 2, yb + 9, 0.18, { head: 9, kind: 1, w: 2.1, marker: noteMarker });
          } else if (tgt.x0 - 46 - noteW >= marginX - 10) {
            nx = tgt.x0 - 46 - noteW;  // or beside its left end
            arrow(nx + noteW + 10, midY, tgt.x0 - 2, yb + 9, -0.18, { head: 9, kind: 1, w: 2.1, marker: noteMarker });
          } else {
            nx = Math.max(lineX, Math.min(maxX - noteW, cx - noteW / 2));
          }
          text(note, nx, nb, noteS, { align: "left", maxX: maxX, fit: true, minSize: 2.4, marker: noteMarker });
          extraRow = true;
          return Math.max(lastBase, nb);
        }
        if (noteUnder) {
          text("↳ " + note, lineX + 24, lastBase + pitch, noteS, { align: "left", maxX: maxX, fit: true, minSize: 2.4, marker: noteMarker });
          extraRow = true;
          return lastBase + pitch;
        }
        // Beside the line: a short ← that stops just after the line's last letter (or the check mark), then the note.
        const ax1 = (tgt && tgt.last && !check ? tgt.x1 : endX) + 12, ay = lastBase - 3.4 * noteS;
        arrow(ax1 + 30, ay, ax1, ay, 0, { head: 8, kind: 1, w: 2.1, marker: noteMarker });
        text(note, ax1 + 40, lastBase, noteS, { align: "left", maxX: maxX, fit: true, minSize: 2.4, marker: noteMarker });
        return lastBase;
      }) : placeBlock(() => {
        // Leave room on the right for a margin note (like the demos' "outside = sin").
        const noteS = (pitch / 11.4) * 0.66;
        const noteW = note ? Math.min((maxX - marginX) * 0.42, labelWidthOf(note, noteS) + 10) : 0;
        res = text(textStr, marginX, cursorY, pitch / 11.4, {
          wrap: !eq,
          step: pitch,
          maxX: (note ? maxX - noteW - 40 : maxX) - (check ? 64 : 0),
          marker: lineMarker,
          maxLines: eq ? 1 : 3,
        });
        const lastBase = cursorY + (res.lines - 1) * pitch;
        let endX = res.x1;
        if (check) {
          const cx = res.x1 + 26, cy = lastBase - 0.25 * pitch;
          poly([[cx, cy], [cx + 12, cy + 14], [cx + 34, cy - 20]], { kind: 0, w: 3, wob: 0.3, pre: 0.15, v: 520, marker: "green" });
          endX = cx + 34;
        }
        if (note) {
          const nx = Math.max(endX + 36, maxX - noteW);
          text(note, nx, cursorY - 6, noteS, { align: "left", maxX: maxX, fit: true, minSize: 2.4, marker: noteMarker });
        }
        return lastBase;
      });
      recordBlock("line", placed.box, idx, textStr);
      layout.push(Object.assign({ kind: "line", text: textStr }, placed.box || {}));
      inkTimes.push({ step: idx, kind: "line", text: textStr, t0: tLine0, t1: cur });
      if (lineGlyphs && lineGlyphs.length) glyphPool.push({ page: pageIndex, glyphs: lineGlyphs });
      if (line && typeof line === "object" && Array.isArray(line.parts) && line.parts.length >= 2 && lineGlyphs && lineGlyphs.length) {
        // Labelled right after the formula is written, like a teacher; if more writing follows in this step it
        // goes below the labels (the labels are rubbed out when the tutor moves on).
        const before = pendingErase.length;
        drawGloss({ parts: line.parts, glyphs: lineGlyphs });
        if (pendingErase.length > before && (lineIdx < stepLines.length - 1 || (st && st.diagram))) {
          // Step past the labels (they sit one or two rows down) so the next line never lands on them.
          const eb = pendingErase[pendingErase.length - 1];
          cursorY += pitch;
          for (let g = 0; g < 3 && cursorY - pitch * 0.7 < eb.y1; g++) cursorY += pitch;
        }
      }
      if (placed.box) lineBoxes[lineIdx] = { x1: res.x1, y0: placed.box.y0, y1: placed.box.y1, page: pageIndex };
      lastInkBottom = placed.box ? placed.box.y1 : null;
      cursorY += Math.max(pitch, res.lines * pitch) + (tallMath ? pitch * 0.5 : 0) + (extraRow ? pitch : 0);
      lastWrittenNorm = norm;
      lastWasEquation = eq;
    });
    if (besideBottom != null) cursorY = Math.max(cursorY, onRule(besideBottom + pitch * 0.8));
    if (brace) {
      const a = lineBoxes[brace.first], b = lineBoxes[brace.last];
      if (a && b && a.page === b.page && a.page === pageIndex && b.y1 - a.y0 > pitch * 0.8) {
        let xr = 0;
        for (let k = brace.first; k <= brace.last; k++) if (lineBoxes[k]) xr = Math.max(xr, lineBoxes[k].x1);
        const sn = snapshot();
        const tipX = drawBrace(xr + 18, a.y0 - 2, b.y1 + 2, "teal");
        text(brace.note, tipX + 12, (a.y0 + b.y1) / 2 + 3.2 * braceS, braceS, { align: "left", maxX: maxX, fit: true, minSize: 2.4, marker: "teal" });
        recordBlock("note", inkBoxSince(sn), idx, brace.note);
      }
    }
    // Vector diagrams: primary for draw_vector; after notebook base, prefer callout overlays
    // (arrows/labels/lines) so filled shapes do not redraw on top of the traced sketch.
    if (st && st.diagram && besideBottom == null) {
      const tDia0 = cur;
      let diagram = st.diagram;
      if (isNotebook && st.notebook_sketch && diagram.type === "sketch" && Array.isArray(diagram.items)) {
        const overlayTypes = { arrow: 1, label: 1, line: 1, dashed: 1, dot: 1 };
        const overlays = diagram.items.filter((it) => it && overlayTypes[it.t]);
        diagram = Object.assign({}, diagram, { items: overlays.length ? overlays : diagram.items });
      }
      const dKey = JSON.stringify(diagram);
      if (dKey && dKey === lastDiagramKey) {
        // Same diagram already inked on this page (interrupted rebuilds used to write it twice).
      } else {
        lastDiagramKey = dKey;
        if (diagram.type === "figure" && diagram.anchor && Array.isArray(diagram.full) &&
            !(figAnchors[diagram.anchor] && figAnchors[diagram.anchor].page === pageIndex)) {
          // The first part of this drawing is on an earlier page: redraw it whole here. Circles pointing at parts
          // of it are drawn after it, so they can be rubbed out when the tutor moves on.
          const hl = diagram.pointing && Array.isArray(diagram.delta) ? diagram.delta : null;
          diagram = Object.assign({}, diagram, { items: hl ? diagram.full.slice(0, diagram.full.length - hl.length) : diagram.full,
            id: diagram.anchor, anchor: null, delta: null, _then: hl });
        }
        const anchorT = diagram.type === "figure" && diagram.anchor ? figAnchors[diagram.anchor] : null;
        let solvePart = null;
        if (diagram.type === "solve" && Array.isArray(diagram.rows) && (diagram.id || diagram.anchor)) {
          // A worked problem written over several steps. Each part goes right under the part before it when
          // nothing else was written in between on this page; otherwise the problem picks up again from its
          // last line (rewritten, as a person would) wherever the pen is now.
          const sa = diagram.anchor ? solveAnchors[diagram.anchor] : null;
          const off = sa ? sa.offset : 0;
          const from = Number(diagram.from) || 0;
          const local = (o) => diagram.rows.slice(o).map((r, k) => (k === 0 ? { eq: r.eq } : r));
          if (sa && sa.page === pageIndex && sa.blocks === blocks.length) {
            const sn = snapshot();
            const part = Object.assign({}, diagram, { rows: local(off), from: from - 2 * off, upto: diagram.upto != null ? diagram.upto - 2 * off : null });
            const bottom = drawDiagram(part, sa.top, stepMarker);
            const box = inkBoxSince(sn);
            if (bottom <= pageFloor()) {
              solvePart = { bottom: bottom, box: box, sa: sa };
            } else {
              rollback(sn);
            }
          }
          if (!solvePart) {
            const o = diagram.anchor ? Math.max(0, Math.ceil(from / 2) - 1) : 0;
            // (the problem's last written line goes down again first, then the new moves)
            diagram = Object.assign({}, diagram, { rows: local(o), from: 0,
              upto: diagram.upto != null ? diagram.upto - 2 * o : null, _solveId: diagram.anchor || diagram.id, _off: o });
          }
        }
        if (solvePart) {
          let bk = null;
          for (let q = blocks.length - 1; q >= 0 && !bk; q--) if (blocks[q].kind === "diagram" && blocks[q].solve === solvePart.sa.id) bk = blocks[q];
          if (bk && solvePart.box) {
            bk.x0 = Math.min(bk.x0, solvePart.box.x0); bk.y0 = Math.min(bk.y0, solvePart.box.y0);
            bk.x1 = Math.max(bk.x1, solvePart.box.x1); bk.y1 = Math.max(bk.y1, solvePart.box.y1);
          }
          solvePart.sa.blocks = blocks.length;
          cursorY = onRule(Math.max(solvePart.bottom, solvePart.box ? solvePart.box.y1 : 0) + pitch * 0.8);
        } else if (anchorT && anchorT.page === pageIndex && Array.isArray(diagram.delta)) {
          // Progressive build: add the new parts onto the drawing already on this page.
          const sn = snapshot();
          drawFigureItems(diagram.delta, anchorT, { marker: stepMarker });
          const box = inkBoxSince(sn);
          if (diagram.pointing) pointCircles(sn, box);
          const parent = blocks.find((bk) => bk.kind === "diagram" && bk.anchor === diagram.anchor && bk.page === pageIndex);
          if (parent && box) {
            parent.x0 = Math.min(parent.x0, box.x0); parent.y0 = Math.min(parent.y0, box.y0);
            parent.x1 = Math.max(parent.x1, box.x1); parent.y1 = Math.max(parent.y1, box.y1);
          }
        } else if (diagram.keep_cursor) {
          // keep_cursor: margin notes / callouts placed at absolute board coords
          // must not push the next written line off the ruling.
          drawDiagram(diagram, cursorY, stepMarker);
        } else {
          ensureRoom(Math.min(diagramNeed(diagram), PAGE_H - topY0 - 60));
          // The diagram starts just under the previous line's descenders, not a full rule lower.
          const top = () => Math.max(pageIndex * PAGE_H + 70, cursorY - pitch * 0.45);
          let placed = null;
          // Only a heading on this page: shrink the picture (down to 72%: desktop text size on a phone) rather than flip and leave
          // the title alone above a blank page (a phone table missing the room by a few units).
          if (cursorY - pageIndex * PAGE_H < topY0 + pitch * 2.2 && pageIndex === Math.floor((cursorY - 1) / PAGE_H)) {
            for (const f of [1, 0.94, 0.88, 0.8, 0.72]) {
              const sn = snapshot();
              LS = LS0 * f;
              const declared = drawDiagram(diagram, top(), stepMarker);
              const box = inkBoxSince(sn);
              const bottom = Math.max(declared || 0, box ? box.y1 : 0);
              if (bottom <= pageFloor()) { placed = { bottom: bottom, box: box, sn: sn }; break; }
              rollback(sn);
            }
            LS = LS0;
          }
          if (!placed) placed = placeBlock(() => drawDiagram(diagram, top(), stepMarker));
          // Still taller than a whole page (big table on a phone): redraw it smaller.
          for (const f of [0.85, 0.72, 0.6, 0.5]) {
            if (placed.bottom <= pageFloor()) break;
            rollback(placed.sn);
            LS = Math.max(0.5, LS0 * f);
            placed = placeBlock(() => drawDiagram(diagram, top(), stepMarker));
          }
          LS = LS0;
          recordBlock("diagram", placed.box, idx, diagram.type === "figure" ? (diagram.kind || "figure") : diagram.type);
          if (diagram.type === "figure" && diagram.id) blocks[blocks.length - 1].anchor = diagram.id;
          if (diagram._then && figAnchors[diagram.id]) {
            const sn = snapshot();
            drawFigureItems(diagram._then, figAnchors[diagram.id], { marker: stepMarker });
            pointCircles(sn, inkBoxSince(sn));
          }
          if (diagram.type === "solve" && diagram._solveId) {
            solveAnchors[diagram._solveId] = { id: diagram._solveId, page: pageIndex, top: lastSolveTop, offset: diagram._off || 0, blocks: blocks.length };
            if (placed.box) blocks[blocks.length - 1].solve = diagram._solveId;
          }
          // Next baseline clears the real ink (labels can sit below the template's own bottom).
          cursorY = onRule(placed.bottom + pitch * 0.8);
        }
      }
      if (cur > tDia0) inkTimes.push({ step: idx, kind: "diagram", text: String(st.diagram.type || ""), t0: tDia0, t1: cur });
      lastWasEquation = false;
    }
    glossLater.forEach((g) => drawGloss(g));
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
      // A step that only talks (nothing to write) still gets its own moment on the timeline. With no length it
      // shared its start with the next step, so its "step" event never fired: the tutor skipped the sentence and
      // the pen raced on (heard as a glitch after a Quick Check).
      const os = outSteps[outSteps.length - 1];
      if (os.end - os.start < 0.25) { cur = os.start + 0.3; os.end = cur; }
    }
  });

  const pages = pageIndex + 1;
  // Extra pad so the last baseline + glyph extent is not clipped at the canvas floor.
  const contentHeight = Math.max(pages * PAGE_H, Math.ceil(contentBottom + Math.max(120, pitch * 2.2)));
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
    layout: layout,
    inkTimes: inkTimes,
    erases: erases,
    blocks: blocks,
    labelScale: LS0,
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
  ENGINES.push(E);
  const emit = (name, payload) => { (E.listeners[name] || []).forEach((fn) => { try { fn(payload); } catch (err) { console.error(err); } }); };
  const isCollapsedPhoneBoard = () => {
    try {
      if (typeof document === "undefined" || !document.body) return false;
      // Phone product board: chat docked (collapsed) or open as a bottom sheet over the board.
      const cl = document.body.classList;
      if (!cl.contains("lt-ob-chat-collapsed") && !cl.contains("lt-m-sheet")) return false;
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
    // Phones: 2x is visually crisp; 3x would repaint 2.25x the pixels every frame and slow every tap.
    const dpr = Math.min(cssW <= 700 ? 2 : 3, window.devicePixelRatio || 1);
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
      wrap.getAttribute("data-hero") === "1" &&
      wrap.clientHeight > 40 &&
      naturalH <= wrap.clientHeight + 1;
    // Collapsed phone used to stretch one bitmap across a page boundary (the seam).
    // Keep the bitmap at natural page height and let the product extend ruling below.
    // When the product gives the wrap a fixed height taller than the lesson, the bitmap
    // fills it: the paper ruling is one continuous phase (see drawPaper) so a tall sheet
    // has no seam. Auto-height wraps keep naturalH (no resize feedback loop).
    const fixedH = !!(wrap.style && (wrap.style.height || wrap.style.maxHeight));
    const fill = !phonePage && (wantFill || (fixedH && wrap.clientHeight > naturalH + 1));
    const cssH = fill ? Math.max(naturalH, wrap.clientHeight) : naturalH;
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
    // Only a step that had words counts as said: an empty placeholder step 0 (the board waiting for the lesson)
    // must not use up the real first step's turn to speak.
    if (step.narration || step.cap) (E.emittedSteps || (E.emittedSteps = Object.create(null)))[idx] = true;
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
    if (typeof step.page === "number" && E.pageOverride == null) scrollToPage(step.page, true);
  };
  /** Pause after a check-in step finishes writing (never skip when rate jumps ahead). */
  const pauseForCheckIn = (idx) => {
    const step = E.script.steps[idx] || {};
    if (!step.check_in || E.dismissedCheckIns[idx]) return false;
    E.stepIdx = idx;
    E.checkInPaused = true;
    E.playing = false;
    emit("playing", false);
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
        // A limit the pen has already passed only stops it where it is: the pen never jumps back.
        nextT = Math.max(prevT, E.stopAt);
        E.stopAt = -1;
        E.playing = false;
        // Pen waits for the narration queue. Emitting "playing" false pauses TTS and cuts Graham off.
      } else if (nextT >= E.script.total) {
        nextT = E.script.total;
        if (!E.awaitingMore) { E.playing = false; emit("playing", false); emit("ended", true); }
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
      // Keep the moving pen tip in view while writing/sketching. Page-by-page boards skip this when a whole
      // page fits; when the visible board is shorter than a page (phone landscape, a short window, the board
      // squeezed by a Quick Check), the view follows the pen so the student always sees what is being written.
      if (wrap && E.playing && !E.checkInPaused && E.nibY != null && canvas && canvas.clientHeight > 0 && E.pageOverride == null) {
        let visH = wrap.clientHeight;
        try {
          const stg = wrap.parentElement && wrap.closest ? wrap.closest(".lt-board-stage") : null;
          if (stg) {
            const seen = stg.getBoundingClientRect().bottom - wrap.getBoundingClientRect().top;
            if (seen > 40 && seen < visH) visH = seen;
          }
        } catch (_) { /* ignore */ }
        const pagedOnly = wrap.dataset && wrap.dataset.noFollow === "1";
        if (!pagedOnly || pageHeightCss() > visH + 8) {
          const scale = canvas.clientHeight / Math.max(H, E.contentHeight || H);
          const tipCssY = E.nibY * scale;
          const pad = Math.min(90, visH * 0.22);
          // Instant, not smooth: a smooth scroll lags behind a fast pen and the board ends up chasing it.
          if (wrap.style.scrollBehavior !== "auto") wrap.style.scrollBehavior = "auto";
          const top = wrap.scrollTop;
          const bot = top + visH;
          if (tipCssY < top + pad) wrap.scrollTop = Math.max(0, tipCssY - visH * 0.35);
          else if (tipCssY > bot - pad) wrap.scrollTop = Math.max(0, tipCssY - visH * 0.6);
        } else if (!snapLock) {
          // A whole page fits: turn to the page the pen is on. One long step can run onto the next page, and the
          // page used to turn only when a new step began, so the pen wrote on pages the student couldn't see.
          const ph = pageHeightCss();
          if (ph > 1) {
            const scale = canvas.clientHeight / Math.max(H, E.contentHeight || H);
            const penPage = Math.floor((E.nibY * scale) / ph);
            // Only at the moment the pen crosses onto a new page (a student who swiped back to reread stays put).
            if (penPage >= 0 && penPage !== E.penPage) {
              const crossed = E.penPage != null;
              E.penPage = penPage;
              if (crossed && penPage !== currentPageFromScroll()) scrollToPage(penPage, true);
            }
          }
        }
      }
    }
    raf = requestAnimationFrame(frame);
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
      const oldSteps = (E.script && E.script.steps) || [];
      E.script = Object.assign({}, EMPTY_SCRIPT, script || {});
      if (!opts.preserveTime) {
        E.emittedSteps = Object.create(null);
        E.t = 0; E.committed = 0; E.layerT = 0; E.stepIdx = -1; E.prog = 0;
        E.dismissedCheckIns = {}; E.checkInPaused = false; E.pageOverride = null;
      }
      else {
        E.t = Math.min(keep, script.total || 0);
        if (typeof opts.seekAtLeast === "number" && opts.seekAtLeast > E.t) {
          E.t = Math.min(opts.seekAtLeast, script.total || 0);
        }
        E.committed = 0; E.layerT = 0; E.layerDirty = true;
        // Keep stepIdx aligned to the playhead without re-firing past narrations. A step the pen has only just
        // begun (the first lesson step arriving while the board clock already ticks) was never said: leave it
        // to the frame loop, which announces it, so its words are spoken while it is drawn.
        let idx = 0;
        (E.script.steps || []).forEach((s, i) => {
          if (s && typeof s.start === "number" && s.start < E.t - 1e-6) idx = i;
        });
        const st0 = (E.script.steps || [])[idx];
        // Only a step that has just arrived (new in this script, or a placeholder that now has words) can be
        // announced late. An older step of the lesson is never re-announced: that scrolled back to an old page
        // and wound the pen back to it.
        const before = oldSteps[idx];
        const arrived = idx >= oldSteps.length || !(before && (before.narration || before.cap));
        const fresh = st0 && arrived && !(E.emittedSteps && E.emittedSteps[idx]) && typeof st0.start === "number" &&
          E.t - st0.start < 3.0;
        E.stepIdx = fresh ? idx - 1 : idx;
      }
      E.layerDirty = true; E.dirty = true; E.stopAt = -1;
      if (opts.autoplay !== false) { E.playing = true; emit("playing", true); }
      resize();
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
    /**
     * Run fn with the whole lesson drawn on the canvas (for exporting notes while the pen is still writing), then put
     * the board back exactly as it was. All synchronous, so the screen never shows the jump and playback and the
     * voice are untouched.
     */
    withFullBoard(fn) {
      const savedT = E.t;
      E.t = E.script.total || 0; E.layerDirty = true;
      try { renderFrame(E); } catch (_) { /* ignore */ }
      try { return fn(); } finally {
        E.t = savedT; E.layerDirty = true;
        try { renderFrame(E); } catch (_) { /* ignore */ }
        E.dirty = true;
      }
    },
    /** Move the playhead without pausing or announcing anything (no "playing" event: that would pause the voice). */
    seekQuiet(frac) {
      E.t = Math.max(0, Math.min(1, frac)) * E.script.total; E.stopAt = -1; E.dirty = true; E.layerDirty = true;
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
    /** Let the pen write up to board time t and wait there (moving the limit later lets it go on). Cancels any
     * pending holdUntil. Used to keep each line waiting for the words that say it. */
    setLimit(t) {
      E.holdGen = (E.holdGen || 0) + 1;
      E.stopAt = Math.max(0, t, E.t);  // never behind the pen
      if (!E.playing && !E.checkInPaused && E.t < E.stopAt - 1e-4) {
        E.playing = true;
        emit("playing", true);
      }
    },
    holdUntil(t, promise) {
      const gen = (E.holdGen = (E.holdGen || 0) + 1);
      if (typeof t === "number" && t >= 0) E.stopAt = Math.max(t, E.t);  // never behind the pen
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
        nibY: E.nibY,
        contentH: Math.max(H, E.contentHeight || H),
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
  normalizeBoardText: normalizeBoardText,
  // Text internals for tests: which atoms a line becomes and whether each has a glyph.
  _text: { toAtoms: toAtoms, parseCues: parseCues, getGlyph: getGlyph, MATH_V2: MATH_V2 },
  _drawPaper: drawPaper,
};

})(typeof window !== "undefined" ? window : globalThis);
