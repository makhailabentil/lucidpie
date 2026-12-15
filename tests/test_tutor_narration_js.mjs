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

await narrator.speak("Hello lecture beat one", { key: "a", breathMs: 0 });
if (!spoken.length) {
  console.error("browser speak did not run");
  process.exit(1);
}

// Serialized queue: overlapping speak() calls must not cancel mid-sentence.
spoken.length = 0;
cancelled.n = 0;
const p1 = narrator.speak("First full sentence about derivatives.", { key: "s1", breathMs: 0 });
const p2 = narrator.speak("Second full sentence about limits.", { key: "s2", breathMs: 0 });
const p3 = narrator.speak("Third full sentence about integrals.", { key: "s3", breathMs: 0 });
await Promise.all([p1, p2, p3]);
if (spoken.length !== 3) {
  console.error("queue should speak all three utterances", spoken);
  process.exit(1);
}
if (spoken[0].indexOf("First") < 0 || spoken[1].indexOf("Second") < 0 || spoken[2].indexOf("Third") < 0) {
  console.error("queue order wrong", spoken);
  process.exit(1);
}
// No cancel between queued items (only browser speak's internal cancel-before-speak is ok per item;
// cancel() API should not have been called by speak()).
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
spoken.length = 0;
narrator.pause();
const held = narrator.speak("Held until resume about the chain rule.", {
  key: "hold1",
  breathMs: 0,
});
await new Promise((r) => setTimeout(r, 60));
if (spoken.length !== 0) {
  console.error("paused speak should not start yet", spoken);
  process.exit(1);
}
narrator.resume();
await held;
if (spoken.length !== 1 || spoken[0].indexOf("Held") < 0) {
  console.error("should speak after resume", spoken);
  process.exit(1);
}

// cancel() must clear paused so a fresh ask is not stuck silent.
narrator.pause();
narrator.cancel();
if (narrator.getState().paused) {
  console.error("cancel should clear paused");
  process.exit(1);
}
spoken.length = 0;
await narrator.speak("After cancel voice works again.", { key: "after-cancel", breathMs: 0 });
if (!spoken.length) {
  console.error("speak after cancel failed");
  process.exit(1);
}

console.log("OK tutor-narration.js smoke tests");
