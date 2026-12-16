/**
 * LucidPie Live Tutor narration — neural TTS with browser speechSynthesis fallback.
 *
 * Speaks the spoken `narration` script (NOT board lines). Prefetches the next beat
 * while the current one plays. Honors mute, pause, teacher pacing
 * (Slow 0.78× / Natural 0.90× / Fast 1.08×), cancel on skip/scrub, and iOS-safe
 * HTML5 <audio playsInline> playback (media volume even with the silent switch on).
 *
 * Graham -> am_puck, Ginger -> af_heart (Kokoro) / onyx|nova (OpenAI fallback).
 */
(function (global) {
  /** Run fn every ms (setTimeout chain); returns a stop function. */
  function repeatEvery(ms, fn) {
    let on = true;
    let id = 0;
    const loop = () => {
      if (!on) return;
      try { fn(); } catch (_) { /* ignore */ }
      if (on) id = setTimeout(loop, ms);
    };
    id = setTimeout(loop, ms);
    return () => { on = false; clearTimeout(id); };
  }

  "use strict";

  const SPEED_SPEECH = {
    slow: 0.78,
    natural: 0.9,
    fast: 1.08,
    // Legacy aliases kept for fixtures / older UI
    "1x": 0.9,
    "1.5x": 1.08,
    "2x": 1.2,
  };

  const TUTOR_VOICES = {
    graham: "graham",
    ginger: "ginger",
    am_puck: "graham",
    af_heart: "ginger",
  };

  function createNarrator(opts) {
    opts = opts || {};
    const getToken = opts.getToken || (() => "");
    const statusUrl = opts.statusUrl || "/api/live-tutor/tts/status";
    const ttsUrl = opts.ttsUrl || "/api/live-tutor/tts";
    const audioEl =
      opts.audioEl ||
      (typeof document !== "undefined" ? document.getElementById("ltTutorAudio") : null);

    const state = {
      enabled: opts.enabled !== false,
      rateKey: opts.rateKey || "natural",
      tutor: TUTOR_VOICES[opts.tutor] || "graham",
      unlocked: false,
      gesture: false,
      provider: "kokoro-deepinfra", // the real voice is assumed until the server says it has none
      // Real voice from the first word: the greeting speaks before the status check returns, and assuming
      // "no voice" until then is what played the robot voice on the home screen.
      neuralAvailable: true,
      paused: false,
      currentKey: null,
      audio: audioEl || null,
      objectUrl: null,
      utter: null,
      cache: new Map(), // cacheKey -> ArrayBuffer | 'browser'
      prefetching: new Set(),
      inflight: new Map(),
      silentCtx: null,
      gen: 0,
      onVisemeStart: typeof opts.onVisemeStart === "function" ? opts.onVisemeStart : null,
      onVisemeEnd: typeof opts.onVisemeEnd === "function" ? opts.onVisemeEnd : null,
      mediaType: "audio/mpeg",
      // Serialized utterance queue: each plays to completion; cancel() clears (user action).
      queue: [],
      draining: false,
      // key -> Promise that resolves when that utterance finishes (for holdUntil / re-entry).
      keyPromises: Object.create(null),
      // Resolvers waiting for the next audio playback to actually start.
      _playStartWaiters: [],
    };

    function speechRate() {
      return SPEED_SPEECH[state.rateKey] || SPEED_SPEECH.natural;
    }

    function cacheKey(text) {
      return state.tutor + "|" + (state.rateKey || "natural") + "|" + text;
    }

    // Where the real pauses are in a voice clip (sentence ends, commas). The subtitles and the mouth snap
    // their word timing to these, so they change exactly when the voice does (the text-based estimate drifts).
    state.pauseInfo = new Map();
    state.wordTimes = new Map();
    function analyzePauses(key, buf) {
      if (state.pauseInfo.has(key)) return;
      state.pauseInfo.set(key, null);
      try {
        const Off = global.OfflineAudioContext || global.webkitOfflineAudioContext;
        if (!Off || !buf) return;
        const ctx = new Off(1, 2, 22050);
        const done = (audio) => {
          try {
            const sr = audio.sampleRate;
            const data = audio.getChannelData(0);
            const hop = Math.max(1, Math.round(sr * 0.01));
            const rms = [];
            for (let i = 0; i + hop <= data.length; i += hop) {
              let e = 0;
              for (let j = i; j < i + hop; j++) e += data[j] * data[j];
              rms.push(Math.sqrt(e / hop));
            }
            const sorted = rms.slice().sort((a, b) => a - b);
            const loud = sorted[Math.floor(sorted.length * 0.9)] || 0;
            if (!loud) return;
            const thr = Math.max(0.004, loud * 0.08);
            const quiet = rms.map((v) => v < thr);
            let first = quiet.indexOf(false);
            let last = quiet.lastIndexOf(false);
            if (first < 0) return;
            const sil = [];
            let i = first;
            while (i <= last) {
              if (quiet[i]) {
                let j = i;
                while (j <= last && quiet[j]) j++;
                if ((j - i) * 0.01 >= 0.09) sil.push([i * 0.01, j * 0.01]);
                i = j;
              } else i++;
            }
            state.pauseInfo.set(key, { dur: audio.duration, start: first * 0.01, end: (last + 1) * 0.01, silences: sil });
          } catch (_) { /* ignore */ }
        };
        const p = ctx.decodeAudioData(buf.slice(0), done, () => {});
        if (p && p.then) p.then(() => {}, () => {});
      } catch (_) { /* ignore */ }
    }

    // The voice is generated at the chosen pace and always played at 1.0x: stretching speech in the
    // browser (playbackRate 0.9) made it warble and glitch.
    function paceKey() {
      const k = String(state.rateKey || "natural");
      return k === "slow" || k === "fast" ? k : "natural";
    }

    function clearAudioSrc() {
      try {
        if (state.audio) {
          state.audio.onended = null;
          state.audio.onerror = null;
          state.audio.onloadedmetadata = null;
          state.audio.pause();
          state.audio.removeAttribute("src");
          try {
            state.audio.load();
          } catch (_) { /* ignore */ }
        }
      } catch (_) { /* ignore */ }
      if (state.objectUrl) {
        try {
          URL.revokeObjectURL(state.objectUrl);
        } catch (_) { /* ignore */ }
        state.objectUrl = null;
      }
      state.primedKey = null;
    }

    function ensureAudioEl() {
      if (state.audio) return state.audio;
      if (typeof document === "undefined") return null;
      let el = document.getElementById("ltTutorAudio");
      if (!el) {
        el = document.createElement("audio");
        el.id = "ltTutorAudio";
        el.setAttribute("playsinline", "true");
        el.playsInline = true;
        el.preload = "auto";
        el.style.display = "none";
        document.body.appendChild(el);
      }
      state.audio = el;
      return el;
    }

    function notifyPlayStarted() {
      const waiters = state._playStartWaiters.splice(0, state._playStartWaiters.length);
      waiters.forEach((fn) => {
        try {
          fn();
        } catch (_) { /* ignore */ }
      });
    }

    function waitUntilPlaying(timeoutMs) {
      const ms = timeoutMs == null ? 600 : Math.max(0, timeoutMs);
      // Already audibly playing.
      try {
        const a = state.audio;
        if (a && !a.paused && a.src && a.currentTime >= 0) {
          return Promise.resolve(true);
        }
      } catch (_) { /* ignore */ }
      if (state.utter && global.speechSynthesis && global.speechSynthesis.speaking) {
        return Promise.resolve(true);
      }
      return new Promise((resolve) => {
        let settled = false;
        const done = (ok) => {
          if (settled) return;
          settled = true;
          resolve(!!ok);
        };
        state._playStartWaiters.push(() => done(true));
        setTimeout(() => done(false), ms);
      });
    }

    function promiseForKey(key) {
      const k = key != null ? String(key) : "";
      if (!k) return null;
      if (state.currentKey === k && state._playingPromise) return state._playingPromise;
      if (state.keyPromises[k]) return state.keyPromises[k];
      const queued = state.queue.find((q) => q.key === k);
      return queued ? queued.promise || null : null;
    }

    function cancel() {
      state.gen += 1;
      state.currentKey = null;
      state.paused = false;
      const pending = state.queue.splice(0, state.queue.length);
      state.draining = false;
      pending.forEach((item) => {
        try {
          item.resolve();
        } catch (_) { /* ignore */ }
      });
      state._playingPromise = null;
      state.keyPromises = Object.create(null);
      const stranded = state._playStartWaiters.splice(0, state._playStartWaiters.length);
      stranded.forEach((fn) => {
        try {
          fn();
        } catch (_) { /* ignore */ }
      });
      clearAudioSrc();
      try {
        if (global.speechSynthesis) global.speechSynthesis.cancel();
      } catch (_) { /* ignore */ }
      state.utter = null;
      if (state.onVisemeEnd) {
        try {
          state.onVisemeEnd();
        } catch (_) { /* ignore */ }
      }
    }

    function pause() {
      state.paused = true;
      try {
        const a = state.audio;
        if (a && !a.paused) a.pause();
      } catch (_) { /* ignore */ }
      try {
        if (global.speechSynthesis && global.speechSynthesis.speaking) {
          global.speechSynthesis.pause();
        }
      } catch (_) { /* ignore */ }
    }

    function resume() {
      state.paused = false;
      if (!state.enabled) return;
      try {
        const a = state.audio;
        if (a && a.paused && a.src) {
          const p = a.play();
          if (p && p.catch) p.catch(() => {});
        }
      } catch (_) { /* ignore */ }
      try {
        if (global.speechSynthesis && global.speechSynthesis.paused) {
          global.speechSynthesis.resume();
        }
      } catch (_) { /* ignore */ }
    }

    /** Park the queue while paused — never skip an utterance (that caused mid-lesson silence). */
    function waitWhilePaused(gen) {
      return new Promise((resolve) => {
        if (!state.paused || gen !== state.gen) {
          resolve();
          return;
        }
        const tick = () => {
          if (gen !== state.gen || !state.paused) {
            resolve();
            return;
          }
          setTimeout(tick, 40);
        };
        tick();
      });
    }

    /** Resolve when cancel() bumps gen so a stuck <audio> onended cannot hang the queue. */
    /** Resolves when the voice is cancelled. Pass a holder ({}) to get .stop(), so the check ends with the line. */
    function waitForCancel(gen, holder) {
      return new Promise((resolve) => {
        if (gen !== state.gen) {
          resolve();
          return;
        }
        let on = true;
        let id = 0;
        if (holder) holder.stop = () => { on = false; clearTimeout(id); resolve(); };
        const tick = () => {
          if (!on) return;
          if (gen !== state.gen) {
            resolve();
            return;
          }
          id = setTimeout(tick, 40);
        };
        tick();
      });
    }

    /**
     * iOS Safari: unlock audio on first user tap/click.
     * Prefer HTML5 <audio playsInline> + audioSession.type = 'playback' so the
     * tutor is audible through media volume even with the ringer/silent switch ON.
     */
    function noteGesture() {
      state.gesture = true;
    }

    function unlock() {
      // Chrome blocks AudioContext unless this runs inside a user gesture.
      // speak() used to call unlock() after the fetch returned, which warned
      // "AudioContext was not allowed to start".
      if (!state.gesture) return;
      if (state.unlocked) return;
      state.unlocked = true;
      try {
        const nv = global.navigator;
        if (nv && nv.audioSession) nv.audioSession.type = "playback";
      } catch (_) { /* ignore */ }
      try {
        const el = ensureAudioEl();
        if (el) {
          el.setAttribute("playsinline", "true");
          el.playsInline = true;
          el.preload = "auto";
          // Silent unlock ping via empty data URI is unreliable; resume from gesture later.
        }
      } catch (_) { /* ignore */ }
      try {
        const Ctx = global.AudioContext || global.webkitAudioContext;
        if (Ctx) {
          const ctx = state.silentCtx || new Ctx();
          state.silentCtx = ctx;
          if (ctx.state === "suspended") ctx.resume();
          const osc = ctx.createOscillator();
          const gain = ctx.createGain();
          gain.gain.value = 0.0001;
          osc.connect(gain);
          gain.connect(ctx.destination);
          osc.start(0);
          osc.stop(ctx.currentTime + 0.05);
        }
      } catch (_) { /* ignore */ }
      try {
        if (global.speechSynthesis) {
          global.speechSynthesis.getVoices();
          const u = new SpeechSynthesisUtterance(" ");
          u.volume = 0;
          global.speechSynthesis.speak(u);
          global.speechSynthesis.cancel();
        }
      } catch (_) { /* ignore */ }
      try {
        // CSP-safe silent unlock: tiny WAV blob (not data: URI — media-src forbids data:)
        // Never ping the shared player while Graham is talking or has a sentence loaded: that cut him off.
        const busyEl = ensureAudioEl();
        if (busyEl && (state.currentKey || (busyEl.getAttribute("src") && !busyEl.ended))) throw new Error("busy");
        const a = busyEl || new Audio();
        const sr = 8000;
        const samples = sr / 20; // 50ms silence
        const buf = new ArrayBuffer(44 + samples * 2);
        const view = new DataView(buf);
        const writeStr = (off, s) => {
          for (let i = 0; i < s.length; i++) view.setUint8(off + i, s.charCodeAt(i));
        };
        writeStr(0, "RIFF");
        view.setUint32(4, 36 + samples * 2, true);
        writeStr(8, "WAVE");
        writeStr(12, "fmt ");
        view.setUint32(16, 16, true);
        view.setUint16(20, 1, true);
        view.setUint16(22, 1, true);
        view.setUint32(24, sr, true);
        view.setUint32(28, sr * 2, true);
        view.setUint16(32, 2, true);
        view.setUint16(34, 16, true);
        writeStr(36, "data");
        view.setUint32(40, samples * 2, true);
        const url = URL.createObjectURL(new Blob([buf], { type: "audio/wav" }));
        a.src = url;
        a.volume = 0.01;
        const p = a.play();
        const cleanup = () => {
          try {
            // Only tidy up our own silent clip: if Graham's voice was loaded into the shared player meanwhile
            // (a quick, cached line), pausing/clearing it here silenced him.
            if (a.src === url) {
              a.pause();
              a.removeAttribute("src");
              a.load();
            }
            a.volume = 1; // the silent unlock ping must never leave the voice at 1% volume
          } catch (_) { /* ignore */ }
          try {
            URL.revokeObjectURL(url);
          } catch (_) { /* ignore */ }
        };
        if (p && p.then) p.then(cleanup).catch(cleanup);
        else cleanup();
      } catch (_) { /* ignore */ }
    }

    // The tutor's real voice is the default. Only an explicit "not available" from the server turns it off;
    // a failed status check (network blip, sign-in not loaded yet, server waking up) is retried, and the
    // voice keeps being tried meanwhile, so one hiccup can't switch the whole lesson to the robot voice.
    let statusTries = 0;
    async function refreshProvider() {
      try {
        const res = await fetch(statusUrl, {
          headers: getToken() ? { Authorization: "Bearer " + getToken() } : {},
        });
        if (!res.ok) throw new Error("status " + res.status);
        const data = await res.json();
        state.neuralAvailable = !!(data && data.available);
        state.provider = state.neuralAvailable ? data.provider || "openai" : "browser";
        statusTries = 0;
      } catch (_) {
        state.neuralAvailable = true; // keep trying the real voice
        statusTries += 1;
        if (statusTries <= 4) setTimeout(refreshProvider, 1500 * statusTries);
      }
    }

    function pickBrowserVoice() {
      if (!global.speechSynthesis) return null;
      const voices = global.speechSynthesis.getVoices() || [];
      const preferFemale = state.tutor === "ginger";
      const gendered = voices.find((v) => {
        if (!/^en/i.test(v.lang)) return false;
        const n = (v.name || "").toLowerCase();
        if (preferFemale) return /female|samantha|karen|moira|fiona|victoria|zira|aria|jenny|nova|susan/i.test(n);
        return /male|daniel|alex|fred|david|mark|aaron|guy|onyx/i.test(n);
      });
      if (gendered) return gendered;
      return (
        voices.find((v) => /en(-|_)US/i.test(v.lang) && /natural|enhanced|premium|samantha|google|aria|jenny/i.test(v.name)) ||
        voices.find((v) => /en(-|_)GB/i.test(v.lang)) ||
        voices.find((v) => /^en/i.test(v.lang)) ||
        null
      );
    }

    /** Resolves true on the student's next click/tap/key (sound is allowed after that), false on timeout or cancel. */
    function waitForGesture(gen, ms) {
      return new Promise((resolve) => {
        let done = false;
        const evs = ["pointerdown", "keydown", "touchend"];
        const finish = (ok) => {
          if (done) return;
          done = true;
          evs.forEach((e) => { try { global.removeEventListener(e, onGesture, true); } catch (_) { /* ignore */ } });
          clearTimeout(timer);
          stopGen();
          resolve(ok);
        };
        const onGesture = () => finish(gen === state.gen);
        evs.forEach((e) => { try { global.addEventListener(e, onGesture, true); } catch (_) { /* ignore */ } });
        const timer = setTimeout(() => finish(false), ms);
        const stopGen = repeatEvery(250, () => { if (gen !== state.gen) finish(false); });
      });
    }

    /**
     * The real voice could not play this line. Graham/Ginger never switch to the browser's robot voice:
     * the line passes quietly (the subtitle/chat still show the words) for about as long as it would take to say.
     */
    async function quietLine(text, key, gen) {
      const words = String(text || "").split(/\s+/).filter(Boolean).length;
      const budget = Math.min(12000, Math.max(900, words * 330));
      let spent = 0;
      let last = performance.now();
      await new Promise((resolve) => {
        const stop = repeatEvery(200, () => {
          const now = performance.now();
          if (!state.paused) spent += now - last;
          last = now;
          if (gen !== state.gen || spent >= budget) { stop(); resolve(); }
        });
      });
      notifyPlayStarted();
    }

    async function speakBrowser(text, key, gen) {
      if (!global.speechSynthesis) return;
      await waitWhilePaused(gen);
      if (gen !== state.gen) return;
      try {
        global.speechSynthesis.cancel();
      } catch (_) { /* ignore */ }
      const u = new SpeechSynthesisUtterance(text);
      u.rate = speechRate();
      u.pitch = state.tutor === "ginger" ? 1.05 : 0.95;
      u.lang = "en-US";
      const voice = pickBrowserVoice();
      if (voice) u.voice = voice;
      state.utter = u;
      const t0 = performance.now();
      if (state.onVisemeStart) {
        try {
          state.onVisemeStart(text, () => ((performance.now() - t0) / 1000) * speechRate());
        } catch (_) { /* ignore */ }
      }
      let stopGuard = () => {};
      await new Promise((resolve) => {
        // Some browsers never fire "end" for speech (or stop mid-sentence): give up after the time the
        // sentence should take, plus a margin, so the voice and the lesson never hang.
        const words = String(text || "").split(/\s+/).filter(Boolean).length;
        const budget = (Math.max(2, words * 0.45) / Math.max(0.5, speechRate()) + 4) * 1000;
        let spent = 0;
        let lastTick = performance.now();
        stopGuard = repeatEvery(500, () => {
          const now = performance.now();
          if (!state.paused) spent += now - lastTick;
          lastTick = now;
          if (gen !== state.gen) { stopGuard(); return; }
          if (spent > budget) {
            stopGuard();
            try { global.speechSynthesis.cancel(); } catch (_) { /* ignore */ }
            if (u.onend) u.onend();
          }
        });
        u.onend = () => {
          stopGuard();
          u.onend = null;
          if (gen === state.gen) state.currentKey = null;
          if (state.onVisemeEnd) {
            try {
              state.onVisemeEnd();
            } catch (_) { /* ignore */ }
          }
          resolve();
        };
        u.onerror = () => {
          stopGuard();
          if (gen === state.gen) state.currentKey = null;
          if (state.onVisemeEnd) {
            try {
              state.onVisemeEnd();
            } catch (_) { /* ignore */ }
          }
          resolve();
        };
        if (gen !== state.gen) {
          resolve();
          return;
        }
        global.speechSynthesis.speak(u);
        notifyPlayStarted();
      });
    }

    async function fetchNeural(text) {
      const key = cacheKey(text);
      const cached = state.cache.get(key);
      if (cached && cached !== "browser") return cached;
      if (cached === "browser") return null;
      if (!state.neuralAvailable) return null;
      // Share one in-flight request between prefetch() and speak() so the pen doesn't
      // start while a duplicate TTS call is still generating the same line.
      if (state.inflight.has(key)) return state.inflight.get(key);
      const token = getToken();
      const once = async () => {
        {
          const res = await fetch(ttsUrl, {
            method: "POST",
            headers: {
              "Content-Type": "application/json",
              Accept: "audio/mpeg, audio/wav, audio/*",
              ...(token ? { Authorization: "Bearer " + token } : {}),
            },
            body: JSON.stringify({
              text: text,
              speed: 1.0,
              pace: paceKey(),
              voice: state.tutor,
              tutor: state.tutor,
            }),
          });
          if (res.status === 501) {
            // The server has no voice at all: browser voice for this session.
            state.cache.set(key, "browser");
            state.neuralAvailable = false;
            state.provider = "browser";
            return null;
          }
          if (!res.ok) {
            // 5xx / 429 / a waking server: worth another try. Other errors: give up on this line only.
            const err = new Error("tts " + res.status);
            err.retry = res.status >= 500 || res.status === 429 || res.status === 408;
            throw err;
          }
          const ctype = (res.headers.get("Content-Type") || "").toLowerCase();
          if (ctype.indexOf("wav") >= 0) state.mediaType = "audio/wav";
          else state.mediaType = "audio/mpeg";
          const provider = res.headers.get("X-LucidPie-TTS-Provider");
          if (provider) state.provider = provider;
          // Exact word timings from the voice (Kokoro): subtitles and mouth follow them word for word.
          try {
            const wh = res.headers.get("X-LucidPie-Words");
            if (wh) {
              const arr = JSON.parse(wh);
              if (Array.isArray(arr) && arr.length) state.wordTimes.set(key, arr);
            }
          } catch (_) { /* ignore */ }
          const buf = await res.arrayBuffer();
          if (!buf || !buf.byteLength) {
            const err = new Error("empty audio");
            err.retry = true;
            throw err;
          }
          state.cache.set(key, buf);
          analyzePauses(key, buf);
          return buf;
        }
      };
      const pending = (async () => {
        // Up to 3 tries (a dropped connection or a slow server must not switch to the robot voice), and a
        // failure is never remembered, so the same line asks for the real voice again next time.
        const waits = [0, 400, 1000, 2000, 3500];
        try {
          for (let i = 0; i < waits.length; i++) {
            if (waits[i]) await new Promise((r) => setTimeout(r, waits[i]));
            try {
              return await once();
            } catch (err) {
              const retry = err && err.retry !== false;
              if (!retry || i === waits.length - 1) {
                try { console.warn("[voice] real voice failed for one line:", err && err.message); } catch (_) { /* ignore */ }
                return null;
              }
            }
          }
          return null;
        } finally {
          state.inflight.delete(key);
        }
      })();
      state.inflight.set(key, pending);
      return pending;
    }

    async function playBuffer(buf, key, gen, text) {
      try {
        const el = ensureAudioEl();
        if (!el) {
          await quietLine(text || "", key, gen);
          return;
        }
        await waitWhilePaused(gen);
        if (gen !== state.gen) return;

        const ck = cacheKey(text || "");
        let url = state.objectUrl;
        const reusePrimed =
          !!url &&
          state.primedKey === ck &&
          el.getAttribute("src") &&
          (el.paused || el.currentTime < 0.05);

        if (!reusePrimed) {
          clearAudioSrc();
          const blob = new Blob([buf], { type: state.mediaType || "audio/mpeg" });
          url = URL.createObjectURL(blob);
          state.objectUrl = url;
          el.setAttribute("playsinline", "true");
          el.playsInline = true;
          el.preload = "auto";
          el.src = url;
          state.primedKey = ck;
        }
        el.playbackRate = 1;
        try {
          el.volume = 1; // full voice (an unlock ping can leave the shared player nearly silent)
          el.muted = false;
        } catch (_) { /* ignore */ }
        state.audio = el;

        const startVisemes = () => {
          if (state.onVisemeStart) {
            try {
              state.onVisemeStart(text || "", () => {
                try {
                  return el.currentTime || 0;
                } catch (_) {
                  return 0;
                }
              }, () => {
                // Real length of the spoken audio, so word timings stretch to match the voice.
                try {
                  const d = el.duration;
                  return isFinite(d) && d > 0 ? d : 0;
                } catch (_) {
                  return 0;
                }
              }, () => {
                const words = state.wordTimes.get(ck);
                const info = state.pauseInfo.get(ck);
                if (words) return Object.assign({}, info || {}, { words: words });
                return info || null;
              });
            } catch (_) { /* ignore */ }
          }
        };

        let stopWd = () => {};
        let fellBack = false;
        const cancelWatch = {};
        await Promise.race([
          new Promise((resolve) => {
            el.onended = () => {
              stopWd();
              if (state.objectUrl === url) {
                try {
                  URL.revokeObjectURL(url);
                } catch (_) { /* ignore */ }
                state.objectUrl = null;
                state.primedKey = null;
              }
              if (gen === state.gen) state.currentKey = null;
              if (state.onVisemeEnd) {
                try {
                  state.onVisemeEnd();
                } catch (_) { /* ignore */ }
              }
              resolve();
            };
            el.onerror = () => {
              stopWd();
              if (state.objectUrl === url) {
                try {
                  URL.revokeObjectURL(url);
                } catch (_) { /* ignore */ }
                state.objectUrl = null;
                state.primedKey = null;
              }
              if (gen === state.gen) state.currentKey = null;
              if (state.onVisemeEnd) {
                try {
                  state.onVisemeEnd();
                } catch (_) { /* ignore */ }
              }
              resolve();
            };

            if (gen !== state.gen) {
              resolve();
              return;
            }

            startVisemes();
            // Never let a stalled sound hang the voice (and the lesson behind it): if playback stops moving
            // for a while without pausing on purpose, or reaches its end without an "ended" event, finish it.
            {
              let lastT = -1;
              let lastMove = performance.now();
              stopWd = repeatEvery(500, () => {
                if (gen !== state.gen || fellBack) { stopWd(); return; }
                if (state.paused) { lastMove = performance.now(); return; }
                let ct = 0;
                try { ct = el.currentTime || 0; } catch (_) { /* ignore */ }
                const dur = isFinite(el.duration) && el.duration > 0 ? el.duration : 0;
                if (dur && ct >= dur - 0.05) { stopWd(); if (el.onended) el.onended(); return; }
                if (ct !== lastT) { lastT = ct; lastMove = performance.now(); return; }
                if (performance.now() - lastMove > 6000) {
                  stopWd();
                  try { el.pause(); } catch (_) { /* ignore */ }
                  if (el.onended) el.onended();
                }
              });
            }
            const startPlay = (attempt) => el.play();
            const p = startPlay(0);
            if (p && typeof p.then === "function") {
              p.then(() => {
                notifyPlayStarted();
              }).catch((err) => {
                // An interrupted start (AbortError) is not a blocked autoplay: try again with the real voice.
                const name = (err && err.name) || "";
                if (name !== "NotAllowedError" && gen === state.gen) {
                  setTimeout(() => {
                    if (gen !== state.gen) return;
                    const p2 = el.play();
                    if (p2 && p2.then) p2.then(() => notifyPlayStarted()).catch(() => { stopWd(); if (el.onended) el.onended(); });
                  }, 60);
                  return;
                }
                fellBack = true;
                stopWd();
                // Tell the page right away so the pen doesn't wait on a voice that can't start yet.
                try { global.dispatchEvent(new CustomEvent("lp:speech-held", { detail: { text: text || "", key: key } })); } catch (_) { /* ignore */ }
                // The browser holds sound until the student clicks or taps (a fresh page load). Never the
                // robot voice: the real voice plays on their first click/tap, or the line passes quietly.
                waitForGesture(gen, 45000).then((ok) => {
                  if (!ok || gen !== state.gen) {
                    if (el.onended) el.onended();
                    return;
                  }
                  try { el.currentTime = 0; } catch (_) { /* ignore */ }
                  const p3 = el.play();
                  if (p3 && p3.then) {
                    p3.then(() => notifyPlayStarted()).catch(() => { if (el.onended) el.onended(); });
                  } else {
                    notifyPlayStarted();
                  }
                });
              });
            } else {
              notifyPlayStarted();
            }
          }),
          waitForCancel(gen, cancelWatch),
        ]);
        if (cancelWatch.stop) cancelWatch.stop();
      } catch (_) { /* ignore */ }
    }

    function primeAudio(buf, text) {
      /** Attach decoded TTS to the hidden <audio> so play() can start immediately. */
      if (!buf || buf === "browser") return;
      try {
        const el = ensureAudioEl();
        if (!el) return;
        // Don't interrupt an utterance that is already audible.
        if (!el.paused && el.src && el.currentTime > 0.05) return;
        clearAudioSrc();
        const blob = new Blob([buf], { type: state.mediaType || "audio/mpeg" });
        const url = URL.createObjectURL(blob);
        state.objectUrl = url;
        state.primedKey = cacheKey(text || "");
        el.setAttribute("playsinline", "true");
        el.playsInline = true;
        el.preload = "auto";
        el.src = url;
        el.playbackRate = 1;
        try {
          el.volume = 1; // full voice (an unlock ping can leave the shared player nearly silent)
          el.muted = false;
        } catch (_) { /* ignore */ }
        state.audio = el;
        try {
          el.load();
        } catch (_) { /* ignore */ }
      } catch (_) { /* ignore */ }
    }

    async function prefetch(text) {
      const t = String(text || "").trim();
      if (!t || !state.enabled) return null;
      // Always return a promise so callers can await "voice ready" before starting the pen.
      if (!state.neuralAvailable) return null;
      const key = cacheKey(t);
      let buf = null;
      if (state.cache.has(key) && state.cache.get(key) !== "browser") {
        buf = state.cache.get(key);
      } else if (state.cache.get(key) === "browser") {
        return null;
      } else if (state.prefetching.has(key) || state.inflight.has(key)) {
        buf = await fetchNeural(t);
      } else {
        state.prefetching.add(key);
        try {
          buf = await fetchNeural(t);
        } finally {
          state.prefetching.delete(key);
        }
      }
      // Only keep the audio ready in memory. Loading it into the shared player here used to cut off
      // the sentence Graham was saying (or the one he was paused on).
      return buf;
    }

    async function playUtterance(text, key, gen, meta) {
      state.currentKey = key;
      state._lastText = text;
      // Do not clear paused here — collapse / play-control pause must hold across queue items.

      // Natural breathing pause between steps (unhurried teacher pacing).
      // Lead-in after cancel / empty queue uses 0 so Graham starts as soon as TTS is ready.
      const breathMs = meta && meta.breathMs != null ? meta.breathMs : 280;
      if (breathMs > 0) {
        await new Promise((r) => setTimeout(r, breathMs));
        if (gen !== state.gen) return;
      }

      await waitWhilePaused(gen);
      if (gen !== state.gen) return;

      const buf = await fetchNeural(text);
      if (gen !== state.gen) return;
      if (buf) {
        await playBuffer(buf, key, gen, text);
        return;
      }
      await quietLine(text, key, gen);
    }

    async function drainQueue() {
      if (state.draining) return;
      state.draining = true;
      while (state.queue.length) {
        const item = state.queue.shift();
        const gen = state.gen;
        let settlePlay = null;
        state._playingPromise = new Promise((r) => {
          settlePlay = r;
        });
        try {
          if (state.enabled) {
            await playUtterance(item.text, item.key, gen, item.meta);
          }
        } catch (_) { /* ignore */ }
        try {
          item.resolve();
        } catch (_) { /* ignore */ }
        try {
          if (settlePlay) settlePlay();
        } catch (_) { /* ignore */ }
        state._playingPromise = null;
        if (gen !== state.gen) {
          // cancel() cleared the rest of the queue
          break;
        }
      }
      state.draining = false;
      state.currentKey = null;
      // A speak() may have enqueued while we were finishing the last item.
      if (state.queue.length && state.enabled) {
        drainQueue();
      }
    }

    /**
     * Enqueue narration. Utterances play strictly in order with no overlap or
     * mid-sentence cutoff. Only cancel() (new question / step replay) drops the queue.
     * Returns a Promise that resolves when THIS utterance has finished (or was cancelled).
     */
    function speak(text, meta) {
      meta = meta || {};
      const t = String(text || "").trim();
      if (!state.enabled || !t) return Promise.resolve();
      // Do not create an AudioContext here — playback uses the element unlocked
      // on the earlier click/keydown. Calling unlock() off-gesture warns in Chrome.
      const key = meta.key != null ? String(meta.key) : t.slice(0, 48);
      // De-dupe identical key already playing or queued (rebuildScript / duplicate step emits).
      // Await the real in-flight / queued promise so holdUntil stays tied to speech end.
      if (state.currentKey === key && state._playingPromise) {
        return state._playingPromise;
      }
      if (state.keyPromises[key]) {
        return state.keyPromises[key];
      }
      const queued = state.queue.find((q) => q.key === key);
      if (queued) {
        return queued.promise || new Promise((resolve) => {
          const prev = queued.resolve;
          queued.resolve = () => {
            try {
              prev();
            } catch (_) { /* ignore */ }
            resolve();
          };
        });
      }
      // First utterance after an idle narrator: no breath delay so voice starts ASAP.
      const leadIn = !state.draining && !state.currentKey && state.queue.length === 0;
      if (meta.breathMs == null && leadIn) {
        meta = Object.assign({}, meta, { breathMs: 0 });
      }
      let settleKey = null;
      const keyPromise = new Promise((resolve) => {
        settleKey = resolve;
      });
      state.keyPromises[key] = keyPromise;
      const itemPromise = new Promise((resolve) => {
        state.queue.push({
          text: t,
          meta: meta,
          key: key,
          promise: keyPromise,
          resolve: () => {
            try {
              settleKey();
            } catch (_) { /* ignore */ }
            try {
              delete state.keyPromises[key];
            } catch (_) { /* ignore */ }
            resolve();
          },
        });
        drainQueue();
      });
      return itemPromise;
    }

    function setEnabled(on) {
      state.enabled = !!on;
      if (!state.enabled) cancel();
    }

    function setRateKey(key) {
      const prev = state.rateKey;
      state.rateKey = key || "natural";
      if (prev !== state.rateKey) state.cache.clear();
      try {
        if (state.audio) {
          state.audio.playbackRate = 1;
        }
      } catch (_) { /* ignore */ }
    }

    function setTutor(tutor) {
      const next = TUTOR_VOICES[tutor] || (tutor === "ginger" ? "ginger" : "graham");
      if (state.tutor === next) return;
      state.tutor = next;
      // Voice change invalidates cached audio (different speaker)
      state.cache.clear();
    }

    // Kick provider discovery (non-blocking)
    refreshProvider();

    return {
      noteGesture: noteGesture,
      unlock: unlock,
      cancel: cancel,
      pause: pause,
      resume: resume,
      speak: speak,
      prefetch: prefetch,
      waitUntilPlaying: waitUntilPlaying,
      promiseForKey: promiseForKey,
      setEnabled: setEnabled,
      setRateKey: setRateKey,
      setTutor: setTutor,
      refreshProvider: refreshProvider,
      getState: () => ({
        enabled: state.enabled,
        provider: state.provider,
        neuralAvailable: state.neuralAvailable,
        unlocked: state.unlocked,
        rateKey: state.rateKey,
        tutor: state.tutor,
        paused: state.paused,
        currentKey: state.currentKey,
        queueLength: state.queue.length,
        draining: state.draining,
      }),
    };
  }

  global.LucidTutorNarration = {
    create: createNarrator,
    SPEED_SPEECH: SPEED_SPEECH,
    TUTOR_VOICES: TUTOR_VOICES,
  };
})(typeof window !== "undefined" ? window : globalThis);
