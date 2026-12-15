/**
 * Node smoke tests for live-tutor.js helpers (LucidLiveTutor export).
 * Run: node tests/test_live_tutor_ui_js.mjs
 */
import fs from "fs";
import path from "path";
import vm from "vm";
import { fileURLToPath } from "url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const src = fs.readFileSync(path.join(__dirname, "..", "static", "js", "live-tutor.js"), "utf8");

function fakeEl(id) {
  const attrs = {};
  return {
    id,
    style: {},
    className: "",
    classList: {
      _s: new Set(),
      toggle(c, on) {
        if (on === undefined) on = !this._s.has(c);
        if (on) this._s.add(c);
        else this._s.delete(c);
      },
      add(c) {
        this._s.add(c);
      },
      remove(c) {
        this._s.delete(c);
      },
      contains(c) {
        return this._s.has(c);
      },
    },
    children: [],
    innerHTML: "",
    hidden: false,
    value: "",
    disabled: false,
    setAttribute(k, v) {
      attrs[k] = v;
    },
    getAttribute(k) {
      return attrs[k];
    },
    removeAttribute(k) {
      delete attrs[k];
    },
    hasAttribute(k) {
      return Object.prototype.hasOwnProperty.call(attrs, k);
    },
    appendChild(ch) {
      this.children.push(ch);
      return ch;
    },
    addEventListener() {},
    removeEventListener() {},
    querySelector() {
      return null;
    },
    querySelectorAll() {
      return [];
    },
    contains() {
      return false;
    },
    focus() {},
    dispatchEvent() {},
  };
}

const ids = [
  "ltStatus",
  "ltCaption",
  "ltCaptionMobile",
  "ltStepMeta",
  "ltChat",
  "ltChatEmpty",
  "ltLayout",
  "ltFsRoot",
  "ltCanvas",
  "ltCanvasWrap",
  "ltTutorCard",
  "ltTutorDockSlot",
  "ltBoardStage",
  "ltBoardMain",
  "ltTutorFloatBtn",
  "ltAttachRow",
  "ltQuestion",
  "ltSend",
  "ltAskForm",
  "ltBpCount",
  "ltBpScore",
  "ltBpLog",
  "ltBpBar",
  "ltBpBarFill",
  "ltBpGoalMeta",
  "ltBpStreak",
  "ltBpFloat",
  "ltBpPop",
  "ltBpBackdrop",
  "ltBpPill",
  "ltBpWrap",
  "ltMarkerTray",
  "ltScrub",
  "ltPlay",
  "ltPlayIcon",
  "ltMascotHost",
  "ltMascotHostMobile",
  "ltTutorAudio",
  "ltPageNav",
  "ltContextBadge",
  "ltChatToggle",
  "ltFsChat",
  "ltFsChatBody",
  "ltChatPanel",
  "ltFsBackdrop",
  "ltGearBtn",
  "ltGearPop",
  "ltFullscreen",
  "ltFsIcon",
  "ltCheckIn",
  "loginLink",
  "signupLink",
  "profileContainer",
  "profileCircle",
];

const byId = Object.fromEntries(ids.map((id) => [id, fakeEl(id)]));

const sandbox = {
  window: {},
  document: {
    getElementById: (id) => byId[id] || null,
    querySelectorAll: () => [],
    body: fakeEl("body"),
    addEventListener() {},
    createElement: (tag) => fakeEl(tag),
  },
  localStorage: {
    _m: {},
    getItem(k) {
      return this._m[k] ?? null;
    },
    setItem(k, v) {
      this._m[k] = String(v);
    },
    removeItem(k) {
      delete this._m[k];
    },
  },
  location: { pathname: "/live-tutor", search: "", href: "http://localhost/live-tutor" },
  console,
  setTimeout,
  clearTimeout,
  matchMedia: () => ({ matches: true, addEventListener() {}, addListener() {} }),
  navigator: { userAgent: "node", platform: "Linux", maxTouchPoints: 0 },
  LucidHandwriting: {
    SPEED_F: { natural: 1, slow: 0.7, fast: 1.35 },
    STYLES: { neat: { rate: 1 }, fast: { rate: 1.2 } },
    createEngine: () => ({
      on() {},
      setPaper() {},
      setInk() {},
      setRate() {},
      setActiveMarkerHandler() {},
      getPage: () => ({ page: 0, pages: 1 }),
      getState: () => ({ steps: [], total: 1, stepIdx: 0 }),
    }),
  },
  LucidTutorMascot: { create: () => ({ setTutor() {}, rest() {} }) },
  LucidTutorNarration: { create: () => ({ setEnabled() {}, setTutor() {}, setRateKey() {} }) },
};
sandbox.window = sandbox;

