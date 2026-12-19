/**
 * LucidPie Live Handwritten Tutor — page controller.
 * Streams /api/live-tutor/stream into LucidHandwriting canvas.
 */
(function () {
  "use strict";

  const LS_TUTOR = "lucidpie-tutor-voice";
  const LS_SPEED = "lucidpie-tutor-speed";
  const LS_VOICE = "lucidpie-tutor-voice-on";
  const LS_BP = "lucidpie-brownie-points";
  const LS_TUTOR_FLOAT = "lucidpie-tutor-float";
  const BP_GOAL = 250;

  const BP_DEFAULT_LOG = [
    { label: "Daily streak", amount: 15, ts: Date.now() - 86400000 * 3 },
    { label: "Quick check nailed", amount: 25, ts: Date.now() - 86400000 * 2 },
    { label: "Lesson finished", amount: 20, ts: Date.now() - 3600000 },
  ];

  function loadTutorPref() {
    try {
      const v = localStorage.getItem(LS_TUTOR);
      return v === "ginger" ? "ginger" : "graham";
    } catch (_) {
      return "graham";
    }
  }
  function loadSpeedPref() {
    try {
      const v = localStorage.getItem(LS_SPEED);
      if (v === "slow" || v === "natural" || v === "fast") return v;
      if (v === "1x") return "natural";
      if (v === "1.5x" || v === "2x") return "fast";
    } catch (_) { /* ignore */ }
    return "natural";
  }
  function loadVoicePref() {
    try {
      const v = localStorage.getItem(LS_VOICE);
      if (v === "0") return false;
      if (v === "1") return true;
    } catch (_) { /* ignore */ }
    return true;
  }

  function shortName(tutor) {
    return tutor === "ginger" ? "Ginger" : "Graham";
  }

  function kindOf(name, kind) {
    if (kind && typeof kind === "string") return kind.toLowerCase();
    const n = String(name || "").toLowerCase();
    if (/\.(pdf)$/.test(n)) return "pdf";
    if (/\.(pptx?|key)$/.test(n)) return "doc";
    if (/\.(docx?|rtf)$/.test(n)) return "doc";
    if (/\.(png|jpe?g|gif|webp|bmp|tiff?)$/.test(n)) return "img";
    if (/\.(txt|md|markdown)$/.test(n)) return "note";
    if (/link|\.url/.test(n)) return "link";
    if (/drive|gdoc/.test(n)) return "drive";
    return "doc";
  }

  function formatMaterialsPayload(materials) {
    return (materials || [])
      .map((m) => {
        const name = (m.name || m.file || m.id || "").trim();
        const text = (m.text || m.text_excerpt || m.content || "").trim();
        if (!name && !text) return null;
        const out = { name: name || "material", text };
        if (m.kind) out.kind = m.kind;
        return out;
      })
      .filter(Boolean);
  }

  function bpStorageKey() {
    const uid = getUserId();
    return uid ? `${LS_BP}:${uid}` : LS_BP;
  }

  function bpApplyAward(score, log, amount, label) {
    const next = (score | 0) + (amount | 0);
    const entry = { label: label || "Brownie Points", amount: amount | 0, ts: Date.now() };
    const nextLog = [entry].concat(Array.isArray(log) ? log : []).slice(0, 24);
    return { score: next, log: nextLog };
  }

  const state = {
    engine: null,
    narrator: null,
    mascot: null,
    mascotMobile: null,
    steps: [],
    history: [],
    streaming: false,
    abort: null,
    style: "neat",
    speed: loadSpeedPref(),
    paper: "lined",
    ink: "black",
    writingMarker: null,
    voice: loadVoicePref(),
    tutor: loadTutorPref(),
    context: "",
    materials: [],
    webSearch: false,
    sessionId: null,
    lastCaption: "",
    lastNarrationKey: "",
    activeCheckIn: null,
    captionTimeline: null,
    captionWordIdx: -1,
    fullscreen: false,
    fsMode: null,
    fsChatOpen: false,
    chatHome: null,
    unreadChat: false,
    chatMin: false,
    tutorFloating: false,
    tutorFloatBeforeFs: null,
    freshPageOn: false,
    quickCheckShown: false,
    lessonBpAwardedForTurn: false,
    brownie: { score: 0, log: [], streak: 0 },
    tutorSessionId: null,
    spokenStepKeys: {},
    voicePausedByUser: false,
    // Lesson bar: the student paused (pen + voice), the furthest point drawn (DVR live edge),
    // a seek that still needs the voice re-synced on play, and a one-step play that must stop.
    userPaused: false,
    tbarMaxT: 0,
    tbarResync: false,
    tbarDragging: false,
    stepHoldIdx: null,
    voicePausedByCollapse: false,
    enginePausedByCollapse: false,
    voicePausedByHide: false,
    deskMq: null,
    boardOptions: { pitch: 80 },
  };

  function refreshBoardOptions() {
    let w = 1280;
    try {
      w = window.innerWidth || (document.documentElement && document.documentElement.clientWidth) || w;
    } catch (_) { /* ignore */ }
    // Same ruling as the approved notebook demos on every device: pitch 80 divides the
    // 720-unit page, so the paper is one continuous phase and every baseline sits on a rule.
    state.boardOptions = {
      pitch: 80,
      marginX: w <= 480 ? 120 : 140,
      topY: 100,
      stepGap: 0,
      // Diagram labels are drawn in 1200-unit board space; on a phone that is ~3x smaller.
      labelScale: w <= 480 ? 1.45 : 1,
      // Sample lessons (for visitors) were taught with the newest board rules, so they draw with the newest layout.
      // The newer board layout is on for everyone (the owner can compare with ?preview=classic).
      layoutV2: !!state.sampleId || (function () { try { return localStorage.getItem("lucidpie-preview") !== "classic"; } catch (_) { return true; } })(),
    };
  }
  refreshBoardOptions();

  const $ = (id) => document.getElementById(id);

  function getToken() {
    return localStorage.getItem("token") || "";
  }

  function getUserId() {
    try {
      const raw = localStorage.getItem("user");
      if (!raw) return null;
      const u = JSON.parse(raw);
      const id = u && (u.id || u.user_id || u.sub);
      return id != null ? String(id) : null;
    } catch (_) {
      return null;
    }
  }

  // ---- Sample lessons for visitors: tap an example, watch a real lesson, then sign up to ask your own.
  let _samplesP = null;
  function loadSamples() {
    if (!_samplesP) {
      _samplesP = fetch("/api/live-tutor/samples")
        .then((r) => (r.ok ? r.json() : { samples: [] }))
        .then((d) => (d && Array.isArray(d.samples) ? d.samples : []))
        .catch(() => []);
    }
    return _samplesP;
  }

  function sampleButtons(list, exceptId) {
    const wrap = document.createElement("div");
    wrap.className = "lt-sample-list";
    list.filter((x) => x.id !== exceptId).forEach((x) => {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "lt-sample";
      b.innerHTML = '<span class="lt-sample-kind"></span><span class="lt-sample-q"></span>';
      b.querySelector(".lt-sample-kind").textContent = x.kind || "";
      b.querySelector(".lt-sample-q").textContent = x.label || x.question;
      b.addEventListener("click", () => playSample(x));
      wrap.appendChild(b);
    });
    return wrap;
  }

  function playSample(x) {
    document.body.classList.remove("lt-sample-done");
    const gate = $("ltGuestGate");
    if (gate) gate.hidden = true;
    document.querySelectorAll(".lt-sample-end").forEach((n) => n.remove());
    askQuestion(x.question, { sample: x.id, display: x.label || x.question, freshPage: true });
  }

  function appendSampleEnd() {
    const list = $("ltChat");
    if (!list || getToken()) return;
    document.body.classList.add("lt-sample-done");
    const lab = document.querySelector(".lt-guest-strip-head");
    if (lab) lab.textContent = "Liked it? Ask your own, or watch another";
    const card = document.createElement("section");
    card.className = "lt-sample-end";
    const ret = encodeURIComponent(window.location.pathname + window.location.search);
    card.innerHTML =
      "<h3>Now ask your own question</h3>" +
      "<p>That was a real lesson from your tutor. Make a free account and ask about anything you're studying.</p>" +
      '<a class="lt-guest-primary" href="/signup?return=' + ret + '">Create a free account</a>' +
      '<a class="lt-guest-secondary" href="/login?return=' + ret + '">Sign in</a>' +
      '<div class="lt-sample-more">Or watch another one</div>';
    loadSamples().then((all) => {
      if (all.length > 1) card.appendChild(sampleButtons(all, state.sampleId));
    });
    list.appendChild(card);
    try { card.scrollIntoView({ block: "nearest", behavior: "smooth" }); } catch (_) { /* ignore */ }
  }

  const LS_PENDING_Q = "lucidpie-pending-question";

  /** Visitors: the type bar stays, and sample lessons sit right above it ("Try these"). */
  function initGuest() {
    document.body.classList.add("lt-guest");
    const comp = $("ltComposer");
    if (!comp || $("ltGuestStrip")) return;
    loadSamples().then((all) => {
      if (!all.length || $("ltGuestStrip")) return;
      const strip = document.createElement("div");
      strip.className = "lt-guest-strip";
      strip.id = "ltGuestStrip";
      strip.innerHTML = '<div class="lt-guest-strip-head">Try these!</div><div class="lt-guest-strip-row"></div>';
      const row = strip.querySelector(".lt-guest-strip-row");
      const join = document.createElement("a");
      join.className = "lt-guest-pill lt-guest-pill-join";
      join.href = "/signup?return=" + encodeURIComponent(window.location.pathname + window.location.search);
      join.textContent = "Ask your own: sign up free";
      row.appendChild(join);
      all.forEach((x) => {
        const b = document.createElement("button");
        b.type = "button";
        b.className = "lt-guest-pill";
        b.setAttribute("aria-label", "Watch a sample lesson: " + (x.label || x.question));
        b.innerHTML =
          '<span class="lt-gp-text"><span class="lt-gp-kind"></span><span class="lt-gp-q"></span></span>' +
          '<span class="lt-gp-play" aria-hidden="true"><svg viewBox="0 0 24 24" width="14" height="14"><path d="M8 5.5v13l10.5-6.5z" fill="currentColor"/></svg></span>';
        b.querySelector(".lt-gp-kind").textContent = x.kind || "Sample";
        b.querySelector(".lt-gp-q").textContent = x.label || x.question;
        b.addEventListener("click", () => playSample(x));
        row.appendChild(b);
      });
      comp.insertBefore(strip, comp.firstChild);
    });
  }

  /** A visitor asked their own question: that needs an account (so free usage can be counted). */
  function showGuestGate(question) {
    const gate = $("ltGuestGate");
    document.body.classList.add("lt-guest");
    if (question) {
      try { localStorage.setItem(LS_PENDING_Q, String(question).slice(0, 2000)); } catch (_) { /* ignore */ }
    }
    if (!gate) return;
    gate.hidden = false;
    const ret = encodeURIComponent(window.location.pathname + window.location.search);
    const login = $("ltGuestLogin");
    const signup = $("ltGuestSignup");
    if (login) login.href = "/login?return=" + ret;
    if (signup) signup.href = "/signup?return=" + ret;
    // Phones keep the chat folded away: open it so the sign-in card is seen.
    const P = window.LucidLiveTutorProduct;
    if (P && typeof P.openChat === "function") {
      try { P.openChat(); } catch (_) { /* ignore */ }
    }
    try { gate.scrollIntoView({ block: "nearest", behavior: "smooth" }); } catch (_) { /* ignore */ }
  }

  /** After signing in, the question they typed as a visitor is waiting in the type bar. */
  function restorePendingQuestion() {
    let q = "";
    try { q = localStorage.getItem(LS_PENDING_Q) || ""; localStorage.removeItem(LS_PENDING_Q); } catch (_) { /* ignore */ }
    const ta = $("ltQuestion");
    if (q && ta && !ta.value) {
      ta.value = q;
      try { autoResizeQuestion(); } catch (_) { /* ignore */ }
      try { syncSendEnabled(); } catch (_) { /* ignore */ }
    }
  }

  function requireAuth(question) {
    if (!getToken()) {
      showGuestGate(question);
      return false;
    }
    return true;
  }

  function placeBrownieInNav() {
    const wrap = $("ltBpWrap");
    const links = $("navLinks");
    const login = $("loginLink");
    const ham = $("hamburgerMenu");
    if (!wrap) return;
    // App pages on a laptop: the points sit at the top right of the page (the top bar is the sidebar).
    const appTop = document.querySelector(".lp-app-tr");
    if (appTop && document.body.classList.contains("lp-app") && isDesktop()) {
      if (wrap.parentNode !== appTop) appTop.appendChild(wrap);
      return;
    }
    const right = document.querySelector("nav.lp-nav .lp-nav-right");
    if (right) {
      if (wrap.parentNode !== right) right.insertBefore(wrap, right.firstChild);
      return;
    }
    if (!links || !login) return;
    if (isDesktop()) {
      links.insertBefore(wrap, login);
    } else if (ham && ham.parentNode) {
      ham.parentNode.insertBefore(wrap, ham);
    }
  }

  function isDesktop() {
    try {
      return window.matchMedia("(min-width: 960px)").matches;
    } catch (_) {
      return window.innerWidth >= 960;
    }
  }

  function syncDeskLock() {
    document.body.classList.toggle("lt-desk-lock", isDesktop());
    placeBrownieInNav();
  }

  function setStatus(msg) {
    const el = $("ltStatus");
    if (el) el.textContent = msg || "";
  }

  function renderCaptionHtml(text, highlightIdx) {
    const raw = text || "";
    if (!raw) return "";
    if (highlightIdx == null || highlightIdx < 0 || !state.captionTimeline) {
      return escapeHtml(raw);
    }
    const words = state.captionTimeline.words || [];
    if (!words.length) return escapeHtml(raw);
    let html = "";
    let cursor = 0;
    words.forEach((w, i) => {
      const start = w.c;
      if (start > cursor) html += escapeHtml(raw.slice(cursor, start));
      const end = start + w.s.length;
      const piece = escapeHtml(raw.slice(start, end));
      if (i === highlightIdx) html += '<span id="ltCaptionWord">' + piece + "</span>";
      else html += piece;
      cursor = end;
    });
    if (cursor < raw.length) html += escapeHtml(raw.slice(cursor));
    return html;
  }

  function escapeHtml(s) {
    return String(s)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function setCaption(text, opts) {
    opts = opts || {};
    const el = $("ltCaption");
    const elMob = $("ltCaptionMobile");
    const fallback = `Ask ${shortName(state.tutor)} a question to begin.`;
    const html = opts.html != null ? opts.html : escapeHtml(text || "");
    // Caption box is display:flex — wrap spoken HTML in one inline span so the
    // highlighted word stays inside the sentence instead of becoming its own flex item.
    const capHtml = '<span class="lt-cap-text">' + (html || escapeHtml(fallback)) + "</span>";
    if (el) el.innerHTML = capHtml;
    if (elMob) elMob.innerHTML = capHtml;
    const meta = $("ltStepMeta");
    const st = state.engine ? state.engine.getState() : null;
    if (meta && st) {
      meta.textContent = st.steps.length
        ? `${Math.min(st.stepIdx + 1, st.steps.length)}/${st.steps.length}`
        : "0/0";
    }
    state.lastCaption = text || "";
  }

  function updateComposerPlaceholders() {
    const name = shortName(state.tutor);
    const q = $("ltQuestion");
    if (q) q.placeholder = "Ask anything…"; // one placeholder everywhere (it used to flip mid-load and got cut off on phones)
    const empty = $("ltChatEmpty");
    if (empty) {
      const p = empty.querySelector("p");
      if (p) p.textContent = `Tap + to attach slides, a homework photo, or your syllabus, then ask ${name}.`;
    }
  }

  function highlightCaptionWord(word, wi, tl) {
    state.captionTimeline = tl || state.captionTimeline;
    state.captionWordIdx = wi;
    setCaption(state.lastCaption, {
      html: renderCaptionHtml(state.lastCaption, wi),
    });
  }

  function stepNarrationText(stepOrInfo) {
    if (!stepOrInfo) return "";
    // One source of truth for spoken + chat: narration (spoken script), then say/cap.
    return (
      stepOrInfo.narration ||
      (stepOrInfo.step && stepOrInfo.step.narration) ||
      stepOrInfo.speech ||
      stepOrInfo.say ||
      stepOrInfo.cap ||
      ""
    ).trim();
  }

  function chatTextForStep(stepOrInfo) {
    // Chat shows exactly what TTS will speak for this step (never a divergent caption).
    return stepNarrationText(stepOrInfo);
  }

  // Ideas this student has already been walked through on this device (the balance picture, the part labels).
  // A later lesson on the same kind of problem skips that slow introduction.
  const SEEN_KEY = "lucidpie-seen-ideas";
  function seenIdeas() {
    try { return Object.keys(JSON.parse(localStorage.getItem(SEEN_KEY) || "{}")).slice(0, 10); } catch (_) { return []; }
  }
  function markSeen(step) {
    if (!step || state.sampleId) return;  // a sample played on the home page teaches nothing to remember
    const add = [];
    if (step.diagram && step.diagram.kind === "balance") add.push("balance");
    if (step.gloss && Array.isArray(step.gloss.parts) && step.gloss.parts.length) add.push("parts");
    if (!add.length) return;
    try {
      const m = JSON.parse(localStorage.getItem(SEEN_KEY) || "{}");
      add.forEach((k) => { m[k] = (m[k] || 0) + 1; });
      localStorage.setItem(SEEN_KEY, JSON.stringify(m));
    } catch (_) { /* private mode: every lesson gets the full introduction */ }
  }

  function looksLikeLearnerQuestion(text) {
    const t = String(text || "").trim();
    if (!t || t.length > 180) return false;
    // Lecture openers that happen to quote the student's question are not a Quick Check.
    if (/^(let's|lets|i'll|i will|we'll|we will|before we|fresh page|notice|think of|watch the|common pitfall|recap|great[! ]|excellent[! ]|now we have|so the answer|the derivative is)/i.test(t)) {
      return false;
    }
    if (/\?\s*$/.test(t) || (t.match(/\?/g) || []).length >= 1) {
      if (/\b(what|which|why|how|where|when|who|can you|do you|does|is it|are we|predict|choose|pick|spot the|try to|your turn|check)\b/i.test(t)) {
        return true;
      }
    }
    if (/\b(predict|your turn|quick check|check-in|check in|which of|what does|what do you)\b/i.test(t) && t.length < 220) {
      return true;
    }
    return false;
  }

  function stepRevealsAnswer(step) {
    const narr = stepNarrationText(step) || "";
    const lines = Array.isArray(step.lines)
      ? step.lines.map((l) => (typeof l === "string" ? l : (l && l.text) || "")).join(" ")
      : "";
    const blob = (narr + " " + lines).toLowerCase();
    // If the step already states a worked final result, do not synthesize a Quick Check from it.
    if (/\b(so the answer|the answer is|therefore|final answer|nailed it|great[! ]|excellent[! ]|now we have our)\b/.test(blob)) {
      return true;
    }
    if (/=/.test(blob) && /\b(f'|dy\/dx|derivative)\b/.test(blob) && blob.length > 40) return true;
    return false;
  }

  function synthesizeCheckIn(step) {
    if (!step) return null;
    if (step.check_in && step.check_in.prompt) return null;
    // Structured lessons plan their own Quick Checks; a question the tutor asks there is part of the talk.
    if (step.contract) return null;
    if (stepRevealsAnswer(step)) return null;
    const narr = stepNarrationText(step);
    // A question the tutor answers right away ("What's in the way? The plus 7.") is rhetorical, not a check.
    const q = narr.lastIndexOf("?");
    if (q >= 0 && /[A-Za-z0-9]/.test(narr.slice(q + 1))) return null;
    const say = (step.say || step.cap || "").trim();
    const source = looksLikeLearnerQuestion(narr) ? narr : looksLikeLearnerQuestion(say) ? say : "";
    if (!source) return null;
    // Prefer the last sentence that looks like a question.
    const parts = source.split(/(?<=[.!])\s+/);
    let prompt = source;
    for (let i = parts.length - 1; i >= 0; i--) {
      if (looksLikeLearnerQuestion(parts[i]) || /\?/.test(parts[i])) {
        prompt = parts[i].trim();
        break;
      }
    }
    prompt = prompt.replace(/^quick check[.:]?\s*/i, "").trim().slice(0, 200);
    if (!prompt) return null;
    return {
      prompt: prompt,
      choices: [],
      hint: "Type your best guess, then we'll keep going together.",
      free: true,
    };
  }

  function ensureStepCheckIn(step) {
    if (!step || typeof step !== "object") return step;
    // Never overwrite a structured model check_in; only fill gaps.
    if (step.check_in && step.check_in.prompt) return step;
    const syn = synthesizeCheckIn(step);
    if (syn) step.check_in = syn;
    return step;
  }

  function speakNarration(text, key) {
    if (!state.voice || !text || !state.narrator) return Promise.resolve();
    const k = key != null ? String(key) : text.slice(0, 64);
    // One utterance per step until the student starts a new question or replays.
    // If we already kicked this key (voice-before-pen), return the in-flight promise
    // so holdUntil still waits on the real speech end.
    if (state.spokenStepKeys[k]) {
      if (typeof state.narrator.promiseForKey === "function") {
        return state.narrator.promiseForKey(k) || Promise.resolve();
      }
      return Promise.resolve();
    }
    state.spokenStepKeys[k] = true;
    state.lastNarrationKey = k;
    return state.narrator.speak(text, { key: k });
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
    state.cueGen = (state.cueGen || 0) + 1;  // any pen waiting for a word stops waiting
    state.lastNarrationKey = "";
    state.spokenStepKeys = {};
    state.voicePausedByUser = false;
    state.voicePausedByCollapse = false;
    state.enginePausedByCollapse = false;
    state.voicePausedByHide = false;
    _sketchApplyGen += 1;
    if (state.engine && typeof state.engine.cancelHold === "function") state.engine.cancelHold();
    if (state.narrator) state.narrator.cancel();
    if (state.mascot) state.mascot.rest();
    if (state.mascotMobile) state.mascotMobile.rest();
    (state.extraMascots || []).forEach((m) => { try { m.rest(); } catch (_) { /* ignore */ } });
  }

  function rebuildScript(opts) {
    opts = opts || {};
    if (!state.engine || !window.LucidHandwriting) return;
    refreshBoardOptions();
    ensureTutorStepIds();
    const script = LucidHandwriting.buildFromTutorSteps(state.steps, state.style, state.boardOptions || {});
    let seekAtLeast = typeof opts.seekAtLeast === "number" ? opts.seekAtLeast : null;
    // Follow-up: jump the playhead to the first new step so Graham answers now, not after leftover beats.
    if (seekAtLeast == null && opts.seekPriorEnd && opts.priorCount > 0) {
      const steps = script.steps || [];
      if (steps[opts.priorCount] && typeof steps[opts.priorCount].start === "number") {
        seekAtLeast = steps[opts.priorCount].start;
      } else if (steps.length && typeof script.total === "number") {
        seekAtLeast = script.total;
      }
    }
    state.engine.setScript(script, {
      preserveTime: !!opts.preserveTime,
      autoplay: opts.autoplay !== false,
      seekAtLeast: seekAtLeast,
    });
    applyRate();
    // Kick off any missing notebook-sketch fetches (cache-first server strokes).
    ensureNotebookSketches({ preserveTime: true, autoplay: opts.autoplay !== false });
    if (state.notebook && typeof state.notebook.refresh === "function") {
      setTimeout(() => state.notebook.refresh(), 40);
    }
  }

  // Coalesce burst SSE step rebuilds onto one animation frame so a full lesson
  // arriving at once cannot stall the main thread before Graham/pen can start.
  let _rebuildRaf = 0;
  let _rebuildPending = null;
  function scheduleRebuildScript(opts) {
    opts = opts || {};
    if (!_rebuildPending) {
      _rebuildPending = {
        preserveTime: !!opts.preserveTime,
        autoplay: opts.autoplay !== false,
        seekPriorEnd: !!opts.seekPriorEnd,
        priorCount: opts.priorCount || 0,
        seekAtLeast: typeof opts.seekAtLeast === "number" ? opts.seekAtLeast : null,
        askGen: opts.askGen != null ? opts.askGen : state.askGen,
      };
    } else {
      _rebuildPending.preserveTime = _rebuildPending.preserveTime || !!opts.preserveTime;
      if (opts.autoplay === false) _rebuildPending.autoplay = false;
      _rebuildPending.seekPriorEnd = _rebuildPending.seekPriorEnd || !!opts.seekPriorEnd;
      _rebuildPending.priorCount = Math.max(_rebuildPending.priorCount || 0, opts.priorCount || 0);
      if (typeof opts.seekAtLeast === "number") {
        _rebuildPending.seekAtLeast =
          _rebuildPending.seekAtLeast == null
            ? opts.seekAtLeast
            : Math.max(_rebuildPending.seekAtLeast, opts.seekAtLeast);
      }
      if (opts.askGen != null) _rebuildPending.askGen = opts.askGen;
    }
    if (_rebuildRaf) return;
    const kick = () => {
      _rebuildRaf = 0;
      const o = _rebuildPending;
      _rebuildPending = null;
      if (!o) return;
      if (o.askGen != null && o.askGen !== state.askGen) return;
      rebuildScript(o);
    };
    if (typeof requestAnimationFrame === "function") {
      _rebuildRaf = requestAnimationFrame(kick);
    } else {
      _rebuildRaf = setTimeout(kick, 16);
    }
  }

  const _sketchFetchInflight = Object.create(null);
  // Bumped on stopVoice / new ask so late sketch patches cannot rewind a finished or replaced lesson.
  let _sketchApplyGen = 0;

  async function fetchNotebookSketch(subject) {
    const key = String(subject || "").trim().toLowerCase();
    if (!key) return null;
    if (_sketchFetchInflight[key]) return _sketchFetchInflight[key];
    const token = getToken();
    if (!token) return null;
    _sketchFetchInflight[key] = (async () => {
      try {
        const res = await fetch("/api/live-tutor/sketch", {
          method: "POST",
          headers: {
            Authorization: "Bearer " + token,
            "Content-Type": "application/json",
          },
          body: JSON.stringify({ subject: subject, allow_generate: true }),
        });
        if (!res.ok) return null;
        const data = await res.json();
        return data && data.sketch ? data.sketch : null;
      } catch (err) {
        console.warn("[live-tutor] sketch fetch failed", err);
        return null;
      } finally {
        delete _sketchFetchInflight[key];
      }
    })();
    return _sketchFetchInflight[key];
  }

  function ensureNotebookSketches(rebuildOpts) {
    if (!state.steps || !state.steps.length) return;
    const applyGen = _sketchApplyGen;
    const pending = [];
    state.steps.forEach((step, idx) => {
      if (!step) return;
      const mode = String(step.draw || step.draw_mode || "").toLowerCase().replace(/-/g, "_");
      const wants =
        mode === "draw_notebook_sketch" ||
        (!!step.sketch_subject && !(step.notebook_sketch && step.notebook_sketch.strokes));
      if (!wants) return;
      if (step.notebook_sketch && Array.isArray(step.notebook_sketch.strokes) && step.notebook_sketch.strokes.length) {
        return;
      }
      const subject = step.sketch_subject || step.reference_query || step.say || "";
      if (!subject) return;
      pending.push(
        fetchNotebookSketch(subject).then((sketch) => {
          if (!sketch || !sketch.strokes || !sketch.strokes.length) return false;
          if (!state.steps[idx]) return false;
          state.steps[idx].draw = "draw_notebook_sketch";
          state.steps[idx].notebook_sketch = sketch;
          state.steps[idx].sketch_status = "ready";
          return true;
        })
      );
    });
    if (!pending.length) return;
    Promise.all(pending).then((results) => {
      if (applyGen !== _sketchApplyGen) return;
      if (!results.some(Boolean)) return;
      if (!state.engine || !window.LucidHandwriting) return;
      refreshBoardOptions();
      const script = LucidHandwriting.buildFromTutorSteps(state.steps, state.style, state.boardOptions || {});
      // Always preserve playhead — a late sketch must never rewind Graham mid-lesson (repeat loop).
      state.engine.setScript(script, {
        preserveTime: true,
        autoplay: !rebuildOpts || rebuildOpts.autoplay !== false,
      });
      applyRate();
    });
  }

  function applyRate() {
    if (!state.engine || !window.LucidHandwriting) return;
    const speedF = LucidHandwriting.SPEED_F[state.speed] || 1;
    const styleRate = (LucidHandwriting.STYLES[state.style] || {}).rate || 1;
    state.engine.setRate(speedF * styleRate);
    state.catchRate = speedF * styleRate;
  }

  function setSegActive(group, value) {
    document.querySelectorAll(`[data-group="${group}"]`).forEach((btn) => {
      btn.classList.toggle("active", btn.getAttribute("data-value") === value);
    });
  }

  function syncMarkerTray() {
    const writing = state.writingMarker;
    const tray = $("ltMarkerTray");
    if (!tray) return;
    tray.querySelectorAll(".lt-ink-dot").forEach((btn) => {
      const marker = btn.getAttribute("data-marker");
      const inkId = btn.getAttribute("data-ink");
      const isMain = !!inkId;
      const selected = isMain && inkId === state.ink;
      const isWriting = writing ? marker === writing : selected;
      btn.classList.toggle("is-selected", selected);
      btn.classList.toggle("is-writing", isWriting);
      btn.setAttribute("aria-pressed", selected || isWriting ? "true" : "false");
    });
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
    setSegActive("tutor", state.tutor);
    setSegActive("speed", state.speed);
    setSegActive("voice", state.voice ? "on" : "off");
    setSegActive("style", state.style);
    setSegActive("paper", state.paper);
  }

  function updatePlayButton(playing) {
    const btn = $("ltPlay");
    const icon = $("ltPlayIcon");
    if (btn) btn.setAttribute("aria-label", playing ? "Pause" : "Play");
    if (icon) {
      icon.innerHTML = playing
        ? '<path d="M9 6v12M15 6v12"/>'
        : '<path d="M8 5l11 7-11 7z"/>';
    }
  }

  function setTutor(tutor) {
    const next = tutor === "ginger" ? "ginger" : "graham";
    state.tutor = next;
    try {
      localStorage.setItem(LS_TUTOR, next);
    } catch (_) { /* ignore */ }
    if (state.mascot) state.mascot.setTutor(next);
    if (state.mascotMobile) state.mascotMobile.setTutor(next);
    (state.extraMascots || []).forEach((m) => { try { m.setTutor(next); } catch (_) { /* ignore */ } });
    if (state.narrator) state.narrator.setTutor(next);
    setSegActive("tutor", next);
    updateComposerPlaceholders();
    try { document.dispatchEvent(new CustomEvent("lp:tutor", { detail: { tutor: next } })); } catch (_) { /* ignore */ }
  }

  function setVoiceEnabled(on) {
    state.voice = !!on;
    try {
      localStorage.setItem(LS_VOICE, state.voice ? "1" : "0");
    } catch (_) { /* ignore */ }
    if (state.narrator) state.narrator.setEnabled(state.voice);
    if (!state.voice) {
      stopVoice();
      if (state.mascot) state.mascot.rest();
      if (state.mascotMobile) state.mascotMobile.rest();
    }
    setSegActive("voice", state.voice ? "on" : "off");
  }

  function setSpeed(value) {
    state.speed = value;
    try {
      localStorage.setItem(LS_SPEED, value);
    } catch (_) { /* ignore */ }
    setSegActive("speed", value);
    applyRate();
    if (state.narrator) state.narrator.setRateKey(value);
  }

  function mergeContextStrings(a, b) {
    const p = (a || "").trim();
    const q = (b || "").trim();
    if (p && q) return p + "\n\n" + q;
    return p || q;
  }

  function syncContextBadge() {
    const badge = $("ltContextBadge");
    if (!badge) return;
    const has = !!(state.context && state.context.trim()) || state.materials.length > 0;
    badge.hidden = !has;
    if (has && badge.textContent === "Study material loaded") {
      badge.textContent = state.materials.length
        ? `${state.materials.length} material${state.materials.length === 1 ? "" : "s"} attached`
        : "Study material loaded";
    }
  }

  function attachKindIcon(kind) {
    const k = String(kind || "doc").toLowerCase();
    const common =
      ' viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"';
    if (k === "link" || k === "url") {
      return (
        "<svg" +
        common +
        '><path d="M10 13a5 5 0 0 0 7.07 0l1.41-1.41a5 5 0 0 0-7.07-7.07L10 5"/><path d="M14 11a5 5 0 0 0-7.07 0L5.5 12.4a5 5 0 0 0 7.07 7.07L14 19"/></svg>'
      );
    }
    if (k === "note" || k === "notebook") {
      return (
        "<svg" +
        common +
        '><path d="M7 3h8a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2z"/><path d="M9 7h6M9 11h6M9 15h4"/></svg>'
      );
    }
    if (k === "img" || k === "image") {
      return (
        "<svg" +
        common +
        '><rect x="4" y="5" width="16" height="14" rx="2"/><circle cx="9" cy="10" r="1.5"/><path d="M4 16l4-3 3 2 4-4 5 5"/></svg>'
      );
    }
    if (k === "drive") {
      return (
        "<svg" +
        common +
        '><path d="M8 4h8l4 7-4 7H8L4 11z"/><path d="M8 4l4 7h8M4 11h8"/></svg>'
      );
    }
    // pdf / doc / default — clean document icon (never raw "LIN"/"NOT" text)
    return (
      "<svg" +
      common +
      '><path d="M7 3h7l5 5v11a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2z"/><path d="M14 3v5h5"/></svg>'
    );
  }

  function attachKindLabel(kind) {
    const k = String(kind || "doc").toLowerCase();
    if (k === "link" || k === "url") return "Link";
    if (k === "note" || k === "notebook") return "Note";
    if (k === "img" || k === "image") return "Image";
    if (k === "drive") return "Drive";
    if (k === "pdf") return "PDF";
    return "File";
  }

  function renderAttachChips() {
    const row = $("ltAttachRow");
    if (!row) return;
    row.innerHTML = "";
    if (!state.materials.length) {
      row.hidden = true;
      return;
    }
    row.hidden = false;
    state.materials.forEach((m, idx) => {
      const chip = document.createElement("div");
      chip.className = "lt-attach-chip";
      const kind = kindOf(m.name, m.kind || m.badge);
      const label = m.badge && String(m.badge).length > 3 ? String(m.badge) : attachKindLabel(kind);
      chip.innerHTML =
        '<span class="lt-kind-tile" aria-hidden="true">' +
        attachKindIcon(kind) +
        '</span><span class="meta"><span class="name">' +
        escapeHtml(m.name || "Material") +
        '</span><span class="badge">' +
        escapeHtml(label) +
        '</span></span><button type="button" class="rm" aria-label="Remove">×</button>';
      const rm = chip.querySelector(".rm");
      if (rm) rm.addEventListener("click", (e) => {
        e.stopPropagation();
        removeMaterial(idx);
      });
      row.appendChild(chip);
    });
    syncSendEnabled();
    syncContextBadge();
  }

  function removeMaterial(index) {
    state.materials.splice(index, 1);
    renderAttachChips();
  }

  function addMaterialEntry(entry) {
    if (!entry || !entry.name) return;
    const id = entry.id || "local-" + Date.now() + "-" + Math.random().toString(36).slice(2, 7);
    state.materials.push(
      Object.assign(
        {
          id,
          kind: kindOf(entry.name, entry.kind),
          text: entry.text || entry.text_excerpt || "",
        },
        entry
      )
    );
    if (entry.contextAppend) {
      state.context = mergeContextStrings(state.context, entry.contextAppend);
    }
    renderAttachChips();
    const badge = $("ltContextBadge");
    if (badge) {
      badge.hidden = false;
      badge.textContent = state.materials.length
        ? `${state.materials.length} material${state.materials.length === 1 ? "" : "s"} attached`
        : "Study material loaded";
    }
  }

  async function uploadMaterialFiles(fileList) {
    if (!requireAuth()) return;
    const files = Array.from(fileList || []).filter((f) => f && f.name);
    if (!files.length) return;
    setStatus("Uploading class materials…");
    const form = new FormData();
    files.forEach((f) => form.append("files", f, f.name));
    try {
      const res = await fetch("/api/live-tutor/materials", {
        method: "POST",
        headers: { Authorization: `Bearer ${getToken()}` },
        body: form,
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || `Upload failed (${res.status})`);
      }
      const data = await res.json();
      (data.materials || []).forEach((m) => {
        addMaterialEntry({
          id: m.id,
          name: m.name,
          kind: m.kind,
          badge: m.badge,
          text: m.text_excerpt || "",
          text_excerpt: m.text_excerpt,
        });
      });
      if (data.context) {
        state.context = mergeContextStrings(state.context, data.context);
      }
      setStatus("Materials ready. Ask your tutor anything");
    } catch (e) {
      console.error(e);
      setStatus(e.message || "Could not upload materials");
    }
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
    // "Ask the tutor about this" from a LucidNotes section: just that section as context.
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
            badge.textContent = state.focusHeading ? `From your notes: ${state.focusHeading}` : "From your LucidNotes";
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
    } else if (state.context) {
      const badge = $("ltContextBadge");
      if (badge) {
        badge.hidden = false;
        badge.textContent = "Study material loaded";
      }
    }
    if (q) {
      const ta = $("ltQuestion");
      if (ta) {
        ta.value = q;
        autoResizeQuestion();
        syncSendEnabled();
      }
    }
    syncContextBadge();
  }

  function hideChatEmpty() {
    const empty = $("ltChatEmpty");
    if (empty) empty.hidden = true;
    const chips = $("ltObChips");
    if (chips) chips.hidden = true;
    document.body.classList.remove("lt-ob-chat-empty", "lt-ob-first");
    if (window.LucidLiveTutorProduct && typeof window.LucidLiveTutorProduct.endWelcome === "function") {
      try {
        /* product module owns hero teardown when a real ask starts */
      } catch (_) { /* ignore */ }
    }
  }

  function citationLabel(cite) {
    const file = cite.file || cite.name || "Material";
    const at = cite.at ? " · " + cite.at : "";
    return file + at;
  }

  function collectCitationsFromSteps(steps) {
    const out = [];
    const seen = new Set();
    (steps || []).forEach((s, i) => {
      const cites = s.citations || s.sources || [];
      cites.forEach((c) => {
        const label = citationLabel(c);
        const key = label + "|" + (c.step != null ? c.step : i);
        if (seen.has(key)) return;
        seen.add(key);
        out.push({ cite: c, stepIndex: typeof c.step === "number" ? c.step : i, label });
      });
    });
    return out;
  }

  function flashBoardStage() {
    const stage = $("ltBoardStage");
    if (!stage) return;
    stage.classList.add("is-flash");
    setTimeout(() => stage.classList.remove("is-flash"), 700);
  }

  function jumpToLessonStep(stepIndex) {
    if (!state.engine || stepIndex == null) return;
    const tutorStep = state.steps[stepIndex];
    const st = state.engine.getState();
    const scriptStep = st.steps[stepIndex];
    if (!scriptStep) return;
    stopVoice();
    hideCheckIn();
    // Notebook mode: jump + circle only — never auto-replay (chips are suggestions).
    const nb = state.notebook || window.__ltNotebook;
    if (nb && tutorStep && tutorStep.id) {
      const page = typeof scriptStep.page === "number" ? scriptStep.page : 0;
      nb.peek(page, { circle: tutorStep.id, hint: false });
      setCaption(scriptStep.cap || tutorStep.say || "");
      return;
    }
    if (!st.total) return;
    const start = typeof scriptStep.start === "number" ? scriptStep.start : 0;
    state.engine.scrub(start / st.total);
    flashBoardStage();
    setCaption(scriptStep.cap || (tutorStep && tutorStep.say) || "");
  }

  function tutorAvatarHtml() {
    const name = shortName(state.tutor);
    return (
      '<div class="lt-msg-avatar" aria-hidden="true"><img src="/static/favicon.png" alt=""></div>' +
      '<span class="lt-hid">' +
      escapeHtml(name) +
      "</span>"
    );
  }

  function appendChatMessage(html) {
    const list = $("ltChat");
    if (!list) return null;
    hideChatEmpty();
    const row = document.createElement("div");
    row.innerHTML = html;
    const node = row.firstElementChild || row;
    list.appendChild(node);
    list.scrollTop = list.scrollHeight;
    return node;
  }

  /** Light math typography for chat (x^2 → x²). Unicode-only — never injects HTML tags into bubbles. */
  function formatChatMathHtml(text) {
    let s = escapeHtml(text || "(See the board.)");
    const supers = { 0: "⁰", 1: "¹", 2: "²", 3: "³", 4: "⁴", 5: "⁵", 6: "⁶", 7: "⁷", 8: "⁸", 9: "⁹", "+": "⁺", "-": "⁻", n: "ⁿ" };
    s = s.replace(/([A-Za-z0-9\)\]])\^(\{[^}]+\}|[0-9+\-n]+)/g, (_, base, exp) => {
      const raw = String(exp).replace(/^\{|\}$/g, "");
      const pretty = raw
        .split("")
        .map((ch) => supers[ch] || ch)
        .join("");
      return base + pretty;
    });
    // Keep dense math-ish chunks from wrapping mid-token (CSS class applied via wrapper in callers if needed).
    return s;
  }

  function appendChatUser(text) {
    appendChatMessage('<div class="lt-msg-user"><div class="bubble">' + formatChatMathHtml(text) + "</div></div>");
  }

  function appendChatTutorTurn(text, stepsInTurn) {
    const cites = collectCitationsFromSteps(stepsInTurn);
    let inner = formatChatMathHtml(text || "(See the board.)");
    const linkSteps = (stepsInTurn || []).filter((s) => s && s.id && s.id !== "greet" && (s.say || s.cap));
    if (linkSteps.length && document.body.classList.contains("lt-live-product")) {
      inner += '<div class="lt-cite-row">';
      linkSteps.slice(0, 3).forEach((s) => {
        const label = String(s.say || s.cap || "this step").slice(0, 42);
        inner +=
          '<button type="button" class="lt-nb-link" data-step-index="' +
          (state.steps || []).indexOf(s) +
          '">' +
          escapeHtml(label) +
          "</button>";
      });
      inner += "</div>";
    }
    if (cites.length) {
      inner += '<div class="lt-cite-row">';
      cites.forEach((item) => {
        inner +=
          '<button type="button" class="lt-cite" data-step="' +
          item.stepIndex +
          '"><span>' +
          escapeHtml(item.label) +
          "</span></button>";
      });
      inner += "</div>";
    }
    const row = appendChatMessage(
      '<div class="lt-msg-tutor">' + tutorAvatarHtml() + '<div class="body">' + inner + "</div></div>"
    );
    if (state.fullscreen && !state.fsChatOpen) setChatBadge(true);
    if (row) {
      row.querySelectorAll(".lt-cite, .lt-nb-link").forEach((btn) => {
        btn.addEventListener("click", () => {
          const raw = btn.getAttribute("data-step-index") || btn.getAttribute("data-step");
          const idx = parseInt(raw, 10);
          if (!Number.isNaN(idx)) jumpToLessonStep(idx);
        });
      });
      const opts = [];
      (stepsInTurn || []).forEach((s) => {
        (s.step_options || []).forEach((opt) => {
          if (opt && opt.label) opts.push(opt);
        });
      });
      if (opts.length) {
        const box = document.createElement("div");
        box.className = "lt-cite-row";
        opts.slice(0, 3).forEach((opt) => {
          const btn = document.createElement("button");
          btn.type = "button";
          btn.className = "lt-cite";
          btn.textContent = opt.label;
          btn.addEventListener("click", () => {
            let idx = typeof opt.step === "number" ? opt.step : -1;
            if (idx < 0) {
              idx = (state.steps || []).findIndex((st) => (st.say || "") === opt.label || (st.say || "").indexOf(opt.label) >= 0);
            }
            if (idx >= 0) jumpToLessonStep(idx);
          });
          box.appendChild(btn);
        });
        const body = row.querySelector(".body");
        if (body) body.appendChild(box);
      }
    }
    return row;
  }

  function questionIsAmbiguousStepRef(q) {
    return /\b(that step|this step|the step|that equation|the equation|that part|go back|which one|the one you wrote)\b/i.test(q || "");
  }

  function appendStepOptionChips() {
    const steps = state.steps || [];
    const picks = [];
    for (let i = steps.length - 1; i >= 0 && picks.length < 3; i--) {
      if (steps[i] && steps[i].id === "greet") continue;
      const label = ((steps[i] && steps[i].say) || "").trim();
      if (label.length < 3) continue;
      if (picks.some((p) => p.label === label)) continue;
      picks.push({ index: i, label: label.slice(0, 72) });
    }
    if (picks.length < 2) return;
    picks.reverse();
    const row = appendChatMessage(
      '<div class="lt-msg-tutor">' +
        tutorAvatarHtml() +
        '<div class="body">I\'m not sure which step you mean. Pick one and I\'ll circle it.</div></div>'
    );
    if (!row) return;
    const box = document.createElement("div");
    box.className = "lt-cite-row";
    picks.forEach((p) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "lt-cite";
      btn.textContent = p.label;
      btn.addEventListener("click", () => jumpToLessonStep(p.index));
      box.appendChild(btn);
    });
    const body = row.querySelector(".body");
    if (body) body.appendChild(box);
  }

  function shouldOfferQuickCheck() {
    // Fake merge-sort Quick Check removed: real Quick Checks come from step.check_in via the pinned card.
    return false;
  }

  function appendQuickCheckCard() {
    /* no-op: production uses pinned check_in cards, never canned merge-sort content */
  }

  function ensureTutorStepIds() {
    (state.steps || []).forEach((st, i) => {
      if (st && !st.id) {
        const seed = (st.say || (Array.isArray(st.lines) ? st.lines.join(" ") : "") || "step").toString();
        st.id = "s" + i + "_" + seed.replace(/\W+/g, "").slice(0, 16);
      }
    });
  }

  // Narrow phones show just the number next to the brownie (the pill also carries the streak flame);
  // every writer of the count text keeps working because the number is mirrored into data-n.
  let bpCountWatched = false;
  function watchBpCount() {
    const el = $("ltBpCount");
    if (!el || bpCountWatched) return;
    bpCountWatched = true;
    const sync = () => {
      const m = /-?\d[\d,]*/.exec(el.textContent || "");
      el.setAttribute("data-n", m ? m[0] : "0");
    };
    sync();
    try { new MutationObserver(sync).observe(el, { childList: true, characterData: true, subtree: true }); } catch (_) { /* ignore */ }
  }

  function persistBrownie() {
    try {
      localStorage.setItem(
        bpStorageKey(),
        JSON.stringify({ score: state.brownie.score, log: state.brownie.log, streak: state.brownie.streak })
      );
    } catch (_) { /* ignore */ }
  }

  function isFixturePage() {
    return /[?&]fixture=/.test(location.search) || /[?&]demo=/.test(location.search);
  }

  function isCannedBrownie(data) {
    if (!data || data.score !== 140 || data.streak !== 4) return false;
    const log = data.log;
    return Array.isArray(log) && log.length >= 3 && log[0] && log[0].label === "Daily streak";
  }

  function loadBrownie() {
    if (isFixturePage()) {
      try {
        const raw = localStorage.getItem(bpStorageKey());
        if (raw) {
          const data = JSON.parse(raw);
          if (typeof data.score === "number" && !isCannedBrownie(data)) {
            state.brownie.score = data.score;
            if (Array.isArray(data.log)) state.brownie.log = data.log;
            if (typeof data.streak === "number") state.brownie.streak = data.streak;
            return;
          }
        }
      } catch (_) { /* ignore */ }
      state.brownie.score = 140;
      state.brownie.log = BP_DEFAULT_LOG.slice();
      state.brownie.streak = 4;
      return;
    }
    try {
      const boot = JSON.parse(localStorage.getItem("lucidpie-lt-boot") || "null");
      if (boot && typeof boot.brownie === "number") {
        state.brownie.score = boot.brownie;
        if (Array.isArray(boot.brownieLog)) state.brownie.log = boot.brownieLog;
        if (typeof boot.streak === "number") state.brownie.streak = boot.streak;
        return;
      }
      const raw = localStorage.getItem(bpStorageKey());
      if (raw) {
        const data = JSON.parse(raw);
        if (data && typeof data.score === "number" && !isCannedBrownie(data)) {
          state.brownie.score = data.score;
          if (Array.isArray(data.log)) state.brownie.log = data.log;
          if (typeof data.streak === "number") state.brownie.streak = data.streak;
          return;
        }
      }
    } catch (_) { /* ignore */ }
    state.brownie.score = 0;
    state.brownie.log = [];
    state.brownie.streak = 0;
  }

  function applyServerBrownie(brownie) {
    if (!brownie || typeof brownie.score !== "number") return;
    state.brownie.score = brownie.score;
    if (Array.isArray(brownie.log)) state.brownie.log = brownie.log;
    if (typeof brownie.streak === "number") state.brownie.streak = brownie.streak;
    persistBrownie();
    renderBrownieUi();
  }

  function renderBrownieUi() {
    const wrap = $("ltBpWrap");
    if (wrap) {
      // Guests should not see a zeroed Brownie pill in the global nav.
      if (getToken()) wrap.hidden = false;
      else wrap.hidden = true;
    }
    const score = state.brownie.score | 0;
    const pct = Math.min(100, Math.round((score / BP_GOAL) * 100));
    const count = $("ltBpCount");
    const sc = $("ltBpScore");
    const bar = $("ltBpBar");
    const fill = $("ltBpBarFill");
    const goalMeta = $("ltBpGoalMeta");
    const streak = $("ltBpStreak");
    const logEl = $("ltBpLog");
    if (count) count.textContent = score + " Brownie Pts";
    if (sc) sc.textContent = String(score);
    if (goalMeta) goalMeta.textContent = score + " / " + BP_GOAL + " Brownie Points";
    if (bar) {
      bar.setAttribute("aria-valuenow", String(pct));
      bar.setAttribute("aria-valuemax", "100");
    }
    if (fill) fill.style.width = pct + "%";
    const days = state.brownie.streak || 0;
    if (streak) streak.textContent = days + "-day streak";
    // Streak flame (Brownie art style): lit when there is a streak, grey at 0.
    const fire = $("ltBpFire");
    const fireN = $("ltBpFireN");
    const streakWrap = $("ltBpStreakWrap");
    if (fireN) fireN.textContent = String(days);
    if (fire) {
      fire.classList.toggle("is-cold", !days);
      fire.title = days ? days + "-day streak" : "Start a streak: study today";
    }
    if (streakWrap) streakWrap.classList.toggle("is-cold", !days);
    const pill = $("ltBpPill");
    if (pill) pill.setAttribute("aria-label", score + " Brownie Points, " + days + "-day streak");
    watchBpCount();
    if (logEl) {
      logEl.innerHTML = "";
      (state.brownie.log || []).slice(0, 8).forEach((entry) => {
        const line = document.createElement("div");
        line.className = "lt-bp-log-row";
        const sign = entry.amount >= 0 ? "+" : "";
        line.innerHTML =
          '<span class="lbl">' +
          escapeHtml(entry.label || "Points") +
          '</span><span class="pts">' +
          sign +
          (entry.amount | 0) +
          "</span>";
        logEl.appendChild(line);
      });
    }
  }

  function bpAward(amount, label, opts) {
    opts = opts || {};
    const applied = bpApplyAward(state.brownie.score, state.brownie.log, amount, label);
    state.brownie.score = applied.score;
    state.brownie.log = applied.log;
    persistBrownie();
    renderBrownieUi();
    if (!isFixturePage() && getToken() && amount) {
      fetch("/api/live-tutor/brownie", {
        method: "POST",
        headers: {
          Authorization: "Bearer " + getToken(),
          "Content-Type": "application/json",
        },
        body: JSON.stringify({ amount: amount | 0, label: label || "Brownie Points" }),
      })
        .then((res) => (res.ok ? res.json() : null))
        .then((data) => {
          const b = data && data.brownie;
          if (!b || typeof b.score !== "number") return;
          state.brownie.score = b.score;
          if (Array.isArray(b.log)) state.brownie.log = b.log;
          if (typeof b.streak === "number") state.brownie.streak = b.streak;
          persistBrownie();
          renderBrownieUi();
          if (window.LucidLiveTutorProduct && typeof window.LucidLiveTutorProduct.writeBootCache === "function") {
            window.LucidLiveTutorProduct.writeBootCache();
          }
        })
        .catch(() => {});
    }
    const float = $("ltBpFloat");
    if (float && opts.celebrate) {
      float.textContent = opts.celebrate;
      float.hidden = false;
      float.setAttribute("aria-hidden", "false");
      clearTimeout(bpAward._t);
      bpAward._t = setTimeout(() => {
        float.hidden = true;
        float.setAttribute("aria-hidden", "true");
      }, 3200);
    }
    return applied;
  }

  function maybeAwardLessonFinish() {
    if (state.demoMode) return;
    if (state.lessonBpAwardedForTurn) return;
    if (!state.steps.length) return;
    // The intro greeting is not a lesson. Award only after the student has asked something.
    const asked = (state.history || []).some((m) => m && m.role === "user" && m.content);
    if (!asked) return;
    if (state.steps.length === 1 && state.steps[0] && state.steps[0].id === "greet") return;
    state.lessonBpAwardedForTurn = true;
    bpAward(20, "Lesson finished");
  }

  function dismissActiveQuickCheck() {
    if (
      window.LucidLiveTutorProduct &&
      typeof window.LucidLiveTutorProduct.hidePinnedCheckIn === "function"
    ) {
      window.LucidLiveTutorProduct.hidePinnedCheckIn();
    }
    hideCheckIn();
    document.body.classList.remove("lt-qcp-focus");
    const chat = $("ltChat");
    if (chat) chat.querySelectorAll(".lt-qcp-dim").forEach((m) => m.classList.remove("lt-qcp-dim"));
  }

  function fractionsIn(text) {
    const out = [];
    const re = /(\d+)\s*\/\s*(\d+)/g;
    let m;
    while ((m = re.exec(String(text || ""))) && out.length < 4) {
      const n = +m[1];
      const d = +m[2];
      if (d > 0 && d <= 24 && n <= 48) out.push([n, d]);
    }
    return out;
  }

  function fractionBarsDiagram(question) {
    const fr = fractionsIn(question);
    if (!fr.length) return null;
    const bars = fr.map(function (pair) {
      return { whole: pair[1], shaded: Math.min(pair[0], pair[1]), label: pair[0] + "/" + pair[1] };
    });
    const caption = /÷|divid/i.test(question) ? bars.map(function (b) { return b.label; }).join(" ÷ ") : bars[0].label;
    return { type: "fraction_bars", color: "blue", bars: bars, caption: caption.slice(0, 48) };
  }

  function wantsFractionModel(question) {
    return fractionsIn(question).length > 0 && /visual|model|bar|area|diagram|draw|show|÷|divid|\//i.test(question || "");
  }

  function evalArith(src) {
    const s = String(src || "").replace(/[×·]/g, "*").replace(/[−—]/g, "-").replace(/\s+/g, "");
    if (!s || !/^[0-9+\-*/÷().]+$/.test(s)) return null;
    let i = 0;
    function peek() { return s[i] || ""; }
    function expr() {
      let v = term();
      while (peek() === "+" || peek() === "-") {
        const op = peek(); i += 1;
        const r = term();
        v = op === "+" ? v + r : v - r;
      }
      return v;
    }
    function term() {
      let v = factor();
      while (peek() === "*" || peek() === "/" || peek() === "÷") {
        const op = peek(); i += 1;
        const r = factor();
        if (op !== "*" && r === 0) throw new Error("div0");
        v = op === "*" ? v * r : v / r;
      }
      return v;
    }
    function factor() {
      if (peek() === "+" || peek() === "-") {
        const sign = peek() === "+" ? 1 : -1;
        i += 1;
        return sign * factor();
      }
      if (peek() === "(") {
        i += 1;
        const v = expr();
        if (peek() !== ")") throw new Error("paren");
        i += 1;
        return v;
      }
      const start = i;
      while (/[0-9]/.test(peek())) i += 1;
      if (i === start) throw new Error("num");
      let whole = Number(s.slice(start, i));
      // a/b is one fraction. ÷ is the division operator, so 3/4 ÷ 1/2 is (3/4)/(1/2).
      if (peek() === "/" && /[0-9]/.test(s[i + 1] || "")) {
        i += 1;
        const denStart = i;
        while (/[0-9]/.test(peek())) i += 1;
        const den = Number(s.slice(denStart, i));
        if (!den) throw new Error("div0");
        whole = whole / den;
      }
      return whole;
    }
    try {
      const value = expr();
      if (i !== s.length || !isFinite(value)) return null;
      return value;
    } catch (_) {
      return null;
    }
  }

  function formatNumber(value) {
    const n = Math.round(value * 1000000) / 1000000;
    const sign = n < 0 ? -1 : 1;
    const abs = Math.abs(n);
    let bestN = Math.round(abs);
    let bestD = 1;
    let bestErr = Math.abs(abs - bestN);
    for (let d = 1; d <= 64; d++) {
      const num = Math.round(abs * d);
      const err = Math.abs(abs - num / d);
      if (err < bestErr - 1e-9) {
        bestN = num;
        bestD = d;
        bestErr = err;
      }
    }
    const g = (function gcd(a, b) { return b ? gcd(b, a % b) : a; })(bestN, bestD) || 1;
    const num = (sign * bestN) / g;
    const den = bestD / g;
    return den === 1 ? String(num) : num + "/" + den;
  }

  function correctEquationText(text) {
    const plain = String(text || "").replace(/[*_~`]/g, "").replace(/\s{2,}/g, " ").trim();
    const m = plain.match(/^(.+?)\s*=\s*(.+?)\s*$/);
    if (!m || !/[+\-*/÷×]/.test(m[1])) return text;
    const left = evalArith(m[1]);
    const right = evalArith(m[2]);
    if (left == null || right == null) return text;
    if (Math.abs(left - right) < 1e-9) return text;
    return m[1].trim() + " = " + formatNumber(left);
  }

  function correctStepMath(step) {
    if (!step) return step;
    if (Array.isArray(step.lines)) {
      step.lines = step.lines.map(function (line) {
        if (typeof line === "string") return correctEquationText(line);
        if (line && typeof line.text === "string") {
          const next = Object.assign({}, line);
          next.text = correctEquationText(line.text);
          return next;
        }
        return line;
      });
    }
    if (typeof step.say === "string") step.say = correctEquationText(step.say);
    const d = step.diagram;
    if (d && typeof d === "object") {
      if (typeof d.caption === "string") d.caption = correctEquationText(d.caption);
      if (typeof d.label === "string") d.label = correctEquationText(d.label);
      if (Array.isArray(d.boxes)) d.boxes = d.boxes.map(function (b) { return typeof b === "string" ? correctEquationText(b) : b; });
      if (Array.isArray(d.bars)) d.bars.forEach(function (b) { if (b && typeof b.label === "string") b.label = correctEquationText(b.label); });
    }
    return step;
  }

  /** Turn a weak box-and-arrow dump into the visual the question actually asked for. */
  function upgradeLiveStep(step, question, index) {
    if (!step || typeof step !== "object") return step;
    const q = question || "";
    const dtype = step.diagram && step.diagram.type;
    const weak = !step.diagram || dtype === "flow" || dtype === "tree" || dtype === "process";
    const sketchItems = step.diagram && Array.isArray(step.diagram.items) ? step.diagram.items : [];
    const curatedLewis = sketchItems.some(function (it) { return it && it.t === "dot"; });
    const replaceable = weak || ((dtype === "sketch" || dtype === "axes_curve") && !curatedLewis);
    if (replaceable && index <= 3 && /\b(molecule|lewis|chemistry structure|h2o|water molecule)\b/i.test(q)) {
      step.diagram = {
        type: "molecule",
        atoms: [{ el: "O", x: 0, y: 0 }, { el: "H", x: -1.05, y: 0.75 }, { el: "H", x: 1.05, y: 0.75 }],
        bonds: [[0, 1], [0, 2]],
      };
      // Drop the generated ellipse sketch so it cannot draw over the structure.
      step.draw = "draw_vector";
      step.draw_mode = "draw_vector";
      step.notebook_sketch = null;
      step.sketch_subject = "";
      return correctStepMath(step);
    }
    if (replaceable && index <= 3 && /\b(graph|plot|parabola|sketch the curve)\b/i.test(q) && /x\s*(\^|²)\s*2|x\s*²|parabola|quadratic/i.test(q)) {
      step.diagram = {
        type: "graph",
        label_x: "x",
        label_y: "y",
        series: [{ points: [[-2, 4], [-1, 1], [0, 0], [1, 1], [2, 4]], label: "y = x^2" }],
      };
      step.draw = "draw_vector";
      step.draw_mode = "draw_vector";
      step.notebook_sketch = null;
      step.sketch_subject = "";
      return correctStepMath(step);
    }
    if (index > 1 && !(dtype === "flow" && /\bcycle\b/i.test(q))) {
      return correctStepMath(step);
    }
    if (wantsFractionModel(q) && weak && index <= 2) {
      const rich = fractionBarsDiagram(q);
      if (rich) step.diagram = rich;
    } else if (weak && index <= 1 && /\btimeline\b/i.test(q)) {
      const events = /water|evaporat|condens|precipitat/i.test(q)
        ? ["Evaporation", "Condensation", "Precipitation", "Collection"]
        : ["Start", "Middle", "End"];
      step.diagram = {
        type: "timeline",
        events: events.map(function (label, i) { return { t: String(i + 1), label: label }; }),
      };
    } else if (weak && index <= 1 && /\btable\b/i.test(q) && /solid|liquid|gas|states of water/i.test(q)) {
      step.diagram = {
        type: "table",
        headers: ["State", "Shape", "Volume"],
        rows: [
          ["Solid", "Definite", "Definite"],
          ["Liquid", "Fits container", "Definite"],
          ["Gas", "Fills container", "Fills container"],
        ],
      };
    } else if (weak && index <= 1 && /\b(water cycle|cycle diagram|as a (?:labeled )?cycle)\b/i.test(q)) {
      const fromBoxes = dtype === "flow" ? (step.diagram.boxes || []) : [];
      const fromLines = (step.lines || []).map(function (line) {
        return String(typeof line === "string" ? line : (line && line.text) || "").replace(/[*_~=`]/g, "").trim();
      }).filter(function (t) { return t && t.length <= 28 && !/=/.test(t); });
      const nodes = (fromBoxes.length >= 3 ? fromBoxes : fromLines).map(String).filter(Boolean).slice(0, 6);
      const water = ["Evaporation", "Condensation", "Precipitation", "Collection"];
      step.diagram = { type: "cycle", color: "teal", nodes: nodes.length >= 3 ? nodes : water };
    } else if (dtype === "flow" && /\bcycle\b|krebs|photosynthesis/i.test(q)) {
      const nodes = (step.diagram.boxes || []).map(String).filter(Boolean).slice(0, 8);
      if (nodes.length >= 3) step.diagram = { type: "cycle", color: step.diagram.color || "teal", nodes: nodes };
    } else if (weak && /\bnumber line\b/i.test(q)) {
      const fr = fractionsIn(q);
      step.diagram = {
        type: "number_line",
        min: 0,
        max: 1,
        ticks: [0, 0.25, 0.5, 0.75, 1],
        marks: fr.length ? [{ at: fr[0][0] / fr[0][1], label: fr[0][0] + "/" + fr[0][1] }] : [],
        label: "number line",
      };
    } else if (weak && /\b(graph|plot the|sketch the curve)\b/i.test(q)) {
      step.diagram = { type: "graph", label_x: "x", label_y: "y", series: [{ points: [[0, 0], [1, 1], [2, 4]], label: "curve" }] };
    } else if (weak && /\b(triangle|geometry figure|circle)\b/i.test(q)) {
      step.diagram = { type: "geometry", shape: /circle/i.test(q) ? "circle" : "triangle", labels: { A: "A", B: "B", C: "C", r: "r" } };
    } else if (weak && index <= 1 && /\btable\b/i.test(q)) {
      step.diagram = { type: "table", headers: ["", "A", "B"], rows: [["1", "—", "—"], ["2", "—", "—"]] };
    } else if (weak && index <= 1 && /\b(molecule|lewis|chemistry structure|h2o|water molecule)\b/i.test(q)) {
      step.diagram = {
        type: "molecule",
        atoms: [{ el: "O", x: 0, y: 0 }, { el: "H", x: -1, y: 0.7 }, { el: "H", x: 1, y: 0.7 }],
        bonds: [[0, 1], [0, 2]],
      };
    }
    return step;
  }

  function sameBars(a, b) {
    const key = (d) => (d && Array.isArray(d.bars) ? d.bars.map((x) => (x.whole | 0) + ":" + (x.shaded | 0)).join(",") : "");
    return !!key(a) && key(a) === key(b);
  }

  function instantFractionOpener(question) {
    if (!wantsFractionModel(question)) return null;
    const diagram = fractionBarsDiagram(question);
    if (!diagram) return null;
    return {
      id: "opener-visual",
      say: diagram.caption,
      narration: "",
      color: "blue",
      lines: [],
      diagram: diagram,
    };
  }

  function truncateUnwrittenSteps() {
    if (!state.engine || !state.steps || !state.steps.length) return;
    try {
      const sc = state.engine.getScript ? state.engine.getScript() : null;
      const st = state.engine.getState ? state.engine.getState() : null;
      if (!sc || !st || !Array.isArray(sc.steps) || sc.steps.length !== state.steps.length) return;
      const t = typeof st.t === "number" ? st.t : 0;
      let keep = 0;
      sc.steps.forEach((s0, i) => {
        if (typeof s0.start === "number" && s0.start <= t + 1e-3) keep = i + 1;
      });
      if (keep < state.steps.length) state.steps = state.steps.slice(0, keep);
    } catch (_) { /* ignore */ }
  }

  /** Stop everything for the current lesson (new question, course switch, new subject). */
  function cancelLesson() {
    state.askGen = (state.askGen || 0) + 1;
    try {
      if (state.abort) state.abort.abort();
    } catch (_) { /* ignore */ }
    state.abort = null;
    state.streaming = false;
    if (_rebuildRaf) {
      if (typeof cancelAnimationFrame === "function") cancelAnimationFrame(_rebuildRaf);
      else clearTimeout(_rebuildRaf);
      _rebuildRaf = 0;
      _rebuildPending = null;
    }
    if (state.engine) {
      if (typeof state.engine.cancelHold === "function") state.engine.cancelHold();
      if (typeof state.engine.pause === "function") state.engine.pause();
      if (typeof state.engine.setAwaitingMore === "function") state.engine.setAwaitingMore(false);
    }
    stopVoice();
    dismissActiveQuickCheck();
  }

  const TOPIC_STOP = new Set(("about also and any are because been but can could did does doing each for from "
    + "give have help how into its just like make many more most much need not now only other our over please "
    + "should show some such tell than that the their them then there these they this those through very want "
    + "was way what when where which while who why will with would you your explain mean means example examples "
    + "again difference differences between compare versus work works happen happens").split(" "));

  function topicWords(text) {
    return String(text || "").toLowerCase().replace(/[^a-z0-9\s]/g, " ").split(/\s+/)
      .filter((w) => w.length >= 4 && !TOPIC_STOP.has(w)).map((w) => w.replace(/(ies)$/, "y").replace(/(es|s)$/, ""));
  }

  /** Is this question about something other than the current lesson? (no shared topic word, not a follow-up) */
  function isNewTopic(question) {
    const prior = (state.history || []).filter((m) => m && m.role === "user").map((m) => m.content);
    if (!prior.length || !(state.steps && state.steps.length)) return false;
    const q = String(question || "").trim();
    // Short follow-ups ("why?", "what about the nucleus?", "explain that again") stay in the lesson.
    if (/^(why|how come|what about|and |but |so |then |wait|huh|what do you mean|explain|tell me more|more|again|can you|could you|show me|give me|example)/i.test(q)
        && q.split(/\s+/).length <= 8) return false;
    // The lesson so far: the questions plus what is already on the board and in the narration.
    const board = (state.steps || []).map((st) => [st.say, st.cap, st.narration, (st.lines || []).join(" "),
      st.diagram ? JSON.stringify(st.diagram).replace(/"[a-z_]+":/g, " ").slice(0, 600) : ""].join(" ")).join(" ");
    const cur = new Set(topicWords(prior.join(" ") + " " + board));
    const words = topicWords(q);
    if (!words.length) return false;
    return !words.some((w) => cur.has(w));
  }

  /** The weekly-limit message in the chat (one at a time); the question stays in the box for later. */
  function showLimitCard(info, question) {
    // Shown just above the chat box (like ChatGPT's limit notice), so it never lands inside a lesson's messages.
    const comp = $("ltComposer");
    const card = window.LucidUsage ? window.LucidUsage.limitCardHtml(info) : "";
    if (comp && card) {
      let slot = $("lpLimitSlot");
      if (!slot) {
        slot = document.createElement("div");
        slot.id = "lpLimitSlot";
        comp.insertBefore(slot, comp.querySelector(".lt-ask-box"));
      }
      slot.innerHTML = card;
      slot.hidden = false;
      const note = $("lpUsageNote");
      if (note) note.hidden = true;
    }
    const q = $("ltQuestion");
    if (q && !q.value && question) { q.value = question; syncSendEnabled(); }
    setStatus("");
  }

  async function askQuestion(question, opts) {
    opts = opts || {};
    // A sample lesson (opts.sample) replays a lesson the real tutor taught, for visitors without an account.
    const sample = opts.sample ? String(opts.sample) : "";
    state.sampleId = sample;
    refreshBoardOptions();
    if (!sample && !requireAuth(question)) return;
    question = (question || "").trim();
    const hasAttach = state.materials.length > 0;
    if (!question && hasAttach) question = "Walk me through my attached class materials.";
    if (!question) return;
    // Out of questions this week (known from the usage meter): say so here, without clearing the lesson.
    const usageNow = window.LucidUsage && window.LucidUsage.get ? window.LucidUsage.get() : null;
    if (!sample && usageNow && usageNow.allowed === false) {
      showLimitCard(usageNow, question);
      return;
    }
    // A new question always wins: stop the pen, the voice, and the in-flight stream
    // before any of the old answer can append another step.
    state.askGen = (state.askGen || 0) + 1;
    const askGen = state.askGen;
    try {
      if (state.abort) state.abort.abort();
    } catch (_) { /* ignore */ }
    state.abort = null;
    if (_rebuildRaf) {
      if (typeof cancelAnimationFrame === "function") cancelAnimationFrame(_rebuildRaf);
      else clearTimeout(_rebuildRaf);
      _rebuildRaf = 0;
      _rebuildPending = null;
    }
    if (state.engine) {
      if (typeof state.engine.cancelHold === "function") state.engine.cancelHold();
      if (typeof state.engine.pause === "function") state.engine.pause();
      state.engine.setAwaitingMore(false);
      // If the student had dragged back to review, return to the live edge first so the
      // steps already drawn are never mistaken for unwritten ones and dropped.
      const st0 = state.engine.getState();
      if (st0 && st0.total && state.tbarMaxT > st0.t + 0.05) {
        state.engine.scrub(Math.min(1, state.tbarMaxT / st0.total));
      }
    }
    state.userPaused = false;
    state.tbarResync = false;
    state.stepHoldIdx = null;
    state.streaming = false;
    // Drop the old answer's steps the pen has not started yet: they must never be written
    // after (or on top of) the new answer. A step already in progress is kept and finishes
    // instantly when the playhead jumps to the new answer.
    truncateUnwrittenSteps();
    if (!state.tutorSessionId) state.tutorSessionId = "lt_" + Date.now().toString(36);

    // Explicit user action: cancel any in-flight / queued narration before the new lesson.
    stopVoice();
    dismissActiveQuickCheck();
    state.chatShownSteps = Object.create(null);
    state.askVoiceGen = (state.askVoiceGen || 0) + 1;
    const askVoiceGen = state.askVoiceGen;

    const leavingWelcome =
      document.body.classList.contains("lt-live-product") &&
      (document.body.classList.contains("lt-ob-chat-empty") ||
        document.body.classList.contains("lt-ob-first"));

    if (
      document.body.classList.contains("lt-live-product") &&
      window.LucidLiveTutorProduct &&
      typeof window.LucidLiveTutorProduct.endWelcome === "function"
    ) {
      window.LucidLiveTutorProduct.endWelcome();
    }

    state.lessonBpAwardedForTurn = false;

    // Snapshot attachments for this request, then clear chips so they don't linger after send.
    const materialsForAsk = formatMaterialsPayload(state.materials);
    const contextForAsk = state.context || null;

    // A question on a new topic starts a new lesson (clean board, new notebook title); a follow-up
    // about the current lesson keeps building on it.
    if (document.body.classList.contains("lt-live-product") && !leavingWelcome && !opts.freshPage && !opts.keepLesson && isNewTopic(question)) {
      opts.freshPage = true;
      // A new topic is a new lesson with its own address (like a new ChatGPT conversation): save the
      // current one as it stands, then start clean. Back (or its URL) reopens the old lesson.
      const P = window.LucidLiveTutorProduct;
      if (!sample && P && typeof P.persistLesson === "function") P.persistLesson();
      state.tutorSessionId = "lt_" + Date.now().toString(36);
      state.history = [];
      state.chatShownSteps = Object.create(null);
      state.tbarMaxT = 0;
      const list = $("ltChat");
      if (list) list.querySelectorAll(".lt-msg-tutor, .lt-msg-user, .lt-topic-divider, .lt-qc-card").forEach((m) => m.remove());
    }

    // The address bar follows the lesson (refresh reopens it; /live-tutor is a new one).
    if (!sample && window.LucidLiveTutorProduct && typeof window.LucidLiveTutorProduct.setLessonUrl === "function") {
      window.LucidLiveTutorProduct.setLessonUrl(state.tutorSessionId);
    }

    // First send (and fresh-page): clear the board so the lesson starts on clean page 1.
    // Follow-ups without fresh page keep prior ink but must not replay old check-ins.
    const hadPriorSteps = !!(state.steps && state.steps.length);
    const keepPriorBoard = hadPriorSteps && !(opts.freshPage || leavingWelcome);
    if (opts.freshPage || leavingWelcome) {
      state.steps = [];
      if (state.engine) state.engine.clear();
    } else if (state.engine && typeof state.engine.dismissCheckInsBefore === "function") {
      // Mark every existing check-in dismissed so a rebuild cannot resurface a stale Quick Check.
      state.engine.dismissCheckInsBefore(state.steps.length);
    }
    const priorCount = keepPriorBoard ? state.steps.length : 0;
    // Follow-ups open a fresh notebook page. Earlier pages stay reviewable.
    state.pendingFreshPage = priorCount > 0;

    if (
      document.body.classList.contains("lt-live-product") &&
      window.LucidLiveTutorProduct &&
      typeof window.LucidLiveTutorProduct.noteLessonTopic === "function" &&
      !opts.keepLesson
    ) {
      window.LucidLiveTutorProduct.noteLessonTopic(question);
    }

    // opts.display: what the student sees (e.g. "Recap what we covered"); the model gets the full ask.
    state.history.push({ role: "user", content: opts.display || question });
    appendChatUser(opts.display || question);
    // Draw a correct fraction model immediately so the board is not blank while the model starts.
    const opener = priorCount === 0 ? instantFractionOpener(question) : null;
    if (opener) {
      state.steps.push(opener);
      scheduleRebuildScript({ autoplay: true, askGen: askGen, preserveTime: false });
      if (opener.say) setCaption(opener.say);
    }
    const streamPrior = priorCount + (opener ? 1 : 0);
    const ta = $("ltQuestion");
    if (ta) {
      ta.value = "";
      autoResizeQuestion();
    }
    if (state.materials.length) {
      state.materials = [];
      renderAttachChips();
    }
    syncSendEnabled();
    state.streaming = true;
    state.engine && state.engine.setAwaitingMore(true);
    setStatus("Streaming tutor steps…");
    updatePlayButton(true);

    const received = [];
    const controller = new AbortController();
    state.abort = controller;
    const offerQc = shouldOfferQuickCheck(question);

    try {
      const res = await fetch(sample ? "/api/live-tutor/samples/" + encodeURIComponent(sample) + "/stream" : "/api/live-tutor/stream", {
        method: "POST",
        headers: sample
          ? { "Content-Type": "application/json", Accept: "text/event-stream" }
          : {
              Authorization: `Bearer ${getToken()}`,
              "Content-Type": "application/json",
              Accept: "text/event-stream",
            },
        body: JSON.stringify({
          question,
          conversation_history: state.history.slice(0, -1),
          context: contextForAsk,
          materials: materialsForAsk,
          session_id: state.sessionId || null,
          seen: seenIdeas(),
          section: state.sectionId || null,
          web_search: state.webSearch || undefined,
          // Owner-only preview of new lesson rules (the server ignores it for everyone else).
          preview: (function () {
            try { return localStorage.getItem("lucidpie-preview") || undefined; } catch (_) { return undefined; }
          })(),
          course_label: (function () {
            const lab = $("ltCourseLabel");
            const text = lab ? (lab.textContent || "").trim() : "";
            if (text && !/^(New subject|New lesson|Lessons)$/.test(text)) return text;
            const P = window.LucidLiveTutorProduct;
            return (P && typeof P.topicLabel === "function" && P.topicLabel()) || undefined;
          })(),
          learning_style: (function () {
            try {
              if (
                window.LucidLiveTutorProduct &&
                typeof window.LucidLiveTutorProduct.activeLearningStyle === "function"
              ) {
                return window.LucidLiveTutorProduct.activeLearningStyle() || undefined;
              }
              const styles = JSON.parse(localStorage.getItem("lucidpie-lt-styles") || "{}");
              const active = localStorage.getItem("lucidpie-lt-active-course");
              return (active && styles[active]) || undefined;
            } catch (_) {
              return undefined;
            }
          })(),
        }),
        signal: controller.signal,
      });

      if (res.status === 401 && !sample) {
        setStatus("Session expired. Please sign in again");
        localStorage.removeItem("token");
        const returnUrl = encodeURIComponent(window.location.pathname + window.location.search);
        window.location.href = `/login?return=${returnUrl}`;
        return;
      }
      if (res.status === 429) {
        // Weekly plan limit reached: say so plainly in the chat (with the reset time and the ways to keep going).
        const info = await res.json().catch(() => ({}));
        const last = state.history[state.history.length - 1];
        if (last && last.role === "user") state.history.pop();
        updatePlayButton(false);
        setStatus("");
        if (window.LucidUsage) window.LucidUsage.update(info);
        showLimitCard(info, question);
        return;
      }
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || `Stream failed (${res.status})`);
      }
      if (window.LucidUsage && !sample) setTimeout(() => window.LucidUsage.refresh(), 600);

      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buf = "";

      while (true) {
        if (askGen !== state.askGen) break;
        const { done, value } = await reader.read();
        if (done) break;
        if (askGen !== state.askGen) break;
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
            if (askGen !== state.askGen) break;
            if (payload.step.contract) {
              // Board-contract steps were validated and laid out by type on the server;
              // the old client-side visual guesses would only fight them.
              if (opener && payload.step.diagram && payload.step.diagram.type === "fraction_bars" &&
                  sameBars(payload.step.diagram, opener.diagram)) {
                payload.step.diagram = null; // the same bars are already on the board
              }
            } else {
              upgradeLiveStep(payload.step, question, received.length);
            }
            correctStepMath(payload.step);
            ensureStepCheckIn(payload.step);
            if (state.pendingFreshPage && !received.length) {
              payload.step.new_page = true;
              state.pendingFreshPage = false;
            } else if (opener && !received.length) {
              // The instant fraction opener already started this answer's fresh page.
              payload.step.new_page = false;
            }
            received.push(payload.step);
            // A picture that finished drawing after the words streamed goes right after the step the pen
            // is on (not at the very end), so it arrives while the lesson is still being taught.
            let insertedAt = -1;
            if (payload.insert === "next" && state.engine && state.engine.getState) {
              const es = state.engine.getState();
              const firstOfAnswer = state.steps.length - (received.length - 1);
              const at = Math.max(firstOfAnswer, Math.min(state.steps.length, (es.stepIdx | 0) + 1));
              if (at < state.steps.length) {
                state.steps.splice(at, 0, payload.step);
                insertedAt = at;
                const shifted = Object.create(null);
                Object.keys(state.chatShownSteps || {}).forEach((k) => {
                  const n = Number(k);
                  shifted[n >= at ? n + 1 : n] = state.chatShownSteps[k];
                });
                state.chatShownSteps = shifted;
              }
            }
            if (insertedAt < 0) state.steps.push(payload.step);
            // Follow-ups must preserve time so we never rewind and re-fire old Quick Checks / redraw old ink.
            // On the first new follow-up step, jump to that content so the answer starts immediately.
            const preserve = received.length > 1 || streamPrior > 0;
            const rebuildOpts = {
              preserveTime: preserve,
              autoplay: true,
              seekPriorEnd: received.length === 1 && streamPrior > 0,
              priorCount: streamPrior,
            };
            const spoken = chatTextForStep(payload.step);
            const product = document.body.classList.contains("lt-live-product");
            // Start the pen on the first token batch. Voice is prefetched in parallel
            // and begins when the engine reaches this step — don't wait out TTS first.
            rebuildOpts.askGen = askGen;
            scheduleRebuildScript(rebuildOpts);
            if (spoken && state.narrator && state.voice) {
              try {
                state.narrator.prefetch(spoken);
              } catch (_) { /* ignore */ }
            }
            if (spoken && payload.step.id !== "opener-visual") {
              const idx = insertedAt >= 0 ? insertedAt : state.steps.length - 1;
              if (!state.chatShownSteps) state.chatShownSteps = Object.create(null);
              // First real sentence shows up with the step. Later sentences wait
              // for the pen so chat, voice, and the board stay in one order.
              const showNow = received.length === 1 || !product;
              if (showNow && !state.chatShownSteps[idx]) {
                state.chatShownSteps[idx] = true;
                appendChatTutorTurn(spoken, [payload.step]);
              }
              if (payload.step.say && received.length === 1) setCaption(payload.step.say);
              else if (!product) setCaption(spoken);
            }
            if (
              product &&
              window.LucidLiveTutorProduct &&
              typeof window.LucidLiveTutorProduct.noteLessonTopic === "function"
            ) {
              window.LucidLiveTutorProduct.noteLessonTopic(null, payload.step);
            }
          } else if (payload.type === "error") {
            setStatus(payload.message || "Tutor error");
          } else if (payload.type === "done") {
            setStatus(received.length ? "Ready for a follow-up" : "Done");
          }
        }
      }

      const summary = received
        .map((s) => chatTextForStep(s) || "")
        .filter(Boolean)
        .join(" ");
      if (summary) {
        state.history.push({ role: "assistant", content: summary.slice(0, 2000) });
        // Per-step chat rows were already appended while streaming — don't duplicate.
        // Brownie for finishing is awarded when the pen actually reaches the end (engine "ended"),
        // not when the stream buffer closes, so a mid-lesson Quick Check is not scored as a finished lesson.
        if (offerQc && received.length) appendQuickCheckCard();
        if (questionIsAmbiguousStepRef(question)) appendStepOptionChips();
        if (
          !sample &&
          document.body.classList.contains("lt-live-product") &&
          window.LucidLiveTutorProduct &&
          typeof window.LucidLiveTutorProduct.persistLesson === "function"
        ) {
          window.LucidLiveTutorProduct.persistLesson();
        }
        if (sample) state.sampleEndPending = true;
      }
    } catch (e) {
      if (e.name !== "AbortError") {
        console.error(e);
        setStatus(e.message || "Something went wrong");
        if (!state.steps.length && window.LucidHandwriting) {
          const demo = [
            {
              say: "I'll sketch a quick demo while we reconnect.",
              lines: ["_Live Tutor_ demo board"],
              diagram: null,
            },
            {
              say: "Ask any question once you're signed in with an API-backed account.",
              lines: ["Ask anything -> watch it *handwritten*"],
              diagram: { type: "flow", boxes: ["Ask", "Stream", "Write"] },
            },
          ];
          state.steps = demo;
          rebuildScript({ autoplay: true });
        }
      }
    } finally {
      // The aborted request must not clear the replacement ask's controller.
      if (askGen === state.askGen) {
        state.streaming = false;
        state.abort = null;
        if (state.engine) state.engine.setAwaitingMore(false);
        syncSendEnabled();
      }
    }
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
    // Prefer pinned in-chat Quick Check (B2) on the product path.
    if (
      window.LucidLiveTutorProduct &&
      typeof window.LucidLiveTutorProduct.showPinnedCheckIn === "function" &&
      document.body.classList.contains("lt-live-product")
    ) {
      // Ensure free-answer fallback when the model asked verbally without choices.
      if (payload && payload.step) ensureStepCheckIn(payload.step);
      if (payload && payload.step && payload.step.check_in && !(payload.check_in && payload.check_in.prompt)) {
        payload = Object.assign({}, payload, { check_in: payload.step.check_in });
      }
      const shown = window.LucidLiveTutorProduct.showPinnedCheckIn(payload);
      if (shown) {
        // Chat already shows this step's narration, and the step handler speaks that same text.
        // Do not enqueue a second script or pause the queue — that cuts Graham off mid-sentence.
        return;
      }
    }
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
    if (!choices.length) {
      const ready = document.createElement("button");
      ready.type = "button";
      ready.className = "lt-checkin-choice";
      ready.textContent = "I'm ready. Continue";
      ready.addEventListener("click", () => answerCheckIn("__ready__"));
      choicesEl.appendChild(ready);
    }
    panel.hidden = false;
    panel.setAttribute("aria-hidden", "false");
    const stepNarr = stepNarrationText(payload.step || payload);
    if (stepNarr) speakNarration(stepNarr, "step-" + (payload.index != null ? payload.index : "x"));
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
          ? ci.hint
            ? "Nice! " + ci.hint
            : "Nice, let's keep going."
          : ci.hint
            ? "Close. " + ci.hint
            : "Good try, watch the next board move.";
      }
    } else if (feedbackEl) {
      feedbackEl.textContent = ci.hint || "Alright, continuing.";
    }
    stopVoice();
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
    const page = info && typeof info.page === "number" ? info.page : state.engine ? state.engine.getPage().page : 0;
    const tbPage = $("ltTbPage");
    if (tbPage) tbPage.textContent = page + 1 + "/" + pages;
    const nav = $("ltPageNav");
    if (!nav) return;
    nav.hidden = pages < 2;
    nav.querySelectorAll("[data-page]").forEach((btn) => {
      const p = parseInt(btn.getAttribute("data-page"), 10);
      btn.classList.toggle("is-active", p === page);
      btn.setAttribute("aria-pressed", p === page ? "true" : "false");
      if (p === 0) btn.hidden = false;
      else if (p === 1) btn.hidden = pages < 2;
      else btn.hidden = p >= pages;
    });
  }

  function initMascot() {
    if (!window.LucidTutorMascot) return;
    const host = $("ltMascotHost");
    const hostMob = $("ltMascotHostMobile");
    const wordCb = (word, wi, tl) => highlightCaptionWord(word, wi, tl);
    if (host) {
      state.mascot = LucidTutorMascot.create(host, {
        tutor: state.tutor,
        onWord: wordCb,
      });
    }
    if (hostMob) {
      state.mascotMobile = LucidTutorMascot.create(hostMob, {
        tutor: state.tutor,
        onWord: wordCb,
      });
    }
  }

  function initNarrator() {
    if (!window.LucidTutorNarration) return;
    const audioEl = $("ltTutorAudio");
    state.narrator = LucidTutorNarration.create({
      getToken: getToken,
      enabled: state.voice,
      rateKey: state.speed,
      tutor: state.tutor,
      audioEl: audioEl,
      onVisemeStart: (text, getTime, getDur, getPauses) => {
        state.lastSpeech = { text: text, getTime: getTime, getDur: getDur, getPauses: getPauses };
        // Let the board follow the voice (the greeting pen is paced to these word timings).
        try {
          document.dispatchEvent(new CustomEvent("lp:speech", { detail: { text: text, getTime: getTime, getDur: getDur, getPauses: getPauses } }));
        } catch (_) { /* ignore */ }
        state.captionTimeline = null;
        state.captionWordIdx = -1;
        if (state.mascot) state.mascot.speakTimeline(text, getTime, getDur, getPauses);
        if (state.mascotMobile) state.mascotMobile.speakTimeline(text, getTime, getDur, getPauses);
        (state.extraMascots || []).forEach((m) => { try { m.speakTimeline(text, getTime, getDur, getPauses); } catch (_) { /* ignore */ } });
      },
      onVisemeEnd: () => {
        if (state.mascot) state.mascot.rest();
        if (state.mascotMobile) state.mascotMobile.rest();
        (state.extraMascots || []).forEach((m) => { try { m.rest(); } catch (_) { /* ignore */ } });
        state.captionWordIdx = -1;
        setCaption(state.lastCaption);
      },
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
      // A paused lesson stays paused: late sketches, streamed steps and speech holds never restart it.
      if (playing && (state.userPaused || state.capturing)) {
        // While notes are being captured, remember that the pen wanted to move and let it after.
        if (state.capturing) state.captureWantedPlay = true;
        state.engine.pause();
        return;
      }
      updatePlayButton(playing);
      if (!state.narrator) return;
      // Board holds (narration pacing, check-ins) must not pause speech.
      // Only an explicit pause from the play control sets voicePausedByUser.
      if (playing && state.voicePausedByUser) {
        state.voicePausedByUser = false;
        state.narrator.resume();
      }
    });
    state.engine.on("step", (info) => {
      // Caption bar, chat, and voice all key off this same step event.
      const product = document.body.classList.contains("lt-live-product");
      const cap = info.cap || info.say || "";
      if (cap) setCaption(cap);
      else if (!product) setCaption(stepNarrationText(info) || "");
      if (typeof info.page === "number") syncPageNav({ page: info.page, pages: state.engine.getPage().pages });
      const narr = stepNarrationText(info);
      const stepIdx = typeof info.index === "number" ? info.index : null;
      // Product path: append the chat bubble when the pen reaches this step (in sync with writing + TTS).
      const isGreet = !!((info.step && info.step.id === "greet") || (state.steps && state.steps[stepIdx] && state.steps[stepIdx].id === "greet"));
      // The greeting is already the chat's welcome line: never repeat it as a tutor bubble.
      if (product && narr && stepIdx != null && !isGreet) {
        if (!state.chatShownSteps) state.chatShownSteps = Object.create(null);
        if (!state.chatShownSteps[stepIdx]) {
          state.chatShownSteps[stepIdx] = true;
          const stepObj = (state.steps && state.steps[stepIdx]) || info.step || info;
          appendChatTutorTurn(narr, [stepObj]);
        }
      }
      // The greeting is said at most once per fresh page (re-centering the board redraws it), and never
      // while a saved lesson is being reopened.
      // The greeting is voiced by the product once per fresh page (sayGreeting), never from board
      // redraws, and never while a saved lesson is being reopened.
      if (stepIdx != null && state.steps && state.steps[stepIdx]) markSeen(state.steps[stepIdx]);
      if (narr && !isGreet) {
        const key = "step-" + (stepIdx != null ? stepIdx : narr.slice(0, 24));
        const end = typeof info.end === "number" ? info.end : null;
        const go = () => {
          const spoken = speakNarration(narr, key);
          // Pace board strokes to the narration queue: finish this step's ink, then hold until TTS completes.
          if (spoken && state.engine && typeof state.engine.holdUntil === "function" && end != null) {
            holdStep(stepIdx, narr, end, spoken);
          }
        };
        // A beat before something new (or after an answer lands): pen and voice both wait a moment.
        const st0 = (state.steps && state.steps[stepIdx]) || info.step || {};
        const beat = state.voice && typeof st0.beat === "number" ? Math.min(2.5, Math.max(0, st0.beat)) : 0;
        if (beat > 0 && state.engine && typeof state.engine.setLimit === "function" && typeof info.start === "number") {
          const gen = state.cueGen;
          state.engine.setLimit(info.start + 0.01);
          setTimeout(() => { if (gen === state.cueGen) go(); }, beat * 1000);
        } else {
          go();
        }
        prefetchUpcoming(stepIdx != null ? stepIdx : 0);
      }
    });
    state.engine.on("checkin", (payload) => showCheckIn(payload));
    state.engine.on("checkin-done", () => hideCheckIn());
    state.engine.on("page", (info) => syncPageNav(info));
    state.engine.on("ended", () => {
      maybeAwardLessonFinish();
      if (state.sampleEndPending) {
        state.sampleEndPending = false;
        appendSampleEnd();
      }
    });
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

  function syncTutorFloatUi() {
    const btn = $("ltTutorFloatBtn");
    const card = $("ltTutorCard");
    const floating = !!(card && card.classList.contains("is-floating"));
    if (btn) {
      btn.setAttribute("aria-label", floating ? "Dock tutor to bottom strip" : "Float tutor to corner");
      btn.title = floating ? "Dock tutor to bottom strip" : "Float tutor to corner";
      const svg = btn.querySelector("svg");
      if (svg) {
        svg.innerHTML = floating
          ? '<path d="M4 10h6V4M10 10L3 3M20 14h-6v6M14 14l7 7"/>'
          : '<path d="M14 4h6v6M20 4l-7 7M10 20H4v-6M4 20l7-7"/>';
      }
    }
  }

  function setTutorFloating(floatOn, opts) {
    opts = opts || {};
    const card = $("ltTutorCard");
    const dock = $("ltTutorDockSlot");
    const stage = $("ltBoardStage");
    const main = $("ltBoardMain");
    if (!card || !dock || !stage) return;
    const want = !!floatOn;
    if (want === state.tutorFloating && !opts.force) return;
    state.tutorFloating = want;
    if (want) {
      stage.appendChild(card);
      card.classList.add("is-floating");
      if (main) main.classList.add("is-tutor-float");
    } else {
      dock.appendChild(card);
      card.classList.remove("is-floating");
      if (main) main.classList.remove("is-tutor-float");
    }
    if (!state.fullscreen) {
      try {
        localStorage.setItem(LS_TUTOR_FLOAT, want ? "1" : "0");
      } catch (_) { /* ignore */ }
    }
    syncTutorFloatUi();
    bumpEngineLayout();
  }

  function loadTutorFloatPref() {
    try {
      return localStorage.getItem(LS_TUTOR_FLOAT) === "1";
    } catch (_) {
      return false;
    }
  }

  function setChatMin(min) {
    const wasMin = !!state.chatMin;
    state.chatMin = !!min;
    const layout = $("ltLayout");
    if (layout) layout.classList.toggle("is-chat-min", state.chatMin);
    const toggle = $("ltChatToggle");
    const minBtn = $("ltChatMinBtn");
    const expanded = !state.chatMin;
    if (toggle) {
      toggle.setAttribute("aria-expanded", expanded ? "true" : "false");
      toggle.setAttribute("aria-label", expanded ? "Minimize chat" : "Show chat");
      toggle.title = expanded ? "Minimize chat" : "Show chat";
    }
    if (minBtn) minBtn.setAttribute("aria-label", state.chatMin ? "Show chat" : "Minimize chat");
    // Collapse/expand must pause/resume Graham cleanly — no leftover overlap into the next view.
    if (state.chatMin && !wasMin) {
      state.voicePausedByCollapse = true;
      if (state.narrator) state.narrator.pause();
      const playing =
        state.engine && state.engine.getState && state.engine.getState().playing;
      if (playing) {
        state.enginePausedByCollapse = true;
        state.engine.pause();
      }
    } else if (!state.chatMin && wasMin) {
      if (state.voicePausedByCollapse) {
        state.voicePausedByCollapse = false;
        if (!state.voicePausedByUser && state.narrator) state.narrator.resume();
      }
      if (state.enginePausedByCollapse) {
        state.enginePausedByCollapse = false;
        // Resume without rewinding — play() at end would restart the whole lesson.
        if (state.engine) {
          if (typeof state.engine.resume === "function") state.engine.resume();
          else state.engine.play();
        }
      }
    }
    bumpEngineLayout();
    // Grid chat collapse animates ~280ms — remasure after it settles so the board fully widens
    // and Graham's greeting can re-center (product listens for lt-chat-min-changed).
    [300, 620].forEach((ms) => {
      setTimeout(() => {
        bumpEngineLayout();
        try {
          document.dispatchEvent(
            new CustomEvent("lt-chat-min-changed", { detail: { chatMin: state.chatMin } })
          );
        } catch (_) { /* ignore */ }
      }, ms);
    });
  }

  function toggleDesktopChat() {
    if (state.fullscreen) {
      setFsChatOpen(!state.fsChatOpen);
      return;
    }
    if (isDesktop()) setChatMin(!state.chatMin);
    else setChatMin(false);
  }

  function isIOSLike() {
    const ua = navigator.userAgent || "";
    if (/iPad|iPhone|iPod/.test(ua)) return true;
    return navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1;
  }

  function supportsNativeFullscreen(el) {
    if (!el) return false;
    if (isIOSLike()) return false;
    return !!(el.requestFullscreen || el.webkitRequestFullscreen || el.msRequestFullscreen);
  }

  function getFullscreenElement() {
    return (
      document.fullscreenElement ||
      document.webkitFullscreenElement ||
      document.msFullscreenElement ||
      null
    );
  }

  function updateFsIcon(active) {
    const btn = $("ltFullscreen");
    const icon = $("ltFsIcon");
    if (btn) {
      btn.setAttribute("aria-pressed", active ? "true" : "false");
      btn.setAttribute("aria-label", active ? "Exit fullscreen" : "Enter fullscreen");
      btn.title = active ? "Exit fullscreen" : "Fullscreen";
      btn.classList.toggle("is-active", !!active);
    }
    if (icon) {
      icon.innerHTML = active
        ? '<path d="M9 4v3H6M15 4v3h3M9 20v-3H6M15 20v-3h3"/>'
        : '<path d="M8 4H5v3M16 4h3v3M8 20H5v-3M16 20h3v-3"/>';
    }
  }

  function bumpEngineLayout() {
    try {
      window.dispatchEvent(new Event("resize"));
    } catch (_) { /* ignore */ }
    const wrap = $("ltCanvasWrap");
    if (wrap && state.engine && typeof state.engine.resize === "function") {
      try {
        state.engine.resize();
      } catch (_) { /* ignore */ }
    }
    setTimeout(() => {
      try {
        window.dispatchEvent(new Event("resize"));
      } catch (_) { /* ignore */ }
    }, 80);
  }

  function setChatBadge(on) {
    state.unreadChat = !!on;
    const badge = $("ltChatBadge");
    if (badge) badge.classList.toggle("is-on", !!on);
  }

  function syncFsChatUi() {
    const root = $("ltFsRoot");
    const toggle = $("ltChatToggle");
    const drawer = $("ltFsChat");
    if (root) root.classList.toggle("lt-fs-chat-open", !!(state.fullscreen && state.fsChatOpen));
    if (toggle) {
      toggle.classList.toggle("is-active", !!(state.fullscreen && state.fsChatOpen));
      if (state.fullscreen) {
        toggle.setAttribute("aria-expanded", state.fsChatOpen ? "true" : "false");
      }
    }
    if (drawer) {
      if (state.fullscreen && state.fsChatOpen) drawer.removeAttribute("hidden");
      else drawer.setAttribute("hidden", "");
    }
  }

  function placeChatInDrawer(intoDrawer) {
    const panel = $("ltChatPanel");
    const body = $("ltFsChatBody");
    const layout = $("ltLayout");
    const root = $("ltFsRoot");
    if (!panel || !body || !layout || !root) return;
    if (intoDrawer) {
      if (!state.chatHome) state.chatHome = { parent: layout, next: root };
      body.appendChild(panel);
      panel.style.border = "0";
      panel.style.padding = "0";
      panel.style.background = "transparent";
      panel.style.height = "100%";
      panel.style.display = "flex";
      panel.style.flexDirection = "column";
      panel.style.minHeight = "0";
      panel.style.overflow = "hidden";
      const chat = $("ltChat");
      if (chat) {
        chat.style.flex = "1 1 auto";
        chat.style.maxHeight = "none";
        chat.style.minHeight = "48px";
        chat.style.overflow = "auto";
      }
      const ask = panel.querySelector(".lt-composer");
      if (ask) {
        ask.style.flex = "0 0 auto";
        ask.style.marginTop = "auto";
      }
    } else if (state.chatHome && state.chatHome.parent) {
      const parent = state.chatHome.parent;
      const next = state.chatHome.next;
      if (next && next.parentNode === parent) parent.insertBefore(panel, next);
      else parent.appendChild(panel);
      panel.style.border = "";
      panel.style.padding = "";
      panel.style.background = "";
      panel.style.height = "";
      panel.style.display = "";
      panel.style.flexDirection = "";
      panel.style.minHeight = "";
      panel.style.overflow = "";
      const chat = $("ltChat");
      if (chat) {
        chat.style.flex = "";
        chat.style.maxHeight = "";
        chat.style.minHeight = "";
        chat.style.overflow = "";
      }
    }
  }

  function setFsChatOpen(open) {
    if (!state.fullscreen) return;
    state.fsChatOpen = !!open;
    if (state.fsChatOpen) {
      placeChatInDrawer(true);
      setChatBadge(false);
      const q = $("ltQuestion");
      if (q) setTimeout(() => q.focus(), 60);
    } else {
      placeChatInDrawer(false);
    }
    syncFsChatUi();
    bumpEngineLayout();
  }

  function applyFullscreenState(active, mode) {
    const root = $("ltFsRoot");
    const was = state.fullscreen;
    state.fullscreen = !!active;
    state.fsMode = active ? mode || state.fsMode || "css" : null;
    if (root) {
      root.classList.toggle("lt-fs-active", !!(active && state.fsMode === "css"));
    }
    document.body.classList.toggle("lt-fs-lock", !!active);
    updateFsIcon(!!active);
    if (active && !was) {
      state.tutorFloatBeforeFs = state.tutorFloating;
      setTutorFloating(true, { force: true });
    }
    if (!active) {
      state.fsChatOpen = false;
      placeChatInDrawer(false);
      if (was) {
        const restore = state.tutorFloatBeforeFs != null ? state.tutorFloatBeforeFs : loadTutorFloatPref();
        state.tutorFloatBeforeFs = null;
        setTutorFloating(restore, { force: true });
      }
    }
    syncFsChatUi();
    bumpEngineLayout();
    if (was !== active && typeof window !== "undefined") {
      try {
        window.dispatchEvent(
          new CustomEvent("lucidpie:fullscreen", { detail: { active: !!active, mode: state.fsMode } })
        );
      } catch (_) { /* ignore */ }
    }
  }

  async function enterFullscreen() {
    const root = $("ltFsRoot");
    if (!root || state.fullscreen) return;
    if (supportsNativeFullscreen(root)) {
      try {
        const req = root.requestFullscreen || root.webkitRequestFullscreen || root.msRequestFullscreen;
        const ret = req.call(root);
        // Some browsers never answer the request (no yes, no no): wait a moment at most, then fill the
        // window ourselves. If the browser says yes later, the fullscreenchange handler switches over.
        if (ret && ret.then) {
          await Promise.race([
            ret.then(() => true, () => false),
            new Promise((r) => setTimeout(() => r(false), 700)),
          ]);
        }
        if (getFullscreenElement() === root) {
          applyFullscreenState(true, "native");
          return;
        }
      } catch (_) { /* css fallback */ }
      if (state.fullscreen) return;
    }
    applyFullscreenState(true, "css");
  }

  async function exitFullscreen() {
    if (!state.fullscreen) return;
    if (state.fsMode === "native" && getFullscreenElement()) {
      try {
        const exit = document.exitFullscreen || document.webkitExitFullscreen || document.msExitFullscreen;
        if (exit) {
          const ret = exit.call(document);
          if (ret && ret.then) await ret;
        }
      } catch (_) { /* ignore */ }
    }
    applyFullscreenState(false, null);
  }

  function toggleFullscreen() {
    if (state.narrator) {
      state.narrator.noteGesture();
      state.narrator.unlock();
    }
    if (state.fullscreen) exitFullscreen();
    else enterFullscreen();
  }

  function autoResizeQuestion() {
    const ta = $("ltQuestion");
    if (!ta) return;
    ta.style.height = "auto";
    ta.style.height = Math.min(160, Math.max(40, ta.scrollHeight)) + "px";
  }

  function syncSendEnabled() {
    const btn = $("ltSend");
    const ta = $("ltQuestion");
    if (!btn) return;
    const hasText = ta && (ta.value || "").trim().length > 0;
    const hasAttach = state.materials.length > 0;
    const ok = hasText || hasAttach;
    btn.disabled = !ok;
    if (ta) ta.removeAttribute("required");
  }

  function setFreshPageToggle(on) {
    state.freshPageOn = !!on;
    const btn = $("ltFreshPage");
    if (btn) {
      btn.classList.toggle("is-on", state.freshPageOn);
      btn.setAttribute("aria-pressed", state.freshPageOn ? "true" : "false");
      btn.title = state.freshPageOn
        ? "Fresh page on: next question clears the board"
        : "Same page: keep writing on the current board";
    }
  }

  function setPlusMenuOpen(open) {
    const menu = $("ltPlusMenu");
    const backdrop = $("ltPlusBackdrop");
    const btn = $("ltPlusBtn");
    if (menu) {
      if (open) menu.removeAttribute("hidden");
      else menu.setAttribute("hidden", "");
    }
    if (backdrop) {
      if (open) backdrop.removeAttribute("hidden");
      else backdrop.setAttribute("hidden", "");
    }
    if (btn) btn.setAttribute("aria-expanded", open ? "true" : "false");
  }

  function setWebSearch(on) {
    state.webSearch = !!on;
    const menuBtn = $("ltWebSearch");
    const toggle = $("ltWebToggle");
    const chip = $("ltWebChip");
    if (menuBtn) menuBtn.setAttribute("aria-checked", state.webSearch ? "true" : "false");
    // CSS uses .lt-plus-toggle.on (not .is-on)
    if (toggle) toggle.classList.toggle("on", state.webSearch);
    if (chip) chip.hidden = !state.webSearch;
  }

  function setBpPopOpen(open) {
    const pop = $("ltBpPop");
    const backdrop = $("ltBpBackdrop");
    const pill = $("ltBpPill");
    if (pop) {
      if (open) pop.removeAttribute("hidden");
      else pop.setAttribute("hidden", "");
    }
    if (backdrop) {
      if (open) backdrop.removeAttribute("hidden");
      else backdrop.setAttribute("hidden", "");
    }
    if (pill) pill.setAttribute("aria-expanded", open ? "true" : "false");
  }

  function wireBrownie() {
    loadBrownie();
    renderBrownieUi();
    const pill = $("ltBpPill");
    const backdrop = $("ltBpBackdrop");
    if (pill) {
      pill.addEventListener("click", (e) => {
        e.stopPropagation();
        const open = $("ltBpPop") && !$("ltBpPop").hasAttribute("hidden");
        setBpPopOpen(!open);
      });
    }
    if (backdrop) backdrop.addEventListener("click", () => setBpPopOpen(false));
    document.addEventListener("click", (e) => {
      const wrap = $("ltBpWrap");
      if (!wrap || !wrap.contains(e.target)) setBpPopOpen(false);
    });
  }

  function wireComposer() {
    const form = $("ltAskForm");
    const ta = $("ltQuestion");
    if (ta) {
      ta.addEventListener("input", () => {
        autoResizeQuestion();
        syncSendEnabled();
      });
      ta.addEventListener("keydown", (e) => {
        if (e.key === "Enter" && !e.shiftKey) {
          e.preventDefault();
          if (form) form.dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
        }
      });
    }
    if (form) {
      form.addEventListener("submit", (e) => {
        e.preventDefault();
        const sentText = ta ? ta.value : "";
        askQuestion(sentText, { freshPage: state.freshPageOn });
        // Phones: close the keyboard once the question is sent, like a chat app, so the board and its lesson
        // controls are on screen while the tutor teaches (the keyboard stayed up over the lesson).
        try {
          const touch = window.matchMedia && window.matchMedia("(pointer: coarse)").matches;
          if (touch && String(sentText).trim() && ta && document.activeElement === ta) ta.blur();
        } catch (_) { /* ignore */ }
        if (state.fullscreen && !state.fsChatOpen) setChatBadge(true);
        if (state.freshPageOn) setFreshPageToggle(false);
      });
    }
    const fresh = $("ltFreshPage");
    if (fresh) {
      fresh.addEventListener("click", () => setFreshPageToggle(!state.freshPageOn));
    }
    const plus = $("ltPlusBtn");
    const plusBackdrop = $("ltPlusBackdrop");
    if (plus) {
      plus.addEventListener("click", (e) => {
        e.stopPropagation();
        const open = $("ltPlusMenu") && !$("ltPlusMenu").hasAttribute("hidden");
        setPlusMenuOpen(!open);
      });
    }
    if (plusBackdrop) plusBackdrop.addEventListener("click", () => setPlusMenuOpen(false));

    const fileInput = $("ltFileInput");
    const attachBtn = $("ltAttachFiles");
    if (attachBtn && fileInput) {
      attachBtn.addEventListener("click", () => {
        setPlusMenuOpen(false);
        fileInput.click();
      });
      fileInput.addEventListener("change", () => {
        if (fileInput.files && fileInput.files.length) uploadMaterialFiles(fileInput.files);
        fileInput.value = "";
      });
    }

    const addLink = $("ltAddLink");
    const urlRow = $("ltUrlRow");
    const urlInput = $("ltUrlInput");
    const urlAdd = $("ltUrlAdd");
    if (addLink && urlRow) {
      addLink.addEventListener("click", () => {
        const open = !urlRow.hidden;
        urlRow.hidden = open;
        addLink.setAttribute("aria-expanded", open ? "false" : "true");
        if (!open && urlInput) urlInput.focus();
      });
    }
    if (urlAdd && urlInput) {
      urlAdd.addEventListener("click", async () => {
        const url = (urlInput.value || "").trim();
        if (!url) return;
        if (!requireAuth()) return;
        let host = url;
        try {
          host = new URL(url).hostname;
        } catch (_) { /* keep raw */ }
        setStatus("Adding link…");
        try {
          const res = await fetch("/api/live-tutor/materials", {
            method: "POST",
            headers: {
              Authorization: `Bearer ${getToken()}`,
              "Content-Type": "application/json",
            },
            body: JSON.stringify({ links: [url] }),
          });
          if (res.ok) {
            const data = await res.json();
            (data.materials || []).forEach((m) => {
              addMaterialEntry({
                id: m.id,
                name: m.name || host + " link",
                kind: m.kind || "link",
                badge: m.badge,
                text: m.text_excerpt || "",
                text_excerpt: m.text_excerpt,
              });
            });
            if (data.context) state.context = mergeContextStrings(state.context, data.context);
          } else {
            const body = "Reference link: " + host + "\nURL: " + url + "\n";
            addMaterialEntry({
              name: host + " link",
              kind: "link",
              text: body,
              contextAppend: body,
            });
          }
        } catch (_) {
          const body = "Reference link: " + host + "\nURL: " + url + "\n";
          addMaterialEntry({
            name: host + " link",
            kind: "link",
            text: body,
            contextAppend: body,
          });
        }
        urlInput.value = "";
        urlRow.hidden = true;
        addLink.setAttribute("aria-expanded", "false");
        setPlusMenuOpen(false);
        setStatus("Link added");
      });
    }

    // LucidNotes + Drive: product mount overrides LucidNotes with the real picker.
    // Do not attach fixture stubs here — they would pollute real lessons.
    const fromNotes = $("ltFromNotes");
    if (fromNotes && !document.body.classList.contains("lt-live-product")) {
      fromNotes.addEventListener("click", () => {
        setPlusMenuOpen(false);
        const stub =
          "[LucidNotes stub] Pulling your latest CS 226 lecture outline — heaps, merge sort, and recursion trees.\n";
        addMaterialEntry({
          name: "LucidNotes — CS 226 outline",
          kind: "note",
          text: stub,
          contextAppend: stub,
        });
        setStatus("LucidNotes sample attached (demo)");
      });
    }
    const fromDrive = $("ltFromDrive");
    if (fromDrive && isFixturePage()) {
      fromDrive.addEventListener("click", (e) => {
        e.preventDefault();
        e.stopPropagation();
        setPlusMenuOpen(false);
        setStatus("Google Drive isn’t connected in this demo — use Upload files.");
      });
    }

    const webBtn = $("ltWebSearch");
    const webChip = $("ltWebChip");
    if (webBtn) webBtn.addEventListener("click", () => setWebSearch(!state.webSearch));
    if (webChip) webChip.addEventListener("click", () => setWebSearch(false));

    syncSendEnabled();
    autoResizeQuestion();
  }

  function wireFullscreen() {
    const fsBtn = $("ltFullscreen");
    if (fsBtn) fsBtn.addEventListener("click", () => toggleFullscreen());

    const chatToggle = $("ltChatToggle");
    if (chatToggle) {
      chatToggle.addEventListener("click", () => {
        if (state.narrator) {
      state.narrator.noteGesture();
      state.narrator.unlock();
    }
        toggleDesktopChat();
      });
    }
    const expand = $("ltChatExpand");
    if (expand) expand.addEventListener("click", () => setChatMin(false));
    const minBtn = $("ltChatMinBtn");
    if (minBtn) minBtn.addEventListener("click", () => setChatMin(true));

    const chatClose = $("ltFsChatClose");
    if (chatClose) chatClose.addEventListener("click", () => setFsChatOpen(false));
    const backdrop = $("ltFsBackdrop");
    if (backdrop) backdrop.addEventListener("click", () => setFsChatOpen(false));

    const onFsChange = () => {
      const root = $("ltFsRoot");
      const el = getFullscreenElement();
      if (el === root) applyFullscreenState(true, "native");
      else if (state.fsMode === "native") applyFullscreenState(false, null);
    };
    document.addEventListener("fullscreenchange", onFsChange);
    document.addEventListener("webkitfullscreenchange", onFsChange);

    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && state.fullscreen && state.fsMode === "css") {
        if (state.fsChatOpen) setFsChatOpen(false);
        else exitFullscreen();
      }
    });
  }

  /* ---------- Lesson bar (rewind · play/pause · step · DVR progress · mute · save · fullscreen) ---------- */

  const TB_PLAY = '<path d="M8 5.5v13l10-6.5z"/>';
  const TB_PAUSE = '<path d="M9 6v12M15 6v12"/>';
  const TB_VOL = '<path d="M4 9.5h3.5L12 5.5v13l-4.5-4H4z"/><path d="M15.5 9a4.2 4.2 0 0 1 0 6M18 6.5a7.8 7.8 0 0 1 0 11"/>';
  const TB_MUTE = '<path d="M4 9.5h3.5L12 5.5v13l-4.5-4H4z"/><path d="M16 9.5l5 5M21 9.5l-5 5"/>';

  function lessonState() {
    return state.engine && state.engine.getState ? state.engine.getState() : null;
  }

  // ---- The pen waits for the words that say each thing it writes ----
  // A teacher writes "-7  -7" as they say "subtracting 7", not while they are still introducing the step. Each
  // line or drawing of a step is matched to the word of the narration that says it (computed here at play time,
  // so it works for every lesson, saved or recorded); the pen moves to the spot and waits for that word.
  const NUMW = { zero: "0", one: "1", two: "2", three: "3", four: "4", five: "5", six: "6", seven: "7", eight: "8", nine: "9",
    ten: "10", eleven: "11", twelve: "12", thirteen: "13", fourteen: "14", fifteen: "15", sixteen: "16", seventeen: "17",
    eighteen: "18", nineteen: "19", twenty: "20", thirty: "30", forty: "40", fifty: "50", hundred: "100" };
  const STOP = { the: 1, and: 1, for: 1, are: 1, but: 1, not: 1, you: 1, all: 1, can: 1, her: 1, was: 1, one: 0, our: 1,
    out: 1, has: 1, his: 1, how: 1, its: 1, who: 1, this: 1, that: 1, with: 1, from: 1, they: 1, have: 1, into: 1,
    then: 1, than: 1, what: 1, when: 1, where: 1, which: 1, will: 1, your: 1, both: 1, sides: 1, side: 1, each: 1 };
  const ORD = { "1st": "first", "2nd": "second", "3rd": "third", "4th": "fourth", "5th": "fifth" };
  function cueTokens(text) {
    return String(text || "").toLowerCase().replace(/[−–]/g, "-").replace(/\b(1st|2nd|3rd|4th|5th)\b/g, (m) => ORD[m])
      .replace(/\^2\b/g, " squared ").replace(/\^3\b/g, " cubed ")
      .replace(/[*_=~`]+/g, " ").match(/[a-z]+|\d+(?:\.\d+)?/g) || [];
  }
  function spokenTokens(text) {
    return cueTokens(text).map((w) => NUMW[w] || w);
  }
  /** Index of the narration word where this board line is said, or -1. */
  function lineCueWord(line, words) {
    const key = spokenTokens(line).filter((w) => /\d/.test(w) || (w.length >= 3 && !STOP[w]));
    if (!key.length) return -1;
    const need = key.length === 1 ? 1 : Math.max(2, Math.ceil(key.length * 0.6));
    if (key.length === 1 && !/\d/.test(key[0]) && key[0].length < 4) return -1;
    for (let j = 0; j < words.length; j++) {
      if (key.indexOf(words[j]) < 0) continue;
      const win = words.slice(j, j + key.length + 6);
      const hit = key.filter((k) => win.indexOf(k) >= 0).length;
      if (hit >= need) return j;
    }
    return -1;
  }
  /** This step's ink, in writing order, each with the narration word it waits for (share of the way in). */
  function stepInkCues(i, narr, eng) {
    const sc = eng.getScript() || {};
    const step = state.steps && state.steps[i];
    const words = spokenTokens(narr);
    if (!step || words.length < 4) return [];
    const strokes = sc.strokes || [];
    const firstInk = (a, b) => {
      let f = Infinity;
      for (let k = 0; k < strokes.length; k++) { const t = strokes[k].t0; if (t >= a && t < b && t < f) f = t; }
      return f;
    };
    const out = [];
    (sc.inkTimes || []).filter((it) => it.step === i).forEach((it) => {
      let w = -1;
      if (it.kind === "diagram" && step.diagram && typeof step.diagram.cue_word === "number") {
        w = Math.round(step.diagram.cue_word * words.length / Math.max(1, step.diagram.cue_of || words.length));
      } else if (it.kind === "gloss" && step.gloss && typeof step.gloss.cue_word === "number") {
        w = Math.round(step.gloss.cue_word * words.length / Math.max(1, step.gloss.cue_of || words.length));
      } else if (it.kind === "line") {
        w = lineCueWord(it.text, words);
      } else if (it.kind === "unit" && step.diagram && step.diagram.unit_cues && typeof step.diagram.unit_cues[it.unit] === "number") {
        // each part of a worked problem waits for its own words: "minus 7" for the move, "15" for its result
        w = Math.round(step.diagram.unit_cues[it.unit] * words.length / Math.max(1, step.diagram.cue_of || words.length));
      }
      const t0 = firstInk(it.t0, Math.max(it.t1, it.t0 + 1e-3));
      if (w >= 3 && isFinite(t0)) out.push({ t0: t0, share: w / words.length });
    });
    return out.sort((a, b) => a.t0 - b.t0);
  }

  /** The pen's normal speed (the student's speed setting and handwriting style). */
  function baseRate() {
    const H = window.LucidHandwriting || {};
    return ((H.SPEED_F || {})[state.speed] || 1) * (((H.STYLES || {})[state.style] || {}).rate || 1);
  }
  // A pen that has fallen behind the voice draws faster until it has caught up (like a teacher who hurries to
  // draw what they're already talking about), instead of drawing on in silence after the sentence ends.
  // The further behind, the more it hurries: 2.5x one part behind, up to 4x.
  const CATCH_UP = 2.5, CATCH_UP_MAX = 4;
  function penCatchUp(on) {
    const eng = state.engine;
    if (!eng || typeof eng.setRate !== "function") return;
    const boost = on === true ? CATCH_UP : on > 0 ? Math.min(CATCH_UP_MAX, CATCH_UP + 0.75 * (on - 1)) : 1;
    const r = baseRate() * (!state.userPaused ? boost : 1);
    if (state.catchRate !== r) { state.catchRate = r; eng.setRate(r); }
  }
  /** After the sentence is over, the rest of the step's ink goes down quickly, then the pen slows again. */
  function catchUpAfterSpeech(mine, end) {
    const eng = state.engine;
    const step = () => {
      if (mine !== state.cueGen) return;  // the next step took over
      const st = eng.getState ? eng.getState() : null;
      if (!st || st.t >= end - 0.05 || !st.playing) { penCatchUp(false); return; }
      penCatchUp(99);  // the sentence is over and nothing is left to wait for: as quick as it goes
      requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  }

  /** Hold the pen for this step: each line waits for its words, then the step waits for the sentence to end. */
  function holdStep(i, narr, end, spoken) {
    const eng = state.engine;
    const mine = (state.cueGen = (state.cueGen || 0) + 1);
    penCatchUp(false);
    let items = [];
    try { items = state.voice ? stepInkCues(i, narr, eng) : []; } catch (_) { items = []; }
    if (state.voice) Promise.resolve(spoken).then(() => catchUpAfterSpeech(mine, end), () => {});
    if (!items.length || typeof eng.setLimit !== "function") { eng.holdUntil(end, spoken); return; }
    // The voice may say a slightly different text (math read out in words), so match on how it starts.
    const norm = (x) => String(x || "").toLowerCase().replace(/[^a-z]+/g, "").slice(0, 24);
    const t0 = performance.now();
    let k = 0;
    let lastLimit = -1;
    let over = false;
    const finish = () => {
      if (over || mine !== state.cueGen) return;
      over = true;
      eng.setLimit(end);  // a pen waiting at a line goes on
      eng.holdUntil(end, spoken);
    };
    Promise.resolve(spoken).then(finish, finish);
    const tick = () => {
      if (over || mine !== state.cueGen) return;
      const sp = state.lastSpeech;
      const ours = sp && norm(sp.text) === norm(narr);
      if (!ours && performance.now() - t0 > 4000) { finish(); return; }  // the voice never started: just write
      if (ours) {
        const at = Number(sp.getTime && sp.getTime()) || 0;
        const info = (sp.getPauses && sp.getPauses()) || null;
        const W = (info && Array.isArray(info.words) ? info.words : []).filter((w) => /\w/.test(String(w[0])));
        const dur = Number(sp.getDur && sp.getDur()) || 0;
        while (k < items.length) {
          const when = W.length ? Number(W[Math.min(W.length - 1, Math.round(items[k].share * W.length))][1])
            : (dur > 0 ? dur * items[k].share : Infinity);
          if (at >= when - 0.15) k += 1; else break;
        }
      }
      // Behind: the voice has already named a part the pen hasn't reached yet.
      if (ours && k > 0) {
        const st = eng.getState ? eng.getState() : null;
        let behind = 0;
        if (st) for (let q = 0; q < k; q++) if (st.t < items[q].t0 - 0.05) behind += 1;
        penCatchUp(behind);
      }
      if (k >= items.length) { finish(); return; }
      const limit = Math.max(0, items[k].t0 - 0.02);
      if (!state.userPaused && limit !== lastLimit) { lastLimit = limit; eng.setLimit(limit); }
      requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);
  }

  /** Index of the step the playhead is in (same rule the engine uses for its step events). */
  function stepIndexAt(t) {
    const s = lessonState();
    const steps = (s && s.steps) || [];
    let idx = 0;
    for (let i = 0; i < steps.length; i++) if (steps[i].start < t - 1e-6) idx = i;
    return idx;
  }

  /** Say step i from the top; the pen waits at the end of the step until the sentence is done. */
  function speakStepAt(i, opts) {
    opts = opts || {};
    const s = lessonState();
    const step = s && s.steps && s.steps[i];
    if (!step) return;
    const narr = stepNarrationText(step);
    if (step.cap) setCaption(step.cap);
    const spoken = narr ? speakNarration(narr, "step-" + i) : Promise.resolve();
    if (typeof state.engine.holdUntil !== "function" || typeof step.end !== "number") return;
    if (opts.stopAfter) {
      // One-step play: the pen stops at the end of this step and waits for the student.
      state.stepHoldIdx = i;
      state.engine.holdUntil(step.end, new Promise(() => {}));
      Promise.resolve(spoken).then(() => {
        if (state.stepHoldIdx === i) state.stepSpeechDone = true;
      });
    } else if (narr) {
      holdStep(i, narr, step.end, spoken);
    }
  }

  /** Jump pen and voice to time t and keep teaching from there. */
  function resumeAt(t, opts) {
    const s = lessonState();
    if (!s || !s.steps || !s.steps.length) return;
    stopVoice();
    hideCheckIn();
    state.userPaused = false;
    state.tbarResync = false;
    state.stepHoldIdx = null;
    state.stepSpeechDone = false;
    const tt = Math.max(0, Math.min(t, s.total));
    state.engine.scrub(s.total ? tt / s.total : 0);
    state.engine.resume();
    if (state.narrator) state.narrator.resume();
    speakStepAt(stepIndexAt(tt), opts);
  }

  /** Move the playhead without playing (paused review); the voice re-syncs on play. */
  function seekPausedTo(t) {
    const s = lessonState();
    if (!s || !s.total) return;
    stopVoice();
    hideCheckIn();
    state.userPaused = true;
    state.voicePausedByUser = true;
    state.tbarResync = true;
    state.stepHoldIdx = null;
    state.engine.scrub(Math.max(0, Math.min(1, t / s.total)));
  }

  function hasLesson() {
    const s = lessonState();
    return !!(s && s.steps && s.steps.length && s.total > 0);
  }

  function lessonAtEnd(s) {
    return !!(s && s.total && s.t >= s.total - 0.01 && !state.streaming);
  }

  function pauseLesson() {
    if (!state.engine) return;
    state.userPaused = true;
    state.voicePausedByUser = true;
    if (state.narrator) state.narrator.pause();
    state.engine.pause();
    updatePlayButton(false);
  }

  function playLesson() {
    if (!state.engine || !hasLesson()) return;
    const s = lessonState();
    if (lessonAtEnd(s)) {
      resumeAt(0.001);
      return;
    }
    if (state.stepHoldIdx != null) {
      // After a one-step play, carry on with the next step (never re-say the one just heard).
      const held = s.steps[state.stepHoldIdx];
      const next = s.steps[state.stepHoldIdx + 1];
      if (held && s.t >= held.end - 0.02) {
        if (next) resumeAt(next.start + 0.002);
        else resumeAt(0.001);
      } else {
        resumeAt(s.t);
      }
      return;
    }
    if (state.tbarResync) {
      resumeAt(s.t);
      return;
    }
    state.userPaused = false;
    state.voicePausedByUser = false;
    if (typeof state.engine.resume === "function") state.engine.resume();
    else state.engine.play();
    if (state.narrator) state.narrator.resume();
  }

  function togglePlayback() {
    if (state.narrator) {
      state.narrator.noteGesture();
      state.narrator.unlock();
    }
    if (tbarShowsPlaying()) pauseLesson();
    else playLesson();
  }

  /** What the play button should show: pause while the pen moves or the tutor is still talking. */
  function tbarShowsPlaying() {
    const s = lessonState();
    if (!s || !hasLesson() || state.userPaused) return false;
    if (lessonAtEnd(s)) return false;
    if (state.stepHoldIdx != null && state.stepSpeechDone && !s.playing) return false;
    return true;
  }

  function rewindStep() {
    const s = lessonState();
    if (!s || !hasLesson()) return;
    const steps = s.steps;
    let i = stepIndexAt(s.t);
    // Near the start of a step: go to the one before it; otherwise restart this one.
    if (i > 0 && s.t - steps[i].start < 1.5) i -= 1;
    const target = steps[i].start + 0.002;
    if (state.userPaused) seekPausedTo(target);
    else resumeAt(target);
  }

  function stepOnce() {
    const s = lessonState();
    if (!s || !hasLesson()) return;
    if (state.narrator) {
      state.narrator.noteGesture();
      state.narrator.unlock();
    }
    const steps = s.steps;
    let i = stepIndexAt(s.t);
    // Mid-step: finish this one. At (or past) its end: play the next one.
    if (s.t >= (steps[i].end || 0) - 0.02 || state.stepHoldIdx === i) i += 1;
    if (i >= steps.length) return;
    resumeAt(steps[i].start + 0.002, { stopAfter: true });
  }

  /** Start of the step that holds the live edge: "Latest" lands there so pen and voice line up. */
  function liveStepStart() {
    const s = lessonState();
    if (!s || !s.steps || !s.steps.length) return 0;
    const i = stepIndexAt(state.tbarMaxT);
    return Math.min(state.tbarMaxT, s.steps[i].start + 0.002);
  }

  function waitFrames(n) {
    return new Promise((resolve) => {
      const tick = () => (n-- <= 0 ? resolve() : requestAnimationFrame(tick));
      requestAnimationFrame(tick);
    });
  }

  async function saveNotesFromBar(btn) {
    const api = window.LucidLiveTutorProduct;
    if (!api || typeof api.exportNotes !== "function") return;
    const s = lessonState();
    // Save the whole board: if the student is reviewing an earlier point, draw to the live edge first.
    const behind = s && s.total && state.tbarMaxT > s.t + 0.05;
    const backTo = s ? s.t : 0;
    const penMoving = !!(s && s.playing);
    // Freeze the pen for the capture so the notes show ink only (no nib mid-stroke).
    state.capturing = true;
    state.captureWantedPlay = false;
    if (penMoving) state.engine.pause();
    if (typeof state.engine.setHideIdleNib === "function") state.engine.setHideIdleNib(true);
    if (behind) state.engine.scrub(Math.min(1, state.tbarMaxT / s.total));
    await waitFrames(3);
    let result = "error";
    try {
      result = await api.exportNotes();
    } catch (_) { /* ignore */ }
    if (typeof state.engine.setHideIdleNib === "function") state.engine.setHideIdleNib(false);
    if (behind) state.engine.scrub(Math.min(1, backTo / s.total));
    state.capturing = false;
    const resume = penMoving || state.captureWantedPlay || (behind && !state.userPaused);
    state.captureWantedPlay = false;
    if (resume && !state.userPaused && typeof state.engine.resume === "function") state.engine.resume();
    if (btn) {
      const ok = result === "saved";
      btn.classList.toggle("is-done", ok);
      btn.setAttribute("aria-label", ok ? "Notes saved" : "Nothing to save yet");
      btn.title = ok ? "Notes saved" : "Nothing to save yet";
      setStatus(ok ? "Notes saved" : "Nothing to save yet");
      setTimeout(() => {
        btn.classList.remove("is-done");
        btn.setAttribute("aria-label", "Save notes");
        btn.title = "Save notes";
      }, 2200);
    }
  }

  function wireTbar() {
    const bar = $("ltTbar");
    if (!bar) return;
    const playBtn = $("ltTbPlay");
    const playIcon = $("ltTbPlayIcon");
    const seek = $("ltTbSeek");
    const live = $("ltTbLive");
    const mute = $("ltTbMute");
    const muteIcon = $("ltTbMuteIcon");
    const save = $("ltTbSave");

    if (playBtn) playBtn.addEventListener("click", () => togglePlayback());
    const rew = $("ltTbRew");
    if (rew) rew.addEventListener("click", () => rewindStep());
    const stepBtn = $("ltTbStep");
    if (stepBtn) stepBtn.addEventListener("click", () => stepOnce());
    if (live) {
      live.addEventListener("click", () => {
        if (state.userPaused) seekPausedTo(liveStepStart());
        else resumeAt(liveStepStart());
      });
    }
    if (mute) {
      mute.addEventListener("click", () => {
        if (state.narrator) {
          state.narrator.noteGesture();
          state.narrator.unlock();
        }
        const turningOn = !state.voice;
        setVoiceEnabled(turningOn);
        // Unmuted mid-lesson: pick the voice back up at the step the pen is on.
        if (turningOn && tbarShowsPlaying()) {
          const s = lessonState();
          if (s) speakStepAt(stepIndexAt(s.t));
        }
      });
    }
    if (save) save.addEventListener("click", () => saveNotesFromBar(save));
    const full = $("ltTbFull");
    if (full) full.addEventListener("click", () => toggleFullscreen());

    if (seek) {
      let wasPlaying = false;
      const edge = () => {
        const s = lessonState();
        return s && s.total ? Math.floor((state.tbarMaxT / s.total) * 1000) : 0;
      };
      const begin = () => {
        if (state.tbarDragging) return;
        state.tbarDragging = true;
        wasPlaying = tbarShowsPlaying();
        stopVoice();
        hideCheckIn();
      };
      seek.addEventListener("pointerdown", begin);
      seek.addEventListener("input", () => {
        begin();
        // DVR rule: never ahead of the furthest point the tutor has drawn.
        if (+seek.value > edge()) seek.value = String(edge());
        const s = lessonState();
        if (state.engine && s && s.total) state.engine.scrub(+seek.value / 1000);
      });
      seek.addEventListener("change", () => {
        const s = lessonState();
        state.tbarDragging = false;
        if (!s || !s.total) return;
        const t = (Math.min(+seek.value, edge()) / 1000) * s.total;
        if (wasPlaying) resumeAt(t);
        else seekPausedTo(t);
      });
      ["pointerup", "pointercancel"].forEach((ev) =>
        seek.addEventListener(ev, () => {
          // Some browsers skip "change" when the value did not move; never leave a drag open.
          setTimeout(() => {
            if (state.tbarDragging) seek.dispatchEvent(new Event("change"));
          }, 0);
        })
      );
    }

    let shownPlaying = null;
    let shownVoice = null;
    let lastTick = 0;
    let shownP = "";
    let shownR = "";
    let shownLive = null;
    let shownEmpty = null;
    const frame = (now) => {
      requestAnimationFrame(frame);
      // ~12 updates a second is plenty for a progress line; only touch the DOM when something changed
      // (per-frame writes kept the phone's main thread busy and made taps feel slow).
      if (!state.tbarDragging && now - lastTick < 80) return;
      lastTick = now;
      const s = lessonState();
      if (s) {
        const total = s.total || 0;
        if (!state.tbarDragging) {
          // A replaced or truncated lesson (new chat, new question) pulls the live edge back.
          if (state.tbarMaxT > total + 0.01) state.tbarMaxT = s.t;
          if (s.t > state.tbarMaxT) state.tbarMaxT = s.t;
        }
        // A one-step play has finished once the pen reached the end and the sentence is done.
        if (state.stepHoldIdx != null && state.stepSpeechDone && !s.playing) {
          const st = s.steps[state.stepHoldIdx];
          if (st && s.t >= st.end - 0.02) {
            state.userPaused = true;
            state.voicePausedByUser = true;
          }
        }
        if (seek) {
          const p = total ? Math.min(100, (s.t / total) * 100) : 0;
          const r = total ? Math.min(100, (state.tbarMaxT / total) * 100) : 0;
          const pv = (state.tbarDragging ? +seek.value / 10 : p).toFixed(1) + "%";
          const rv = r.toFixed(1) + "%";
          if (!state.tbarDragging) {
            const v = String(Math.round(p * 10));
            if (seek.value !== v) seek.value = v;
          }
          if (pv !== shownP) { shownP = pv; seek.style.setProperty("--p", pv); }
          if (rv !== shownR) { shownR = rv; seek.style.setProperty("--r", rv); }
        }
        const liveHidden = !(total && s.t < liveStepStart() - 0.05 && !state.tbarDragging);
        if (live && liveHidden !== shownLive) { shownLive = liveHidden; live.hidden = liveHidden; }
      }
      const playing = tbarShowsPlaying();
      if (playing !== shownPlaying && playBtn && playIcon) {
        shownPlaying = playing;
        playIcon.innerHTML = playing ? TB_PAUSE : TB_PLAY;
        playBtn.setAttribute("aria-label", playing ? "Pause" : "Play");
        playBtn.title = playing ? "Pause" : "Play";
      }
      if (state.voice !== shownVoice && mute && muteIcon) {
        shownVoice = state.voice;
        muteIcon.innerHTML = state.voice ? TB_VOL : TB_MUTE;
        mute.classList.toggle("is-on", !state.voice);
        mute.setAttribute("aria-pressed", state.voice ? "false" : "true");
        mute.setAttribute("aria-label", state.voice ? "Mute the tutor" : "Unmute the tutor");
        mute.title = state.voice ? "Mute" : "Unmute";
      }
      const has = hasLesson();
      if (has !== shownEmpty) { shownEmpty = has; bar.classList.toggle("is-empty", !has); }
    };
    requestAnimationFrame(frame);
  }

  function wireControls() {
    wireComposer();
    wireTbar();

    const playBtn = $("ltPlay");
    if (playBtn) {
      playBtn.addEventListener("click", () => {
        if (state.narrator) {
      state.narrator.noteGesture();
      state.narrator.unlock();
    }
        const playing = state.engine && state.engine.getState && state.engine.getState().playing;
        if (playing) {
          state.voicePausedByUser = true;
          if (state.narrator) state.narrator.pause();
          state.engine.pause();
        } else if (state.engine) {
          state.voicePausedByUser = false;
          state.engine.play();
          if (state.narrator) state.narrator.resume();
        }
      });
    }
    const stepBtn = $("ltStep");
    if (stepBtn) {
      stepBtn.addEventListener("click", () => {
        if (state.narrator) {
      state.narrator.noteGesture();
      state.narrator.unlock();
    }
        stopVoice();
        state.engine && state.engine.step();
      });
    }

    const floatBtn = $("ltTutorFloatBtn");
    if (floatBtn) floatBtn.addEventListener("click", () => setTutorFloating(!state.tutorFloating));

    const newChat = $("ltNewChat");
    if (newChat) {
      newChat.addEventListener("click", (e) => {
        const P = window.LucidLiveTutorProduct;
        if (document.body.classList.contains("lt-live-product") && P && typeof P.freshStart === "function") {
          e.stopImmediatePropagation();
          state.tutorSessionId = null;
          state.quickCheckShown = false;
          P.freshStart();
          setStatus("New lesson");
          return;
        }
        state.history = [];
        state.tutorSessionId = null;
        state.quickCheckShown = false;
        const list = $("ltChat");
        if (list) {
          list.innerHTML = "";
          const empty = document.createElement("div");
          empty.className = "lt-chat-empty";
          empty.id = "ltChatEmpty";
          list.appendChild(empty);
          if (
            document.body.classList.contains("lt-live-product") &&
            window.LucidLiveTutorProduct &&
            typeof window.LucidLiveTutorProduct.welcome === "function"
          ) {
            const line =
              typeof window.LucidLiveTutorProduct.greetingLine === "function"
                ? window.LucidLiveTutorProduct.greetingLine(false)
                : "Ready when you are.";
            window.LucidLiveTutorProduct.welcome(line);
          } else {
            empty.innerHTML =
              "<h3>What are we learning today?</h3><p>Tap + to attach slides, a homework photo, or your syllabus, then ask " +
              shortName(state.tutor) +
              ".</p>";
          }
        }
        setStatus("New conversation");
      });
    }

    const skipBtn = $("ltCheckInSkip");
    if (skipBtn) skipBtn.addEventListener("click", () => skipCheckIn());

    document.querySelectorAll("#ltPageNav [data-page]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const p = parseInt(btn.getAttribute("data-page"), 10);
        if (state.engine) state.engine.goToPage(p);
        syncPageNav({ page: p, pages: state.engine ? state.engine.getPage().pages : 1 });
      });
    });

    const scrub = $("ltScrub");
    if (scrub) {
      scrub.addEventListener("input", (e) => {
        stopVoice();
        if (state.engine) state.engine.scrub(parseInt(e.target.value, 10) / 1000);
        hideCheckIn();
      });
    }

    const gearBtn = $("ltGearBtn");
    const gearPop = $("ltGearPop");
    const gearDone = $("ltGearDone");
    function setGearOpen(open) {
      if (gearPop) gearPop.classList.toggle("is-open", open);
      if (gearBtn) {
        gearBtn.classList.toggle("is-open", open);
        gearBtn.setAttribute("aria-expanded", open ? "true" : "false");
      }
    }
    if (gearBtn && gearPop) {
      gearBtn.addEventListener("click", (e) => {
        e.stopPropagation();
        setGearOpen(!gearPop.classList.contains("is-open"));
      });
      document.addEventListener("click", (e) => {
        if (!gearPop.classList.contains("is-open")) return;
        if (gearPop.contains(e.target) || gearBtn.contains(e.target)) return;
        setGearOpen(false);
      });
    }
    if (gearDone) gearDone.addEventListener("click", () => setGearOpen(false));

    document.querySelectorAll(".lt-seg button").forEach((btn) => {
      btn.addEventListener("click", () => {
        const group = btn.getAttribute("data-group");
        const value = btn.getAttribute("data-value");
        if (group === "paper") {
          state.paper = value;
          setSegActive("paper", value);
          state.engine && state.engine.setPaper(value);
          syncMarkerTray();
        } else if (group === "style") {
          state.style = value;
          setSegActive("style", value);
          rebuildScript({ preserveTime: true, autoplay: false });
          applyRate();
          syncMarkerTray();
        } else if (group === "speed") {
          setSpeed(value);
        } else if (group === "tutor") {
          if (state.narrator) {
      state.narrator.noteGesture();
      state.narrator.unlock();
    }
          setTutor(value);
        } else if (group === "voice") {
          if (state.narrator) {
      state.narrator.noteGesture();
      state.narrator.unlock();
    }
          setVoiceEnabled(value === "on");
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

    const unlockOnce = () => {
      if (state.narrator) {
        state.narrator.noteGesture();
        state.narrator.unlock();
      }
    };
    ["pointerdown", "touchstart", "keydown"].forEach((evt) => {
      document.addEventListener(evt, unlockOnce, { once: true, passive: true });
    });
  }

  function initNavAuth() {
    const token = getToken();
    const userRaw = localStorage.getItem("user");
    let user = null;
    try {
      user = userRaw ? JSON.parse(userRaw) : null;
    } catch (_) {}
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
    const fixture = [
      {
        narration:
          "We'll warm up with one quick prediction, then keep teaching. " +
          "I'm talking through the plan while the board only shows a tiny prompt, " +
          "the way a real teacher talks more than they write.",
        say: "Warm-up, then a quick check-in",
        lines: ["_Quick warm-up_"],
        check_in: {
          prompt: "Predict the first move: what should we do first?",
          choices: ["Name what we know", "Jump to the final answer"],
          answer: "Name what we know",
          hint: "Start from what's given, then reason forward.",
        },
      },
      {
        narration:
          "Fresh page for the worked board. We'll walk the mechanism carefully: " +
          "setup, reason, check, while the ink stays short and scannable.",
        say: "Worked board on a fresh page",
        lines: ["_Worked board_", "Setup -> Reason -> Check"],
        new_page: true,
        color: "blue",
      },
      {
        narration:
          "One more check before we wrap: try restating the key idea in your own words. " +
          "If you'd rather keep listening, that's fine too; either path continues the lecture.",
        say: "Check yourself, then wrap",
        lines: [{ text: "==Key idea==", color: "red" }],
        check_in: {
          prompt: "Want to try restating the key idea, or keep going?",
          choices: ["I'll try restating", "Keep teaching"],
          answer: "I'll try restating",
          hint: "Either way is fine. The board will keep moving.",
        },
      },
    ];
    state.steps = fixture;
    setSpeed("fast");
    if (state.engine) state.engine.setRate(2.4);
    rebuildScript({ autoplay: true });
    setStatus("Check-in fixture loaded — answer or tap Skip");
  }

  // ?preview=v3 turns the owner preview on for this browser, ?preview=off turns it off. A small tag on the
  // board says when it is on, so a preview lesson is never mistaken for what students get.
  (function previewSwitch() {
    try {
      const q = new URLSearchParams(location.search).get("preview");
      if (q === "off") localStorage.removeItem("lucidpie-preview");
      else if (q) localStorage.setItem("lucidpie-preview", q.slice(0, 20));
      // v3 is now what everyone gets: a stored "v3" is no longer a preview.
      if (localStorage.getItem("lucidpie-preview") === "v3") localStorage.removeItem("lucidpie-preview");
      const on = localStorage.getItem("lucidpie-preview");
      if (!on) return;
      const tag = document.createElement("div");
      tag.className = "lt-preview-tag";
      tag.textContent = on === "classic" ? "Preview: old lesson rules" : "Preview: new lesson rules (" + on + ")";
      tag.title = "Only you see this. Add ?preview=off to the address to turn it off.";
      document.body.appendChild(tag);
    } catch (_) { /* ignore */ }
  })();

  window.LucidLiveTutor = {
    shortName,
    correctEquationText,
    kindOf,
    formatMaterialsPayload,
    bpApplyAward,
    bpAward,
    // Local demo hooks (Quick Check clarify prototype, ?fixture=quickcheck).
    _demo: {
      state: state,
      setCaption: setCaption,
      askQuestion: (q, o) => askQuestion(q, o),
      addMascot: function (m) {
        if (!m) return;
        state.extraMascots = (state.extraMascots || []).filter((x) => x !== m).concat([m]);
        try { m.setTutor(state.tutor); } catch (_) { /* ignore */ }
      },
      removeMascot: function (m) { state.extraMascots = (state.extraMascots || []).filter((x) => x !== m); },
      getTutor: function () { return state.tutor; },
      setTutor: function (t) { setTutor(t); },
      getVoiceEnabled: () => !!state.voice,
      unlockVoice: () => {
        if (state.narrator) {
          state.narrator.noteGesture();
          state.narrator.unlock();
        }
      },
      sayGreeting: function (text) {
        if (!text || state.noGreetVoice) return;
        if (state.greetVoiceLast && state.greetVoiceLast.text === text && Date.now() - state.greetVoiceLast.at < 15000) return;
        state.greetVoiceLast = { text: text, at: Date.now() };
        // Keyed by the words: after switching tutor, the new greeting is a new line (it used to be skipped as "already said").
        speakNarration(text, "greet:" + text);
      },
      rebuildScript: rebuildScript,
      renderBrownieUi: renderBrownieUi,
      persistBrownie: persistBrownie,
      bpAward: bpAward,
      setSpeed: setSpeed,
      setVoiceEnabled: setVoiceEnabled,
      stopVoice: stopVoice,
      cancelLesson: cancelLesson,
      appendChatUser: appendChatUser,
      appendChatTutorTurn: appendChatTutorTurn,
      chatTextForStep: chatTextForStep,
      addMaterialEntry: addMaterialEntry,
      applyServerBrownie: applyServerBrownie,
      mergeContext: mergeContextStrings,
      renderAttachChips: renderAttachChips,
      setChatMin: setChatMin,
      toggleDesktopChat: toggleDesktopChat,
      setStatus: setStatus,
    },
  };

  document.addEventListener("DOMContentLoaded", async () => {
    syncDeskLock();
    state.deskMq = window.matchMedia("(min-width: 960px)");
    const onMq = () => syncDeskLock();
    if (state.deskMq.addEventListener) state.deskMq.addEventListener("change", onMq);
    else if (state.deskMq.addListener) state.deskMq.addListener(onMq);

    initNavAuth();
    wireBrownie();
    initMascot();
    initNarrator();
    initEngine();
    document.body.classList.remove("lt-boot");
    if (!getToken() && !isFixturePage()) initGuest();
    else if (getToken()) setTimeout(restorePendingQuestion, 0);
    wireControls();
    wireFullscreen();
    // Leave / background: stop or pause so Graham never keeps talking into another tab.
    window.addEventListener("pagehide", () => {
      try {
        stopVoice();
      } catch (_) { /* ignore */ }
    });
    document.addEventListener("visibilitychange", () => {
      try {
        if (document.visibilityState === "hidden") {
          if (state.narrator && state.voice && !state.voicePausedByUser && !state.voicePausedByCollapse) {
            state.voicePausedByHide = true;
            state.narrator.pause();
          }
        } else if (state.voicePausedByHide) {
          state.voicePausedByHide = false;
          if (
            state.narrator &&
            state.voice &&
            !state.voicePausedByUser &&
            !state.voicePausedByCollapse
          ) {
            state.narrator.resume();
          }
        }
      } catch (_) { /* ignore */ }
    });
    setTutor(state.tutor);
    setVoiceEnabled(state.voice);
    setSegActive("paper", state.paper);
    setSegActive("style", state.style);
    setSegActive("speed", state.speed);
    setFreshPageToggle(false);
    setWebSearch(false);
    syncMarkerTray();
    updatePlayButton(false);
    updateFsIcon(false);
    syncFsChatUi();
    syncTutorFloatUi();
    if (loadTutorFloatPref()) setTutorFloating(true);
    else setTutorFloating(false);
    updateComposerPlaceholders();
    await loadContextFromQuery();
    if (!getToken()) {
      setStatus("Sign in to ask the live handwritten tutor");
    } else {
      setStatus("Ask a question. The pen starts as soon as the first step streams in");
    }
    const params = new URLSearchParams(window.location.search);
    const fixture = params.get("fixture");
    if (fixture === "checkin") {
      loadCheckInFixture();
      return;
    }
    if (fixture === "onboarding" && window.LucidOnboardingDemo) {
      window.LucidOnboardingDemo.start(window.LucidLiveTutor._demo);
      return;
    }
    if (fixture === "notebook" && window.LucidNotebookDemo) {
      window.LucidNotebookDemo.start(window.LucidLiveTutor._demo);
      return;
    }
    if (fixture === "quickcheck-pinned" && window.LucidQuickCheckPinnedDemo) {
      window.LucidQuickCheckPinnedDemo.start(window.LucidLiveTutor._demo);
      return;
    }
    if (fixture === "quickcheck-chat" && window.LucidQuickCheckChatDemo) {
      window.LucidQuickCheckChatDemo.start(window.LucidLiveTutor._demo);
      return;
    }
    if ((fixture === "quickcheck" || params.get("demo") === "quickcheck") && window.LucidQuickCheckDemo) {
      window.LucidQuickCheckDemo.start(window.LucidLiveTutor._demo);
      return;
    }
    // Default product experience: notebook + onboarding empty state + collapse + pinned QC.
    if (window.LucidLiveTutorProduct && typeof window.LucidLiveTutorProduct.mount === "function") {
      try {
        await window.LucidLiveTutorProduct.mount(window.LucidLiveTutor._demo);
      } catch (err) {
        console.error("Live Tutor product mount failed", err);
        document.body.classList.remove("lt-boot");
      }
    } else {
      document.body.classList.remove("lt-boot");
    }
    const autoQ = params.get("q") || params.get("question");
    if (autoQ && getToken()) {
      askQuestion(autoQ, { freshPage: true });
    }
  });
})();