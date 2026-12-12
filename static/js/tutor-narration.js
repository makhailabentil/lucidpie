/**
 * LucidPie Live Tutor narration — neural TTS with browser speechSynthesis fallback.
 *
 * Speaks the spoken `narration` script (NOT board lines). Prefetches the next beat
 * while the current one plays. Honors mute, pause, speed (1x/1.5x/2x), cancel on
 * skip/scrub, and iOS Safari audio unlock on first user gesture.
 */
(function (global) {
  "use strict";

  const SPEED_SPEECH = {
    slow: 0.9,
    natural: 1,
    fast: 1.55,
    "1x": 1,
    "1.5x": 1.5,
    "2x": 1.85,
  };

  function createNarrator(opts) {
    opts = opts || {};
    const getToken = opts.getToken || (() => "");
    const statusUrl = opts.statusUrl || "/api/live-tutor/tts/status";
    const ttsUrl = opts.ttsUrl || "/api/live-tutor/tts";

    const state = {
      enabled: opts.enabled !== false,
      rateKey: opts.rateKey || "1x",
      unlocked: false,
      provider: "browser", // browser | openai
      neuralAvailable: false,
      paused: false,
      currentKey: null,
      audio: null,
      utter: null,
      cache: new Map(), // text -> ArrayBuffer | 'browser'
      prefetching: new Set(),
      silentGain: null,
      silentCtx: null,
      gen: 0,
    };

    function speechRate() {
      return SPEED_SPEECH[state.rateKey] || 1;
    }

    function cancel() {
      state.gen += 1;
      state.currentKey = null;
      try {
        if (state.audio) {
          state.audio.onended = null;
          state.audio.onerror = null;
          state.audio.pause();
          state.audio.src = "";
          state.audio = null;
        }
      } catch (_) { /* ignore */ }
      try {
        if (global.speechSynthesis) global.speechSynthesis.cancel();
      } catch (_) { /* ignore */ }
      state.utter = null;
    }

    function pause() {
      state.paused = true;
      try {
        if (state.audio && !state.audio.paused) state.audio.pause();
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
        if (state.audio && state.audio.paused && state.audio.src) {
          const p = state.audio.play();
          if (p && p.catch) p.catch(() => {});
        }
      } catch (_) { /* ignore */ }
      try {
        if (global.speechSynthesis && global.speechSynthesis.paused) {
          global.speechSynthesis.resume();
        }
      } catch (_) { /* ignore */ }
    }

    /** iOS Safari: unlock audio on first user tap/click. */
    function unlock() {
      if (state.unlocked) return;
      state.unlocked = true;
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
        // Warm speechSynthesis voices list (iOS often needs a gesture)
        if (global.speechSynthesis) {
          global.speechSynthesis.getVoices();
          const u = new SpeechSynthesisUtterance(" ");
          u.volume = 0;
          global.speechSynthesis.speak(u);
          global.speechSynthesis.cancel();
        }
      } catch (_) { /* ignore */ }
      try {
        const a = new Audio();
        a.src =
          "data:audio/mp3;base64,//uQZAAAAAAAAAAAAAAAAAAAAAAAWGluZwAAAA8AAAACAAACcQCAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICA//////////////////////////////////////////////////////////////////8AAAA8TEFNRTMuMTAwAc0AAAAAAAAAABSAJAJAQgAAgAAAA/GaaY7///////////////////////////////////////////w==";
        a.volume = 0.01;
        const p = a.play();
        if (p && p.then) p.then(() => a.pause()).catch(() => {});
      } catch (_) { /* ignore */ }
    }

    async function refreshProvider() {
      try {
        const res = await fetch(statusUrl, {
          headers: getToken() ? { Authorization: "Bearer " + getToken() } : {},
        });
        if (!res.ok) {
          state.neuralAvailable = false;
          state.provider = "browser";
          return;
        }
        const data = await res.json();
        state.neuralAvailable = !!(data && data.available);
        state.provider = state.neuralAvailable ? (data.provider || "openai") : "browser";
      } catch (_) {
        state.neuralAvailable = false;
        state.provider = "browser";
      }
    }

    function pickBrowserVoice() {
      if (!global.speechSynthesis) return null;
      const voices = global.speechSynthesis.getVoices() || [];
      const preferred = voices.find((v) => /en(-|_)US/i.test(v.lang) && /natural|enhanced|premium|samantha|google|aria|jenny/i.test(v.name))
        || voices.find((v) => /en(-|_)GB/i.test(v.lang))
        || voices.find((v) => /^en/i.test(v.lang));
      return preferred || null;
    }

    function speakBrowser(text, key, gen) {
      return new Promise((resolve) => {
        if (!global.speechSynthesis) {
          resolve();
          return;
        }
        try {
          global.speechSynthesis.cancel();
        } catch (_) { /* ignore */ }
        const u = new SpeechSynthesisUtterance(text);
        u.rate = speechRate();
        u.pitch = 1;
        u.lang = "en-US";
        const voice = pickBrowserVoice();
        if (voice) u.voice = voice;
        state.utter = u;
        u.onend = () => {
          if (gen === state.gen) state.currentKey = null;
          resolve();
        };
        u.onerror = () => {
          if (gen === state.gen) state.currentKey = null;
          resolve();
        };
        if (state.paused) {
          resolve();
          return;
        }
        global.speechSynthesis.speak(u);
      });
    }

    async function fetchNeural(text) {
      const cached = state.cache.get(text);
      if (cached && cached !== "browser") return cached;
      if (cached === "browser") return null;
      if (!state.neuralAvailable) return null;
      const token = getToken();
      try {
        const res = await fetch(ttsUrl, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            Accept: "audio/mpeg",
            ...(token ? { Authorization: "Bearer " + token } : {}),
          },
          body: JSON.stringify({
            text: text,
            speed: speechRate(),
            voice: "nova",
          }),
        });
        if (res.status === 503 || res.status === 501) {
          state.cache.set(text, "browser");
          state.neuralAvailable = false;
          state.provider = "browser";
          return null;
        }
        if (!res.ok) {
          state.cache.set(text, "browser");
          return null;
        }
        const buf = await res.arrayBuffer();
        if (!buf || !buf.byteLength) {
          state.cache.set(text, "browser");
          return null;
        }
        state.cache.set(text, buf);
        return buf;
      } catch (_) {
        state.cache.set(text, "browser");
        return null;
      }
    }

    function playBuffer(buf, key, gen) {
      return new Promise((resolve) => {
        try {
          const blob = new Blob([buf], { type: "audio/mpeg" });
          const url = URL.createObjectURL(blob);
          const audio = new Audio();
          audio.src = url;
          audio.playbackRate = Math.max(0.7, Math.min(2, speechRate()));
          state.audio = audio;
          audio.onended = () => {
            URL.revokeObjectURL(url);
            if (gen === state.gen) state.currentKey = null;
            resolve();
          };
          audio.onerror = () => {
            URL.revokeObjectURL(url);
            if (gen === state.gen) state.currentKey = null;
            resolve();
          };
          if (state.paused) {
            resolve();
            return;
          }
          const p = audio.play();
          if (p && p.catch) {
            p.catch(() => {
              // Autoplay blocked — fall back to browser TTS
              URL.revokeObjectURL(url);
              speakBrowser(state._lastText || "", key, gen).then(resolve);
            });
          }
        } catch (_) {
          resolve();
        }
      });
    }

    async function prefetch(text) {
      const t = String(text || "").trim();
      if (!t || !state.enabled || !state.neuralAvailable) return;
      if (state.cache.has(t) || state.prefetching.has(t)) return;
      state.prefetching.add(t);
      try {
        await fetchNeural(t);
      } finally {
        state.prefetching.delete(t);
      }
    }

    async function speak(text, meta) {
      meta = meta || {};
      const t = String(text || "").trim();
      if (!state.enabled || !t) return;
      unlock();
      cancel();
      const gen = state.gen;
      const key = meta.key != null ? String(meta.key) : t.slice(0, 48);
      state.currentKey = key;
      state._lastText = t;
      state.paused = false;

      const buf = await fetchNeural(t);
      if (gen !== state.gen) return;
      if (buf) {
        await playBuffer(buf, key, gen);
        return;
      }
      await speakBrowser(t, key, gen);
    }

    function setEnabled(on) {
      state.enabled = !!on;
      if (!state.enabled) cancel();
    }

    function setRateKey(key) {
      state.rateKey = key || "1x";
      try {
        if (state.audio) state.audio.playbackRate = Math.max(0.7, Math.min(2, speechRate()));
      } catch (_) { /* ignore */ }
    }

    // Kick provider discovery (non-blocking)
    refreshProvider();

    return {
      unlock: unlock,
      cancel: cancel,
      pause: pause,
      resume: resume,
      speak: speak,
      prefetch: prefetch,
      setEnabled: setEnabled,
      setRateKey: setRateKey,
      refreshProvider: refreshProvider,
      getState: () => ({
        enabled: state.enabled,
        provider: state.provider,
        neuralAvailable: state.neuralAvailable,
        unlocked: state.unlocked,
        rateKey: state.rateKey,
        paused: state.paused,
        currentKey: state.currentKey,
      }),
    };
  }

  global.LucidTutorNarration = {
    create: createNarrator,
    SPEED_SPEECH: SPEED_SPEECH,
  };
})(typeof window !== "undefined" ? window : globalThis);