vm.runInNewContext(src, sandbox);

const api = sandbox.LucidLiveTutor;
if (!api) {
  console.error("LucidLiveTutor export missing");
  process.exit(1);
}

if (api.shortName("ginger") !== "Ginger" || api.shortName("graham") !== "Graham") {
  console.error("shortName failed");
  process.exit(1);
}

if (api.kindOf("lecture.pdf", null) !== "pdf" || api.kindOf("pic.png", null) !== "img") {
  console.error("kindOf failed");
  process.exit(1);
}

const payload = api.formatMaterialsPayload([
  { name: "a.pdf", text: "hello" },
  { name: "b.docx", text_excerpt: "x" },
]);
if (!payload.length || payload[0].name !== "a.pdf" || payload[1].text !== "x") {
  console.error("formatMaterialsPayload failed", payload);
  process.exit(1);
}

if (api.correctEquationText("3/4 ÷ 1/2 = 3/4") !== "3/4 ÷ 1/2 = 3/2") {
  console.error("correctEquationText failed", api.correctEquationText("3/4 ÷ 1/2 = 3/4"));
  process.exit(1);
}
if (api.correctEquationText("2 + 2 = 4") !== "2 + 2 = 4") {
  console.error("correct equation was rewritten");
  process.exit(1);
}

const awarded = api.bpApplyAward(140, [{ label: "Old", amount: 5 }], 25, "Quick check nailed");
if (awarded.score !== 165 || awarded.log[0].amount !== 25) {
  console.error("bpApplyAward failed", awarded);
  process.exit(1);
}

const css = fs.readFileSync(path.join(__dirname, "..", "static/css/live-tutor.css"), "utf8");
if (!/max-width:\s*calc\(100%\s*-\s*16px\)/.test(css)) {
  console.error("mobile promethean dock must use max-width: calc(100% - 16px)");
  process.exit(1);
}
if (!/\.lt-promethean-dock\s*\{[^}]*transform:\s*translateX\(-50%\)/s.test(css)) {
  console.error("mobile promethean dock must be centered with translateX(-50%)");
  process.exit(1);
}
if (!/\.lt-dock-tool\s*\{[^}]*width:\s*22px/s.test(css) || !/\.lt-ink-dot\s*\{[^}]*width:\s*20px/s.test(css)) {
  console.error("mobile dock tools/inks must use compact 22px/20px hit targets");
  process.exit(1);
}

if (!/\.lt-cap-text\s*\{[^}]*display:\s*inline/s.test(css)) {
  console.error("caption text wrapper .lt-cap-text must be display:inline");
  process.exit(1);
}
if (!/lt-cap-text/.test(src) || !/state\.boardOptions/.test(src)) {
  console.error("live-tutor must wrap captions in lt-cap-text and pass state.boardOptions");
  process.exit(1);
}
// Board pitch: phone-readable (>= 80) and it must divide the 720-unit page so the ruling is
// one continuous phase (a 64 pitch restarted the rules every page and left an unruled seam).
{
  const m = /boardOptions\s*=\s*\{\s*pitch:\s*(\d+)/.exec(src);
  const pitch = m ? Number(m[1]) : NaN;
  if (!(pitch >= 80) || 720 % pitch !== 0) {
    console.error("board pitch must be >= 80 and divide the 720 page (got " + pitch + ")");
    process.exit(1);
  }
}

console.log("OK live-tutor.js smoke tests");
