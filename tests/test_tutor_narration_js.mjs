/**
 * Node smoke tests for LucidTutorNarration (mute, cancel, unlock, rate).
 * Run: node tests/test_tutor_narration_js.mjs
 */
import fs from "fs";
import path from "path";
import vm from "vm";
import { fileURLToPath } from "url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const src = fs.readFileSync(
  path.join(__dirname, "..", "static", "js", "tutor-narration.js"),
  "utf8"
);

class FakeUtterance {
  constructor(text) {
    this.text = text;
    this.rate = 1;
    this.pitch = 1;
    this.volume = 1;
    this.lang = "en-US";
    this.voice = null;
    this.onend = null;
    this.onerror = null;
  }
}

const spoken = [];
const cancelled = { n: 0 };

const speechSynthesis = {
  speaking: false,
  paused: false,
  getVoices() {
    return [{ lang: "en-US", name: "Google US English" }];
  },
  speak(u) {
    this.speaking = true;
    spoken.push(u.text);
    queueMicrotask(() => {
      this.speaking = false;
      if (u.onend) u.onend();
    });
  },
  cancel() {
    cancelled.n += 1;
    this.speaking = false;
    this.paused = false;
  },
  pause() {
    this.paused = true;
  },
  resume() {
    this.paused = false;
  },
};

class FakeAudioContext {
  constructor() {
    this.state = "running";
    this.currentTime = 0;
  }
  resume() {
    this.state = "running";
    return Promise.resolve();
  }
  createOscillator() {
    return {
      connect() {},
      start() {},
      stop() {},
    };
  }
  createGain() {
    return { gain: { value: 1 }, connect() {} };
  }
  get destination() {
    return {};
  }
}

class FakeAudio {
  constructor() {
    this.src = "";
    this.volume = 1;
    this.playbackRate = 1;
    this.paused = true;
    this.playsInline = true;
    this.preload = "auto";
    this.onended = null;
    this.onerror = null;
  }
  setAttribute() {}
  removeAttribute() {}
  load() {}
  play() {
    this.paused = false;
    return Promise.resolve();
  }
  pause() {
    this.paused = true;
  }
}

const sandbox = {
  window: {},
  globalThis: {},
  console,
  performance: { now: () => Date.now() },
  setTimeout,
  clearTimeout,
  fetch: async () => ({
    ok: true,
    json: async () => ({ available: false, provider: "none" }),
  }),
  SpeechSynthesisUtterance: FakeUtterance,
  Blob: class { constructor(parts, o) { this.parts = parts; this.type = (o && o.type) || ""; } },
  AudioContext: FakeAudioContext,
  webkitAudioContext: FakeAudioContext,
  Audio: FakeAudio,
  URL: {
    createObjectURL: () => "blob:fake",
    revokeObjectURL() {},
  },
  document: {
    getElementById: () => null,
    createElement: () => new FakeAudio(),
    body: { appendChild() {} },
  },
  navigator: {},
};
sandbox.window = sandbox;
sandbox.globalThis = sandbox;
sandbox.window.speechSynthesis = speechSynthesis;
sandbox.speechSynthesis = speechSynthesis;

vm.runInNewContext(src, sandbox);

const api = sandbox.LucidTutorNarration;
if (!api || typeof api.create !== "function") {
  console.error("LucidTutorNarration missing");
  process.exit(1);
}

const narrator = api.create({ enabled: true, rateKey: "natural", tutor: "graham" });
narrator.unlock();
if (narrator.getState().unlocked) {
  console.error("unlock without a user gesture must not start AudioContext");
  process.exit(1);
}
narrator.noteGesture();
narrator.unlock();
const st1 = narrator.getState();
if (!st1.unlocked) {
  console.error("unlock failed", st1);
  process.exit(1);
}
if (st1.tutor !== "graham") {
  console.error("default tutor should be graham", st1);
  process.exit(1);
}

spoken.length = 0; // unlock() may prime the speech engine with a blank, silent utterance
// No real voice available: Graham/Ginger NEVER switch to the browser's robot voice. Lines pass quietly, in order.
await narrator.speak("Hello lecture beat one", { key: "a", breathMs: 0 });
if (spoken.length) {
  console.error("the robot (browser) voice must never be used", spoken);
  process.exit(1);
}
const order = [];
const p1 = narrator.speak("First full sentence about derivatives.", { key: "s1", breathMs: 0 }).then(() => order.push(1));
const p2 = narrator.speak("Second full sentence about limits.", { key: "s2", breathMs: 0 }).then(() => order.push(2));
const p3 = narrator.speak("Third full sentence about integrals.", { key: "s3", breathMs: 0 }).then(() => order.push(3));
await Promise.all([p1, p2, p3]);
if (order.join(",") !== "1,2,3" || spoken.length) {
  console.error("queue should finish all three, in order, without the robot voice", order, spoken);
  process.exit(1);
}
if (narrator.getState().queueLength !== 0) {
  console.error("queue should be empty after drain", narrator.getState());
  process.exit(1);
}

