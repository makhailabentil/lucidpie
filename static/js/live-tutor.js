/**
 * LucidPie Live Handwritten Tutor — page controller.
 * Streams /api/live-tutor/stream into LucidHandwriting canvas.
 */
(function () {
  "use strict";

  const STARTERS = [
    "Sketch a neuron and explain signal flow",
    "Draw the Lewis dot diagram for H₂O",
    "Why is merge sort O(n log n)?",
    "Explain the chain rule with an example",
    "Give me intuition for Bayes' theorem",
    "How does binary search work?",
  ];

  const state = {
    engine: null,
    steps: [],
    history: [],
    streaming: false,
    abort: null,
    style: "neat",
    speed: "natural",
    paper: "lined",
    ink: "black",
    writingMarker: null,
    voice: false,
    context: "",
    sessionId: null,
    sectionId: null,
    focusHeading: "",
    lastCaption: "",
  };

  const $ = (id) => document.getElementById(id);

  function getToken() {
    return localStorage.getItem("token") || "";
  }

  function requireAuth() {
    if (!getToken()) {
      const returnUrl = encodeURIComponent(window.location.pathname + window.location.search);
      window.location.href = `/login?return=${returnUrl}`;
      return false;
    }
    return true;
  }

  function setStatus(msg) {
    const el = $("ltStatus");
    if (el) el.textContent = msg || "";
  }

  function setCaption(text) {
    const el = $("ltCaption");
    if (el) el.textContent = text || "";
    const meta = $("ltStepMeta");
    const st = state.engine ? state.engine.getState() : null;
    if (meta && st) {
      meta.textContent = st.steps.length ? `${Math.min(st.stepIdx + 1, st.steps.length)} / ${st.steps.length}` : "";
    }
    if (state.voice && text && text !== state.lastCaption) {
      speak(text);
    }
    state.lastCaption = text || "";
  }

  function speak(text) {
    try {
      if (!window.speechSynthesis) return;
      window.speechSynthesis.cancel();
      const u = new SpeechSynthesisUtterance(text);
      u.rate = 1.02;
      window.speechSynthesis.speak(u);
    } catch (_) { /* ignore */ }
  }

  function rebuildScript(opts) {
    opts = opts || {};
    if (!state.engine || !window.LucidHandwriting) return;
    const script = LucidHandwriting.buildFromTutorSteps(state.steps, state.style, {});
    state.engine.setScript(script, {
      preserveTime: !!opts.preserveTime,
      autoplay: opts.autoplay !== false,
    });
    applyRate();
  }

  function applyRate() {
    if (!state.engine || !window.LucidHandwriting) return;
    const speedF = LucidHandwriting.SPEED_F[state.speed] || 1;
    const styleRate = (LucidHandwriting.STYLES[state.style] || {}).rate || 1;
    state.engine.setRate(speedF * styleRate);
  }

  function setSegActive(group, value) {
    document.querySelectorAll(`[data-group="${group}"]`).forEach((btn) => {
      btn.classList.toggle("active", btn.getAttribute("data-value") === value);
    });
  }

  function syncMarkerTray() {
    const writing = state.writingMarker; // null => main ink
    const tray = $("ltMarkerTray");
    if (!tray) return;
    tray.querySelectorAll(".lt-ink-dot").forEach((btn) => {
      const marker = btn.getAttribute("data-marker");
      const inkId = btn.getAttribute("data-ink");
      const isMain = !!inkId;
      const selected = isMain && inkId === state.ink;
      const isWriting = writing
        ? marker === writing
        : selected;
      btn.classList.toggle("is-selected", selected);
      btn.classList.toggle("is-writing", isWriting);
      btn.setAttribute("aria-pressed", selected || isWriting ? "true" : "false");
    });
    const voiceBtn = $("ltDockVoice");
    if (voiceBtn) voiceBtn.classList.toggle("is-active", !!state.voice);
    const styleBtn = $("ltDockStyle");
    if (styleBtn) {
      styleBtn.classList.toggle("is-active", state.style === "fast");
      styleBtn.title = state.style === "fast" ? "Handwriting: Fast (click for Neat)" : "Handwriting: Neat (click for Fast)";
    }
    const paperBtn = $("ltDockPaper");
    if (paperBtn) {
      paperBtn.title = "Paper: " + state.paper + " (click to cycle)";
      paperBtn.classList.toggle("is-active", state.paper === "board");
    }
  }

  function updatePlayButton(playing) {
    const btn = $("ltPlay");
    if (btn) btn.textContent = playing ? "Pause" : "Play";
  }

  async function loadContextFromQuery() {
    const params = new URLSearchParams(window.location.search);
    state.sessionId = params.get("session_id") || params.get("session") || null;
    state.sectionId = params.get("section") || null;
    const q = params.get("q") || params.get("question") || "";
    const contextParam = params.get("context");
    if (contextParam) {
      try {
        state.context = decodeURIComponent(contextParam);
      } catch (_) {
        state.context = contextParam;
      }
    }
    if (state.sessionId && state.sectionId) {
      try {
        const res = await fetch(
          `/api/notes/${encodeURIComponent(state.sessionId)}/sections/${encodeURIComponent(state.sectionId)}`,
          { headers: { Authorization: `Bearer ${getToken()}` } }
        );
        if (res.ok) {
          const data = await res.json();
          state.context = data.context || state.context;
          state.focusHeading = data.heading || "";
          const badge = $("ltContextBadge");
          if (badge) {
            badge.hidden = false;
            badge.textContent = state.focusHeading
              ? `From your notes: ${state.focusHeading}`
              : "From your LucidNotes";
          }
          if (!q && data.question) {
            const box = $("ltQuestion");
            if (box) box.value = data.question;
          }
        }
      } catch (e) {
        console.warn("Could not load note section", e);
      }
    }
    if (state.sessionId && !state.context) {
      try {
        const res = await fetch(`/api/editor/load/${encodeURIComponent(state.sessionId)}`, {
          headers: { Authorization: `Bearer ${getToken()}` },
        });
        if (res.ok) {
          const data = await res.json();
          state.context = (data.content || data.latex_content || data.markdown || "").slice(0, 8000);
          const title = data.title || "your notes";
          setStatus(`Tutoring with context from “${title}”`);
          const badge = $("ltContextBadge");
          if (badge) {
            badge.hidden = false;
            badge.textContent = `Notes: ${title}`;
          }
        }
      } catch (e) {
        console.warn("Could not load session context", e);
      }
    } else if (state.context && !state.focusHeading) {
      const badge = $("ltContextBadge");
      if (badge) {
        badge.hidden = false;
        badge.textContent = "Study material loaded";
      }
    }
    if (q) {
      $("ltQuestion").value = q;
    }
  }

  async function askQuestion(question, opts) {
    opts = opts || {};
    if (!requireAuth()) return;
    question = (question || "").trim();
    if (!question || state.streaming) return;

    if (opts.freshPage) {
      state.steps = [];
      if (state.engine) state.engine.clear();
    }

    state.history.push({ role: "user", content: question });
    appendChat("user", question);
    $("ltQuestion").value = "";
    state.streaming = true;
    state.engine && state.engine.setAwaitingMore(true);
    setStatus("Streaming tutor steps…");
    updatePlayButton(true);

    const received = [];
    const controller = new AbortController();
    state.abort = controller;

    try {
      const res = await fetch("/api/live-tutor/stream", {
        method: "POST",
        headers: {
          Authorization: `Bearer ${getToken()}`,
          "Content-Type": "application/json",
          Accept: "text/event-stream",
        },
        body: JSON.stringify({
          question: question,
          conversation_history: state.history.slice(0, -1),
          context: state.context || null,
          session_id: state.sessionId || null,
          section: state.sectionId || null,
        }),
        signal: controller.signal,
      });

      if (res.status === 401) {
        setStatus("Session expired — please sign in again");
        localStorage.removeItem("token");
        const returnUrl = encodeURIComponent(window.location.pathname + window.location.search);
        window.location.href = `/login?return=${returnUrl}`;
        return;
      }
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || `Stream failed (${res.status})`);
      }

      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buf = "";

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buf += decoder.decode(value, { stream: true });
        let sep;
        while ((sep = buf.indexOf("\n\n")) >= 0) {
          const frame = buf.slice(0, sep);
          buf = buf.slice(sep + 2);
          const dataLine = frame.split("\n").find((l) => l.startsWith("data:"));
          if (!dataLine) continue;
          let payload;
          try {
            payload = JSON.parse(dataLine.slice(5).trim());
          } catch (_) {
            continue;
          }
          if (payload.type === "status") {
            setStatus(payload.message || "");
          } else if (payload.type === "step" && payload.step) {
            received.push(payload.step);
            state.steps.push(payload.step);
            rebuildScript({ preserveTime: received.length > 1, autoplay: true });
            if (received.length === 1) {
              setCaption(payload.step.say || "");
            }
            appendChat("tutor-step", payload.step.say || "(writing…)");
          } else if (payload.type === "error") {
            setStatus(payload.message || "Tutor error");
          } else if (payload.type === "done") {
            setStatus(received.length ? "Ready for a follow-up" : "Done");
          }
        }
      }

      const summary = received.map((s) => s.say).filter(Boolean).join(" ");
      if (summary) state.history.push({ role: "assistant", content: summary.slice(0, 2000) });
    } catch (e) {
      if (e.name !== "AbortError") {
        console.error(e);
        setStatus(e.message || "Something went wrong");
        // Offline demo if stream failed with no steps
        if (!state.steps.length && window.LucidHandwriting) {
          const demo = [
            { say: "I'll sketch a quick demo while we reconnect.", lines: ["_Live Tutor_ demo board"], diagram: null },
            { say: "Ask any question once you're signed in with an API-backed account.", lines: ["Ask anything -> watch it *handwritten*"], diagram: { type: "flow", boxes: ["Ask", "Stream", "Write"] } },
          ];
          state.steps = demo;
          rebuildScript({ autoplay: true });
        }
      }
    } finally {
      state.streaming = false;
      state.abort = null;
      if (state.engine) state.engine.setAwaitingMore(false);
    }
  }

  function appendChat(role, text) {
    const list = $("ltChat");
    if (!list) return;
    const row = document.createElement("div");
    row.className = "lt-chat-row lt-chat-" + role;
    row.textContent = text;
    list.appendChild(row);
    list.scrollTop = list.scrollHeight;
  }

  function renderStarters() {
    const wrap = $("ltStarters");
    if (!wrap) return;
    wrap.innerHTML = "";
    STARTERS.forEach((s) => {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "lt-chip";
      b.textContent = s;
      b.addEventListener("click", () => askQuestion(s, { freshPage: true }));
      wrap.appendChild(b);
    });
  }

  function initEngine() {
    const canvas = $("ltCanvas");
    const wrap = $("ltCanvasWrap");
    if (!canvas || !wrap || !window.LucidHandwriting) {
      setStatus("Handwriting engine failed to load");
      return;
    }
    state.engine = LucidHandwriting.createEngine(canvas, wrap);
    state.engine.setPaper(state.paper);
    state.engine.setInk(state.ink);
    applyRate();
    state.engine.on("playing", updatePlayButton);
    state.engine.on("step", (info) => setCaption(info.cap || ""));
    state.engine.on("progress", (p) => {
      const scrub = $("ltScrub");
      if (scrub && document.activeElement !== scrub) scrub.value = String(p);
    });
    state.engine.setActiveMarkerHandler((markerId) => {
      state.writingMarker = markerId || null;
      syncMarkerTray();
    });
    syncMarkerTray();
  }

  function wireControls() {
    $("ltAskForm").addEventListener("submit", (e) => {
      e.preventDefault();
      const fresh = $("ltFreshPage").checked;
      askQuestion($("ltQuestion").value, { freshPage: fresh });
    });

    $("ltPlay").addEventListener("click", () => state.engine && state.engine.toggle());
    $("ltStep").addEventListener("click", () => state.engine && state.engine.step());
    $("ltReplay").addEventListener("click", () => state.engine && state.engine.replay());
    $("ltClear").addEventListener("click", () => {
      state.steps = [];
      if (state.engine) state.engine.clear();
      setCaption("");
      setStatus("Board cleared");
    });

    $("ltScrub").addEventListener("input", (e) => {
      if (state.engine) state.engine.scrub(parseInt(e.target.value, 10) / 1000);
    });

    $("ltVoice").addEventListener("change", (e) => {
      state.voice = !!e.target.checked;
      if (!state.voice && window.speechSynthesis) window.speechSynthesis.cancel();
    });

    document.querySelectorAll(".lt-seg button").forEach((btn) => {
      btn.addEventListener("click", () => {
        const group = btn.getAttribute("data-group");
        const value = btn.getAttribute("data-value");
        setSegActive(group, value);
        if (group === "paper") {
          state.paper = value;
          state.engine && state.engine.setPaper(value);
        } else if (group === "style") {
          state.style = value;
          rebuildScript({ preserveTime: true, autoplay: false });
          applyRate();
        } else if (group === "speed") {
          state.speed = value;
          applyRate();
        }
      });
    });

    const tray = $("ltMarkerTray");
    if (tray) {
      tray.querySelectorAll(".lt-ink-dot").forEach((btn) => {
        btn.addEventListener("click", () => {
          const inkId = btn.getAttribute("data-ink");
          if (inkId) {
            state.ink = inkId;
            state.engine && state.engine.setInk(inkId);
            syncMarkerTray();
          }
        });
      });
    }

    const paperCycle = ["lined", "graph", "board"];
    const dockPaper = $("ltDockPaper");
    if (dockPaper) {
      dockPaper.addEventListener("click", () => {
        const idx = paperCycle.indexOf(state.paper);
        const next = paperCycle[(idx + 1) % paperCycle.length];
        state.paper = next;
        setSegActive("paper", next);
        state.engine && state.engine.setPaper(next);
        syncMarkerTray();
      });
    }
    const dockStyle = $("ltDockStyle");
    if (dockStyle) {
      dockStyle.addEventListener("click", () => {
        state.style = state.style === "neat" ? "fast" : "neat";
        setSegActive("style", state.style);
        rebuildScript({ preserveTime: true, autoplay: false });
        applyRate();
        syncMarkerTray();
      });
    }
    const dockVoice = $("ltDockVoice");
    if (dockVoice) {
      dockVoice.addEventListener("click", () => {
        const voiceEl = $("ltVoice");
        state.voice = !state.voice;
        if (voiceEl) voiceEl.checked = state.voice;
        if (!state.voice && window.speechSynthesis) window.speechSynthesis.cancel();
        syncMarkerTray();
      });
    }
    const dockReplay = $("ltDockReplay");
    if (dockReplay) {
      dockReplay.addEventListener("click", () => state.engine && state.engine.replay());
    }
    const dockClear = $("ltDockClear");
    if (dockClear) {
      dockClear.addEventListener("click", () => {
        state.steps = [];
        if (state.engine) state.engine.clear();
        setCaption("");
        setStatus("Board cleared");
      });
    }
  }

  function initNavAuth() {
    const token = getToken();
    const userRaw = localStorage.getItem("user");
    let user = null;
    try { user = userRaw ? JSON.parse(userRaw) : null; } catch (_) {}
    const login = $("loginLink");
    const signup = $("signupLink");
    const profile = $("profileContainer");
    const circle = $("profileCircle");
    if (token) {
      if (login) login.style.setProperty("display", "none", "important");
      if (signup) signup.style.setProperty("display", "none", "important");
      if (profile) profile.style.setProperty("display", "block", "important");
      if (circle) {
        const name = (user && (user.name || user.email)) || "U";
        circle.textContent = name.charAt(0).toUpperCase();
      }
    } else {
      if (login) login.style.display = "";
      if (signup) signup.style.display = "";
      if (profile) profile.style.display = "none";
    }
  }

  document.addEventListener("DOMContentLoaded", async () => {
    initNavAuth();
    renderStarters();
    initEngine();
    wireControls();
    setSegActive("paper", state.paper);
    setSegActive("style", state.style);
    setSegActive("speed", state.speed);
    syncMarkerTray();
    await loadContextFromQuery();
    const params = new URLSearchParams(window.location.search);
    const autoQ = params.get("q") || params.get("question");
    if (!getToken()) {
      setStatus("Sign in to ask the live handwritten tutor");
    } else if (!(autoQ && getToken())) {
      setStatus(
        state.focusHeading
          ? `Ready to explain “${state.focusHeading}” from your LucidNotes`
          : "Ask a question — the pen starts as soon as the first step streams in"
      );
    }
    // Auto-ask if question provided via URL (including a LucidNotes section handoff)
    if (autoQ && getToken()) {
      askQuestion(autoQ, { freshPage: true });
    }
  });
})();
