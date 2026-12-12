/**
 * LucidPie Live Handwritten Tutor — page controller.
 * Streams /api/live-tutor/stream into LucidHandwriting canvas.
 */
(function () {
  "use strict";

  const STARTERS = [
    "Walk me through an RLC bandpass filter with the transfer function",
    "Explain nephron filtration with a labeled diagram",
    "Trace Dijkstra's shortest path step by step",
    "Tell the story of how One Direction formed (July 2010)",
    "Sketch a neuron and explain signal flow",
    "Why is merge sort O(n log n)?",
  ];

  const state = {
    engine: null,
    narrator: null,
    steps: [],
    history: [],
    streaming: false,
    abort: null,
    style: "neat",
    speed: "1x",
    paper: "lined",
    ink: "black",
    writingMarker: null,
    voice: true,
    context: "",
    sessionId: null,
    lastCaption: "",
    lastNarrationKey: "",
    activeCheckIn: null,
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
    state.lastCaption = text || "";
  }

  function stepNarrationText(stepOrInfo) {
    if (!stepOrInfo) return "";
    // Prefer dedicated narration (spoken lecture). Never fall back to joining board lines.
    return (
      stepOrInfo.narration ||
      (stepOrInfo.step && stepOrInfo.step.narration) ||
      stepOrInfo.speech ||
      stepOrInfo.say ||
      stepOrInfo.cap ||
      ""
    ).trim();
  }

  function speakNarration(text, key) {
    if (!state.voice || !text || !state.narrator) return;
    const k = key != null ? String(key) : text.slice(0, 64);
    if (k && k === state.lastNarrationKey) return;
    state.lastNarrationKey = k;
    state.narrator.speak(text, { key: k });
  }

  function prefetchUpcoming(fromIndex) {
    if (!state.narrator || !state.voice) return;
    const steps = state.steps || [];
    for (let i = fromIndex + 1; i < Math.min(steps.length, fromIndex + 3); i++) {
      const n = stepNarrationText(steps[i]);
      if (n) state.narrator.prefetch(n);
    }
  }

  function stopVoice() {
    state.lastNarrationKey = "";
    if (state.narrator) state.narrator.cancel();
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
    const q = params.get("q") || params.get("question") || "";
    const contextParam = params.get("context");
    if (contextParam) {
      try {
        state.context = decodeURIComponent(contextParam);
      } catch (_) {
        state.context = contextParam;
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
    } else if (state.context) {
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

  function hideCheckIn() {
    const panel = $("ltCheckIn");
    if (panel) {
      panel.hidden = true;
      panel.setAttribute("aria-hidden", "true");
    }
    state.activeCheckIn = null;
  }

  function showCheckIn(payload) {
    const panel = $("ltCheckIn");
    const promptEl = $("ltCheckInPrompt");
    const choicesEl = $("ltCheckInChoices");
    const feedbackEl = $("ltCheckInFeedback");
    if (!panel || !promptEl || !choicesEl) return;
    const ci = payload && payload.check_in;
    if (!ci || !ci.prompt) {
      hideCheckIn();
      return;
    }
    state.activeCheckIn = { index: payload.index, check_in: ci };
    promptEl.textContent = ci.prompt;
    if (feedbackEl) feedbackEl.textContent = "";
    choicesEl.innerHTML = "";
    const choices = Array.isArray(ci.choices) ? ci.choices : [];
    choices.forEach((label) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "lt-checkin-choice";
      btn.textContent = label;
      btn.addEventListener("click", () => answerCheckIn(label));
      choicesEl.appendChild(btn);
    });
    // Free-response path when no choices: still show Skip; optional quick "I'm ready" affirmation.
    if (!choices.length) {
      const ready = document.createElement("button");
      ready.type = "button";
      ready.className = "lt-checkin-choice";
      ready.textContent = "I'm ready — continue";
      ready.addEventListener("click", () => answerCheckIn("__ready__"));
      choicesEl.appendChild(ready);
    }
    panel.hidden = false;
    panel.setAttribute("aria-hidden", "false");
    // Speak the check-in invitation (narration of that beat + prompt), not board shorthand.
    const stepNarr = stepNarrationText(payload.step || payload);
    const spoken = stepNarr || ("Quick check-in. " + ci.prompt);
    speakNarration(spoken, "checkin-" + (payload.index != null ? payload.index : "x"));
  }

  function answerCheckIn(choice) {
    const active = state.activeCheckIn;
    if (!active || !state.engine) return;
    const ci = active.check_in || {};
    const feedbackEl = $("ltCheckInFeedback");
    if (choice !== "__ready__" && ci.answer) {
      const ok = String(choice).trim().toLowerCase() === String(ci.answer).trim().toLowerCase();
      if (feedbackEl) {
        feedbackEl.textContent = ok
          ? (ci.hint ? "Nice — " + ci.hint : "Nice — let's keep going.")
          : (ci.hint ? "Close — " + ci.hint : "Good try — watch the next board move.");
      }
    } else if (feedbackEl) {
      feedbackEl.textContent = ci.hint || "Alright — continuing.";
    }
    stopVoice();
    // Brief beat so feedback is readable, then resume teaching
    setTimeout(() => {
      hideCheckIn();
      state.engine.resumeAfterCheckIn(active.index);
    }, choice === "__ready__" ? 180 : 650);
  }

  function skipCheckIn() {
    const active = state.activeCheckIn;
    stopVoice();
    hideCheckIn();
    if (state.engine) state.engine.resumeAfterCheckIn(active ? active.index : undefined);
    setStatus("Keeping teaching…");
  }

  function syncPageNav(info) {
    const pages = (info && info.pages) || (state.engine && state.engine.getPage().pages) || 1;
    const page = (info && typeof info.page === "number") ? info.page : (state.engine ? state.engine.getPage().page : 0);
    const nav = $("ltPageNav");
    if (!nav) return;
    nav.hidden = pages < 2;
    nav.querySelectorAll("[data-page]").forEach((btn) => {
      const p = parseInt(btn.getAttribute("data-page"), 10);
      btn.classList.toggle("is-active", p === page);
      btn.setAttribute("aria-pressed", p === page ? "true" : "false");
      // Hide unused page buttons beyond available pages
      if (p === 0) btn.hidden = false;
      else if (p === 1) btn.hidden = pages < 2;
      else btn.hidden = p >= pages;
    });
  }

  function initNarrator() {
    if (!window.LucidTutorNarration) return;
    state.narrator = LucidTutorNarration.create({
      getToken: getToken,
      enabled: state.voice,
      rateKey: state.speed,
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
    state.engine.on("playing", (playing) => {
      updatePlayButton(playing);
      if (!state.narrator) return;
      if (playing) state.narrator.resume();
      else state.narrator.pause();
    });
    state.engine.on("step", (info) => {
      setCaption(info.cap || "");
      if (typeof info.page === "number") syncPageNav({ page: info.page, pages: state.engine.getPage().pages });
      // Speak narration in sync with the board beat (separate from concise lines).
      if (!info.check_in) {
        const narr = stepNarrationText(info);
        if (narr) {
          speakNarration(narr, "step-" + (info.index != null ? info.index : narr.slice(0, 24)));
          prefetchUpcoming(typeof info.index === "number" ? info.index : 0);
        }
      }
    });
    state.engine.on("checkin", (payload) => showCheckIn(payload));
    state.engine.on("checkin-done", () => hideCheckIn());
    state.engine.on("page", (info) => syncPageNav(info));
    state.engine.on("progress", (p) => {
      const scrub = $("ltScrub");
      if (scrub && document.activeElement !== scrub) scrub.value = String(p);
    });
    state.engine.setActiveMarkerHandler((markerId) => {
      state.writingMarker = markerId || null;
      syncMarkerTray();
    });
    syncMarkerTray();
    syncPageNav({ page: 0, pages: 1 });
  }

  function wireControls() {
    $("ltAskForm").addEventListener("submit", (e) => {
      e.preventDefault();
      const fresh = $("ltFreshPage").checked;
      askQuestion($("ltQuestion").value, { freshPage: fresh });
    });

    $("ltPlay").addEventListener("click", () => {
      if (state.narrator) state.narrator.unlock();
      state.engine && state.engine.toggle();
    });
    $("ltStep").addEventListener("click", () => {
      if (state.narrator) state.narrator.unlock();
      stopVoice();
      state.engine && state.engine.step();
    });
    $("ltReplay").addEventListener("click", () => {
      if (state.narrator) state.narrator.unlock();
      stopVoice();
      state.engine && state.engine.replay();
    });
    $("ltClear").addEventListener("click", () => {
      state.steps = [];
      hideCheckIn();
      stopVoice();
      if (state.engine) state.engine.clear();
      setCaption("");
      setStatus("Board cleared");
      syncPageNav({ page: 0, pages: 1 });
    });

    const skipBtn = $("ltCheckInSkip");
    if (skipBtn) skipBtn.addEventListener("click", () => skipCheckIn());

    document.querySelectorAll("#ltPageNav [data-page]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const p = parseInt(btn.getAttribute("data-page"), 10);
        if (state.engine) state.engine.goToPage(p);
        syncPageNav({ page: p, pages: state.engine ? state.engine.getPage().pages : 1 });
      });
    });

    $("ltScrub").addEventListener("input", (e) => {
      stopVoice();
      if (state.engine) state.engine.scrub(parseInt(e.target.value, 10) / 1000);
      hideCheckIn();
    });

    $("ltVoice").addEventListener("change", (e) => {
      state.voice = !!e.target.checked;
      if (state.narrator) state.narrator.setEnabled(state.voice);
      if (!state.voice) stopVoice();
      syncMarkerTray();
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
          if (state.narrator) state.narrator.setRateKey(value);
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
        if (state.narrator) {
          state.narrator.unlock();
          state.narrator.setEnabled(state.voice);
        }
        if (!state.voice) stopVoice();
        syncMarkerTray();
      });
    }
    const dockReplay = $("ltDockReplay");
    if (dockReplay) {
      dockReplay.addEventListener("click", () => {
        stopVoice();
        state.engine && state.engine.replay();
      });
    }
    const dockClear = $("ltDockClear");
    if (dockClear) {
      dockClear.addEventListener("click", () => {
        state.steps = [];
        hideCheckIn();
        stopVoice();
        if (state.engine) state.engine.clear();
        setCaption("");
        setStatus("Board cleared");
        syncPageNav({ page: 0, pages: 1 });
      });
    }

    // iOS Safari audio unlock on first user gesture anywhere in the lecture UI
    const unlockOnce = () => {
      if (state.narrator) state.narrator.unlock();
    };
    ["pointerdown", "touchstart", "keydown"].forEach((evt) => {
      document.addEventListener(evt, unlockOnce, { once: true, passive: true });
    });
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
    if (token && user) {
      if (login) login.style.display = "none";
      if (signup) signup.style.display = "none";
      if (profile) profile.style.display = "block";
      if (circle) {
        const name = user.name || user.email || "U";
        circle.textContent = name.charAt(0).toUpperCase();
      }
    } else {
      if (login) login.style.display = "";
      if (signup) signup.style.display = "";
      if (profile) profile.style.display = "none";
    }
  }

  function loadCheckInFixture() {
    // Short board for stress / QA: hits a check-in quickly, then Page 2 + a second check-in.
    // Narration is conversational; board lines stay terse shorthand.
    const fixture = [
      {
        narration:
          "We'll warm up with one quick prediction, then keep teaching. " +
          "I'm talking through the plan while the board only shows a tiny prompt — " +
          "the way a real teacher talks more than they write.",
        say: "Warm-up, then a quick check-in",
        lines: ["_Quick warm-up_"],
        check_in: {
          prompt: "Predict the first move — what should we do first?",
          choices: ["Name what we know", "Jump to the final answer"],
          answer: "Name what we know",
          hint: "Start from what's given, then reason forward.",
        },
      },
      {
        narration:
          "Fresh page for the worked board. We'll walk the mechanism carefully — " +
          "setup, reason, check — while the ink stays short and scannable.",
        say: "Worked board on a fresh page",
        lines: ["_Worked board_", "Setup -> Reason -> Check"],
        new_page: true,
        color: "blue",
      },
      {
        narration:
          "One more check before we wrap — try restating the key idea in your own words. " +
          "If you'd rather keep listening, that's fine too; either path continues the lecture.",
        say: "Check yourself, then wrap",
        lines: [{ text: "==Key idea==", color: "red" }],
        check_in: {
          prompt: "Want to try restating the key idea, or keep going?",
          choices: ["I'll try restating", "Keep teaching"],
          answer: "I'll try restating",
          hint: "Either way is fine — the board will keep moving.",
        },
      },
    ];
    state.steps = fixture;
    state.speed = "2x";
    setSegActive("speed", "2x");
    applyRate();
    if (state.narrator) state.narrator.setRateKey("2x");
    if (state.engine) state.engine.setRate(4.2);
    rebuildScript({ autoplay: true });
    setStatus("Check-in fixture loaded — answer or tap Skip");
  }

  document.addEventListener("DOMContentLoaded", async () => {
    initNavAuth();
    renderStarters();
    initNarrator();
    initEngine();
    wireControls();
    // Sync voice checkbox with default-on lecture voice
    const voiceEl = $("ltVoice");
    if (voiceEl) {
      state.voice = !!voiceEl.checked;
      if (state.narrator) state.narrator.setEnabled(state.voice);
    }
    setSegActive("paper", state.paper);
    setSegActive("style", state.style);
    setSegActive("speed", state.speed);
    syncMarkerTray();
    await loadContextFromQuery();
    if (!getToken()) {
      setStatus("Sign in to ask the live handwritten tutor");
    } else {
      setStatus("Ask a question — the pen starts as soon as the first step streams in");
    }
    // Auto-ask if question provided via URL
    const params = new URLSearchParams(window.location.search);
    const fixture = params.get("fixture");
    if (fixture === "checkin") {
      loadCheckInFixture();
      return;
    }
    const autoQ = params.get("q") || params.get("question");
    if (autoQ && getToken()) {
      askQuestion(autoQ, { freshPage: true });
    }
  });
})();
