/**
 * LucidPie Live Tutor — production default experience (no ?fixture=).
 * Promotes onboarding empty state, notebook mode, course switcher, collapse,
 * and pinned Quick Check onto the real /live-tutor page using real user data.
 * Fixtures remain available for demos via Lucid*Demo.start().
 */
(function (global) {
  "use strict";

  const PAGE = 720;
  // Keep in sync with live-tutor refreshBoardOptions() phone pitch.
  const PITCH = 88;
  const LOGO = "/static/images/lp-logo.png";
  const BROWNIE = "/static/images/brownie-final.svg";
  const LS_COURSES = "lucidpie-lt-courses";
  const LS_STYLES = "lucidpie-lt-styles";
  const LS_ACTIVE = "lucidpie-lt-active-course";
  const DEFAULT_CHIPS = [
    "Help me study for an exam",
    "Walk me through this problem",
    "Explain this from my notes",
  ];

  // Rotating starter pool — fresh chat should never feel stuck on one course label.
  const STARTER_POOL = [
    "Help me study for an exam",
    "Walk me through this problem",
    "Explain this from my notes",
    "Quiz me with a quick check",
    "Draw a diagram of this concept",
    "Give me the intuition first",
    "Work a full example step by step",
    "What am I usually confusing here?",
    "Teach me like I'm new to this",
    "Compare two ideas side by side",
    "Make a one-page study sheet",
    "Explain the mechanism with a sketch",
  ];

  const $ = (id) => document.getElementById(id);
  const esc = (s) =>
    String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

  const ICON_CLOUD =
    '<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M7 17.5A4.5 4.5 0 0 1 6.6 8.6 6 6 0 0 1 18.2 9.3 4.1 4.1 0 0 1 17.5 17.5"/><path d="M12 20.5V11.5"/><path d="M8.7 14.6 12 11.3l3.3 3.3"/></svg>';

  let api = null;
  let S = null;
  let desk = false;
  let nb = null;
  let hero = null;
  let heroMascot = null;
  let heroOn = true;
  let card = null;
  let chatCollapsed = false;
  let openY = null;
  let lockY = null;
  let qcPanel = null;
  let endResolve = null;
  let greetShift = { dx: 0, dy: 0 };
  let greetPasses = 0;
  let activeCourseId = null;
  let serverSessions = [];
  let hydrating = false;
  let syncTimer = null;
  let lessonId = null;

  function isDesktop() {
    return window.innerWidth >= 960;
  }

  function firstName() {
    try {
      const raw = localStorage.getItem("user");
      const u = raw ? JSON.parse(raw) : null;
      const n = (u && (u.name || "")).trim();
      if (n) return n.split(/\s+/)[0];
    } catch (_) { /* ignore */ }
    return "";
  }

  function timeOfDay(hourOverride) {
    const hq = hourOverride != null ? hourOverride : new URLSearchParams(location.search).get("hour");
    const hr =
      hq != null && hq !== "" && isFinite(+hq)
        ? Math.max(0, Math.min(23, Math.floor(+hq)))
        : new Date().getHours();
    if (hr >= 4 && hr < 12) return "Morning";
    if (hr >= 12 && hr < 17) return "Afternoon";
    if (hr >= 17 && hr < 22) return "Evening";
    return "Late night";
  }

  function greetingLine(returning) {
    const tod = timeOfDay();
    const name = firstName();
    // Empty fresh chat: invite a new ask. "Pick up where we left off" only fits mid-lesson restore.
    const tail = returning
      ? "What do you want to dig into next?"
      : "Ready when you are.";
    return name ? tod + ", " + name + ". " + tail : tod + ". " + tail;
  }

  function normalizeCourseLabel(label) {
    return String(label || "")
      .trim()
      .toLowerCase()
      .replace(/\s+/g, " ")
      .replace(/\s*·\s*/g, "·");
  }

  function dedupeCourses(list) {
    const arr = Array.isArray(list) ? list.slice() : [];
    const byKey = new Map();
    // Keep newest by created_at; prefer richer labels when colliding.
    arr
      .slice()
      .sort((a, b) => (Number(b && b.created_at) || 0) - (Number(a && a.created_at) || 0))
      .forEach((c) => {
        if (!c || !c.id) return;
        const lab = String(c.label || "").trim();
        if (!lab || lab === "New subject") {
          if (!byKey.has(c.id)) byKey.set(c.id, c);
          return;
        }
        const key = "lab:" + normalizeCourseLabel(lab);
        const prev = byKey.get(key);
        if (!prev) {
          byKey.set(key, c);
          return;
        }
        if (labelScore(lab) > labelScore(prev.label)) byKey.set(key, c);
      });
    // Preserve relative order from input, dropping superseded ids.
    const keep = new Set();
    byKey.forEach((c) => keep.add(c.id));
    const out = [];
    const seen = new Set();
    arr.forEach((c) => {
      if (!c || !c.id || !keep.has(c.id) || seen.has(c.id)) return;
      seen.add(c.id);
      out.push(c);
    });
    // Append any keepers not in original order (shouldn't happen).
    byKey.forEach((c) => {
      if (c && c.id && !seen.has(c.id)) out.push(c);
    });
    return out;
  }

  function loadCourses() {
    try {
      const raw = localStorage.getItem(LS_COURSES);
      const list = raw ? JSON.parse(raw) : [];
      const cleaned = dedupeCourses(Array.isArray(list) ? list : []);
      if (cleaned.length !== (Array.isArray(list) ? list.length : 0)) {
        try {
          localStorage.setItem(LS_COURSES, JSON.stringify(cleaned));
        } catch (_) { /* ignore */ }
      }
      return cleaned;
    } catch (_) {
      return [];
    }
  }

  function saveCourses(list) {
    try {
      localStorage.setItem(LS_COURSES, JSON.stringify(dedupeCourses(list || [])));
    } catch (_) { /* ignore */ }
    if (!hydrating) scheduleSync();
  }

  function loadStyles() {
    try {
      const raw = localStorage.getItem(LS_STYLES);
      return raw ? JSON.parse(raw) || {} : {};
    } catch (_) {
      return {};
    }
  }

  function saveStyle(courseId, styleKeys) {
    const map = loadStyles();
    map[courseId] = styleKeys || [];
    try {
      localStorage.setItem(LS_STYLES, JSON.stringify(map));
    } catch (_) { /* ignore */ }
    if (!hydrating) scheduleSync();
  }

  function authHeaders() {
    return {
      Authorization: "Bearer " + getToken(),
      "Content-Type": "application/json",
    };
  }

  function writeBootCache() {
    try {
      const sessions = serverSessions || [];
      const returning = sessions.length > 0;
      const b = S && S.brownie ? S.brownie : { score: 0, log: [], streak: 0 };
      const lab = $("ltCourseLabel");
      const label = lab ? (lab.textContent || "").trim() : "New subject";
      localStorage.setItem(
        "lucidpie-lt-boot",
        JSON.stringify({
          returning: returning,
          line: greetingLine(returning),
          chips: returning ? chipsFromSessions(sessions, label) : chipsFromSessions([], label),
          courseLabel: label,
          courseEmpty: !label || label === "New subject",
          brownie: b.score | 0,
          brownieLog: b.log || [],
          streak: b.streak | 0,
        })
      );
    } catch (_) { /* ignore */ }
  }

  const LS_ACTIVE_LESSON = "lucidpie-lt-active-lesson";

  function snapshotActiveLesson() {
    if (!S || !getToken()) return;
    if (!S.steps || !S.steps.length) return;
    try {
      const st = S.engine && S.engine.getState ? S.engine.getState() : null;
      sessionStorage.setItem(
        LS_ACTIVE_LESSON,
        JSON.stringify({
          steps: S.steps,
          history: S.history || [],
          tutorSessionId: S.tutorSessionId || null,
          chatShownSteps: S.chatShownSteps || {},
          spokenStepKeys: S.spokenStepKeys || {},
          t: st && typeof st.t === "number" ? st.t : 0,
          activeCourseId: activeCourseId,
          savedAt: Date.now(),
        })
      );
    } catch (_) { /* ignore */ }
  }

  function clearActiveLessonSnapshot() {
    try {
      sessionStorage.removeItem(LS_ACTIVE_LESSON);
    } catch (_) { /* ignore */ }
  }

  function restoreActiveLessonSnapshot() {
    if (!S || !getToken() || !api) return false;
    let raw = null;
    try {
      raw = sessionStorage.getItem(LS_ACTIVE_LESSON);
    } catch (_) {
      return false;
    }
    if (!raw) return false;
    let data = null;
    try {
      data = JSON.parse(raw);
    } catch (_) {
      return false;
    }
    if (!data || !Array.isArray(data.steps) || !data.steps.length) return false;
    // Ignore stale snapshots older than 6 hours.
    if (data.savedAt && Date.now() - data.savedAt > 6 * 60 * 60 * 1000) {
      clearActiveLessonSnapshot();
      return false;
    }
    try {
      S.steps = data.steps;
      S.history = Array.isArray(data.history) ? data.history : [];
      S.tutorSessionId = data.tutorSessionId || S.tutorSessionId;
      S.chatShownSteps = data.chatShownSteps || Object.create(null);
      S.spokenStepKeys = data.spokenStepKeys || {};
      if (data.activeCourseId) {
        activeCourseId = data.activeCourseId;
        try {
          localStorage.setItem(LS_ACTIVE, activeCourseId || "");
        } catch (_) { /* ignore */ }
      }
      if (typeof api.rebuildScript === "function") {
        api.rebuildScript({
          preserveTime: true,
          autoplay: false,
          seekAtLeast: typeof data.t === "number" ? data.t : null,
        });
      }
      // Re-paint chat bubbles for restored steps (product path normally waits for pen).
      const chat = $("ltChat");
      if (chat && typeof api.appendChatTutorTurn !== "function") {
        /* keep greeting; engine step events will fill if play resumes */
      }
      endWelcome();
      if (S.engine && typeof S.engine.resume === "function") S.engine.resume();
      else if (S.engine && typeof S.engine.play === "function") S.engine.play();
      if (api.setStatus) api.setStatus("Picking up where you left off");
      return true;
    } catch (_) {
      return false;
    }
  }

  function scheduleSync() {
    clearTimeout(syncTimer);
    syncTimer = setTimeout(pushProfile, 200);
  }

  async function pushProfile() {
    const token = getToken();
    if (!token) return;
    try {
      await fetch("/api/live-tutor/profile", {
        method: "PUT",
        headers: authHeaders(),
        body: JSON.stringify({
          courses: loadCourses(),
          styles: loadStyles(),
          active_course_id: activeCourseId,
        }),
      });
      writeBootCache();
    } catch (_) { /* ignore */ }
  }

  async function hydrateFromServer() {
    const token = getToken();
    if (!token) return null;
    try {
      const res = await fetch("/api/live-tutor/state", { headers: { Authorization: "Bearer " + token } });
      if (!res.ok) return null;
      const data = await res.json();
      hydrating = true;
      if (Array.isArray(data.courses)) saveCourses(data.courses);
      if (data.styles && typeof data.styles === "object") {
        try {
          localStorage.setItem(LS_STYLES, JSON.stringify(data.styles));
        } catch (_) { /* ignore */ }
      }
      activeCourseId = data.active_course_id || null;
      try {
        localStorage.setItem(LS_ACTIVE, activeCourseId || "");
      } catch (_) { /* ignore */ }
      hydrating = false;
      serverSessions = Array.isArray(data.sessions) ? data.sessions : [];
      if (api && typeof api.applyServerBrownie === "function") api.applyServerBrownie(data.brownie);
      writeBootCache();
      return data;
    } catch (_) {
      hydrating = false;
      return null;
    }
  }

  function getToken() {
    return localStorage.getItem("token") || "";
  }

  async function fetchRecentSessions() {
    const token = getToken();
    if (!token) return [];
    try {
      const res = await fetch("/api/editor/sessions", {
        headers: { Authorization: "Bearer " + token },
      });
      if (!res.ok) return [];
      const data = await res.json();
      const sessions = (data && (data.sessions || data)) || [];
      return Array.isArray(sessions) ? sessions : [];
    } catch (_) {
      return [];
    }
  }

  function chipKey(text) {
    return String(text || "")
      .toLowerCase()
      .normalize("NFKC")
      .replace(/[^\w\s·]+/g, " ")
      .replace(/\s+/g, " ")
      .trim();
  }

  function looksLikeCourseLabel(text, courseLabels) {
    const key = chipKey(text);
    if (!key || key === "new subject" || key === "untitled" || key === "untitled lesson" || key === "lesson") {
      return true;
    }
    // Bare course names (and "Course · Topic" clones) are not useful ask chips.
    for (let i = 0; i < (courseLabels || []).length; i++) {
      const lab = chipKey(courseLabels[i]);
      if (!lab) continue;
      if (key === lab) return true;
      // "calculus · derivatives" vs "derivatives"
      const parts = lab.split("·").map((p) => p.trim()).filter(Boolean);
      if (parts.length > 1 && parts.some((p) => p === key)) return true;
    }
    return false;
  }

  function looksLikeAskPrompt(text) {
    const t = String(text || "").trim();
    if (!t) return false;
    if (/[?]/.test(t)) return true;
    if (
      /^(explain|help|walk|teach|show|derive|prove|quiz|compare|draw|sketch|what|how|why|when|where|who|give|make|work|review|practice)\b/i.test(
        t
      )
    ) {
      return true;
    }
    // Short noun-y titles from old saves are usually course clones, not asks.
    return t.split(/\s+/).length >= 5;
  }

  function courseAwareStarters(courseLabel) {
    const label = String(courseLabel || "").trim();
    if (!label || label === "New subject") return [];
    const short = label.includes("·") ? label.split("·").pop().trim() : label;
    const topic = short.length > 36 ? short.slice(0, 34) + "…" : short;
    return [
      "Explain " + topic + " with a diagram",
      "Quiz me on " + topic,
      "Work an example in " + topic,
      "What's the intuition behind " + topic + "?",
      "Common mistakes in " + topic,
    ];
  }

  function rotatedStarters(count) {
    const pool = STARTER_POOL.slice();
    // Stable-ish rotation from calendar day + optional user name so chips change day to day.
    let seed = 0;
    try {
      const d = new Date();
      seed = d.getFullYear() * 1000 + (d.getMonth() + 1) * 40 + d.getDate();
      const name = firstName();
      if (name) {
        for (let i = 0; i < name.length; i++) seed = (seed + name.charCodeAt(i) * (i + 3)) % 9973;
      }
    } catch (_) {
      seed = 1;
    }
    const start = pool.length ? seed % pool.length : 0;
    const out = [];
    for (let i = 0; i < pool.length && out.length < count; i++) {
      out.push(pool[(start + i) % pool.length]);
    }
    return out;
  }

  function chipsFromSessions(sessions, courseLabel) {
    const courses = loadCourses();
    const courseLabels = courses
      .map((c) => (c && c.label) || "")
      .concat([courseLabel || ""])
      .filter(Boolean);
    const labEl = $("ltCourseLabel");
    const activeLabel =
      (courseLabel && String(courseLabel).trim()) ||
      (labEl ? (labEl.textContent || "").trim() : "") ||
      "";

    const seen = Object.create(null);
    const out = [];
    const push = (raw) => {
      if (out.length >= 3) return;
      let title = String(raw || "").trim().replace(/\s+/g, " ");
      if (!title) return;
      if (looksLikeCourseLabel(title, courseLabels)) return;
      title = title.length > 42 ? title.slice(0, 40) + "…" : title;
      const key = chipKey(title);
      if (!key || seen[key]) return;
      seen[key] = true;
      out.push(title);
    };

    // 1) Resume chips: only real prior asks / questions (never bare course labels).
    (sessions || []).forEach((s) => {
      if (out.length >= 3) return;
      const title = (s && (s.title || s.question) || "").trim();
      if (!looksLikeAskPrompt(title)) return;
      push(title);
    });

    // 2) Course-aware prompts when a subject is already selected.
    courseAwareStarters(activeLabel).forEach(push);

    // 3) Rotating general starters (changes by day / user) — never the same three forever.
    rotatedStarters(8).forEach(push);

    // 4) Absolute fallback.
    DEFAULT_CHIPS.forEach(push);

    return out.length ? out.slice(0, 3) : DEFAULT_CHIPS.slice(0, 3);
  }

  // ---------- chat empty state ----------
  function welcome(line, chipsFor) {
    const empty = $("ltChatEmpty");
    if (!empty) return;
    empty.hidden = false;
    empty.innerHTML =
      '<div class="lt-ob-hello-group"><img class="lt-ob-hello-logo" src="' +
      LOGO +
      '" alt="" aria-hidden="true"><div class="lt-ob-hello">' +
      esc(line || greetingLine(false)) +
      "</div></div>";
    let chips = $("ltObChips");
    if (!chips) {
      chips = document.createElement("div");
      chips.id = "ltObChips";
      chips.className = "lt-ob-chips lt-ob-ex";
      const composer = $("ltComposer");
      if (composer && composer.parentNode) composer.parentNode.insertBefore(chips, composer);
    }
    const labels = chipsFor && chipsFor.length ? chipsFor : DEFAULT_CHIPS;
    chips.innerHTML = labels.map((t) => '<button type="button">' + esc(t) + "</button>").join("");
    chips.hidden = false;
    chips.querySelectorAll("button").forEach((b) => {
      b.addEventListener("click", () => {
        const ta = $("ltQuestion");
        if (!ta) return;
        ta.value = b.textContent || "";
        ta.dispatchEvent(new Event("input", { bubbles: true }));
        const form = $("ltAskForm");
        if (form) form.requestSubmit();
      });
    });
    document.body.classList.add("lt-ob-chat-empty");
    if (heroOn) document.body.classList.add("lt-ob-first");
    const q = $("ltQuestion");
    if (q) q.setAttribute("placeholder", "Ask anything…");
  }

  function endWelcome() {
    const empty = $("ltChatEmpty");
    if (empty) empty.hidden = true;
    const chips = $("ltObChips");
    if (chips) chips.hidden = true;
    document.body.classList.remove("lt-ob-first", "lt-ob-chat-empty", "lt-ob-returning");
    // First send: clear Graham intro ink so the lesson starts on a clean ruled page 1.
    if (heroOn || (S && S.steps && S.steps.some((st) => st && st.id === "greet"))) {
      if (S) S.steps = [];
      if (S && S.engine && typeof S.engine.clear === "function") S.engine.clear();
      else if (api && typeof api.rebuildScript === "function") {
        api.rebuildScript({ preserveTime: false, autoplay: false });
      }
    }
    if (heroOn) heroExit();
    clearPaperExt();
    // Reset board camera so the new lesson sketch is not drawn above a stale scroll.
    const wrap = $("ltCanvasWrap");
    if (wrap) {
      wrap.removeAttribute("data-no-follow");
      wrap.scrollTop = 0;
    }
  }

  // ---------- collapse (iPhone: composer-only; board fills screen) ----------
  function viewportH() {
    try {
      if (window.visualViewport && window.visualViewport.height > 0) return window.visualViewport.height;
    } catch (_) { /* ignore */ }
    return window.innerHeight;
  }

  /** Pixels of layout viewport covered by the on-screen keyboard (iOS Safari). */
  function keyboardInset() {
    try {
      const vv = window.visualViewport;
      if (!vv || !(vv.height > 0)) return 0;
      return Math.max(0, Math.round(window.innerHeight - vv.height - vv.offsetTop));
    } catch (_) {
      return 0;
    }
  }

  /**
   * Pin the type bar to the top of the keyboard. Without this, iOS scrolls the
   * focused composer mid-screen and leaves a dead white gap above the keyboard.
   */
  function syncKeyboardLayout() {
    if (desk) return;
    const root = document.documentElement;
    const kbOn = document.body.classList.contains("lt-ob-kb");
    if (!kbOn) {
      root.style.removeProperty("--lt-kb-inset");
      root.style.removeProperty("--lt-kb-panel-max");
      if (chatCollapsed) layoutCollapsedBoard();
      else sizeChat();
      return;
    }
    const inset = keyboardInset();
    const vvH = viewportH();
    // Landscape / short visual viewports need almost the full height so the type bar stays on-camera.
    const short = vvH < 420;
    root.style.setProperty("--lt-kb-inset", inset + "px");
    root.style.setProperty("--lt-kb-panel-max", Math.max(120, Math.round(vvH * (short ? 0.9 : 0.58))) + "px");
    // Cancel iOS's focus scroll that creates the gap under the type bar.
    try {
      const vv = window.visualViewport;
      const y = vv ? vv.offsetTop : 0;
      if (Math.abs(window.scrollY - y) > 1) window.scrollTo(0, y);
    } catch (_) { /* ignore */ }
    if (chatCollapsed) layoutCollapsedBoard();
    else sizeChat();
  }

  function setKeyboardOpen(on) {
    if (desk) return;
    const next = !!on;
    if (document.body.classList.contains("lt-ob-kb") === next) {
      if (next) syncKeyboardLayout();
      return;
    }
    document.body.classList.toggle("lt-ob-kb", next);
    syncKeyboardLayout();
  }

  function layoutCollapsedBoard() {
    if (!chatCollapsed || desk) return;
    const stage = $("ltBoardStage");
    const wrap = $("ltCanvasWrap");
    if (!stage || !wrap) return;
    const intro = document.querySelector(".lt-hero");
    if (intro) intro.style.display = "none";
    const vv = window.visualViewport;
    const stageTop = stage.getBoundingClientRect().top - (vv ? vv.offsetTop : 0);
    const comp = $("ltComposer") ? $("ltComposer").getBoundingClientRect().height : 64;
    // When the keyboard is up the composer is position:fixed — don't subtract it twice.
    const reserve = document.body.classList.contains("lt-ob-kb") ? 8 : comp + 10;
    const h = Math.max(120, Math.round(viewportH() - Math.max(0, stageTop) - reserve));
    stage.style.setProperty("height", h + "px", "important");
    if ($("ltBoardMain")) $("ltBoardMain").style.setProperty("height", h + "px", "important");
    const body = document.querySelector(".lt-board-body");
    if (body) body.style.setProperty("height", h + "px", "important");
    if ($("ltFsRoot")) $("ltFsRoot").style.setProperty("height", "auto", "important");
    if (heroOn) {
      // One continuous tall sheet: engine heroFill redraws ruling across the whole wrap.
      wrap.setAttribute("data-hero", "1");
      wrap.style.setProperty("height", Math.max(120, h - 2) + "px", "important");
      wrap.style.setProperty("max-height", Math.max(120, h - 2) + "px", "important");
      wrap.style.overflow = "hidden";
      clearPaperExt();
    } else {
      wrap.style.setProperty("height", Math.max(120, h - 2) + "px", "important");
      wrap.style.setProperty("max-height", Math.max(120, h - 2) + "px", "important");
      wrap.style.overflowX = "hidden";
      wrap.style.overflowY = "auto";
    }
    sizeChat();
    fit();
    if (nb) nb.refresh();
  }

  function setChatCollapsed(on) {
    if (desk) return;
    chatCollapsed = !!on;
    const keepScroll = $("ltCanvasWrap") ? $("ltCanvasWrap").scrollTop : 0;
    if (chatCollapsed) {
      const nav = document.querySelector(".navbar");
      const st0 = $("ltBoardStage");
      if (st0) {
        openY = Math.max(
          0,
          st0.getBoundingClientRect().top + window.scrollY - (nav ? nav.offsetHeight : 64) - 4
        );
      }
    }
    const keepY = chatCollapsed ? window.scrollY : openY != null ? openY : window.scrollY;
    if (!chatCollapsed) openY = null;
    document.body.classList.toggle("lt-ob-chat-collapsed", chatCollapsed);
    const btn = $("ltChatMinBtn");
    if (btn) {
      btn.setAttribute("aria-label", chatCollapsed ? "Expand" : "Minimize");
      btn.title = chatCollapsed ? "Expand" : "Minimize";
      btn.setAttribute("aria-expanded", chatCollapsed ? "false" : "true");
    }
    const stage = $("ltBoardStage");
    const wrap = $("ltCanvasWrap");
    if (!stage || !wrap) return;
    if (chatCollapsed) {
      layoutCollapsedBoard();
    } else {
      const intro0 = document.querySelector(".lt-hero");
      if (intro0) intro0.style.removeProperty("display");
      stage.style.removeProperty("height");
      if ($("ltBoardMain")) $("ltBoardMain").style.removeProperty("height");
      const body0 = document.querySelector(".lt-board-body");
      if (body0) body0.style.removeProperty("height");
      if ($("ltFsRoot")) $("ltFsRoot").style.removeProperty("height");
      wrap.style.removeProperty("height");
      clearPaperExt();
      sizeChat();
      fit();
    }
    const restore = () => {
      const w = $("ltCanvasWrap");
      if (w && Math.abs(w.scrollTop - keepScroll) > 1) w.scrollTop = keepScroll;
    };
    const restoreY = () => {
      if (chatCollapsed) {
        const nav = document.querySelector(".navbar");
        lockY = Math.max(
          0,
          stage.getBoundingClientRect().top + window.scrollY - (nav ? nav.offsetHeight : 64) - 4
        );
        if (Math.abs(window.scrollY - lockY) > 1) window.scrollTo(0, lockY);
        return;
      }
      lockY = keepY;
      if (Math.abs(window.scrollY - keepY) > 1) window.scrollTo(0, keepY);
    };
    restore();
    restoreY();
    [80, 300, 700, 1200].forEach((ms) =>
      setTimeout(() => {
        restore();
        restoreY();
        if (chatCollapsed) layoutCollapsedBoard();
        else {
          fit();
          sizeChat();
        }
      }, ms)
    );
    if (nb) setTimeout(() => { nb.refresh(); restore(); }, 60);
    // One recenter cycle after layout settles (not per timeout — avoids stacking shifts).
    setTimeout(() => recenterGreetingSoon(), 120);
  }

  function afterDesktopChatToggle() {
    // Board widens via is-chat-min grid; refill cream paper + recenter Graham intro.
    [40, 200, 500].forEach((ms) =>
      setTimeout(() => {
        fit();
        if (heroOn) recenterGreetingSoon();
        if (nb) nb.refresh();
      }, ms)
    );
  }

  function initCollapse() {
    const btn = $("ltChatMinBtn");
    if (!btn) return;
    if (desk) {
      // Desktop: use existing is-chat-min strip via live-tutor setChatMin (already wired).
      // Ensure » toggles rather than only minimizing, then refill the cream board.
      btn.addEventListener(
        "click",
        (e) => {
          e.preventDefault();
          e.stopImmediatePropagation();
          if (api && typeof api.toggleDesktopChat === "function") api.toggleDesktopChat();
          else if (api && typeof api.setChatMin === "function") {
            api.setChatMin(!S.chatMin);
          }
          afterDesktopChatToggle();
        },
        true
      );
      const strip = document.querySelector(".lt-chat-min");
      if (strip) {
        strip.addEventListener("click", () => afterDesktopChatToggle());
      }
      return;
    }
    // Phone expand control: chevron only (same expand/minimize language as desktop »/«).
    // Do NOT label this "Chat" — that was a regression; LucidNotes has its own Chat drawer.
    if ($("ltObExpandBtn")) return;
    const ex = document.createElement("button");
    ex.type = "button";
    ex.id = "ltObExpandBtn";
    ex.className = "lt-icon-btn";
    ex.setAttribute("aria-label", "Expand");
    ex.title = "Expand";
    ex.innerHTML =
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M11 6l-6 6 6 6M19 6l-6 6 6 6"/></svg>';
    ex.addEventListener("click", (e) => {
      e.preventDefault();
      e.stopPropagation();
      if (chatCollapsed) setChatCollapsed(false);
    });
    const stage = $("ltBoardStage");
    if (stage) stage.appendChild(ex);
    btn.addEventListener(
      "click",
      (e) => {
        e.preventDefault();
        e.stopImmediatePropagation();
        setChatCollapsed(!chatCollapsed);
      },
      true
    );
    // Composer tap/focus must NOT expand — type & send while collapsed; only « expands.
    // iOS keyboard: pin composer to visualViewport bottom (kills the white gap under the type bar).
    const onVv = () => {
      if (document.body.classList.contains("lt-ob-kb")) syncKeyboardLayout();
      else if (chatCollapsed) layoutCollapsedBoard();
      else sizeChat();
    };
    if (window.visualViewport) {
      window.visualViewport.addEventListener("resize", onVv);
      window.visualViewport.addEventListener("scroll", onVv);
    }
    const onOrient = () => {
      // iOS fires orientationchange before visualViewport settles — reflow twice.
      setTimeout(onVv, 60);
      setTimeout(onVv, 320);
      setTimeout(onVv, 700);
    };
    window.addEventListener("orientationchange", onOrient);
    window.addEventListener("resize", onOrient);
    document.addEventListener(
      "focusin",
      (e) => {
        if (!e.target) return;
        if (e.target.id === "ltQuestion" || (e.target.closest && e.target.closest("#ltComposer"))) {
          setKeyboardOpen(true);
          setTimeout(syncKeyboardLayout, 50);
          setTimeout(syncKeyboardLayout, 280);
          setTimeout(syncKeyboardLayout, 600);
        }
      },
      true
    );
    document.addEventListener(
      "focusout",
      (e) => {
        if (!e.target || e.target.id !== "ltQuestion") return;
        setTimeout(() => {
          if (document.activeElement && document.activeElement.id === "ltQuestion") return;
          if (document.activeElement && document.activeElement.closest && document.activeElement.closest("#ltComposer")) return;
          setKeyboardOpen(false);
        }, 80);
      },
      true
    );
  }

  function sizeChat() {
    if (desk) return;
    const chatPanel = $("ltChatPanel");
    if (!chatPanel) return;
    const kbOn = document.body.classList.contains("lt-ob-kb");
    if (chatCollapsed) {
      const h = $("ltComposer") ? Math.ceil($("ltComposer").getBoundingClientRect().height + 2) : 70;
      chatPanel.style.setProperty("height", h + "px", "important");
      chatPanel.style.setProperty("min-height", "0", "important");
      chatPanel.style.removeProperty("max-height");
      return;
    }
    if (kbOn) {
      // Fixed dock above the keyboard — cap to visual viewport, don't stretch into the gap.
      const vvH = viewportH();
      const short = vvH < 420;
      const maxH = Math.max(120, Math.round(vvH * (short ? 0.9 : 0.58)));
      chatPanel.style.setProperty("height", maxH + "px", "important");
      chatPanel.style.setProperty("min-height", "0", "important");
      chatPanel.style.setProperty("max-height", maxH + "px", "important");
      return;
    }
    // Drop fixed-dock leftovers so rotate-back / blur don't leave a grey band.
    chatPanel.style.removeProperty("bottom");
    chatPanel.style.removeProperty("top");
    chatPanel.style.removeProperty("left");
    chatPanel.style.removeProperty("right");
    const vv = window.visualViewport;
    const vvBottom = (vv ? vv.offsetTop + vv.height : window.innerHeight);
    const t = chatPanel.getBoundingClientRect().top;
    // Fill from chat top to the bottom of the visual viewport (no dead grey band).
    const fill = Math.max(160, Math.round(vvBottom - Math.max(0, t) - 4));
    chatPanel.style.setProperty("height", fill + "px", "important");
    chatPanel.style.setProperty("min-height", "0", "important");
    chatPanel.style.removeProperty("max-height");
  }

  function paintPaperExt(stage, wrap, cv, topCss, wpx, hpx) {
    if (hpx <= 1 || wpx <= 0) {
      const dead = stage.querySelector(".lt-ob-paper-ext");
      if (dead) dead.remove();
      const deadBr = stage.querySelector(".lt-ob-margin-bridge");
      if (deadBr) deadBr.remove();
      return;
    }
    let ext = stage.querySelector(".lt-ob-paper-ext");
    if (!ext) {
      ext = document.createElement("canvas");
      ext.className = "lt-ob-paper-ext";
      stage.appendChild(ext);
    }
    ext.style.left = wrap.offsetLeft + "px";
    ext.style.top = topCss + "px";
    ext.style.width = wpx + "px";
    ext.style.height = hpx + "px";
    const dpr = Math.min(3, window.devicePixelRatio || 1);
    ext.width = Math.max(1, Math.round(wpx * dpr));
    ext.height = Math.max(1, Math.round(hpx * dpr));
    const g = ext.getContext("2d");
    g.setTransform(dpr, 0, 0, dpr, 0, 0);
    let paper = "#FCFBF7";
    try {
      const d = cv
        .getContext("2d")
        .getImageData(
          Math.round(cv.width * 0.6),
          Math.round(Math.min(cv.height - 2, (wrap.scrollTop + wrap.clientHeight * 0.85) * (cv.width / Math.max(1, cv.clientWidth)))),
          1,
          1
        ).data;
      if (d[3] > 0) paper = "rgb(" + d[0] + "," + d[1] + "," + d[2] + ")";
    } catch (_) { /* ignore */ }
    g.fillStyle = paper;
    g.fillRect(0, 0, wpx, hpx);
    const u = wpx / 1200;
    const pitch = PITCH * u;
    const pageH = (wpx * PAGE) / 1200;
    // Continue the engine's ruled grid past the page end — same pitch/phase as the canvas page.
    // Phase: engine rules sit at y = 100 + k*PITCH in page units; map into this extension strip.
    const pageTopUnits = wrap.scrollTop / u;
    const phase = ((100 - (pageTopUnits % PITCH)) % PITCH) * u;
    g.strokeStyle = "rgba(110,130,160,0.18)";
    g.lineWidth = Math.max(0.5, 1.2 * u);
    // First line in the extension: continue from where the page's last visible rule would fall.
    let y0 = phase;
    // Align so lines that belong on the main page are not double-drawn in the first few px.
    while (y0 < 2) y0 += pitch;
    for (let y = y0; y <= hpx + 2; y += pitch) {
      g.beginPath();
      g.moveTo(30 * u, y);
      g.lineTo(wpx - 30 * u, y);
      g.stroke();
    }
    const canvasHUnits = (cv.height / (cv.width / Math.max(1, cv.clientWidth))) / u;
    const marginEndUnits = canvasHUnits - 20 - pageTopUnits;
    let my = marginEndUnits * u - (pageH - 1);
    my = Math.min(my, 0);
    g.strokeStyle = "rgba(200,110,110,0.22)";
    g.lineWidth = Math.max(0.5, 1.5 * u);
    g.beginPath();
    g.moveTo(104 * u, my);
    g.lineTo(104 * u, hpx);
    g.stroke();
    // Bridge the short gap where the page margin stops above the canvas end.
    let br = stage.querySelector(".lt-ob-margin-bridge");
    const yStart = wrap.offsetTop + marginEndUnits * u;
    const yEnd = wrap.offsetTop + pageH + 1;
    if (yEnd <= yStart) {
      if (br) br.remove();
      return;
    }
    if (!br) {
      br = document.createElement("canvas");
      br.className = "lt-ob-margin-bridge";
      stage.appendChild(br);
    }
    const bw = 6;
    br.style.left = wrap.offsetLeft + 104 * u - bw / 2 + "px";
    br.style.top = yStart + "px";
    br.style.width = bw + "px";
    br.style.height = yEnd - yStart + "px";
    br.width = Math.round(bw * dpr);
    br.height = Math.round((yEnd - yStart) * dpr);
    const bg = br.getContext("2d");
    bg.setTransform(dpr, 0, 0, dpr, 0, 0);
    bg.strokeStyle = "rgba(200,110,110,0.22)";
    bg.lineWidth = Math.max(0.5, 1.5 * u);
    bg.beginPath();
    bg.moveTo(bw / 2, 0);
    bg.lineTo(bw / 2, yEnd - yStart);
    bg.stroke();
  }

  function fillMobileCollapsed() {
    const wrap = $("ltCanvasWrap");
    const stage = $("ltBoardStage");
    const cv = $("ltCanvas");
    if (!wrap || !stage || !cv) return;
    const pageH = (wrap.clientWidth * PAGE) / 1200;
    // Collapsed phone: use the full stage as the board viewport so last-line ink is not
    // pinched into a ~222px strip. Canvas keeps natural multi-page height and scrolls.
    const stageH = Math.max(pageH, Math.round((stage.clientHeight || pageH) - 2));
    wrap.style.setProperty("height", stageH + "px", "important");
    wrap.style.setProperty("max-height", stageH + "px", "important");
    wrap.style.overflowX = "hidden";
    wrap.style.overflowY = "auto";
    wrap.classList.add("lt-page-snap");
    if (cv) {
      cv.style.width = "100%";
      cv.style.maxWidth = "100%";
      cv.style.minHeight = "0";
      cv.style.objectFit = "unset";
      // Leave height to the engine (naturalH) — never force pageH on the bitmap.
      cv.style.removeProperty("height");
    }
    // Scrolling canvas draws its own ruled paper — paper-ext under a clipped wrap caused
    // "cream continues but glyphs are cut off" seams on iPhone.
    clearPaperExt();
    if (S && S.engine && typeof S.engine.resize === "function") {
      try {
        S.engine.resize();
      } catch (_) { /* ignore */ }
    }
  }

  function clearPaperExt() {
    const stage = $("ltBoardStage");
    if (!stage) return;
    const ext = stage.querySelector(".lt-ob-paper-ext");
    if (ext) ext.remove();
    const br = stage.querySelector(".lt-ob-margin-bridge");
    if (br) br.remove();
    // Do NOT clear wrap overflow here — collapsed phone boards need overflow-y:auto
    // so multi-page ink can scroll. Clearing it re-clips last lines.
  }

  function recenterGreetingSoon() {
    if (!heroOn) return;
    // Recompute from a clean origin so collapse/restore cannot stack leftover shifts.
    greetPasses = 0;
    greetShift.dx = 0;
    greetShift.dy = 0;
    if (hero) {
      hero.style.transition = "none";
      hero.style.transform = "";
    }
    if (S && api) {
      S.steps = greetSteps();
      api.rebuildScript({ preserveTime: false, autoplay: false });
      if (S.engine) S.engine.scrub(1);
    }
    [80, 320, 750].forEach((ms) =>
      setTimeout(() => {
        if (!heroOn) return;
        fit();
        centerGreeting();
      }, ms)
    );
  }

  function paintStageFill() {
    // Always continue cream ruling + margin below the one-page wrap whenever the stage is taller.
    const wrap = $("ltCanvasWrap");
    const stage = $("ltBoardStage");
    const cv = $("ltCanvas");
    if (!wrap || !stage || !cv) return;
    const top = wrap.offsetTop + wrap.offsetHeight - 1;
    const wpx = cv.clientWidth || wrap.clientWidth;
    const hpx = Math.max(0, stage.clientHeight - top);
    if (hpx > 2) paintPaperExt(stage, wrap, cv, top, wpx, hpx);
    else clearPaperExt();
  }

  function syncRulePitch() {
    // Keep CSS stage ruling aligned with the active board pitch at the current wrap width.
    const wrap = $("ltCanvasWrap");
    const stage = $("ltBoardStage");
    if (!wrap || !stage) return;
    const w = wrap.clientWidth || stage.clientWidth || 800;
    const u = w / 1200;
    let pitch = PITCH;
    try {
      if (S && S.boardOptions && S.boardOptions.pitch) pitch = S.boardOptions.pitch;
      else if (api && api.state && api.state.boardOptions && api.state.boardOptions.pitch) {
        pitch = api.state.boardOptions.pitch;
      }
    } catch (_) { /* ignore */ }
    stage.style.setProperty("--lt-rule", Math.max(12, pitch * u) + "px");
  }

  function fit() {
    const wrap = $("ltCanvasWrap");
    const stage = $("ltBoardStage");
    const cv = $("ltCanvas");
    if (!wrap || !stage) return;
    if (desk) {
      const stageW = Math.max(1, stage.clientWidth || 800);
      const stageH = Math.max(1, stage.clientHeight || 600);
      // One continuous cream sheet: wrap fills the full stage (no CSS/canvas seam).
      const w = stageW;
      wrap.style.width = w + "px";
      wrap.style.maxWidth = "100%";
      wrap.style.height = Math.max(120, stageH) + "px";
      wrap.style.margin = "0";
      wrap.setAttribute("data-hero", heroOn ? "1" : "1");
      if (cv) {
        cv.style.width = "100%";
        cv.style.maxWidth = "100%";
        cv.style.height = "100%";
      }
      wrap.style.overflow = "hidden";
      syncRulePitch();
      clearPaperExt();
      // Nudge engine to redraw paper for the tall wrap.
      if (S && S.engine && typeof S.engine.resize === "function") {
        try { S.engine.resize(); } catch (_) { /* ignore */ }
      } else if (S && S.engine && typeof S.engine.scrub === "function") {
        try { S.engine.scrub(Math.min(1, S.engine.t || 0)); } catch (_) { /* ignore */ }
      }
    } else if (chatCollapsed && heroOn) {
      // Collapsed empty-state: wrap is the full stage; engine draws continuous ruling (data-hero).
      wrap.setAttribute("data-hero", "1");
      clearPaperExt();
      if (S && S.engine && typeof S.engine.resize === "function") {
        try {
          S.engine.resize();
        } catch (_) { /* ignore */ }
      } else if (S && S.engine && typeof S.engine.scrub === "function") {
        // Fallback nudge if resize is unavailable.
        try {
          S.engine.scrub(1);
        } catch (_) { /* ignore */ }
      }
    } else if (chatCollapsed) {
      // Lesson board: one-page wrap + paper-ext continues ruling/margin below (no cream seam).
      syncRulePitch();
      fillMobileCollapsed();
    } else {
      // Expanded chat on phone: prefer a usable board (~36vh) over a tiny 1200/720 strip.
      const pageH = (wrap.clientWidth * PAGE) / 1200;
      const minBoard = Math.round(viewportH() * 0.36);
      wrap.style.height = Math.max(pageH, minBoard) + "px";
      wrap.style.maxWidth = "100%";
      syncRulePitch();
      clearPaperExt();
    }
    if (nb) nb.refresh();
  }

  // ---------- + menu icons ----------
  function initUploadUi() {
    document.body.classList.add("lt-ob-up-cloud");
    const att = $("ltAttachFiles");
    if (att) {
      att.innerHTML = ICON_CLOUD + "<span>Upload files</span>";
    }
    const notes = $("ltFromNotes");
    if (notes) {
      const sv = notes.querySelector("svg");
      if (sv) sv.remove();
      if (!notes.querySelector(".lt-ob-pie")) {
        notes.insertAdjacentHTML(
          "afterbegin",
          '<img class="lt-ob-pie" src="' + LOGO + '" alt="" width="19" height="19">'
        );
      }
      const span = notes.querySelector("span");
      if (span) span.textContent = "Add from LucidNotes";
      notes.addEventListener(
        "click",
        (e) => {
          e.preventDefault();
          e.stopImmediatePropagation();
          openNotesPicker();
        },
        true
      );
    }
    const drive = $("ltFromDrive");
    if (drive) {
      drive.addEventListener(
        "click",
        (e) => {
          e.preventDefault();
          e.stopImmediatePropagation();
          openDrive();
        },
        true
      );
    }
  }

  async function openDrive() {
    const menu = $("ltPlusMenu");
    if (menu) menu.hidden = true;
    const back = $("ltPlusBackdrop");
    if (back) back.hidden = true;
    const token = getToken();
    if (!token) {
      if (api && api.setStatus) api.setStatus("Sign in to connect Google Drive");
      return;
    }
    let status = {};
    try {
      const res = await fetch("/api/live-tutor/drive/status", { headers: { Authorization: "Bearer " + token } });
      status = res.ok ? await res.json() : {};
    } catch (_) {
      status = {};
    }
    if (!status.configured) {
      const missing = (status.missing && status.missing.length ? status.missing : ["GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "BASE_URL"]).join(", ");
      if (api && api.setStatus) {
        api.setStatus("Google Drive needs " + missing + " (and Drive redirect " + (status.redirect_uri || "{BASE_URL}/api/live-tutor/drive/callback") + ").");
      }
      return;
    }
    if (!status.connected) {
      const res = await fetch("/api/live-tutor/drive/connect", { headers: { Authorization: "Bearer " + token } });
      const data = await res.json().catch(() => ({}));
      if (data.url) {
        window.location.href = data.url;
        return;
      }
      if (api && api.setStatus) api.setStatus(data.detail || "Could not start Google Drive sign-in");
      return;
    }
    let files = [];
    try {
      const res = await fetch("/api/live-tutor/drive/files", { headers: { Authorization: "Bearer " + token } });
      const data = await res.json();
      files = (data && data.files) || [];
    } catch (_) {
      files = [];
    }
    let el = $("ltObNotes");
    if (!el) {
      el = document.createElement("section");
      el.className = "lt-qcx lt-qcp-card lt-ob-card lt-ob-notes";
      el.id = "ltObNotes";
      document.body.appendChild(el);
    }
    el.innerHTML =
      '<div class="lt-qcx-head"><span class="lt-qcx-tag is-soft">Google Drive</span><span class="lt-ob-hint">Newest first</span></div>' +
      (files.length
        ? files
            .map(
              (f) =>
                '<button type="button" class="lt-ob-nrow" data-fid="' +
                esc(f.id) +
                '"><span><b>' +
                esc(f.name || "Untitled") +
                "</b><small>" +
                esc((f.modified_time || "").slice(0, 10)) +
                "</small></span></button>"
            )
            .join("")
        : '<p style="margin:8px 4px;font:600 0.9rem Lato,system-ui;color:#8c7f70">No files in Drive yet.</p>') +
      '<button type="button" class="lt-ob-browse" id="ltObDriveClose">Close</button>';
    el.hidden = false;
    placeFloatingCard(el);
    const close = $("ltObDriveClose");
    if (close) close.addEventListener("click", () => { el.hidden = true; });
    el.querySelectorAll("[data-fid]").forEach((b) => {
      b.addEventListener("click", async () => {
        const fid = b.getAttribute("data-fid");
        el.hidden = true;
        if (api && api.setStatus) api.setStatus("Importing from Drive…");
        try {
          const res = await fetch("/api/live-tutor/drive/import", {
            method: "POST",
            headers: authHeaders(),
            body: JSON.stringify({ file_id: fid }),
          });
          if (!res.ok) throw new Error("import");
          const data = await res.json();
          (data.materials || []).forEach((m) => {
            if (api && api.addMaterialEntry) {
              api.addMaterialEntry({
                id: m.id,
                name: m.name,
                kind: "drive",
                badge: m.badge,
                text: m.text_excerpt || "",
                text_excerpt: m.text_excerpt,
              });
            }
          });
          if (data.context && S) S.context = [S.context || "", data.context].filter(Boolean).join("\n\n").slice(0, 12000);
          if (api && api.setStatus) api.setStatus("Drive file attached");
        } catch (_) {
          if (api && api.setStatus) api.setStatus("Could not import that Drive file");
        }
      });
    });
  }

  function placeFloatingCard(el) {
    const panel = $("ltChatPanel");
    const pr = panel ? panel.getBoundingClientRect() : { left: 10, right: window.innerWidth - 10 };
    el.style.left = Math.round(pr.left + 10) + "px";
    el.style.right = Math.round(window.innerWidth - pr.right + 10) + "px";
    el.style.bottom = "120px";
  }

  async function openNotesPicker() {
    const menu = $("ltPlusMenu");
    if (menu) menu.hidden = true;
    const back = $("ltPlusBackdrop");
    if (back) back.hidden = true;
    const editorSessions = await fetchRecentSessions();
    let tutorSessions = serverSessions.slice();
    try {
      const token = getToken();
      if (token) {
        const res = await fetch("/api/live-tutor/sessions", { headers: { Authorization: "Bearer " + token } });
        if (res.ok) {
          const data = await res.json();
          tutorSessions = (data && data.sessions) || tutorSessions;
          serverSessions = tutorSessions;
        }
      }
    } catch (_) { /* ignore */ }
    const courses = loadCourses();
    const courseName = (id) => {
      const c = courses.find((x) => x.id === id);
      return (c && c.label) || "General";
    };
    const groups = {};
    const seenTutor = Object.create(null);
    tutorSessions.forEach((s) => {
      const id = s.id || s.session_id || "";
      const dedupeKey = id || ((s.title || "") + "|" + (s.updated_at || ""));
      if (seenTutor[dedupeKey]) return;
      seenTutor[dedupeKey] = true;
      const key = courseName(s.course_id);
      (groups[key] = groups[key] || []).push(s);
    });
    const groupHtml = Object.keys(groups)
      .map((name) => {
        const rows = groups[name]
          .slice(0, 8)
          .map((s) => {
            return (
              '<button type="button" class="lt-ob-nrow" data-lt="' +
              esc(s.id || "") +
              '"><img class="lt-ob-pie" src="' +
              LOGO +
              '" alt="" width="20" height="20"><span><b>' +
              esc(s.title || "Untitled lesson") +
              "</b><small>" +
              esc(name + (s.updated_at ? " · " + String(s.updated_at).slice(0, 10) : "")) +
              "</small></span></button>"
            );
          })
          .join("");
        return '<div class="lt-plus-sec" style="margin:8px 4px 2px">' + esc(name) + "</div>" + rows;
      })
      .join("");
    const seenEditor = Object.create(null);
    const editorHtml = editorSessions
      .filter((s) => {
        const id = s.session_id || s.id || "";
        const key = id || ((s.title || "") + "|" + (s.updated_at || ""));
        if (seenEditor[key] || seenTutor[key]) return false;
        seenEditor[key] = true;
        return true;
      })
      .slice(0, 8)
      .map((s) => {
        const title = s.title || "Untitled";
        const meta = s.updated_at ? String(s.updated_at).slice(0, 10) : "";
        return (
          '<button type="button" class="lt-ob-nrow" data-sid="' +
          esc(s.session_id || "") +
          '"><img class="lt-ob-pie" src="' +
          LOGO +
          '" alt="" width="20" height="20"><span><b>' +
          esc(title) +
          "</b><small>LucidNotes · " +
          esc(meta) +
          "</small></span></button>"
        );
      })
      .join("");
    const sessionCount =
      Object.keys(groups).reduce((n, k) => n + groups[k].length, 0) + Object.keys(seenEditor).length;
    let el = $("ltObNotes");
    if (!el) {
      el = document.createElement("section");
      el.className = "lt-qcx lt-qcp-card lt-ob-card lt-ob-notes";
      el.id = "ltObNotes";
      document.body.appendChild(el);
    }
    if (!sessionCount) {
      el.innerHTML =
        '<div class="lt-qcx-head"><img class="lt-ob-pie" src="' +
        LOGO +
        '" alt="" width="18" height="18"><span class="lt-qcx-tag is-soft">Add from LucidNotes</span></div>' +
        '<p style="margin:8px 4px;font:600 0.9rem Lato,system-ui;color:#8c7f70">No saved tutor notebooks yet. Finish a lesson and it will show up here, newest first, by class.</p>' +
        '<button type="button" class="lt-ob-browse" id="ltObNotesClose">Close</button>';
    } else {
      el.innerHTML =
        '<div class="lt-qcx-head"><img class="lt-ob-pie" src="' +
        LOGO +
        '" alt="" width="18" height="18"><span class="lt-qcx-tag is-soft">Add from LucidNotes</span><span class="lt-ob-hint">Newest first</span></div>' +
        groupHtml +
        (editorHtml ? '<div class="lt-plus-sec" style="margin:8px 4px 2px">LucidNotes</div>' + editorHtml : "");
    }
    el.hidden = false;
    el.classList.remove("is-spring");
    void el.offsetWidth;
    el.classList.add("is-spring");
    const panel = $("ltChatPanel");
    const pr = panel ? panel.getBoundingClientRect() : { left: 10, right: window.innerWidth - 10 };
    el.style.left = Math.round(pr.left + 10) + "px";
    el.style.right = Math.round(window.innerWidth - pr.right + 10) + "px";
    el.style.bottom = "120px";
    const close = $("ltObNotesClose");
    if (close) close.addEventListener("click", () => { el.hidden = true; });
    el.querySelectorAll(".lt-ob-nrow").forEach((b) => {
      b.addEventListener("click", async () => {
        const lt = b.getAttribute("data-lt");
        const sid = b.getAttribute("data-sid");
        el.hidden = true;
        if (!api || typeof api.addMaterialEntry !== "function") return;
        try {
          const token = getToken();
          if (lt) {
            const res = await fetch("/api/live-tutor/sessions/" + encodeURIComponent(lt), {
              headers: { Authorization: "Bearer " + token },
            });
            if (!res.ok) throw new Error("load failed");
            const data = await res.json();
            const session = (data && data.session) || {};
            const text = session.notes_text || (session.title || "Tutor notebook");
            api.addMaterialEntry({
              name: session.title || "Tutor notebook",
              kind: "note",
              text: String(text).slice(0, 12000),
              contextAppend: String(text).slice(0, 12000),
            });
            if (api.setStatus) api.setStatus("Tutor notebook attached");
            return;
          }
          if (!sid) return;
          const res = await fetch("/api/editor/load/" + encodeURIComponent(sid), {
            headers: { Authorization: "Bearer " + token },
          });
          if (!res.ok) throw new Error("load failed");
          const data = await res.json();
          const text =
            (data && (data.plain_text || data.content || data.latex_content || data.preview)) ||
            "LucidNotes session: " + (data.title || sid);
          api.addMaterialEntry({
            name: (data && data.title) || "LucidNotes",
            kind: "note",
            text: String(text).slice(0, 12000),
            contextAppend: String(text).slice(0, 12000),
          });
          if (api.setStatus) api.setStatus("LucidNotes attached");
        } catch (_) {
          if (api.setStatus) api.setStatus("Could not load those notes");
        }
      });
    });
    document.addEventListener(
      "click",
      function closer(ev) {
        if (!el.hidden && !el.contains(ev.target) && !(ev.target.closest && ev.target.closest("#ltFromNotes"))) {
          el.hidden = true;
          document.removeEventListener("click", closer, true);
        }
      },
      true
    );
  }

  // ---------- course pill + switcher ----------
  function mountCard() {
    if ($("ltObCard")) {
      card = $("ltObCard");
      return;
    }
    card = document.createElement("section");
    card.className = "lt-qcx lt-qcp-card lt-ob-card";
    card.id = "ltObCard";
    card.hidden = true;
    const composer = $("ltComposer");
    if (composer && composer.parentNode) composer.parentNode.insertBefore(card, composer);
  }

  function setCard(html, cls) {
    if (!card) mountCard();
    card.className = "lt-qcx lt-qcp-card lt-ob-card" + (cls ? " " + cls : "");
    card.innerHTML = html;
    card.hidden = false;
    card.classList.remove("is-spring");
    void card.offsetWidth;
    card.classList.add("is-spring");
    setTimeout(() => card.classList.remove("is-spring"), 1500);
  }

  function hideCard() {
    if (!card) return;
    card.hidden = true;
    card.innerHTML = "";
  }

  function pillOpen(on) {
    const p = $("ltCoursePill");
    if (p) {
      p.classList.toggle("is-open", on);
      p.setAttribute("aria-expanded", on ? "true" : "false");
    }
  }

  function setCourseLabel(label, empty) {
    const pill = $("ltCoursePill");
    const lab = $("ltCourseLabel");
    if (lab) lab.textContent = label || "New subject";
    if (pill) {
      pill.classList.toggle("is-empty", !!empty);
      const dot = pill.querySelector(".dot");
      if (dot) dot.style.background = empty ? "#c9bba9" : "#0D9488";
      if (!empty && label) {
        pill.classList.remove("is-new");
        void pill.offsetWidth;
        pill.classList.add("is-new");
      }
    }
  }

  function titleCase(s) {
    return String(s || "")
      .split(/\s+/)
      .filter(Boolean)
      .map((w) => w.charAt(0).toUpperCase() + w.slice(1))
      .join(" ");
  }

  /**
   * Infer a course pill label from the student's question and/or first tutor step.
   * Example: "Can you teach me how to derive in calculus?" → "Calculus · Derivatives"
   */
  function inferCourseLabel(question, step) {
    const blob = [
      question || "",
      step && step.say,
      step && step.narration,
      step && Array.isArray(step.lines) ? step.lines.map((l) => (typeof l === "string" ? l : l && l.text)).join(" ") : "",
    ]
      .filter(Boolean)
      .join(" ")
      .toLowerCase();
    if (!blob.trim()) return null;

    const subjects = [
      // Match "derivative" / "derivatives" / "differentiate" (not only the stem before a word boundary).
      { re: /\b(calculus|derivative\w*|differenti\w*|integral\w*|limits?|product rule|chain rule)\b/i, course: "Calculus" },
      { re: /\b(algebra|quadratic|polynomial|factor)\b/, course: "Algebra" },
      { re: /\b(geometry|triangle|circle|angle)\b/, course: "Geometry" },
      { re: /\b(physics|force|velocity|newton|circuit)\b/, course: "Physics" },
      { re: /\b(chemistr\w*|molecule|atom|bond|stoich\w*)\b/, course: "Chemistry" },
      {
        re: /\b(med(?:ical)?\s*school|usmle|clinical|vignette|stemi|nstemi|myocardial|chest pain|hypotension|pathophys\w*|pharmacolog\w*|diagnos\w*|patient presents|inferior mi|right[- ]sided)\b/,
        course: "Med school",
      },
      { re: /\b(anatomy|neuron|brachial|plexus|organ)\b/, course: "Anatomy" },
      { re: /\b(biology|cell|dna|mitosis|enzyme)\b/, course: "Biology" },
      { re: /\b(quantum|qubit|superposition|entangle)\b/, course: "Quantum Computing" },
      { re: /\b(data structure|algorithm|hash table|binary tree|big[- ]?o)\b/, course: "CS" },
      { re: /\b(history|civil war|revolution)\b/, course: "History" },
      { re: /\b(statistic\w*|probability|regression)\b/, course: "Statistics" },
    ];
    const topics = [
      { re: /\b(derivatives?|derive|differentiat\w*|product rule)\b/, topic: "Derivatives" },
      { re: /\b(integrals?|integrat\w*)\b/, topic: "Integrals" },
      { re: /\blimits?\b/, topic: "Limits" },
      { re: /\bchain rule\b/, topic: "Chain rule" },
      { re: /\b(stemi|nstemi|myocardial|chest pain|inferior mi|right[- ]sided)\b/, topic: "Acute coronary" },
      { re: /\bneuron\b/, topic: "Neurons" },
      { re: /\bhash table\b/, topic: "Hash tables" },
      { re: /\bmerge sort\b/, topic: "Merge sort" },
      { re: /\bquadratic\b/, topic: "Quadratics" },
      { re: /\bstoich\w*\b/, topic: "Stoichiometry" },
    ];
    let course = null;
    for (let i = 0; i < subjects.length; i++) {
      if (subjects[i].re.test(blob)) {
        course = subjects[i].course;
        break;
      }
    }
    let topic = null;
    for (let i = 0; i < topics.length; i++) {
      if (topics[i].re.test(blob)) {
        topic = topics[i].topic;
        break;
      }
    }
    if (course && topic) return course + " · " + topic;
    if (course) return course;
    if (topic) return topic;
    // Fallback: first few content words from the question
    const q = String(question || "")
      .replace(/[?!.,]/g, " ")
      .replace(/\b(can|you|teach|me|how|to|what|is|the|a|an|please|help|with|in|of|for|walk|through|finding)\b/gi, " ")
      .replace(/\s+/g, " ")
      .trim();
    if (q.length >= 4) {
      const words = q.split(" ").slice(0, 4);
      return titleCase(words.join(" "));
    }
    return null;
  }

  function courseFamily(label) {
    return String(label || "")
      .split("·")[0]
      .trim()
      .toLowerCase();
  }

  function labelScore(label) {
    const s = String(label || "").trim();
    if (!s || s === "New subject") return 0;
    return (s.indexOf("·") >= 0 ? 100 : 0) + Math.min(80, s.length);
  }

  function noteLessonTopic(question, step) {
    const label = inferCourseLabel(question, step);
    if (!label) return;
    const lab = $("ltCourseLabel");
    const curLabel = lab ? (lab.textContent || "").trim() : "";
    if (curLabel === label) return;
    // Never downgrade a richer pill (e.g. "Calculus · Derivatives" → "Derivatives") when a later step re-infers.
    if (labelScore(label) < labelScore(curLabel)) return;

    const courses = loadCourses();
    const active = courses.find((c) => c.id === activeCourseId);
    const sameLabel = courses.find(
      (c) => c && c.id !== activeCourseId && normalizeCourseLabel(c.label) === normalizeCourseLabel(label)
    );
    // If another course already owns this label, jump there instead of cloning.
    if (sameLabel) {
      if (active && (active.label === "New subject" || !String(active.label || "").trim())) {
        const rest = courses.filter((c) => c.id !== active.id);
        saveCourses(rest);
      }
      selectCourse(sameLabel.id);
      setCourseLabel(label, false);
      return;
    }
    // Prefer renaming the active course in place when we're upgrading/filling it.
    if (active && (labelScore(active.label) <= labelScore(label))) {
      active.label = label;
      if (!active.where) active.where = "Just started";
      saveCourses(courses);
      selectCourse(active.id);
      setCourseLabel(label, false);
      return;
    }
    let cur = courses.find((c) => normalizeCourseLabel(c.label) === normalizeCourseLabel(label));
    if (!cur) {
      cur = { id: "c_" + Date.now().toString(36), label: label, where: "Just started", created_at: Date.now() };
      courses.unshift(cur);
      saveCourses(courses);
    }
    selectCourse(cur.id);
    setCourseLabel(label, false);
  }

  function initCoursePill() {
    const pill = $("ltCoursePill");
    if (!pill) return;
    pill.setAttribute("role", "button");
    pill.setAttribute("tabindex", "0");
    pill.setAttribute("aria-label", "Switch course");
    pill.setAttribute("aria-haspopup", "true");
    if (!pill.querySelector(".caret")) {
      pill.insertAdjacentHTML(
        "beforeend",
        '<span class="caret" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"><path d="M6 9l6 6 6-6"/></svg></span>'
      );
    }
    pill.addEventListener("click", () => {
      if (card && !card.hidden && card.classList.contains("lt-ob-subjects")) {
        pillOpen(false);
        hideCard();
      } else {
        openCourseDrawer();
      }
    });
    pill.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        pill.click();
      }
    });

    const courses = loadCourses();
    try {
      activeCourseId = localStorage.getItem(LS_ACTIVE) || (courses[0] && courses[0].id) || null;
    } catch (_) {
      activeCourseId = courses[0] && courses[0].id;
    }
    const cur = courses.find((c) => c.id === activeCourseId);
    if (cur) setCourseLabel(cur.label, false);
    else setCourseLabel("New subject", true);
  }

  function closeCourseDrawer() {
    pillOpen(false);
    if (card && card.classList.contains("lt-ob-subjects")) hideCard();
  }

  function openCourseDrawer() {
    mountCard();
    pillOpen(true);
    const courses = loadCourses();
    const styles = loadStyles();
    const styleLabel = (id) => {
      const keys = styles[id] || [];
      if (!keys.length) return "Unset";
      const map = { cases: "Cases first", diagrams: "Diagrams first", steps: "Step by step", quiz: "Quiz me a lot" };
      return map[keys[0]] || keys[0];
    };
    setCard(
      '<div class="lt-qcx-head"><span class="lt-qcx-tag is-soft">Your subjects</span><span class="lt-ob-hint">Everything auto-saves</span></div>' +
        (courses.length
          ? courses
              .map((c) => {
                return (
                  '<div class="lt-ob-crow"><button type="button" class="lt-ob-course' +
                  (c.id === activeCourseId ? " is-cur" : "") +
                  '" data-course="' +
                  esc(c.id) +
                  '"><span class="tile" style="background:#fff1e6"><img class="lt-ob-pie" src="' +
                  LOGO +
                  '" alt="" width="20" height="20"></span><span><b>' +
                  esc(c.label) +
                  "</b><small>" +
                  esc(c.where || "Ready when you are") +
                  '</small></span><span class="right">' +
                  esc(styleLabel(c.id)) +
                  "</span></button>" +
                  '<button type="button" class="lt-ob-more" data-more="' +
                  esc(c.id) +
                  '" aria-label="Options">⋯</button></div>'
                );
              })
              .join("")
          : '<p style="margin:6px 4px 10px;font:600 0.88rem Lato,system-ui;color:#8c7f70">No courses yet — start a new subject.</p>') +
        '<button type="button" class="lt-ob-newsub">+ New subject</button>',
      "lt-ob-subjects"
    );
    card.querySelectorAll(".lt-ob-course").forEach((b) => {
      b.addEventListener("click", () => {
        const id = b.getAttribute("data-course");
        selectCourse(id);
        closeCourseDrawer();
        maybeStyleCheck(id, false);
      });
    });
    card.querySelectorAll(".lt-ob-more").forEach((b) => {
      b.addEventListener("click", (e) => {
        e.stopPropagation();
        const id = b.getAttribute("data-more");
        maybeStyleCheck(id, true);
      });
    });
    const neu = card.querySelector(".lt-ob-newsub");
    if (neu) {
      neu.addEventListener("click", () => {
        startNewSubject();
      });
    }
    // Esc / outside click dismisses the switcher.
    const onKey = (e) => {
      if (e.key === "Escape") {
        closeCourseDrawer();
        document.removeEventListener("keydown", onKey, true);
        document.removeEventListener("pointerdown", onOut, true);
      }
    };
    const onOut = (e) => {
      const pill = $("ltCoursePill");
      if (card && card.contains(e.target)) return;
      if (pill && pill.contains(e.target)) return;
      closeCourseDrawer();
      document.removeEventListener("keydown", onKey, true);
      document.removeEventListener("pointerdown", onOut, true);
    };
    setTimeout(() => {
      document.addEventListener("keydown", onKey, true);
      document.addEventListener("pointerdown", onOut, true);
    }, 0);
  }

  function selectCourse(id) {
    const prev = activeCourseId;
    const courses = loadCourses();
    const cur = courses.find((c) => c.id === id);
    activeCourseId = id;
    try {
      localStorage.setItem(LS_ACTIVE, id || "");
    } catch (_) { /* ignore */ }
    if (cur) setCourseLabel(cur.label, false);
    // Switching courses must cut Graham immediately — no leftover lesson audio.
    if (prev && id && prev !== id && api && typeof api.stopVoice === "function") {
      try {
        api.stopVoice();
      } catch (_) { /* ignore */ }
    }
    if (!hydrating) scheduleSync();
    writeBootCache();
  }

  function startNewSubject() {
    // No browser prompt — create a blank subject; the next question detects the real label.
    clearActiveLessonSnapshot();
    if (api && typeof api.stopVoice === "function") {
      try {
        api.stopVoice();
      } catch (_) { /* ignore */ }
    }
    const id = "c_" + Date.now().toString(36);
    const courses = loadCourses();
    courses.unshift({ id, label: "New subject", where: "Just started", created_at: Date.now() });
    saveCourses(courses);
    selectCourse(id);
    setCourseLabel("New subject", true);
    pillOpen(false);
    hideCard();
    // Clear chat + board so the new subject starts clean.
    try {
      if (S) {
        S.steps = [];
        S.history = [];
        if (S.engine && typeof S.engine.clear === "function") S.engine.clear();
      }
      const chat = $("ltChat");
      if (chat) {
        chat.querySelectorAll(".lt-msg-tutor, .lt-msg-user").forEach((m) => m.remove());
      }
      if (typeof hidePinnedCheckIn === "function") hidePinnedCheckIn();
      welcome(greetingLine(false), chipsFromSessions([], "New subject"));
      document.body.classList.add("lt-ob-chat-empty", "lt-ob-first");
      heroOn = true;
      startBoardGreeting().catch(() => {});
    } catch (_) { /* ignore */ }
    maybeStyleCheck(id, true);
  }

  function maybeStyleCheck(courseId, force) {
    const styles = loadStyles();
    const existing = styles[courseId] || [];
    if (existing.length && !force) {
      // quiet skippable check
      const map = { cases: "clinical cases first", diagrams: "diagrams first", steps: "step by step", quiz: "quiz me a lot" };
      const label = map[existing[0]] || existing[0];
      setCard(
        '<div class="lt-ob-check" id="ltObCheckB">Same as last time: <b>' +
          esc(label) +
          '</b>? <button type="button" class="lt-ob-ok" id="ltObSame" aria-label="Yes">✓</button><button type="button" id="ltObChange">Change</button></div>'
      );
      const same = $("ltObSame");
      const change = $("ltObChange");
      if (same)
        same.addEventListener("click", () => {
          hideCard();
        });
      if (change)
        change.addEventListener("click", () => {
          showStylePicker(courseId);
        });
      return;
    }
    showStylePicker(courseId);
  }

  function showStylePicker(courseId) {
    const courses = loadCourses();
    const cur = courses.find((c) => c.id === courseId);
    const subject = (cur && cur.label) || "this course";
    const STYLES = [
      { k: "cases", t: "Clinical cases first", s: "Start from a patient" },
      { k: "diagrams", t: "Diagrams first", s: "Sketch it, then name it" },
      { k: "steps", t: "Step by step", s: "One idea at a time" },
      { k: "quiz", t: "Quiz me a lot", s: "Quick Checks as we go" },
    ];
    const tick =
      '<span class="tick"><svg viewBox="0 0 24 24" width="12" height="12" fill="none" stroke="currentColor" stroke-width="3.4" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12.5l4.5 4.5L19 7"/></svg></span>';
    setCard(
      '<div class="lt-qcx-head"><span class="lt-qcx-tag is-soft">How do you learn best in ' +
        esc(subject) +
        "?</span></div>" +
        '<div class="lt-ob-sub">Pick any. <b>You can change this anytime.</b></div>' +
        '<div class="lt-ob-styles">' +
        STYLES.map(
          (x) =>
            '<button type="button" class="lt-ob-style" data-k="' +
            x.k +
            '">' +
            tick +
            "<b>" +
            esc(x.t) +
            "</b><small>" +
            esc(x.s) +
            "</small></button>"
        ).join("") +
        '</div><div class="lt-ob-row2"><button type="button" class="lt-ob-ghost" id="ltObFigure">Let Graham figure it out</button>' +
        '<button type="button" class="lt-ob-go" id="ltObGo" disabled>Save →</button></div>'
    );
    const picked = new Set();
    card.querySelectorAll(".lt-ob-style").forEach((b) => {
      b.addEventListener("click", () => {
        const k = b.getAttribute("data-k");
        if (picked.has(k)) picked.delete(k);
        else picked.add(k);
        b.classList.toggle("is-on", picked.has(k));
        const go = $("ltObGo");
        if (go) go.disabled = !picked.size;
      });
    });
    const go = $("ltObGo");
    if (go)
      go.addEventListener("click", () => {
        saveStyle(courseId, Array.from(picked));
        hideCard();
      });
    const fig = $("ltObFigure");
    if (fig)
      fig.addEventListener("click", () => {
        saveStyle(courseId, []);
        hideCard();
      });
  }

  // ---------- first-visit board greeting ----------
  function lab(text, x, y, size, color, extra) {
    return Object.assign({ t: "label", text, x, y, size, color }, extra || {});
  }
  function marks(page, items) {
    const dy = page * PAGE - 40;
    const sh = (p) => [p[0], p[1] + dy];
    return {
      type: "sketch",
      keep_cursor: true,
      box: [0, 40, 100, 100],
      items: items.map((it) => {
        const o = Object.assign({}, it);
        if (o.y != null) o.y += dy;
        if (o.from) o.from = sh(o.from);
        if (o.to) o.to = sh(o.to);
        if (o.pointer) o.pointer = sh(o.pointer);
        if (o.pts) o.pts = o.pts.map(sh);
        return o;
      }),
    };
  }
  const HINT = "type it or upload it";
  const HINT_W4 = 361;
  function greetSteps() {
    const dx = greetShift.dx;
    const dy = greetShift.dy;
    const hx = 600 + dx;
    const hy = 520 + dy;
    let size = 4.0;
    let w = HINT_W4;
    const gap = 34;
    const right = 1176;
    const items = [
      lab("Hi! I'm Graham.", 600 + dx, 260 + dy, 6.6, null),
      lab("What do you want", 600 + dx, 340 + dy, 6.6, null),
      lab("to learn?", 600 + dx, 420 + dy, 6.6, null),
    ];
    if (desk) {
      const len = 60;
      if (hx + w + gap + len > right) {
        size = Math.max(3.0, (4.0 * (right - gap - len - hx)) / w);
        w = (HINT_W4 * size) / 4.0;
      }
      const ax = hx + w + gap;
      items.push(lab(HINT, hx, hy, size, "orange"), {
        t: "arrow",
        from: [ax, hy - 15],
        to: [ax + len, hy - 15],
        color: "orange",
      });
    } else {
      items.push(lab(HINT, hx, hy, size, "orange"), {
        t: "arrow",
        from: [Math.min(1120, hx + w + gap + 120), hy + 28],
        to: [Math.min(1120, hx + w + gap + 120), hy + 120],
        color: "orange",
      });
    }
    return [{ say: "Hi! I'm Graham. What do you want to learn?", diagram: marks(0, items), id: "greet", tap: false }];
  }

  function mountHero() {
    const wrap = $("ltCanvasWrap");
    if (!wrap || $("ltObHero")) {
      hero = $("ltObHero");
      return;
    }
    hero = document.createElement("div");
    hero.className = "lt-ob-hero";
    hero.id = "ltObHero";
    hero.innerHTML = '<div class="lt-mascot-host" id="ltObHeroHost"></div>';
    wrap.appendChild(hero);
    heroMascot =
      global.LucidTutorMascot ? global.LucidTutorMascot.create($("ltObHeroHost"), { tutor: "graham" }) : null;
  }

  function heroExit() {
    heroOn = false;
    const wrap = $("ltCanvasWrap");
    if (hero) {
      hero.classList.add("is-out");
      setTimeout(() => {
        if (hero) hero.remove();
        hero = null;
        heroMascot = null;
      }, 650);
    }
    // Cream veil while the board leaves hero mode (avoids a flash of empty/black canvas).
    if (wrap) {
      const veil = document.createElement("div");
      veil.className = "lt-ob-veil";
      wrap.appendChild(veil);
      setTimeout(() => veil.classList.add("is-out"), 750);
      setTimeout(() => veil.remove(), 1150);
      wrap.removeAttribute("data-hero");
    }
    document.body.classList.remove("lt-ob-first");
    if (chatCollapsed) {
      // Leave hero-fill; fall back to one-page wrap + paper-ext for the lesson board.
      layoutCollapsedBoard();
    } else {
      fit();
    }
  }

  function writeSteps(steps, opts) {
    opts = opts || {};
    return new Promise((resolve) => {
      endResolve = resolve;
      steps.forEach((s) => S.steps.push(s));
      api.rebuildScript({ preserveTime: !opts.fresh, autoplay: true });
      if (S.engine && opts.rate) S.engine.setRate(opts.rate);
    });
  }

  function centerGreeting() {
    if (!heroOn) return;
    const stage = $("ltBoardStage");
    const wrap = $("ltCanvasWrap");
    const cv = $("ltCanvas");
    const heroEl = $("ltObHero");
    if (!stage || !wrap || !cv || !heroEl) return;
    const sr = stage.getBoundingClientRect();
    const wr = wrap.getBoundingClientRect();
    const scale = wr.width / Math.max(1, wrap.offsetWidth || wr.width);
    const u = cv.getBoundingClientRect().width / 1200;
    let gb = null;
    const img =
      Array.from(heroEl.querySelectorAll("img")).find((i) => i.offsetWidth && getComputedStyle(i).opacity !== "0") ||
      heroEl.querySelector("img");
    try {
      const c = document.createElement("canvas");
      c.width = img.naturalWidth;
      c.height = img.naturalHeight;
      const g = c.getContext("2d");
      g.drawImage(img, 0, 0);
      const d = g.getImageData(0, 0, c.width, c.height).data;
      let x0 = 1e9;
      let y0 = 1e9;
      let x1 = -1;
      let y1 = -1;
      for (let y = 0; y < c.height; y++)
        for (let x = 0; x < c.width; x++)
          if (d[(y * c.width + x) * 4 + 3] > 24) {
            if (x < x0) x0 = x;
            if (x > x1) x1 = x;
            if (y < y0) y0 = y;
            if (y > y1) y1 = y;
          }
      const ir = img.getBoundingClientRect();
      gb = {
        l: ir.left + (x0 / c.width) * ir.width,
        r: ir.left + ((x1 + 1) / c.width) * ir.width,
        t: ir.top + (y0 / c.height) * ir.height,
        b: ir.top + ((y1 + 1) / c.height) * ir.height,
      };
    } catch (_) {
      const hr = heroEl.getBoundingClientRect();
      gb = { l: hr.left, r: hr.right, t: hr.top, b: hr.bottom };
    }
    let tb = null;
    try {
      const d = cv.getContext("2d").getImageData(0, 0, cv.width, Math.min(cv.height, Math.round((cv.width * 800) / 1200))).data;
      let x0 = 1e9;
      let y0 = 1e9;
      let x1 = -1;
      let y1 = -1;
      for (let y = 0; y < Math.min(cv.height, Math.round((cv.width * 800) / 1200)); y++)
        for (let x = 0; x < cv.width; x++) {
          const i = (y * cv.width + x) * 4;
          if (d[i + 3] > 20 && (d[i] + d[i + 1] + d[i + 2] < 600 || d[i] - d[i + 2] > 70)) {
            if (x < x0) x0 = x;
            if (x > x1) x1 = x;
            if (y < y0) y0 = y;
            if (y > y1) y1 = y;
          }
        }
      const cr = cv.getBoundingClientRect();
      if (x1 >= 0)
        tb = {
          l: cr.left + (x0 / cv.width) * cr.width,
          r: cr.left + ((x1 + 1) / cv.width) * cr.width,
          t: cr.top + (y0 / cv.width) * cr.width,
          b: cr.top + ((y1 + 1) / cv.width) * cr.width,
        };
    } catch (_) { /* ignore */ }
    if (!tb) return;
    const gl = Math.min(gb.l, tb.l);
    const gr = Math.max(gb.r, tb.r);
    const gt = Math.min(gb.t, tb.t);
    const gbm = Math.max(gb.b, tb.b);
    const bl = sr.left + scale;
    const brr = sr.right - scale;
    const bt = sr.top + scale;
    const bb = sr.bottom - scale;
    const sx = ((bl + brr) / 2 - (gl + gr) / 2) / u;
    const sy = ((bt + bb) / 2 - (gt + gbm) / 2) / u;
    if (Math.abs(sx) < 0.6 && Math.abs(sy) < 0.6) return;
    greetShift.dx += sx;
    greetShift.dy += sy;
    heroEl.style.transition = "none";
    heroEl.style.transform =
      "translate(" + (greetShift.dx * u) / scale + "px," + (greetShift.dy * u) / scale + "px)";
    redrawGreeting();
  }

  function redrawGreeting() {
    if (++greetPasses > 4) return;
    S.steps = greetSteps();
    api.rebuildScript({ preserveTime: false, autoplay: false });
    if (S.engine) S.engine.scrub(1);
    requestAnimationFrame(() => requestAnimationFrame(centerGreeting));
  }

  async function startBoardGreeting() {
    mountHero();
    const wrap = $("ltCanvasWrap");
    if (wrap) wrap.dataset.hero = "1";
    // Keep board captions empty during the intro — handwriting carries the greeting.
    if (api.setCaption) api.setCaption("");
    S.steps = [];
    if (S.engine) {
      S.engine.on("ended", () => {
        const r = endResolve;
        endResolve = null;
        if (r) r();
      });
    }
    await writeSteps(greetSteps(), { fresh: true, rate: 2.8 });
    fit();
    await sleep(250);
    greetPasses = 0;
    centerGreeting();
    [400, 900, 1600].forEach((ms) =>
      setTimeout(() => {
        fit();
        centerGreeting();
      }, ms)
    );
  }

  // ---------- pinned Quick Check from real check_in ----------
  function ensureQcPanel() {
    if (qcPanel) return qcPanel;
    qcPanel = document.createElement("section");
    qcPanel.className = "lt-qcx lt-qcp-card";
    qcPanel.id = "ltQcx";
    qcPanel.hidden = true;
    qcPanel.setAttribute("aria-label", "Quick Check");
    const composer = $("ltComposer");
    if (composer && composer.parentNode) composer.parentNode.insertBefore(qcPanel, composer);
    return qcPanel;
  }

  function dimHistory(on) {
    const l = $("ltChat");
    if (!l) return;
    if (on) l.querySelectorAll(".lt-msg-tutor, .lt-msg-user").forEach((m) => m.classList.add("lt-qcp-dim"));
    else l.querySelectorAll(".lt-qcp-dim").forEach((m) => m.classList.remove("lt-qcp-dim"));
  }

  function hidePinnedCheckIn() {
    const panel = ensureQcPanel();
    if (panel) {
      panel.hidden = true;
      panel.classList.remove("is-ok-glow", "is-wrong-glow", "is-spring");
      panel.innerHTML = "";
    }
    dimHistory(false);
    document.body.classList.remove("lt-qcp-focus");
    if (S) S.activeCheckIn = null;
  }

  function showPinnedCheckIn(payload) {
    const ci = payload && payload.check_in;
    if (!ci || !ci.prompt) return false;
    // hide legacy separate panel
    const legacy = $("ltCheckIn");
    if (legacy) {
      legacy.hidden = true;
      legacy.setAttribute("aria-hidden", "true");
    }
    const panel = ensureQcPanel();
    const choices = Array.isArray(ci.choices) ? ci.choices.filter(Boolean) : [];
    const free = !!ci.free || choices.length === 0;
    panel.classList.remove("is-ok-glow", "is-wrong-glow");
    panel.innerHTML =
      '<div class="lt-qcx-head"><span class="lt-qcx-tag">Quick Check</span><span class="lt-qcx-pts"><img src="' +
      BROWNIE +
      '" alt="" width="16" height="16">+25 Brownie Pts</span></div>' +
      '<p class="lt-qcx-prompt">' +
      esc(ci.prompt) +
      "</p>" +
      (choices.length
        ? '<div class="lt-qcx-choices">' +
          choices
            .map((c) => '<button type="button" class="lt-qcx-choice" data-c="' + esc(c) + '">' + esc(c) + "</button>")
            .join("") +
          "</div>"
        : '<div class="lt-qcx-free"><label class="lt-hid" for="ltQcxFree">Your answer</label>' +
          '<input type="text" id="ltQcxFree" class="lt-qcx-free-input" placeholder="Type your answer…" autocomplete="off">' +
          '<button type="button" class="lt-qcx-choice lt-qcx-free-go" id="ltQcxFreeGo">Check</button></div>') +
      '<div class="lt-qcx-row"><button type="button" class="lt-qcx-help" id="ltQcxHelp">Help me</button>' +
      '<button type="button" class="lt-qcx-help is-soft" id="ltQcxSkip">Skip — keep teaching</button></div>' +
      '<div class="lt-qcx-feedback" aria-live="polite" hidden></div>';
    panel.hidden = false;
    panel.classList.remove("is-spring");
    void panel.offsetWidth;
    panel.classList.add("is-spring");
    dimHistory(true);
    document.body.classList.add("lt-qcp-focus");
    S.activeCheckIn = { index: payload.index, check_in: ci };
    // The engine is already paused on this check-in. Do not pause the narration queue —
    // that cuts the sentence that matches the chat text.
    if (nb && typeof nb.setQuestionPage === "function" && payload.step && typeof payload.step.page === "number") {
      nb.setQuestionPage(payload.step.page);
    }

    let finished = false;
    const settleAndContinue = () => {
      dimHistory(false);
      document.body.classList.remove("lt-qcp-focus");
      panel.hidden = true;
      panel.classList.remove("is-ok-glow", "is-wrong-glow");
      if (S.narrator && typeof S.narrator.resume === "function") {
        try {
          S.narrator.resume();
        } catch (_) { /* ignore */ }
      }
      if (S.engine && typeof S.engine.resumeAfterCheckIn === "function") {
        S.engine.resumeAfterCheckIn(payload.index);
      }
      S.activeCheckIn = null;
    };

    const finish = (choice, btn, opts) => {
      if (finished) return;
      opts = opts || {};
      const skipped = choice === "__ready__" || choice === "__skip__";
      const hasAnswer = !!(ci.answer && String(ci.answer).trim());
      const given = String(choice || "").trim().toLowerCase();
      const expect = String(ci.answer || "").trim().toLowerCase();
      const ok =
        !skipped &&
        hasAnswer &&
        (given === expect || (free && expect && (given.indexOf(expect) >= 0 || expect.indexOf(given) >= 0)));
      const softOk = !skipped && !hasAnswer && free && String(choice || "").trim();

      // Wrong answer: glow red, stay warm, keep the card so the student can retry.
      if (!ok && !skipped && !softOk) {
        if (btn) {
          btn.classList.add("is-amber");
          btn.classList.remove("is-ok");
        }
        panel.classList.remove("is-ok-glow");
        panel.classList.add("is-wrong-glow");
        const fb = panel.querySelector(".lt-qcx-feedback");
        if (fb) {
          fb.hidden = false;
          fb.className = "lt-qcx-feedback is-amber";
          fb.textContent = ci.hint
            ? "Close — " + ci.hint
            : "Good try — take another look. You've got this.";
        }
        // Re-enable choices after a short beat so retry is obvious.
        setTimeout(() => {
          panel.querySelectorAll(".lt-qcx-choice, .lt-qcx-help, .lt-qcx-free-input, .lt-qcx-free-go").forEach((b) => {
            b.disabled = false;
            b.classList.remove("is-amber");
          });
        }, 450);
        return;
      }

      finished = true;
      panel.querySelectorAll(".lt-qcx-choice, .lt-qcx-help, .lt-qcx-free-input, .lt-qcx-free-go").forEach((b) => {
        b.disabled = true;
      });
      if (btn) btn.classList.add(ok ? "is-ok" : "is-amber");
      panel.classList.toggle("is-ok-glow", ok && !skipped);
      panel.classList.toggle("is-wrong-glow", false);
      const fb = panel.querySelector(".lt-qcx-feedback");
      if (fb) {
        fb.hidden = false;
        if (ok && !skipped) {
          fb.className = "lt-qcx-feedback is-ok";
          fb.innerHTML =
            '<span class="lt-qcx-check" aria-hidden="true"><svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12.5l4.5 4.5L19 7"/></svg></span>' +
            "<span>Nailed it! <b>+25 Brownie Points</b></span><img class=\"lt-qcx-brownie\" src=\"" +
            BROWNIE +
            '" alt="" width="30" height="30">';
          if (api && api.bpAward) api.bpAward(25, "Quick check nailed");
        } else if (skipped) {
          fb.className = "lt-qcx-feedback is-amber";
          fb.textContent = "Alright — continuing.";
          panel.classList.remove("is-ok-glow", "is-wrong-glow");
        } else {
          fb.className = "lt-qcx-feedback is-amber";
          fb.textContent = "Thanks — I'll keep going from what you wrote.";
          panel.classList.remove("is-ok-glow", "is-wrong-glow");
        }
      }
      setTimeout(settleAndContinue, ok ? 900 : 1100);
    };

    panel.querySelectorAll(".lt-qcx-choice:not(.lt-qcx-free-go)").forEach((b) => {
      b.addEventListener("click", () => finish(b.getAttribute("data-c"), b));
    });
    const freeGo = $("ltQcxFreeGo");
    const freeIn = $("ltQcxFree");
    if (freeGo && freeIn) {
      const submitFree = () => {
        const v = (freeIn.value || "").trim();
        if (!v) {
          freeIn.focus();
          return;
        }
        finish(v, freeGo);
      };
      freeGo.addEventListener("click", submitFree);
      freeIn.addEventListener("keydown", (e) => {
        if (e.key === "Enter") {
          e.preventDefault();
          submitFree();
        }
      });
      setTimeout(() => freeIn.focus(), 200);
    }
    const help = $("ltQcxHelp");
    const skip = $("ltQcxSkip");
    if (help)
      help.addEventListener("click", () => {
        const fb = panel.querySelector(".lt-qcx-feedback");
        if (fb) {
          fb.hidden = false;
          fb.className = "lt-qcx-feedback is-amber";
          fb.textContent = ci.hint || "Let's keep going together — watch the board.";
        }
        setTimeout(() => finish("__ready__", null), 800);
      });
    if (skip) skip.addEventListener("click", () => finish("__skip__", null));
    return true;
  }

  function hideTutorCaptionCard() {
    // Default experience: spoken text lives in chat only — never a Graham caption card above the board.
    const caps = [$("ltCaption"), $("ltCaptionMobile")].filter(Boolean);
    caps.forEach((c) => {
      c.textContent = "";
      c.classList.add("is-faded");
    });
    if (api && typeof api.setCaption === "function") api.setCaption("");
    document.body.classList.add("lt-ob-no-caption");
  }

  function wireCaptionFade() {
    // Product path: keep the card hidden rather than fading duplicate text.
    if (document.body.classList.contains("lt-live-product")) {
      hideTutorCaptionCard();
      return;
    }
    const caps = [$("ltCaption"), $("ltCaptionMobile")].filter(Boolean);
    let t = 0;
    const kick = () => {
      caps.forEach((c) => c.classList.remove("is-faded"));
      clearTimeout(t);
      t = setTimeout(() => caps.forEach((c) => c.classList.add("is-faded")), 1400);
    };
    const mo = new MutationObserver(kick);
    caps.forEach((c) => mo.observe(c, { childList: true, subtree: true, characterData: true }));
  }

  function ensureStepIds() {
    (S.steps || []).forEach((st, i) => {
      if (st && !st.id) st.id = "s" + i + "_" + ((st.say || st.lines || "").toString().slice(0, 12) || i);
    });
  }

  // ---------- public mount ----------
  async function mount(demoApi) {
    api = demoApi;
    S = api.state;
    desk = isDesktop();
    // Reuse fixture layout CSS (hero hide, bottom bar hide, chat chrome) without demoMode.
    document.body.classList.add(
      "lt-live-product",
      "lt-ob-demo",
      "lt-ob-ui",
      "lt-ob-first",
      "lt-qcx-demo",
      "lt-qcp-demo"
    );
    if (desk) document.body.classList.add("lt-ob-desk", "lt-qcp-desk");

    const wrap = $("ltCanvasWrap");
    const canvas = $("ltCanvas");
    const stage = $("ltBoardStage");
    // Keep tip-follow ON for progressive sketch lessons. noFollow left the pen
    // drawing above a scrolled-empty viewport for ~30s (neuron/Lewis mid-draw).
    if (wrap) wrap.removeAttribute("data-no-follow");

    if (S.engine && S.engine.setHideIdleNib) S.engine.setHideIdleNib(true);
    if (global.LucidNotebook && S.engine && wrap && canvas && stage) {
      nb = global.LucidNotebook.attach({
        engine: S.engine,
        wrap: wrap,
        canvas: canvas,
        stage: stage,
        mobile: !desk,
        steps: () => {
          ensureStepIds();
          return S.steps;
        },
        title: () => {
          const courses = loadCourses();
          const cur = courses.find((c) => c.id === activeCourseId);
          return (cur && cur.label) || "Notebook";
        },
      });
      S.notebook = nb;
      global.__ltNotebook = nb;
    }

    initUploadUi();
    initCollapse();
    // Phones: start board-first (chat collapsed). Expanded chat otherwise leaves ~222px of board.
    if (!desk && !chatCollapsed) {
      try {
        setChatCollapsed(true);
      } catch (_) { /* ignore */ }
    }
    // Desktop »/« also fires from live-tutor setChatMin — remasure after the grid transition.
    document.addEventListener("lt-chat-min-changed", () => {
      afterDesktopChatToggle();
    });
    mountCard();
    await hydrateFromServer();
    initCoursePill();
    ensureQcPanel();
    ensureExportChip();
    wireCaptionFade();

    // Hide page status chrome that reads as video UI
    const status = $("ltStatus");
    if (status) status.textContent = "";
    const pageNav = $("ltPageNav");
    if (pageNav) pageNav.hidden = true;

    fit();
    sizeChat();
    if (!desk && chatCollapsed) {
      try {
        layoutCollapsedBoard();
      } catch (_) { /* ignore */ }
    }
    window.addEventListener("resize", () => {
      desk = isDesktop();
      if (!desk && chatCollapsed) layoutCollapsedBoard();
      else {
        fit();
        sizeChat();
      }
      if (nb) nb.refresh();
    });

    // Mid-lesson refresh: restore the in-progress board/chat before empty greeting.
    const restored = restoreActiveLessonSnapshot();
    // Returning / hydrated sessions can remount the board — re-assert phone board-first layout.
    if (!desk) {
      try {
        if (!chatCollapsed) setChatCollapsed(true);
        else layoutCollapsedBoard();
      } catch (_) { /* ignore */ }
    }
    if (!restored) {
    // Empty state: returning if this account has real saved lessons (else LucidNotes history).
    let sessions = serverSessions.slice();
    if (!sessions.length) sessions = await fetchRecentSessions();
    const returning = sessions.length > 0;
    const labEl = $("ltCourseLabel");
    const courseLabel = labEl ? (labEl.textContent || "").trim() : "";
    if (returning) {
      document.body.classList.add("lt-ob-returning");
      document.body.classList.remove("lt-ob-first");
      heroOn = false;
      welcome(greetingLine(true), chipsFromSessions(sessions, courseLabel));
      if (wrap) wrap.removeAttribute("data-hero");
      fit();
      if (S && S.engine) {
        try { S.engine.setPaper(S.paper || "lined"); } catch (_) { /* ignore */ }
        try { S.engine.scrub(0); } catch (_) { /* ignore */ }
      }
      // Hide empty Graham card on returning
      const caps = [$("ltCaption"), $("ltCaptionMobile")];
      caps.forEach((c) => {
        if (c) c.textContent = "";
      });
    } else {
      welcome(greetingLine(false), chipsFromSessions([], courseLabel));
      await startBoardGreeting();
    }
    } else {
      document.body.classList.add("lt-ob-returning");
      document.body.classList.remove("lt-ob-first", "lt-ob-chat-empty");
      heroOn = false;
      if (wrap) wrap.removeAttribute("data-hero");
    }

    // Keep a fresh snapshot while teaching so refresh can resume.
    setInterval(snapshotActiveLesson, 4000);
    window.addEventListener("pagehide", snapshotActiveLesson);

    // When the student actually asks, leave the greeting
    document.addEventListener(
      "submit",
      (e) => {
        if (!e.target || e.target.id !== "ltAskForm") return;
        if (document.body.classList.contains("lt-ob-chat-empty") || heroOn) endWelcome();
      },
      true
    );

    // Mobile scroll: board under nav
    if (!desk) {
      const nav = document.querySelector(".navbar");
      const navH = nav ? nav.offsetHeight : 64;
      const target = $("ltBoardStage") || $("ltMobileTutor");
      if (target) {
        const top = target.getBoundingClientRect().top + window.scrollY - navH - 4;
        window.scrollTo(0, Math.max(0, top));
        lockY = Math.max(0, top);
      }
      setTimeout(sizeChat, 50);
      setTimeout(sizeChat, 400);
    }

    writeBootCache();
    // Reveal shell only after greeting + (first-visit) Graham intro are painted.
    document.body.classList.remove("lt-boot");
    document.body.dataset.ltReady = "1";

    return {
      notebook: nb,
      endWelcome,
      welcome,
      setChatCollapsed,
      showPinnedCheckIn,
      ensureStepIds,
    };
  }

  function activeLearningStyle() {
    if (!activeCourseId) return null;
    const styles = loadStyles();
    const keys = styles[activeCourseId];
    return keys && keys.length ? keys.slice() : null;
  }

  function lessonTitle() {
    // Prefer the student's question so returning chips are topic-specific, not three course clones.
    const first = (S && S.history || []).find((m) => m.role === "user");
    if (first && first.content && String(first.content).trim()) {
      const q = String(first.content).trim().replace(/\s+/g, " ");
      return q.length > 72 ? q.slice(0, 70) + "…" : q;
    }
    const courses = loadCourses();
    const cur = courses.find((c) => c.id === activeCourseId);
    if (cur && cur.label && cur.label !== "New subject") return cur.label;
    return "Lesson";
  }

  function notesTextFromSteps() {
    const lines = ["# " + lessonTitle(), ""];
    (S && S.history || []).forEach((m) => {
      if (!m || !m.content) return;
      lines.push((m.role === "user" ? "**You:** " : "**Graham:** ") + m.content);
      lines.push("");
    });
    (S && S.steps || []).forEach((st) => {
      if (!st || st.id === "greet") return;
      lines.push("## " + (st.say || "Step"));
      if (st.narration) lines.push(st.narration);
      (st.lines || []).forEach((line) => {
        const text = typeof line === "string" ? line : line && line.text;
        if (text) lines.push("- " + text);
      });
      lines.push("");
    });
    return lines.join("\n").slice(0, 80000);
  }

  async function persistLesson() {
    const token = getToken();
    if (!token || !S) return null;
    if (S.tutorSessionId) lessonId = S.tutorSessionId;
    if (!lessonId) {
      lessonId = "lt_" + Date.now().toString(36);
      S.tutorSessionId = lessonId;
    }
    const pages = S.engine && S.engine.getPage ? S.engine.getPage().pages : 1;
    snapshotActiveLesson();
    try {
      const res = await fetch("/api/live-tutor/sessions", {
        method: "PUT",
        headers: authHeaders(),
        body: JSON.stringify({
          id: lessonId,
          course_id: activeCourseId,
          title: lessonTitle(),
          pages: pages,
          messages: (S.history || []).slice(-40),
          steps: S.steps || [],
          notes_text: notesTextFromSteps(),
        }),
      });
      if (!res.ok) return null;
      const data = await res.json();
      if (data && data.id) lessonId = data.id;
      const known = serverSessions.find((s) => s.id === lessonId);
      const summary = { id: lessonId, course_id: activeCourseId, title: lessonTitle(), updated_at: new Date().toISOString(), pages: pages };
      serverSessions = [summary].concat(serverSessions.filter((s) => s.id !== lessonId));
      if (!known) writeBootCache();
      return data;
    } catch (_) {
      return null;
    }
  }

  function exportNotebookPdf() {
    if (!nb || typeof nb.exportPdf !== "function") return null;
    const courses = loadCourses();
    const cur = courses.find((c) => c.id === activeCourseId);
    const title = (cur && cur.label) || "LucidPie Notebook";
    const result = nb.exportPdf(title);
    if (!result || !result.blob) return null;
    try {
      const a = document.createElement("a");
      const url = URL.createObjectURL(result.blob);
      a.href = url;
      a.download = title.replace(/[^\w\-]+/g, "_").slice(0, 48) + ".pdf";
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1500);
    } catch (_) { /* ignore */ }
    // Persist a lightweight session marker so "notes saved" is real for this course.
    try {
      const key = "lucidpie-lt-notebooks";
      const all = JSON.parse(localStorage.getItem(key) || "{}");
      const list = Array.isArray(all[activeCourseId]) ? all[activeCourseId] : [];
      list.unshift({
        id: "nb_" + Date.now().toString(36),
        title: title,
        pages: result.pages || 1,
        steps: result.steps || 0,
        bytes: result.bytes || 0,
        saved_at: Date.now(),
      });
      all[activeCourseId || "default"] = list.slice(0, 20);
      localStorage.setItem(key, JSON.stringify(all));
      const courses2 = loadCourses();
      const cur2 = courses2.find((c) => c.id === activeCourseId);
      if (cur2) {
        cur2.where = "Saved · " + (result.pages || 1) + " page" + ((result.pages || 1) === 1 ? "" : "s");
        saveCourses(courses2);
      }
    } catch (_) { /* ignore */ }
    return result;
  }

  function ensureExportChip() {
    if ($("ltNbExport")) return;
    const head = document.querySelector(".lt-chat-head");
    if (!head) return;
    const btn = document.createElement("button");
    btn.type = "button";
    btn.id = "ltNbExport";
    btn.className = "lt-ob-saved";
    btn.textContent = "Export notes";
    btn.title = "Download this board as a PDF";
    btn.addEventListener("click", async () => {
      const hasInk = !!(S && S.steps && S.steps.some((st) => st && st.id !== "greet"));
      if (!hasInk && !(S && S.history && S.history.length)) {
        btn.textContent = "Nothing to export";
        setTimeout(() => {
          btn.textContent = "Export notes";
        }, 1800);
        return;
      }
      const saved = await persistLesson();
      const r = exportNotebookPdf();
      if (!r && saved && lessonId && getToken()) {
        try {
          const res = await fetch("/api/live-tutor/sessions/" + encodeURIComponent(lessonId) + "/export", {
            headers: { Authorization: "Bearer " + getToken() },
          });
          if (res.ok) {
            const blob = await res.blob();
            const a = document.createElement("a");
            const url = URL.createObjectURL(blob);
            a.href = url;
            a.download = (lessonTitle() || "notes").replace(/[^\w\-]+/g, "_").slice(0, 48) + ".md";
            document.body.appendChild(a);
            a.click();
            a.remove();
            setTimeout(() => URL.revokeObjectURL(url), 1500);
          }
        } catch (_) { /* ignore */ }
      }
      if (!r && !saved) {
        btn.textContent = "Nothing to export";
        setTimeout(() => {
          btn.textContent = "Export notes";
        }, 1800);
        return;
      }
      btn.textContent = "Saved";
      setTimeout(() => {
        btn.textContent = "Export notes";
      }, 2200);
    });
    head.appendChild(btn);
  }

  global.LucidLiveTutorProduct = {
    mount,
    greetingLine,
    endWelcome,
    welcome,
    showPinnedCheckIn,
    hidePinnedCheckIn,
    noteLessonTopic,
    setCourseLabel,
    activeLearningStyle,
    exportNotebookPdf,
    persistLesson,
    writeBootCache,
  };
})(typeof window !== "undefined" ? window : globalThis);