narrator.setEnabled(false);
const beforeCancel = cancelled.n;
narrator.cancel();
if (cancelled.n <= beforeCancel) {
  console.error("cancel did not hit speechSynthesis.cancel");
  process.exit(1);
}

narrator.setEnabled(true);
narrator.setRateKey("fast");
if (narrator.getState().rateKey !== "fast") {
  console.error("rate key not set");
  process.exit(1);
}
if (Math.abs(api.SPEED_SPEECH.natural - 0.9) > 1e-6) {
  console.error("natural rate should be 0.90", api.SPEED_SPEECH);
  process.exit(1);
}
narrator.setTutor("ginger");
if (narrator.getState().tutor !== "ginger") {
  console.error("tutor switch failed");
  process.exit(1);
}

narrator.pause();
if (!narrator.getState().paused) {
  console.error("pause flag missing");
  process.exit(1);
}
narrator.resume();
if (narrator.getState().paused) {
  console.error("resume failed");
  process.exit(1);
}

// Pause must park the queue — never skip remaining utterances (mid-lesson silence bug).
narrator.pause();
let heldDone = false;
const held = narrator.speak("Held until resume about the chain rule.", { key: "hold1", breathMs: 0 }).then(() => { heldDone = true; });
await new Promise((r) => setTimeout(r, 1500));
if (heldDone) {
  console.error("paused speak should not finish while paused");
  process.exit(1);
}
narrator.resume();
await held;
if (spoken.length) {
  console.error("no robot voice after resume", spoken);
  process.exit(1);
}

// cancel() must clear paused so a fresh ask is not stuck silent.
narrator.pause();
narrator.cancel();
if (narrator.getState().paused) {
  console.error("cancel should clear paused");
  process.exit(1);
}
await narrator.speak("After cancel voice works again.", { key: "after-cancel", breathMs: 0 });
if (spoken.length) {
  console.error("no robot voice after cancel", spoken);
  process.exit(1);
}

// The homescreen greeting case: the browser blocks sound until the first click/tap. The REAL voice must
// wait and play on that click (never the robot voice in the meantime).
{
  const listeners = {};
  sandbox.addEventListener = (t, fn) => { (listeners[t] = listeners[t] || []).push(fn); };
  sandbox.removeEventListener = (t, fn) => { listeners[t] = (listeners[t] || []).filter((f) => f !== fn); };
  let plays = 0;
  class BlockedAudio extends FakeAudio {
    getAttribute(k) { return k === "src" ? this.src : null; }
    play() {
      plays += 1;
      if (plays === 1) {
        const e = new Error("blocked");
        e.name = "NotAllowedError";
        return Promise.reject(e);
      }
      this.paused = false;
      setTimeout(() => this.onended && this.onended(), 30);
      return Promise.resolve();
    }
  }
  const el = new BlockedAudio();
  sandbox.fetch = async (url) => {
    if (String(url).includes("status")) return { ok: true, json: async () => ({ available: true, provider: "kokoro-deepinfra" }) };
    return { ok: true, status: 200, headers: { get: (h) => (h === "Content-Type" ? "audio/mpeg" : null) }, arrayBuffer: async () => new ArrayBuffer(16) };
  };
  const n2 = api.create({ enabled: true, rateKey: "natural", tutor: "graham", audioEl: el });
  spoken.length = 0;
  const done = n2.speak("Hi! I'm Graham. What do you want to learn?", { key: "greet", breathMs: 0 });
  await new Promise((r) => setTimeout(r, 400));
  if (plays !== 1 || spoken.length) {
    console.error("blocked start: real voice should be waiting, no robot", plays, spoken);
    process.exit(1);
  }
  (listeners.pointerdown || []).slice().forEach((f) => f());
  await done;
  if (plays !== 2 || spoken.length) {
    console.error("the real voice should play on the first click, never the robot", plays, spoken);
    process.exit(1);
  }
}

console.log("OK tutor-narration.js smoke tests");
