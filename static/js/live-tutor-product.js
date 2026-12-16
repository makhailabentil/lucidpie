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
  const PITCH = 80; // must match live-tutor boardOptions + the notebook demos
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
  /** Greeting hero up/down. Phones show one Graham at a time: the board greeting, or the strip during lessons. */
  function setHero(on) {
    heroOn = !!on;
    document.documentElement.classList.remove("lt-boot");
    if (document.body) document.body.classList.toggle("lt-hero-on", heroOn);
    if (!desk) setTimeout(() => { try { layoutCollapsedBoard(); } catch (_) { /* ignore */ } }, 0);
  }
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
  let serverTrash = { days: 30, sessions: [], courses: [] };
  let lastLessonGone = false;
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

  /** Keep the app sidebar (lessons + subjects) in step with the tutor. */
  function emitLessons() {
    try {
      document.dispatchEvent(new CustomEvent("lp:lessons", { detail: {
        sessions: serverSessions || [], courses: loadCourses(), trash: serverTrash,
        current: (S && S.tutorSessionId) || null, activeCourse: activeCourseId || null,
      } }));
    } catch (_) { /* ignore */ }
  }

  function writeBootCache() {
    emitLessons();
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
    if (!S) return;
    // The intro greeting is not a lesson: saving it made a reload "restore" a bare greeting
    // with no Graham, no caption and an empty chat.
    if (!S.steps || !S.steps.some((st) => st && st.id !== "greet")) {
      clearActiveLessonSnapshot();
      return;
    }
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

  function repaintChatFromLesson(data) {
    const chat = $("ltChat");
    if (!chat || !api || typeof api.appendChatUser !== "function") return;
    chat.querySelectorAll(".lt-msg-tutor, .lt-msg-user").forEach((m) => m.remove());
    const hist = Array.isArray(data.history) ? data.history : [];
    const shown = data.chatShownSteps || {};
    const steps = S.steps || [];
    let si = 0;
    let lastTutor = -1;
    hist.forEach((turn, i) => { if (turn && turn.role !== "user" && turn.content) lastTutor = i; });
    hist.forEach((turn, ti) => {
      if (!turn || !turn.content) return;
      if (turn.role === "user") {
        api.appendChatUser(turn.content);
        return;
      }
      // Assistant turn: one bubble per step that had been shown, else the summary.
      let any = false;
      while (si < steps.length) {
        const st = steps[si];
        if (st && st.id === "greet") { si++; continue; }
        const text = api.chatTextForStep ? api.chatTextForStep(st) : "";
        if ((ti !== lastTutor || shown[si]) && text) {
          api.appendChatTutorTurn(text, [st]);
          any = true;
        }
        si++;
        // The last answer owns every remaining step (it may span several notebook pages).
        if (ti !== lastTutor && si < steps.length && steps[si] && steps[si].new_page) break;
      }
      if (!any) api.appendChatTutorTurn(String(turn.content).slice(0, 600), []);
    });
  }

  // ---------- lesson URLs (like ChatGPT): /live-tutor is a new lesson, /live-tutor/lesson/<id> reopens one ----------
  const LESSON_PATH = /^\/live-tutor\/lesson\/([A-Za-z0-9_-]{3,64})\/?$/;

  function lessonIdFromUrl() {
    const m = LESSON_PATH.exec(location.pathname);
    return m ? m[1] : null;
  }

  /** Point the address bar at the lesson being taught (push when it is a different lesson). */
  function setLessonUrl(id) {
    if (!id || !history || typeof history.replaceState !== "function") return;
    const cur = lessonIdFromUrl();
    if (cur === id) return;
    const url = "/live-tutor/lesson/" + encodeURIComponent(id);
    try {
      if (cur) history.pushState({ lt: id }, "", url);
      else history.replaceState({ lt: id }, "", url);
    } catch (_) { /* ignore */ }
    setTimeout(emitLessons, 0);
  }

  function setNewLessonUrl(push) {
    if (!lessonIdFromUrl()) return;
    try {
      if (push) history.pushState({ lt: null }, "", "/");
      else history.replaceState({ lt: null }, "", "/");
    } catch (_) { /* ignore */ }
    setTimeout(emitLessons, 0);
  }

  function readSnapshot(expectId) {
    let raw = null;
    try {
      raw = sessionStorage.getItem(LS_ACTIVE_LESSON);
    } catch (_) {
      return null;
    }
    if (!raw) return null;
    let data = null;
    try {
      data = JSON.parse(raw);
    } catch (_) {
      return null;
    }
    if (!data || !Array.isArray(data.steps)) return null;
    if (expectId && data.tutorSessionId !== expectId) return null;
    return data;
  }

  /** Server copy of a saved lesson, shaped like a snapshot (opened at its end, chat fully shown). */
  async function fetchLessonData(id) {
    const token = getToken();
    if (!token) return null;
    try {
      const res = await fetch("/api/live-tutor/sessions/" + encodeURIComponent(id), { headers: { Authorization: "Bearer " + token } });
      lastLessonGone = res.status === 410;
      if (!res.ok) return null;
      const session = ((await res.json()) || {}).session || {};
      const steps = Array.isArray(session.steps) ? session.steps : [];
      if (!steps.length) return null;
      const shown = {};
      steps.forEach((_, i) => { shown[i] = true; });
      return {
        steps: steps,
        history: Array.isArray(session.messages) ? session.messages : [],
        tutorSessionId: session.id || id,
        chatShownSteps: shown,
        spokenStepKeys: {},
        t: 1e9,
        atEnd: true,
        activeCourseId: session.course_id || null,
        title: session.title || "",
        updatedAt: session.updated_at || "",
      };
    } catch (_) {
      return null;
    }
  }

  /** "Welcome back" choice for a reopened lesson: a quick recap from Graham, or carry straight on. */
  function showWelcomeBack(data) {
    if (!api || document.getElementById("ltWb")) return;
    const asked = (data.history || []).filter((m) => m && m.role === "user").length;
    if (!asked) return;
    const title = (data.title || "this lesson").trim();
    const when = relTime(data.updatedAt);
    const el = document.createElement("div");
    el.id = "ltWb";
    el.className = "lt-wb";
    el.innerHTML =
      '<div class="lt-wb-scrim" data-wb="continue"></div>' +
      '<div class="lt-wb-card" role="dialog" aria-modal="true" aria-labelledby="ltWbT">' +
      '<button type="button" class="lt-wb-x" data-wb="continue" aria-label="Close">' +
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg></button>' +
      '<img class="lt-wb-logo" src="' + LOGO + '" alt="" width="40" height="40">' +
      '<h3 id="ltWbT">Welcome back to “' + esc(title.length > 60 ? title.slice(0, 58) + "…" : title) + '”</h3>' +
      (when ? '<p class="lt-wb-when">Last studied ' + esc(when) + "</p>" : "") +
      '<div class="lt-wb-opts">' +
      '<button type="button" class="lt-wb-opt is-primary" data-wb="recap"><b>Recap</b><span>Graham gives a quick overview of what you covered last time</span></button>' +
      '<button type="button" class="lt-wb-opt" data-wb="continue"><b>Continue</b><span>Pick up right where you left off</span></button>' +
      "</div></div>";
    document.body.appendChild(el);
    const close = () => {
      el.remove();
      document.removeEventListener("keydown", onKey, true);
    };
    const onKey = (e) => {
      if (e.key === "Escape") {
        close();
        afterContinue();
      }
    };
    document.addEventListener("keydown", onKey, true);
    const afterContinue = () => {
      resumeAfterChoice();
      if (api.setStatus) api.setStatus("Ask a follow-up to keep going");
      if (isDesktop()) {
        const q = $("ltQuestion");
        if (q) {
          q.setAttribute("placeholder", "Ask a follow-up…");
          try { q.focus(); } catch (_) { /* ignore */ }
        }
      }
    };
    el.addEventListener("click", (e) => {
      const b = e.target.closest("[data-wb]");
      if (!b) return;
      const choice = b.getAttribute("data-wb");
      close();
      if (choice === "recap") pendingResume = false;
      if (choice === "recap" && typeof api.askQuestion === "function") {
        api.askQuestion(
          "Give me a short recap of what we covered in this lesson so far: the main ideas in a few quick steps, " +
            "redrawing the key picture or diagram if there was one, then one question to check I remember it and a suggestion for what to learn next.",
          { keepLesson: true, display: "Recap what we covered last time" }
        );
      } else {
        afterContinue();
      }
    });
    setTimeout(() => {
      const first = el.querySelector(".lt-wb-opt");
      if (first) try { first.focus(); } catch (_) { /* ignore */ }
    }, 0);
  }

  let pendingResume = false;
  /** Carry on a reloaded mid-lesson once the student has chosen (Continue / closed the card). */
  function resumeAfterChoice() {
    if (!pendingResume) return;
    pendingResume = false;
    if (S && S.engine && typeof S.engine.resume === "function") S.engine.resume();
    else if (S && S.engine && typeof S.engine.play === "function") S.engine.play();
  }

  function restoreActiveLessonSnapshot(given, opts) {
    opts = opts || {};
    if (!S || !api) return false;
    const data = given || readSnapshot(null);
    if (!data || !Array.isArray(data.steps)) return false;
    data.steps = data.steps.filter((st) => st && st.id !== "greet");
    if (!data.steps.length) return false;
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
        const c = loadCourses().find((x) => x.id === activeCourseId);
        if (c) setCourseLabel(c.label, false);
      } else {
        activeCourseId = null;
        setCourseLabel("Lessons", true);
      }
      pinnedCourse = !!activeCourseId;
      // endWelcome() wipes the board when the intro hero is up — drop the hero FIRST,
      // otherwise the restored lesson was cleared and the page sat empty after a reload.
      setHero(false);
      const steps = S.steps;
      endWelcome();
      S.steps = steps;
      if (typeof api.rebuildScript === "function") {
        api.rebuildScript({
          preserveTime: true,
          autoplay: false,
          seekAtLeast: typeof data.t === "number" ? data.t : null,
        });
      }
      // Re-paint the conversation right away (it used to wait for the pen, 35 s+).
      repaintChatFromLesson(data);
      // Everything already written stays reachable on the lesson bar.
      const st = S.engine && S.engine.getState ? S.engine.getState() : null;
      S.tbarMaxT = Math.max(S.tbarMaxT || 0, (st && st.t) || 0, data.atEnd && st && st.total ? st.total : 0);
      if (!data.atEnd) {
        if (opts.holdForChoice) pendingResume = true;
        else if (S.engine && typeof S.engine.resume === "function") S.engine.resume();
        else if (S.engine && typeof S.engine.play === "function") S.engine.play();
      }
      // Graham's caption speaks for this lesson, not the empty-page prompt.
      const lastSay = steps.slice().reverse().map((x) => x && (x.say || x.narration)).find(Boolean);
      if (lastSay && typeof api.setCaption === "function") api.setCaption(String(lastSay).slice(0, 220));
      setLessonUrl(S.tutorSessionId);
      snapshotActiveLesson();
      if (api.setStatus) api.setStatus(data.atEnd ? "Lesson reopened" : "Picking up where you left off");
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
      if (data.trash && typeof data.trash === "object") serverTrash = data.trash;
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
    if (!label || label === "New subject" || label === "New lesson" || label === "Lessons") return [];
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

  const RESUME_ICON =
    '<svg class="lt-ob-resume-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M9 14 4 9l5-5"/><path d="M4 9h10.5a5.5 5.5 0 0 1 0 11H11"/></svg>';

  /** Go back to a saved lesson (its own address, like opening an old ChatGPT conversation). */
  function openLesson(id) {
    if (!id) return;
    try {
      if (api && typeof api.cancelLesson === "function") api.cancelLesson();
      else if (api && typeof api.stopVoice === "function") api.stopVoice();
    } catch (_) { /* ignore */ }
    if (S && S.tutorSessionId && S.steps && S.steps.length) {
      try { persistLesson(); } catch (_) { /* ignore */ }
    }
    location.assign("/live-tutor/lesson/" + encodeURIComponent(id));
  }

  function relTime(iso) {
    const t = Date.parse(iso || "");
    if (!t) return "";
    const m = Math.max(0, Math.round((Date.now() - t) / 60000));
    if (m < 1) return "just now";
    if (m < 60) return m + " min ago";
    const h = Math.round(m / 60);
    if (h < 24) return h + "h ago";
    const d = Math.round(h / 24);
    if (d < 7) return d + "d ago";
    return new Date(t).toLocaleDateString(undefined, { month: "short", day: "numeric" });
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
    const push = (raw, lessonId) => {
      if (out.length >= 3) return;
      let title = String(raw || "").trim().replace(/\s+/g, " ");
      if (!title) return;
      if (looksLikeCourseLabel(title, courseLabels)) return;
      title = title.length > 42 ? title.slice(0, 40) + "…" : title;
      const key = chipKey(title);
      if (!key || seen[key]) return;
      seen[key] = true;
      out.push(lessonId ? { title: title, lessonId: lessonId } : title);
    };

    // 1) Resume chips: a saved lesson reopens that lesson (its own page); never asks it again.
    (sessions || []).forEach((s) => {
      if (out.length >= 3) return;
      const title = (s && (s.title || s.question) || "").trim();
      if (!looksLikeAskPrompt(title)) return;
      const id = s && s.id && /^lt_/.test(String(s.id)) ? String(s.id) : null;
      if (id && S && id === S.tutorSessionId) return;
      push(title, id);
    });

    // 2) Course-aware prompts when a subject is already selected.
    courseAwareStarters(activeLabel).forEach((t) => push(t));

    // 3) Rotating general starters (changes by day / user) — never the same three forever.
    rotatedStarters(8).forEach((t) => push(t));

    // 4) Absolute fallback.
    DEFAULT_CHIPS.forEach((t) => push(t));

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
    chips.innerHTML = labels
      .map((t) =>
        t && typeof t === "object"
          ? '<button type="button" class="lt-ob-resume" data-lesson="' + esc(t.lessonId) + '" aria-label="Reopen lesson: ' +
            esc(t.title) + '">' + RESUME_ICON + "<span>" + esc(t.title) + "</span></button>"
          : '<button type="button">' + esc(t) + "</button>"
      )
      .join("");
    chips.hidden = false;
    chips.querySelectorAll("button").forEach((b) => {
      b.addEventListener("click", () => {
        const lesson = b.getAttribute("data-lesson");
        if (lesson) {
          openLesson(lesson);
          return;
        }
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
    penSync++; // a lesson is starting: the greeting pen stops following the voice
    penActive = false;
    hideGate();
    greetPhase = "idle";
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
  }

  // ---------- collapse (iPhone: composer-only; board fills screen) ----------
  function viewportH() {
    try {
      if (window.visualViewport && window.visualViewport.height > 0) return window.visualViewport.height;
    } catch (_) { /* ignore */ }
    return window.innerHeight;
  }

  /** Height of the bottom dock on a phone: the composer, plus a Quick Check card when one is up. */
  function dockH() {
    const comp = $("ltComposer") ? $("ltComposer").getBoundingClientRect().height : 64;
    if (!chatCollapsed) return comp + 2;
    const qc = $("ltQcx");
    const qcH = qc && !qc.hidden && qc.offsetParent ? qc.getBoundingClientRect().height + 8 : 0;
    return comp + qcH + 2;
  }

  let lastLayoutSig = "";
  let lastWrapH = "";
  function layoutCollapsedBoard() {
    if (desk) return;
    const stage = $("ltBoardStage");
    const wrap = $("ltCanvasWrap");
    if (!stage || !wrap) return;
    const intro = document.querySelector(".lt-hero");
    if (intro) intro.style.display = "none";
    // Phones never scroll the page: nav, tutor strip, board, lesson bar and dock fill one screen.
    // With the keyboard up too: the layout already fits above it, so iOS's own scroll-the-input-into-view
    // would push everything up and leave an empty band over the keyboard.
    if (window.scrollY !== 0) window.scrollTo(0, 0);
    const vv = window.visualViewport;
    const stageTop = stage.getBoundingClientRect().top - (vv ? vv.offsetTop : 0);
    // Full screen: only the board and its lesson bar are on screen, so the board takes all the height.
    const fs = document.body.classList.contains("lt-fs-lock");
    const comp = fs ? 0 : dockH();
    // Leave room under the board for the lesson bar (rewind · play/pause · progress · save).
    const tbar = $("ltTbar");
    const tbarH = tbar && tbar.offsetParent ? Math.ceil(tbar.getBoundingClientRect().height + 6) : 0;
    const minH = document.body.classList.contains("lt-ob-kb") ? 110 : 180;
    // The chat box keeps the same small gap under it as above it (it used to touch the screen's bottom edge).
    const BOTTOM_GAP = 8;
    const h = Math.max(minH, Math.round(viewportH() - Math.max(0, stageTop) - comp - 10 - BOTTOM_GAP - tbarH));
    const sig = [fs ? 1 : 0, h, tbarH, Math.round(comp), Math.round(viewportH()), vv ? Math.round(vv.offsetTop) : 0,
      heroOn ? 1 : 0, Math.round(stage.clientWidth)].join(",");
    if (sig === lastLayoutSig && wrap.style.height === lastWrapH) {
      sizeChat();
      return; // same layout: no canvas resize / notebook refresh (those made every tap feel slow)
    }
    stage.style.setProperty("height", h + "px", "important");
    if ($("ltBoardMain")) $("ltBoardMain").style.setProperty("height", h + tbarH + "px", "important");
    const body = document.querySelector(".lt-board-body");
    if (body) body.style.setProperty("height", h + tbarH + "px", "important");
    if ($("ltFsRoot")) $("ltFsRoot").style.setProperty("height", "auto", "important");
    if (heroOn) wrap.setAttribute("data-hero", "1");
    else wrap.removeAttribute("data-hero");
    lastLayoutSig = sig;
    // The board fills the whole stage: one continuous ruled sheet, pages scroll inside it.
    wrap.style.setProperty("height", h + "px", "important");
    wrap.style.setProperty("max-height", h + "px", "important");
    wrap.style.overflowX = "hidden";
    wrap.style.overflowY = "auto";
    sizeChat();
    // Measure once more: panel padding and gaps vary by device, so the dock must end on screen.
    // (With the chat sheet open, the same space stays reserved so the board never jumps.)
    const panel = $("ltChatPanel");
    const lastEl = !fs && chatCollapsed && panel ? panel : tbar && tbar.offsetParent ? tbar : stage;
    const limit = (vv ? vv.offsetTop : 0) + viewportH() - (fs ? BOTTOM_GAP : chatCollapsed ? BOTTOM_GAP : comp + 6);
    const over = Math.ceil(lastEl.getBoundingClientRect().bottom - limit);
    if (over > 0 && h - over >= minH) {
      const h2 = h - over;
      stage.style.setProperty("height", h2 + "px", "important");
      if ($("ltBoardMain")) $("ltBoardMain").style.setProperty("height", h2 + tbarH + "px", "important");
      if (body) body.style.setProperty("height", h2 + tbarH + "px", "important");
      wrap.style.setProperty("height", h2 + "px", "important");
      wrap.style.setProperty("max-height", h2 + "px", "important");
    }
    fit();
    lastWrapH = wrap.style.height; // after fit(): it owns the final wrap height
    if (nb) nb.refresh();
  }

  function ensureSheetScrim() {
    let scrim = $("ltSheetScrim");
    if (scrim) return scrim;
    scrim = document.createElement("button");
    scrim.type = "button";
    scrim.id = "ltSheetScrim";
    scrim.className = "lt-sheet-scrim";
    scrim.setAttribute("aria-label", "Close chat");
    scrim.tabIndex = -1;
    scrim.addEventListener("click", (e) => {
      e.preventDefault();
      setChatCollapsed(true);
    });
    document.body.appendChild(scrim);
    return scrim;
  }

  function setChatCollapsed(on) {
    if (desk) return;
    chatCollapsed = !!on;
    const keepScroll = $("ltCanvasWrap") ? $("ltCanvasWrap").scrollTop : 0;
    document.body.classList.toggle("lt-ob-chat-collapsed", chatCollapsed);
    // Open chat on a phone = a bottom sheet over the board (the board keeps its size and place).
    document.body.classList.toggle("lt-m-sheet", !chatCollapsed);
    ensureSheetScrim();
    if (!chatCollapsed) {
      const list = $("ltChat");
      if (list) setTimeout(() => { list.scrollTop = list.scrollHeight; }, 30);
    }
    const btn = $("ltChatMinBtn");
    if (btn) {
      btn.setAttribute("aria-label", chatCollapsed ? "Expand" : "Minimize");
      btn.title = chatCollapsed ? "Expand" : "Minimize";
      btn.setAttribute("aria-expanded", chatCollapsed ? "false" : "true");
    }
    const stage = $("ltBoardStage");
    const wrap = $("ltCanvasWrap");
    if (!stage || !wrap) return;
    layoutCollapsedBoard();
    const restore = () => {
      const w = $("ltCanvasWrap");
      if (w && Math.abs(w.scrollTop - keepScroll) > 1) w.scrollTop = keepScroll;
    };
    restore();
    // One settle pass after the sheet animation (was 3 full refits per tap).
    setTimeout(() => {
      restore();
      layoutCollapsedBoard();
    }, 260);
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
    // Both layouts are wired up front (each handler checks the layout when clicked), so a window
    // resized from laptop to phone size (or back) still has working chat buttons.
    {
      // Desktop: use existing is-chat-min strip via live-tutor setChatMin (already wired).
      // Ensure » toggles rather than only minimizing, then refill the cream board.
      btn.addEventListener(
        "click",
        (e) => {
          if (!isDesktop()) return;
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
    }
    // Phone expand control: chevron only (same expand/minimize language as desktop »/«).
    // Do NOT label this "Chat" — that was a regression; LucidNotes has its own Chat drawer.
    if ($("ltObExpandBtn")) return;
    const ex = document.createElement("button");
    ex.type = "button";
    ex.id = "ltObExpandBtn";
    ex.className = "lt-icon-btn";
    ex.setAttribute("aria-label", "Open chat");
    ex.title = "Open chat";
    ex.innerHTML =
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 12l6-6 6 6M6 19l6-6 6 6"/></svg>'; // opens the chat sheet upward
    ex.addEventListener("click", (e) => {
      e.preventDefault();
      e.stopPropagation();
      if (chatCollapsed) setChatCollapsed(false);
    });
    ex.setAttribute("aria-label", "Open chat");
    ex.title = "Open chat";
    const stage = $("ltBoardStage");
    if (stage) stage.appendChild(ex);
    btn.addEventListener(
      "click",
      (e) => {
        if (isDesktop()) return;
        e.preventDefault();
        e.stopImmediatePropagation();
        setChatCollapsed(!chatCollapsed);
      },
      true
    );
    // Composer tap/focus must NOT expand — type & send while collapsed; only « expands.
    // iOS keyboard: reflow board to visualViewport so the layout does not jump/break.
    // iOS scrolls the page when the composer gets focus (and sometimes again after). The phone layout
    // never needs page scroll, so put it straight back.
    let pinRaf = 0;
    window.addEventListener(
      "scroll",
      () => {
        if (desk || window.scrollY === 0 || pinRaf) return;
        pinRaf = requestAnimationFrame(() => {
          pinRaf = 0;
          if (window.scrollY !== 0) window.scrollTo(0, 0);
        });
      },
      { passive: true }
    );
    let vvRaf = 0;
    let vvLast = "";
    const onVv = () => {
      if (vvRaf) return;
      vvRaf = requestAnimationFrame(() => {
        vvRaf = 0;
        const v = window.visualViewport;
        const k = v ? Math.round(v.height) + "," + Math.round(v.offsetTop) + "," + Math.round(v.width) : "";
        if (k === vvLast) return;
        vvLast = k;
        layoutCollapsedBoard();
      });
    };
    // Re-fit when the dock changes size (fonts arrive, a multi-line question, Quick Check card).
    if (typeof ResizeObserver === "function") {
      let raf = 0;
      const ro = new ResizeObserver(() => {
        if (raf) return;
        raf = requestAnimationFrame(() => {
          raf = 0;
          layoutCollapsedBoard();
        });
      });
      ["ltComposer", "ltMobileTutor", "ltTbar"].forEach((id) => { if ($(id)) ro.observe($(id)); });
      const qcWatch = setInterval(() => {
        if ($("ltQcx")) { ro.observe($("ltQcx")); clearInterval(qcWatch); }
      }, 1000);
    }
    if (document.fonts && document.fonts.ready) document.fonts.ready.then(() => layoutCollapsedBoard());
    if (window.visualViewport) {
      window.visualViewport.addEventListener("resize", onVv);
      window.visualViewport.addEventListener("scroll", onVv);
    }
    document.addEventListener(
      "focusin",
      (e) => {
        if (e.target && (e.target.id === "ltQuestion" || (e.target.closest && e.target.closest("#ltComposer")))) {
          // Keyboard mode only where an on-screen keyboard appears (touch). On a laptop, clicking the
          // composer must not hide the tutor strip and lesson bar.
          const touch = window.matchMedia && window.matchMedia("(pointer: coarse)").matches;
          if (!touch) return;
          document.body.classList.add("lt-ob-kb");
          // The keyboard slides up over ~300ms: settle the layout during and after it.
          [50, 300, 650].forEach((ms) => setTimeout(layoutCollapsedBoard, ms));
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
          document.body.classList.remove("lt-ob-kb");
          layoutCollapsedBoard();
        }, 80);
      },
      true
    );
  }

  function sizeChat() {
    if (desk) return;
    const chatPanel = $("ltChatPanel");
    if (!chatPanel) return;
    if (chatCollapsed) {
      // Docked: composer (+ Quick Check card) under the lesson bar; sized by its content so
      // a late font load or a two-line question can never clip the composer.
      chatPanel.style.removeProperty("top");
      chatPanel.style.setProperty("height", "auto", "important");
      chatPanel.style.setProperty("min-height", "0", "important");
      chatPanel.style.removeProperty("max-height");
      return;
    }
    // Bottom sheet pinned to the visible viewport (keeps the composer above the iOS keyboard / toolbar).
    const vv = window.visualViewport;
    const vh = viewportH();
    const top0 = vv ? vv.offsetTop : 0;
    const nav = document.querySelector(".navbar");
    const navH = nav ? nav.getBoundingClientRect().height : 64;
    const kb = document.body.classList.contains("lt-ob-kb");
    const sheetH = Math.round(kb ? Math.max(220, vh - 12) : Math.min(vh - navH - 24, Math.max(360, vh * 0.72)));
    chatPanel.style.setProperty("top", Math.round(top0 + vh - sheetH) + "px", "important");
    chatPanel.style.setProperty("height", sheetH + "px", "important");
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
    let pitchUnits = PITCH;
    try {
      if (S && S.boardOptions && S.boardOptions.pitch) pitchUnits = S.boardOptions.pitch;
    } catch (_) { /* ignore */ }
    const pitch = pitchUnits * u;
    const pageH = (wpx * PAGE) / 1200;
    // Continue the engine's ruled grid past the page end — same pitch and phase.
    // Engine rules sit at base+100+k*pitch and stop 24 units before the page end.
    const pageTopUnits = wrap.scrollTop / u;
    const pageIdx = Math.round(pageTopUnits / PAGE);
    const base = pageIdx * PAGE - pageTopUnits;
    g.strokeStyle = "rgba(110,130,160,0.18)";
    g.lineWidth = Math.max(0.5, 1.2 * u);
    for (let k = 0; k < 80; k++) {
      const yu = base + 100 + k * pitchUnits;
      const yCss = yu * u - (pageH - 1);
      if (yCss > hpx + 2) break;
      if (yu < base + PAGE - 24) continue;
      if (yCss < -2) continue;
      g.beginPath();
      g.moveTo(30 * u, yCss);
      g.lineTo(wpx - 30 * u, yCss);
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
    const fullH = Math.max(120, Math.round(stage.clientHeight || (wrap.clientWidth * PAGE) / 1200));
    // Fill the stage; later pages scroll inside the wrap on the same continuous paper.
    wrap.style.setProperty("height", fullH + "px", "important");
    wrap.style.setProperty("max-height", fullH + "px", "important");
    wrap.style.overflowX = "hidden";
    wrap.style.overflowY = "auto";
    wrap.classList.add("lt-page-snap");
    if (cv) {
      cv.style.width = "100%";
      cv.style.maxWidth = "100%";
      cv.style.minHeight = "0";
      cv.style.objectFit = "unset";
      cv.style.removeProperty("height");
    }
    if (S && S.engine && typeof S.engine.resize === "function") {
      try {
        S.engine.resize();
      } catch (_) { /* ignore */ }
    }
    paintStageFill();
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
    [60, 300].forEach((ms) =>
      setTimeout(() => {
        if (!heroOn) return;
        fit();
        centerGreeting();
      }, ms)
    );
  }

  function paintStageFill() {
    // The canvas itself fills the stage now (one continuous ruled sheet), so there is no
    // second painted strip under it — that strip was the seam and the mismatched rules.
    clearPaperExt();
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

  function onePageSize(stageW, stageH) {
    const pageByW = (stageW * PAGE) / 1200;
    if (pageByW <= stageH) return { w: stageW, h: pageByW };
    return { w: (stageH * 1200) / PAGE, h: stageH };
  }

  let relayoutTimer = 0;
  let relayoutTimer2 = 0;
  let lastGreetKind = "";
  let greetRedrawTimer = 0;
  /** Fit the board to its current space (laptop or phone), then put Graham's greeting back in place. */
  function relayoutBoard() {
    const was = desk;
    desk = isDesktop();
    const wrap = $("ltCanvasWrap");
    const cls = document.body.classList;
    if (!desk) {
      if (was) {
        // Leaving the laptop layout: drop the fixed laptop sizes so the phone layout can size the board,
        // and switch every part of the tutor to its phone mode (same as a fresh load on a phone).
        if (wrap) ["width", "maxWidth", "height", "maxHeight", "margin"].forEach((k) => { wrap.style[k] = ""; });
        const cp = $("ltChatPanel");
        if (cp) ["top", "height", "min-height", "max-height", "width"].forEach((k) => cp.style.removeProperty(k));
        cls.remove("lt-ob-desk", "lt-qcp-desk", "lt-nb-desk");
        if (cls.contains("lt-nb")) cls.add("lt-nb-mobile");
        lastLayoutSig = "";
        setChatCollapsed(true);
      }
      layoutCollapsedBoard();
    } else {
      if (!was) {
        // Back from the phone layout: drop every size the phone layout pinned (board, sheet, intro).
        const clear = (el, props) => { if (el) props.forEach((k) => el.style.removeProperty(k)); };
        clear($("ltBoardStage"), ["height"]);
        clear($("ltBoardMain"), ["height"]);
        clear(document.querySelector(".lt-board-body"), ["height"]);
        clear($("ltFsRoot"), ["height"]);
        clear($("ltChatPanel"), ["top", "height", "min-height", "max-height"]);
        clear(wrap, ["height", "max-height"]);
        const intro = document.querySelector(".lt-hero");
        if (intro) intro.style.removeProperty("display");
        // Every part of the tutor back to its laptop mode (same as a fresh load on a laptop).
        cls.remove("lt-nb-mobile", "lt-ob-chat-collapsed", "lt-m-sheet");
        cls.add("lt-ob-desk", "lt-qcp-desk");
        if (cls.contains("lt-nb")) cls.add("lt-nb-desk");
        chatCollapsed = false;
        lastLayoutSig = "";
      }
      fit();
      sizeChat();
    }
    if (nb) nb.refresh();
    if (heroOn && S && S.engine) {
      const g = greetLayout();
      placeHero(g);
      // The greeting's shape AND where its words sit: a narrower or taller board moves the words even when
      // the shape stays "stacked", and the pie moves with them, so both must be redrawn together.
      const kind = greetKind(g) + "|" + (g.lines || []).map((l) => Math.round((l.x || 0) / 12) + "," + Math.round((l.y || 0) / 12)).join(";");
      if (lastGreetKind && kind !== lastGreetKind && !(S.history || []).some((m) => m && m.role === "user")) {
        // The greeting changed shape or position (side by side <-> stacked, the chat moved, the board
        // resized): once the window stops changing, show it in the new place all at once (no pen
        // re-writing it mid-resize).
        clearTimeout(greetRedrawTimer);
        greetRedrawTimer = setTimeout(() => {
          if (!heroOn || (S.history || []).some((m) => m && m.role === "user")) return;
          centerGreeting();
        }, 180);
      }
      lastGreetKind = kind;
    }
  }

  function fit() {
    const wrap = $("ltCanvasWrap");
    const stage = $("ltBoardStage");
    const cv = $("ltCanvas");
    if (!wrap || !stage) return;
    if (desk) {
      const stageW = Math.max(1, stage.clientWidth || 800);
      const stageH = Math.max(1, stage.clientHeight || 600);
      // The board fills the stage: one continuous ruled sheet (no painted strip below).
      wrap.style.width = Math.round(stageW) + "px";
      wrap.style.maxWidth = "100%";
      wrap.style.height = Math.max(120, Math.round(stageH)) + "px";
      wrap.style.maxHeight = Math.max(120, Math.round(stageH)) + "px";
      wrap.style.margin = "0 auto";
      wrap.style.overflowX = "hidden";
      wrap.style.overflowY = "auto";
      if (heroOn) wrap.setAttribute("data-hero", "1");
      else wrap.removeAttribute("data-hero");
      if (cv) {
        cv.style.width = "100%";
        cv.style.maxWidth = "100%";
        cv.style.removeProperty("height");
      }
      syncRulePitch();
      if (S && S.engine && typeof S.engine.resize === "function") {
        try { S.engine.resize(); } catch (_) { /* ignore */ }
      } else if (S && S.engine && typeof S.engine.scrub === "function") {
        try { S.engine.scrub(Math.min(1, S.engine.t || 0)); } catch (_) { /* ignore */ }
      }
      paintStageFill();
    } else if (heroOn) {
      wrap.setAttribute("data-hero", "1");
      const fullH = Math.max(120, Math.round(stage.clientHeight || (wrap.clientWidth * PAGE) / 1200));
      wrap.style.setProperty("height", fullH + "px", "important");
      wrap.style.setProperty("max-height", fullH + "px", "important");
      wrap.style.overflowX = "hidden";
      wrap.style.overflowY = "hidden";
      if (S && S.engine && typeof S.engine.resize === "function") {
        try { S.engine.resize(); } catch (_) { /* ignore */ }
      }
      paintStageFill();
    } else {
      // Phone lesson board fills its stage whether the chat sheet is open or not.
      syncRulePitch();
      fillMobileCollapsed();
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
    // Fallback: the student's own question, tidied into a short title that still reads as a phrase
    // ("How does the eye see", "Solve 3x + 7 = 22", "What's a 15% tip on $48.60"). Picking out four
    // "content words" produced titles like "Does Eye See" and "'s 15% Tip On".
    return tidyTitle(question);
  }

  function tidyTitle(question) {
    let q = String(question || "").replace(/\s+/g, " ").trim().replace(/[?!.]+$/, "");
    q = q.replace(/^(hey|hi|ok|okay|so)[,!]?\s+/i, "")
      .replace(/^(can|could|would) you (please )?(help me )?(explain|teach me|tell me|show me)( about| how)?\s+/i, (m) => (/how\s*$/i.test(m) ? "how " : ""))
      .replace(/^(please )?(explain|teach me|tell me about|help me (with|understand))\s+/i, "")
      .trim();
    if (q.length < 3) return null;
    if (q.length > 42) {
      q = q.slice(0, 43).replace(/\s+\S*$/, ""); // whole words only
      for (let k = 0; k < 3; k++) q = q.replace(/\s+(and|or|of|on|to|the|a|an|in|for|with|from|vs|by|its|their|his|her|is|are|was|were|that|which)$/i, "");
    }
    return q.charAt(0).toUpperCase() + q.slice(1);
  }

  function courseFamily(label) {
    return String(label || "")
      .split("·")[0]
      .trim()
      .toLowerCase();
  }

  function labelScore(label) {
    const s = String(label || "").trim();
    if (!s || s === "New subject" || s === "New lesson" || s === "Lessons") return 0;
    return (s.indexOf("·") >= 0 ? 100 : 0) + Math.min(80, s.length);
  }

  // A subject the student picked on purpose (tapped it, or made a new one) is kept for this lesson.
  let pinnedCourse = false;

  // The lesson's topic ("Anatomy · Neurons") titles its notebook. Subjects are the student's own folders:
  // a lesson joins one only when started there, moved there, or when its topic is plainly that subject.
  let lessonTopic = "";

  function noteLessonTopic(question, step) {
    const label = inferCourseLabel(question, step);
    if (!label) return;
    if (labelScore(label) >= labelScore(lessonTopic)) lessonTopic = label;
    if (!pinnedCourse && !activeCourseId) {
      const fam = courseFamily(label);
      const match = loadCourses().find((c) => c && labelScore(c.label) > 0 && courseFamily(c.label) === fam);
      if (match) {
        activeCourseId = match.id;
        try { localStorage.setItem(LS_ACTIVE, match.id); } catch (_) { /* ignore */ }
        setCourseLabel(match.label, false);
        scheduleSync();
      }
    }
    if (nb) nb.refresh();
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
      if (lib && !lib.hidden) closeLibrary();
      else openLibrary(activeCourseId && loadCourses().some((c) => c.id === activeCourseId)
        ? { name: "subject", courseId: activeCourseId } : { name: "home", courseId: null });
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
    else setCourseLabel("Lessons", true);
  }

  /** A new lesson starts without a subject; the first question names it (or the student picks one). */
  function clearLessonSubject() {
    pinnedCourse = false;
    activeCourseId = null;
    try {
      localStorage.setItem(LS_ACTIVE, "");
    } catch (_) { /* ignore */ }
    setCourseLabel("Lessons", true);
    lessonTopic = "";
  }

  // ---------- Library: lessons work like chats, subjects like projects ----------
  // One full-height panel over the chat with a single scroll area (no nested scrollers).
  let lib = null;
  let libView = { name: "home", courseId: null };
  let libOpenMenu = null; // { lesson | course, mode: "menu" | "rename" | "move" }
  let libDialog = null; // { kind: "lesson" | "course" | "forever-lesson" | "forever-course" | "empty", id }
  let libToastTimer = 0;
  const LIB_ICON = {
    back: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M15 6l-6 6 6 6"/></svg>',
    plus: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M12 5v14M5 12h14"/></svg>',
    more: '<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><circle cx="5" cy="12" r="1.8"/><circle cx="12" cy="12" r="1.8"/><circle cx="19" cy="12" r="1.8"/></svg>',
    folder: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/></svg>',
    chat: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 12a8 8 0 0 1-11.6 7.1L4 20l1.1-4.4A8 8 0 1 1 21 12z"/></svg>',
    next: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M9 6l6 6-6 6"/></svg>',
    trash: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13M10 11v6M14 11v6"/></svg>',
  };

  // Subject = the LucidPie pie on a rounded tile (like the original subject list).
  // Each subject picks its tile color (⋯ › Color). New subjects take the next color so they differ.
  // Pastels picked to stay easy to tell apart (every pair at least ~13 CIEDE2000; the first pastels were 5.7).
  const SUBJECT_COLORS = [
    { id: "none", name: "None", bg: "#FFFFFF" },
    { id: "red", name: "Red", bg: "#F9B4AE" },
    { id: "orange", name: "Orange", bg: "#FDD0A8" },
    { id: "yellow", name: "Yellow", bg: "#F6E7A1" },
    { id: "green", name: "Green", bg: "#B6E2B0" },
    { id: "teal", name: "Teal", bg: "#A9E0DC" },
    { id: "blue", name: "Blue", bg: "#B4D3F7" },
    { id: "purple", name: "Purple", bg: "#CDC3F7" },
    { id: "pink", name: "Pink", bg: "#F9BCDB" },
    { id: "gray", name: "Gray", bg: "#D0CBC5" },
  ];

  // Colors saved before the palette change.
  const OLD_COLOR = { mint: "teal", peach: "orange", butter: "yellow", sky: "blue", lavender: "purple", rose: "pink", sage: "green", sand: "gray" };
  const colorId = (c) => {
    const id = c && c.color ? OLD_COLOR[c.color] || c.color : "teal";
    return SUBJECT_COLORS.some((x) => x.id === id) ? id : "teal";
  };

  function subjectBg(c) {
    const id = colorId(c);
    return SUBJECT_COLORS.find((x) => x.id === id).bg;
  }
  function nextSubjectColor() {
    const used = loadCourses().map((c) => colorId(c));
    const colors = SUBJECT_COLORS.filter((x) => x.id !== "none");
    const free = colors.find((x) => used.indexOf(x.id) < 0);
    return (free || colors[used.length % colors.length]).id;
  }
  // A chosen colour shows in both themes (inline !important beats the dark theme's plain tile colour).
  const pieStyle = (id, bg) => (id === "none" ? "" : ' style="background:' + bg + ' !important"');
  const libPie = (c) => '<span class="lt-lib-pie' + (colorId(c) === "none" ? " is-none" : "") + '"' + pieStyle(colorId(c), subjectBg(c)) + '><img src="' + LOGO + '" alt="" width="20" height="20" decoding="async"></span>';
  const LIB_PIE = libPie(null);

  function libLessons(courseId) {
    return (serverSessions || [])
      .filter((x) => x && x.id && /^lt_/.test(String(x.id)))
      .filter((x) => courseId === undefined || (x.course_id || null) === courseId)
      .slice()
      .sort((a, b) => String(b.updated_at || "").localeCompare(String(a.updated_at || "")));
  }

  function libGroup(iso) {
    const t = Date.parse(iso || "");
    if (!t) return "Older";
    const d0 = new Date(); d0.setHours(0, 0, 0, 0);
    const day = 86400000;
    if (t >= d0.getTime()) return "Today";
    if (t >= d0.getTime() - day) return "Yesterday";
    if (t >= d0.getTime() - 7 * day) return "Previous 7 days";
    if (t >= d0.getTime() - 30 * day) return "Previous 30 days";
    return "Older";
  }

  function libCourseName(cid) {
    const c = loadCourses().find((x) => x.id === cid);
    return c ? c.label : "";
  }

  function libLessonRow(x, showSubject) {
    const cur = S && x.id === S.tutorSessionId;
    const m = libOpenMenu && libOpenMenu.lesson === x.id ? libOpenMenu.mode : null;
    const meta = cur ? "Open now" : [showSubject ? libCourseName(x.course_id) : "", relTime(x.updated_at)].filter(Boolean).join(" · ");
    let html = '<div class="lt-lib-row' + (cur ? " is-cur" : "") + (m ? " is-menu" : "") + '" data-lesson="' + esc(x.id) + '">';
    if (m === "rename") {
      html += '<form class="lt-lib-edit" data-act="rename-save"><input name="t" maxlength="80" value="' + esc(x.title || "") +
        '" aria-label="Lesson name"><button type="submit">Save</button><button type="button" data-act="menu-close">Cancel</button></form>';
    } else {
      html += '<button type="button" class="lt-lib-open" data-act="open">' + LIB_ICON.chat + '<span><b>' + esc(x.title || "Lesson") +
        "</b><small>" + esc(meta) + '</small></span></button><button type="button" class="lt-lib-more" data-act="menu" aria-label="Lesson options">' +
        LIB_ICON.more + "</button>";
    }
    html += "</div>";
    if (m === "menu") {
      html += '<div class="lt-lib-menu" data-lesson="' + esc(x.id) + '"><button type="button" data-act="rename">Rename</button>' +
        '<button type="button" data-act="move">Move to subject</button><button type="button" class="is-danger" data-act="delete">Delete</button></div>';
    } else if (m === "move") {
      const opts = loadCourses()
        .filter((c) => c.id !== x.course_id)
        .map((c) => '<button type="button" data-act="move-to" data-course="' + esc(c.id) + '">' + libPie(c) + "<span>" + esc(c.label) + "</span></button>")
        .join("");
      html += '<div class="lt-lib-menu is-move" data-lesson="' + esc(x.id) + '"><small>Move to</small>' + opts +
        (x.course_id ? '<button type="button" data-act="move-to" data-course="">No subject</button>' : "") +
        '<button type="button" data-act="menu-close">Cancel</button></div>';
    }
    return html;
  }

  function libLessonList(list, showSubject, grouped) {
    if (!list.length) return "";
    if (!grouped) return list.map((x) => libLessonRow(x, showSubject)).join("");
    let out = "";
    let last = null;
    list.forEach((x) => {
      const g = libGroup(x.updated_at);
      if (g !== last) {
        out += '<div class="lt-lib-group">' + esc(g) + "</div>";
        last = g;
      }
      out += libLessonRow(x, showSubject);
    });
    return out;
  }

  function libDialogHtml() {
    if (!libDialog) return "";
    const d = libDialog;
    if (d.kind === "course-edit") {
      const cur = SUBJECT_COLORS.find((x) => x.id === d.color) || SUBJECT_COLORS[0];
      return '<div class="lt-lib-scrim" data-act="dialog-cancel"></div>' +
        '<form class="lt-lib-dialog lt-lib-editdlg" data-act="course-edit-save" role="dialog" aria-modal="true" aria-labelledby="ltLibDlgT">' +
        '<h3 id="ltLibDlgT">' + (d.id ? "Edit subject" : "New subject") + "</h3>" +
        '<div class="lt-lib-preview" aria-hidden="true"><span class="lt-lib-pie' + (cur.id === "none" ? " is-none" : "") + '"' + pieStyle(cur.id, cur.bg) + '><img src="' + LOGO +
        '" alt="" width="22" height="22"></span><b>' + esc(d.name || "Subject name") + "</b></div>" +
        '<label class="lt-lib-field"><span>Name</span><input name="t" maxlength="60" required value="' + esc(d.name || "") +
        '" placeholder="e.g. Biology 101" autocomplete="off"></label>' +
        '<div class="lt-lib-field"><span id="ltLibColorL">Color</span><div class="lt-lib-swatches" role="radiogroup" aria-labelledby="ltLibColorL">' +
        SUBJECT_COLORS.map((x) => '<button type="button" class="lt-lib-swatchbtn' + (x.id === cur.id ? " is-on" : "") + '" role="radio" aria-checked="' +
          (x.id === cur.id) + '" aria-label="' + x.name + '" title="' + x.name + '" data-act="edit-color" data-color="' + x.id +
          '"><span class="' + (x.id === "none" ? "is-none" : "") + '" style="background:' + x.bg + '"></span><small>' + x.name + "</small></button>").join("") +
        "</div></div>" +
        '<div class="lt-lib-dlg-btns"><button type="button" data-act="dialog-cancel">Cancel</button><button type="submit" class="is-primary">' +
        (d.id ? "Save" : "Create subject") + "</button></div></form>";
    }
    let title = "";
    let text = "";
    let extra = "";
    let ok = "Delete";
    const days = (serverTrash && serverTrash.days) || 30;
    if (d.kind === "lesson") {
      const x = (serverSessions || []).find((y) => y.id === d.id) || {};
      title = "Delete lesson?";
      text = "“" + esc(x.title || "This lesson") + "” moves to Recently deleted. You can restore it for " + days + " days.";
    } else if (d.kind === "course") {
      const c = loadCourses().find((y) => y.id === d.id) || {};
      const n = libLessons(d.id).length;
      title = "Delete subject “" + esc(c.label || "") + "”?";
      text = "It moves to Recently deleted. You can restore it for " + days + " days.";
      if (n) {
        extra = '<fieldset class="lt-lib-choice"><legend>Its ' + n + (n === 1 ? " lesson" : " lessons") + "</legend>" +
          '<label><input type="radio" name="ltLibWith" value="keep"' + (d.withLessons ? "" : " checked") + "> Keep " + (n === 1 ? "it" : "them") +
          " in my lesson list</label>" +
          '<label><input type="radio" name="ltLibWith" value="delete"' + (d.withLessons ? " checked" : "") + "> Delete " + (n === 1 ? "it" : "them") +
          " too</label></fieldset>";
      }
      ok = "Delete subject";
    } else if (d.kind === "forever-lesson" || d.kind === "forever-course") {
      const list = d.kind === "forever-lesson" ? (serverTrash.sessions || []) : (serverTrash.courses || []);
      const x = list.find((y) => y.id === d.id) || {};
      title = "Delete forever?";
      text = "“" + esc(x.title || x.label || "This item") + "” will be permanently deleted" +
        (d.kind === "forever-course" && x.lessons ? ", along with " + x.lessons + (x.lessons === 1 ? " lesson" : " lessons") + " deleted with it" : "") +
        ". This can’t be undone.";
      ok = "Delete forever";
    } else if (d.kind === "empty") {
      title = "Empty Recently deleted?";
      text = "Everything in Recently deleted will be permanently deleted. This can’t be undone.";
      ok = "Empty";
    }
    return '<div class="lt-lib-scrim" data-act="dialog-cancel"></div><div class="lt-lib-dialog" role="alertdialog" aria-modal="true" aria-labelledby="ltLibDlgT" aria-describedby="ltLibDlgD">' +
      '<h3 id="ltLibDlgT">' + title + '</h3><p id="ltLibDlgD">' + text + "</p>" + extra +
      '<div class="lt-lib-dlg-btns"><button type="button" data-act="dialog-cancel">Cancel</button><button type="button" class="is-danger" data-act="dialog-ok">' +
      ok + "</button></div></div>";
  }

  /** Bottom toast with Undo (like Gmail / Notion), announced to screen readers. */
  function libToast(text, undo) {
    let t = $("ltLibToast");
    if (!t) {
      t = document.createElement("div");
      t.id = "ltLibToast";
      t.className = "lt-lib-toast";
      t.setAttribute("role", "status");
      t.setAttribute("aria-live", "polite");
      document.body.appendChild(t);
    }
    clearTimeout(libToastTimer);
    t.innerHTML = "<span>" + esc(text) + "</span>" + (undo ? '<button type="button">Undo</button>' : "");
    t.hidden = false;
    t.classList.add("is-on");
    const b = t.querySelector("button");
    if (b) {
      b.addEventListener("click", async () => {
        t.classList.remove("is-on");
        t.hidden = true;
        clearTimeout(libToastTimer);
        try { await undo(); } catch (_) { libToast("Couldn’t undo that"); }
      }, { once: true });
    }
    libToastTimer = setTimeout(() => { t.classList.remove("is-on"); t.hidden = true; }, undo ? 8000 : 4000);
  }

  /** Server state is the truth after any delete / restore: lessons, Recently deleted, subjects. */
  function applyLibState(state) {
    if (!state) return;
    if (Array.isArray(state.sessions)) serverSessions = state.sessions;
    if (state.trash) serverTrash = state.trash;
    if (Array.isArray(state.courses)) {
      hydrating = true;
      saveCourses(state.courses);
      hydrating = false;
    }
    if (activeCourseId && !loadCourses().some((c) => c.id === activeCourseId)) {
      activeCourseId = null;
      pinnedCourse = false;
      try { localStorage.setItem(LS_ACTIVE, ""); } catch (_) { /* ignore */ }
      setCourseLabel("Lessons", true);
    }
    if (S && S.tutorSessionId) {
      const cur = serverSessions.find((x) => x.id === S.tutorSessionId);
      if (cur && (cur.course_id || null) !== (activeCourseId || null) && cur.course_id) {
        activeCourseId = cur.course_id;
        pinnedCourse = true;
        const c = loadCourses().find((y) => y.id === cur.course_id);
        if (c) setCourseLabel(c.label, false);
      }
    }
    if (nb) nb.refresh();
    writeBootCache();
    if (lib && !lib.hidden) renderLibrary();
  }

  async function libApi(method, url, body) {
    const res = await fetch(url, { method: method, headers: authHeaders(), body: body ? JSON.stringify(body) : undefined });
    if (!res.ok) throw new Error(String(res.status));
    return res.json().catch(() => ({}));
  }

  async function refreshLibState() {
    const res = await fetch("/api/live-tutor/state", { headers: { Authorization: "Bearer " + getToken() } });
    if (res.ok) applyLibState(await res.json());
  }

  function leaveDeletedLesson(id) {
    if (S && id && id === S.tutorSessionId) {
      const nc = $("ltNewChat");
      if (nc) nc.click();
      else freshStart();
    }
  }

  async function doDelete(d) {
    if (d.kind === "lesson") {
      const x = (serverSessions || []).find((y) => y.id === d.id) || {};
      await libApi("DELETE", "/api/live-tutor/sessions/" + encodeURIComponent(d.id));
      leaveDeletedLesson(d.id);
      await refreshLibState();
      libToast("“" + (x.title || "Lesson") + "” deleted", async () => {
        await libApi("POST", "/api/live-tutor/sessions/" + encodeURIComponent(d.id) + "/restore");
        await refreshLibState();
        libToast("Lesson restored");
      });
    } else if (d.kind === "course") {
      const c = loadCourses().find((y) => y.id === d.id) || {};
      const out = await libApi("POST", "/api/live-tutor/courses/" + encodeURIComponent(d.id) + "/delete", { lessons: d.withLessons ? "delete" : "keep" });
      if (d.withLessons && S && S.tutorSessionId && libLessons(d.id).some((x) => x.id === S.tutorSessionId)) leaveDeletedLesson(S.tutorSessionId);
      libView = { name: "home", courseId: null };
      applyLibState(out.state);
      libToast("Subject “" + (c.label || "") + "” deleted", async () => {
        const back = await libApi("POST", "/api/live-tutor/courses/" + encodeURIComponent(d.id) + "/restore");
        applyLibState(back.state);
        libToast("Subject restored");
      });
    } else if (d.kind === "forever-lesson") {
      await libApi("DELETE", "/api/live-tutor/sessions/" + encodeURIComponent(d.id) + "?permanent=1");
      await refreshLibState();
      libToast("Deleted forever");
    } else if (d.kind === "forever-course") {
      const out = await libApi("DELETE", "/api/live-tutor/courses/" + encodeURIComponent(d.id));
      applyLibState(out.state);
      libToast("Deleted forever");
    } else if (d.kind === "empty") {
      const out = await libApi("POST", "/api/live-tutor/trash/empty");
      applyLibState(out.state);
      libToast("Recently deleted emptied");
    }
  }

  /** A subject's ⋯ menu (Color, Rename, Learning style, Delete), from its page or its row in the list. */
  function courseMenuHtml(c, m) {
    if (m !== "course-menu") return "";
    return '<div class="lt-lib-menu" data-course="' + esc(c.id) + '"><button type="button" data-act="course-edit">Edit subject</button>' +
      '<button type="button" data-act="course-style">Learning style</button>' +
      '<button type="button" class="is-danger" data-act="course-delete">Delete subject</button></div>';
  }


  function renderLibrary() {
    if (!lib) return;
    const courses = loadCourses();
    let head = "";
    let body = "";
    if (libView.name === "subject") {
      const c = courses.find((x) => x.id === libView.courseId);
      if (!c) {
        libView = { name: "home", courseId: null };
        return renderLibrary();
      }
      const m = libOpenMenu && libOpenMenu.course === c.id ? libOpenMenu.mode : null;
      head =
        '<button type="button" class="lt-lib-x" data-act="home" aria-label="All lessons">' + LIB_ICON.back + "</button>" +
        '<button type="button" class="lt-lib-tile" data-act="course-edit" aria-label="Edit ' + esc(c.label) + '">' + libPie(c) + "</button>" +
        '<b class="lt-lib-title"><span>' + esc(c.label) + "</span></b>" +
        '<button type="button" class="lt-lib-more" data-act="course-menu" aria-label="Subject options">' + LIB_ICON.more + "</button>";
      body += courseMenuHtml(c, m);
      const list = libLessons(c.id);
      body += '<button type="button" class="lt-lib-new" data-act="new-in">' + LIB_ICON.plus + "<span>New lesson in " + esc(c.label) + "</span></button>";
      body += list.length
        ? '<div class="lt-lib-sec">Lessons</div>' + libLessonList(list, false, true)
        : '<p class="lt-lib-empty">No lessons in ' + esc(c.label) + " yet. Start one above, or move a lesson here from its ⋯ menu.</p>";
    } else if (libView.name === "trash") {
      const t = serverTrash || { days: 30, sessions: [], courses: [] };
      head = '<button type="button" class="lt-lib-x" data-act="home" aria-label="All lessons">' + LIB_ICON.back +
        '</button><b class="lt-lib-title">' + LIB_ICON.trash + "<span>Recently deleted</span></b>";
      const n = (t.sessions || []).length + (t.courses || []).length;
      body += '<p class="lt-lib-note">Deleted lessons and subjects stay here for ' + (t.days || 30) +
        " days, then they are removed for good.</p>";
      if (!n) body += '<p class="lt-lib-empty">Nothing here.</p>';
      (t.courses || []).forEach((c) => {
        body += '<div class="lt-lib-trow" data-course="' + esc(c.id) + '">' + libPie(c) + "<span><b>" + esc(c.label || "Subject") + "</b><small>Subject" +
          (c.lessons ? " · with " + c.lessons + (c.lessons === 1 ? " lesson" : " lessons") : "") + " · deleted " + esc(relTime(c.deleted_at)) +
          '</small></span><button type="button" class="lt-lib-tbtn" data-act="restore-course">Restore</button>' +
          '<button type="button" class="lt-lib-tbtn is-danger" data-act="forever-course" aria-label="Delete forever">' + LIB_ICON.trash + "</button></div>";
      });
      (t.sessions || []).filter((x) => !x.deleted_with).forEach((x) => {
        body += '<div class="lt-lib-trow" data-lesson="' + esc(x.id) + '">' + '<span class="lt-lib-tico">' + LIB_ICON.chat + "</span><span><b>" +
          esc(x.title || "Lesson") + "</b><small>Lesson · deleted " + esc(relTime(x.deleted_at)) +
          '</small></span><button type="button" class="lt-lib-tbtn" data-act="restore-lesson">Restore</button>' +
          '<button type="button" class="lt-lib-tbtn is-danger" data-act="forever-lesson" aria-label="Delete forever">' + LIB_ICON.trash + "</button></div>";
      });
      if (n) body += '<button type="button" class="lt-lib-addsub is-danger" data-act="empty-trash">' + LIB_ICON.trash + "<span>Empty Recently deleted</span></button>";
    } else {
      head = '<button type="button" class="lt-lib-x" data-act="close" aria-label="Back to chat">' + LIB_ICON.back +
        '</button><b class="lt-lib-title">' + LIB_PIE + '<span>Lessons</span></b><span class="lt-lib-hint">Everything auto-saves</span>';
      // Each "new" button heads its own section: New subject under Subjects, New lesson under Lessons.
      body += '<div class="lt-lib-sec">Subjects</div>';
      body += '<button type="button" class="lt-lib-addsub" data-act="new-subject">' + LIB_ICON.plus + "<span>New subject</span></button>";
      body += courses
        .map((c) => {
          const n = libLessons(c.id).length;
          const m = libOpenMenu && libOpenMenu.course === c.id ? libOpenMenu.mode : null;
          return '<div class="lt-lib-srow' + (m ? " is-menu" : "") + '" data-course="' + esc(c.id) + '">' +
            '<button type="button" class="lt-lib-more" data-act="course-menu" aria-label="Options for ' + esc(c.label) + '">' + LIB_ICON.more + "</button>" +
            '<button type="button" class="lt-lib-tile" data-act="course-edit" aria-label="Edit ' + esc(c.label) + '" title="Edit subject">' + libPie(c) + "</button>" +
            '<button type="button" class="lt-lib-subj' + (c.id === activeCourseId ? " is-cur" : "") + '" data-act="subject" data-course="' +
            esc(c.id) + '"><span><b>' + esc(c.label) + "</b><small>" + n + (n === 1 ? " lesson" : " lessons") +
            "</small></span>" + LIB_ICON.next + "</button></div>" +
            courseMenuHtml(c, m);
        })
        .join("");
      const all = libLessons(undefined);
      body += '<div class="lt-lib-sec">Lessons</div>';
      body += '<button type="button" class="lt-lib-new" data-act="new">' + LIB_ICON.plus + "<span>New lesson</span></button>";
      body += all.length ? libLessonList(all, true, true) : '<p class="lt-lib-empty">Your lessons show up here so you can go back to them.</p>';
      const tn = ((serverTrash && serverTrash.sessions) || []).filter((x) => !x.deleted_with).length + ((serverTrash && serverTrash.courses) || []).length;
      body += '<button type="button" class="lt-lib-trash" data-act="trash">' + LIB_ICON.trash + "<span>Recently deleted</span>" +
        (tn ? '<small>' + tn + "</small>" : "") + "</button>";
    }
    // Re-rendering must not move the list: keep the scroll position unless the view changed.
    const prevBody = $("ltLibBody");
    const viewKey = libView.name + ":" + (libView.courseId || "");
    const keepTop = prevBody && lib.dataset.view === viewKey ? prevBody.scrollTop : 0;
    lib.dataset.view = viewKey;
    lib.innerHTML = '<div class="lt-lib-head">' + head + '</div><div class="lt-lib-body" id="ltLibBody">' + body + "</div>" + libDialogHtml();
    const nextBody = $("ltLibBody");
    if (nextBody) nextBody.scrollTop = keepTop;
    // An opened menu stays in view by scrolling the list only (never the page or the chat).
    const openMenu = lib.querySelector(".lt-lib-body .lt-lib-menu");
    if (openMenu && nextBody) {
      const mb = openMenu.getBoundingClientRect();
      const bb = nextBody.getBoundingClientRect();
      if (mb.bottom > bb.bottom - 8) nextBody.scrollTop += mb.bottom - bb.bottom + 8;
    }
    const dlgInput = lib.querySelector(".lt-lib-editdlg input");
    if (dlgInput) {
      dlgInput.addEventListener("input", () => {
        if (libDialog) libDialog.name = dlgInput.value;
        const pb = lib.querySelector(".lt-lib-preview b");
        if (pb) pb.textContent = dlgInput.value.trim() || "Subject name";
      });
      setTimeout(() => { try { dlgInput.focus(); dlgInput.select(); } catch (_) { /* ignore */ } }, 0);
      return;
    }
    const dlgBtn = lib.querySelector(".lt-lib-dialog [data-act=dialog-cancel]");
    if (dlgBtn) {
      setTimeout(() => { try { dlgBtn.focus(); } catch (_) { /* ignore */ } }, 0);
      return;
    }
    const input = lib.querySelector(".lt-lib-edit input");
    if (input) setTimeout(() => { try { input.focus(); input.select(); } catch (_) { /* ignore */ } }, 0);
  }

  function mountLibrary() {
    if (lib) return lib;
    const inner = $("ltChatInner") || ($("ltChatPanel") && $("ltChatPanel").firstElementChild);
    if (!inner) return null;
    inner.classList.add("lt-lib-host");
    lib = document.createElement("section");
    lib.className = "lt-lib";
    lib.id = "ltLib";
    lib.hidden = true;
    lib.setAttribute("aria-label", "Lessons and subjects");
    inner.appendChild(lib);
    lib.addEventListener("click", onLibClick);
    lib.addEventListener("submit", onLibSubmit);
    lib.addEventListener("keydown", (e) => {
      if (e.key === "Escape") {
        e.stopPropagation();
        if (libDialog) { libDialog = null; renderLibrary(); } else if (libOpenMenu) { libOpenMenu = null; renderLibrary(); } else closeLibrary();
      }
    });
    return lib;
  }

  function openLibrary(view) {
    if (!mountLibrary()) return;
    libView = view || { name: "home", courseId: null };
    libOpenMenu = null;
    libDialog = null;
    closeCourseDrawer();
    // Leave the composer (and the phone keyboard layout) before the library takes the chat area.
    try {
      if (document.activeElement && document.activeElement.id === "ltQuestion") document.activeElement.blur();
    } catch (_) { /* ignore */ }
    document.body.classList.remove("lt-ob-kb");
    renderLibrary();
    lib.hidden = false;
    document.body.classList.add("lt-lib-on");
    pillOpen(true);
    if (!isDesktop() && chatCollapsed) {
      try { setChatCollapsed(false); } catch (_) { /* ignore */ }
    }
    const body = $("ltLibBody");
    if (body) body.scrollTop = 0;
  }

  function closeLibrary() {
    if (!lib || lib.hidden) return;
    lib.hidden = true;
    libOpenMenu = null;
    document.body.classList.remove("lt-lib-on");
    pillOpen(false);
  }

  /** Start a new lesson that belongs to a subject (like a new chat inside a project). */
  function startLessonIn(courseId) {
    const nc = $("ltNewChat");
    if (nc) nc.click();
    else freshStart();
    const c = loadCourses().find((x) => x.id === courseId);
    if (!c) return;
    activeCourseId = c.id;
    pinnedCourse = true;
    try { localStorage.setItem(LS_ACTIVE, c.id); } catch (_) { /* ignore */ }
    setCourseLabel(c.label, false);
    scheduleSync();
    if (nb) nb.refresh();
  }

  async function libPatch(id, body) {
    const res = await fetch("/api/live-tutor/sessions/" + encodeURIComponent(id), { method: "PATCH", headers: authHeaders(), body: JSON.stringify(body) });
    if (!res.ok) throw new Error("save failed");
    const out = ((await res.json()) || {}).session;
    if (out) serverSessions = (serverSessions || []).map((x) => (x.id === id ? Object.assign({}, x, out) : x));
    writeBootCache();
    return out;
  }

  async function moveLessonTo(lessonId, target) {
    try {
      await libPatch(lessonId, { course_id: target });
      if (S && lessonId === S.tutorSessionId) {
        activeCourseId = target;
        pinnedCourse = !!target;
        try { localStorage.setItem(LS_ACTIVE, target || ""); } catch (_) { /* ignore */ }
        setCourseLabel(target ? libCourseName(target) : "Lessons", !target);
        if (nb) nb.refresh();
        writeBootCache();
      }
      libStatus(target ? "Moved to " + libCourseName(target) : "Removed from its subject");
      return true;
    } catch (_) { libStatus("Couldn't move that lesson"); return false; }
  }

  /** What the app top bar shows: "Subject / Lesson title". */
  function currentLesson() {
    const id = (S && S.tutorSessionId) || null;
    const asked = (S && S.history || []).some((m) => m && m.role === "user");
    const saved = id ? (serverSessions || []).find((x) => x.id === id) : null;
    const c = activeCourseId ? loadCourses().find((x) => x.id === activeCourseId) : null;
    return {
      id: saved ? id : null,
      title: saved && saved.title ? saved.title : (asked ? lessonTitle() : "New lesson"),
      courseId: c ? c.id : null,
      courseLabel: c ? c.label : "",
      courseColor: c ? c.color : null,
    };
  }

  function libStatus(text) {
    if (api && api.setStatus) api.setStatus(text);
  }

  async function onLibClick(e) {
    const b = e.target.closest("[data-act]");
    if (!b || !lib.contains(b) || b.tagName === "FORM") return;
    const act = b.getAttribute("data-act");
    const row = b.closest("[data-lesson]");
    const lessonId = row ? row.getAttribute("data-lesson") : null;
    const holder = b.closest("[data-course]");
    const courseId = (holder && holder.getAttribute("data-course")) || libView.courseId;
    switch (act) {
      case "close": closeLibrary(); return;
      case "home": libView = { name: "home", courseId: null }; libOpenMenu = null; renderLibrary(); return;
      case "subject": libView = { name: "subject", courseId: b.getAttribute("data-course") }; libOpenMenu = null; renderLibrary(); return;
      case "new": closeLibrary(); { const nc = $("ltNewChat"); if (nc) nc.click(); else freshStart(); } return;
      case "new-in": closeLibrary(); startLessonIn(courseId); return;
      case "open":
        closeLibrary();
        if (S && lessonId === S.tutorSessionId) return;
        openLesson(lessonId);
        return;
      case "menu":
        libOpenMenu = libOpenMenu && libOpenMenu.lesson === lessonId ? null : { lesson: lessonId, mode: "menu" };
        renderLibrary(); return;
      case "menu-close": libOpenMenu = null; renderLibrary(); return;
      case "rename": case "move":
        libOpenMenu = { lesson: lessonId, mode: act }; renderLibrary(); return;
      case "delete":
        libOpenMenu = null; libDialog = { kind: "lesson", id: lessonId }; renderLibrary(); return;
      case "move-to": {
        await moveLessonTo(lessonId, b.getAttribute("data-course") || null);
        libOpenMenu = null; renderLibrary(); return;
      }
      case "new-subject":
        libOpenMenu = null;
        libDialog = { kind: "course-edit", id: null, name: "", color: nextSubjectColor() };
        renderLibrary(); return;
      case "course-edit": {
        const c = loadCourses().find((x) => x.id === courseId);
        if (!c) return;
        libOpenMenu = null;
        libDialog = { kind: "course-edit", id: c.id, name: c.label, color: colorId(c) };
        renderLibrary(); return;
      }
      case "edit-color": {
        // Pick a color in the Edit subject dialog: update it in place (keeps what was typed).
        if (!libDialog) return;
        libDialog.color = b.getAttribute("data-color");
        lib.querySelectorAll(".lt-lib-swatchbtn").forEach((x) => {
          const on = x === b;
          x.classList.toggle("is-on", on);
          x.setAttribute("aria-checked", on ? "true" : "false");
        });
        const pv = lib.querySelector(".lt-lib-preview .lt-lib-pie");
        if (pv) {
          const bg = (SUBJECT_COLORS.find((x) => x.id === libDialog.color) || SUBJECT_COLORS[0]).bg;
          if (libDialog.color === "none") pv.style.removeProperty("background");
          else pv.style.setProperty("background", bg, "important");
          pv.classList.toggle("is-none", libDialog.color === "none");
        }
        return;
      }
      case "course-menu":
        libOpenMenu = libOpenMenu && libOpenMenu.course === courseId ? null : { course: courseId, mode: "course-menu" };
        renderLibrary(); return;
      case "course-style": closeLibrary(); maybeStyleCheck(courseId, true); return;
      case "course-delete":
        libOpenMenu = null;
        libDialog = { kind: "course", id: courseId, withLessons: false };
        renderLibrary(); return;
      case "trash": libView = { name: "trash", courseId: null }; libOpenMenu = null; renderLibrary(); refreshLibState().catch(() => {}); return;
      case "restore-lesson": {
        const id = b.closest("[data-lesson]").getAttribute("data-lesson");
        try {
          await libApi("POST", "/api/live-tutor/sessions/" + encodeURIComponent(id) + "/restore");
          await refreshLibState();
          libToast("Lesson restored");
        } catch (_) { libToast("Couldn’t restore that lesson"); }
        return;
      }
      case "restore-course": {
        const id = b.closest("[data-course]").getAttribute("data-course");
        try {
          const out = await libApi("POST", "/api/live-tutor/courses/" + encodeURIComponent(id) + "/restore");
          applyLibState(out.state);
          libToast("Subject restored");
        } catch (_) { libToast("Couldn’t restore that subject"); }
        return;
      }
      case "forever-lesson":
        libDialog = { kind: "forever-lesson", id: b.closest("[data-lesson]").getAttribute("data-lesson") }; renderLibrary(); return;
      case "forever-course":
        libDialog = { kind: "forever-course", id: b.closest("[data-course]").getAttribute("data-course") }; renderLibrary(); return;
      case "empty-trash": libDialog = { kind: "empty" }; renderLibrary(); return;
      case "dialog-cancel": libDialog = null; renderLibrary(); return;
      case "dialog-ok": {
        const d = libDialog;
        if (!d) return;
        const radio = lib.querySelector("input[name=ltLibWith]:checked");
        if (radio) d.withLessons = radio.value === "delete";
        b.disabled = true;
        libDialog = null;
        try { await doDelete(d); } catch (_) { libToast("Couldn’t delete that. Check your connection and try again."); }
        renderLibrary();
        return;
      }
      default:
    }
  }

  async function onLibSubmit(e) {
    const form = e.target.closest("form[data-act]");
    if (!form) return;
    e.preventDefault();
    const act = form.getAttribute("data-act");
    const val = ((form.querySelector("input") || {}).value || "").trim();
    if (!val) return;
    if (act === "rename-save") {
      const id = (form.closest("[data-lesson]") || {}).getAttribute && form.closest("[data-lesson]").getAttribute("data-lesson");
      try { await libPatch(id, { title: val }); } catch (_) { libStatus("Couldn't rename that lesson"); }
    } else if (act === "course-edit-save") {
      const d = libDialog || {};
      const courses = loadCourses();
      if (d.id) {
        const c = courses.find((x) => x.id === d.id);
        if (c) {
          c.label = val.slice(0, 60);
          c.color = d.color;
          saveCourses(courses);
          if (activeCourseId === c.id) setCourseLabel(c.label, false);
          if (nb) nb.refresh();
          libToast("Subject saved");
        }
      } else {
        const c = { id: "c_" + Date.now().toString(36), label: val.slice(0, 60), where: "Just started", created_at: Date.now(), color: d.color || nextSubjectColor() };
        courses.unshift(c);
        saveCourses(courses);
        libView = { name: "subject", courseId: c.id };
      }
      libDialog = null;
    }
    libOpenMenu = null;
    renderLibrary();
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
    const lessons = (serverSessions || [])
      .filter((x) => x && x.id && /^lt_/.test(String(x.id)))
      .slice()
      .sort((a, b) => String(b.updated_at || "").localeCompare(String(a.updated_at || "")))
      .slice(0, 8);
    const courseName = (cid) => {
      const c = courses.find((x) => x.id === cid);
      return c && c.label && c.label !== "New subject" ? c.label : "";
    };
    const lessonRows = lessons
      .map((x) => {
        const cur = S && x.id === S.tutorSessionId;
        const meta = [courseName(x.course_id), relTime(x.updated_at)].filter(Boolean).join(" · ");
        return (
          '<button type="button" class="lt-ob-lesson' + (cur ? " is-cur" : "") + '" data-lesson="' + esc(x.id) + '">' +
          RESUME_ICON + '<span><b>' + esc(x.title || "Lesson") + "</b><small>" + esc(cur ? "Open now" : meta) + "</small></span></button>"
        );
      })
      .join("");
    setCard(
      '<div class="lt-qcx-head"><span class="lt-qcx-tag is-soft">Lessons</span><span class="lt-ob-hint">Everything auto-saves</span></div>' +
        '<button type="button" class="lt-ob-newlesson">+ New lesson</button>' +
        (lessonRows
          ? '<div class="lt-ob-lessons">' + lessonRows + "</div>"
          : '<p style="margin:6px 4px 10px;font:600 0.88rem Lato,system-ui;color:#8c7f70">Your lessons show up here so you can go back to them.</p>') +
        '<div class="lt-qcx-head lt-ob-subhead"><span class="lt-qcx-tag is-soft">Your subjects</span></div>' +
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
          : '<p style="margin:6px 4px 10px;font:600 0.88rem Lato,system-ui;color:#8c7f70">No courses yet. Start a new subject.</p>') +
        '<button type="button" class="lt-ob-newsub">+ New subject</button>',
      "lt-ob-subjects"
    );
    card.querySelectorAll(".lt-ob-lesson").forEach((b) => {
      b.addEventListener("click", () => {
        const id = b.getAttribute("data-lesson");
        closeCourseDrawer();
        if (S && id === S.tutorSessionId) return;
        openLesson(id);
      });
    });
    const newLesson = card.querySelector(".lt-ob-newlesson");
    if (newLesson) {
      newLesson.addEventListener("click", () => {
        closeCourseDrawer();
        const nc = $("ltNewChat");
        if (nc) nc.click();
        else freshStart();
      });
    }
    card.querySelectorAll(".lt-ob-course").forEach((b) => {
      b.addEventListener("click", () => {
        const id = b.getAttribute("data-course");
        const fromLesson = !!(S && S.steps && S.steps.some((x) => x && x.id !== "greet"));
        if (id === activeCourseId && fromLesson) resetBoardForCourse("");
        selectCourse(id);
        pinnedCourse = true;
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

  function selectCourse(id, opts) {
    opts = opts || {};
    const prev = activeCourseId;
    const courses = loadCourses();
    const cur = courses.find((c) => c.id === id);
    activeCourseId = id;
    try {
      localStorage.setItem(LS_ACTIVE, id || "");
    } catch (_) { /* ignore */ }
    if (cur) setCourseLabel(cur.label, false);
    // Switching courses cuts Graham, the pen and the stream, and opens a clean board for
    // the new course (it used to stay on the old course's page).
    if (prev && id && prev !== id && !hydrating && !opts.keepBoard) resetBoardForCourse(cur ? cur.label : "");
    if (!hydrating) scheduleSync();
    writeBootCache();
  }

  function resetBoardForCourse(label) {
    try {
      if (api && typeof api.cancelLesson === "function") api.cancelLesson();
      else if (api && typeof api.stopVoice === "function") api.stopVoice();
    } catch (_) { /* ignore */ }
    clearActiveLessonSnapshot();
    setNewLessonUrl(true);
    setTimeout(emitLessons, 60);
    lessonId = null;
    if (!S) return;
    S.tutorSessionId = null;
    S.steps = [];
    S.history = [];
    S.chatShownSteps = Object.create(null);
    if (S.engine && typeof S.engine.clear === "function") S.engine.clear();
    const wrap = $("ltCanvasWrap");
    if (wrap) wrap.scrollTop = 0;
    const chat = $("ltChat");
    if (chat) chat.querySelectorAll(".lt-msg-tutor, .lt-msg-user").forEach((m) => m.remove());
    if (typeof hidePinnedCheckIn === "function") hidePinnedCheckIn();
    welcome(greetingLine(true), chipsFromSessions(serverSessions || [], label || ""));
    greetWords = ["Switched to", label ? String(label).slice(0, 18) : "this course", "Ask away!"];
    setHero(true);
    document.body.classList.add("lt-ob-chat-empty");
    startBoardGreeting().catch(() => {});
  }

  /** "New chat": a truly new lesson -- voice, pen, stream, board, chat and Quick Check all reset. */
  function freshStart() {
    try {
      if (api && typeof api.cancelLesson === "function") api.cancelLesson();
      else if (api && typeof api.stopVoice === "function") api.stopVoice();
    } catch (_) { /* ignore */ }
    clearActiveLessonSnapshot();
    setNewLessonUrl(true);
    setTimeout(emitLessons, 60);
    lessonId = null;
    clearLessonSubject();
    if (!S) return;
    S.noGreetVoice = false;
    S.greetVoiceLast = null;
    S.tutorSessionId = null;
    S.steps = [];
    S.history = [];
    S.chatShownSteps = Object.create(null);
    S.tbarMaxT = 0;
    S.userPaused = false;
    S.stepHoldIdx = null;
    if (S.engine && typeof S.engine.clear === "function") S.engine.clear();
    const wrap = $("ltCanvasWrap");
    if (wrap) wrap.scrollTop = 0;
    const chat = $("ltChat");
    if (chat) chat.querySelectorAll(".lt-msg-tutor, .lt-msg-user, .lt-topic-divider").forEach((m) => m.remove());
    if (typeof hidePinnedCheckIn === "function") hidePinnedCheckIn();
    welcome(greetingLine(true), chipsFromSessions(serverSessions || [], ""));
    greetWords = ["Fresh page!", "What should we", "dig into?"];
    setHero(true);
    document.body.classList.add("lt-ob-chat-empty");
    startBoardGreeting().catch(() => {});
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
    pinnedCourse = true;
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
      setHero(true);
      greetReturning = false;
      greetWords = greetFor(false);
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

  /**
   * Visible board in board units (1200 wide). The greeting is laid out from this once —
   * no pixel scanning, no iterative shifting (that shifting pushed the text off the
   * one-page phone canvas: a blank board) and no negative sizes (mirrored text).
   */
  /** The board greeting (written and spoken). Graham: "Hey, it's Graham. What are we working on today?" for everyone
      (his "Hi!" sounded odd in his voice); Ginger keeps hers. Kept in sync with sample_lessons.FIXED_LINES. */
  let greetReturning = false;
  let penSync = 0;
  let penActive = false; // the greeting is being written in step with the voice
  // The greeting runs one way only: "idle" (nothing on the board yet) -> "writing" (the pen follows the voice) ->
  // "done". Layout passes can't skip ahead: they draw nothing before it starts and never re-lay the page under
  // the pen unless the board's shape really changed.
  let greetPhase = "idle";
  let greetSig = "";
  function greetFor(returning) {
    if (tutorName() === "Graham") return ["Hey, it's Graham.", "What are we", "working on today?"];
    if (returning) return ["Welcome back!", "What should we", "dig into next?"];
    return ["Hi! I'm Ginger.", "What do you want", "to learn?"];
  }

  function tutorName() {
    let t = "graham";
    try { t = (api && api.getTutor ? api.getTutor() : localStorage.getItem("lucidpie-tutor-voice")) || "graham"; } catch (_) { /* ignore */ }
    return t === "ginger" ? "Ginger" : "Graham";
  }

  function viewUnits() {
    const wrap = $("ltCanvasWrap");
    const w = wrap && wrap.clientWidth ? wrap.clientWidth : 800;
    let h = wrap && wrap.clientHeight ? wrap.clientHeight : (w * PAGE) / 1200;
    // Only the part of the board you can actually see counts: under the page header the board runs
    // past the bottom of its frame, and the welcome arrow used to be drawn into that hidden strip.
    const stage = $("ltBoardStage");
    if (wrap && stage && wrap.clientHeight) {
      const seen = stage.getBoundingClientRect().bottom - wrap.getBoundingClientRect().top;
      if (seen > 80 && seen < h) h = seen;
    }
    return { u: w / 1200, h: Math.max(PAGE * 0.6, (h * 1200) / w) };
  }

  // Returning students are greeted as returning from the first frame (the board used to say
  // "Hi! I'm Graham" first and then switch to "Welcome back").
  let greetWords = (function () {
    try {
      const b = JSON.parse(localStorage.getItem("lucidpie-lt-boot") || "null");
      greetReturning = !!(b && b.returning);
    } catch (_) { /* ignore */ }
    return greetFor(greetReturning);
  })();

  // Which way the chat (its "Ask anything" box, or the hidden-chat button) is from the board.
  function chatDir() {
    const stage = $("ltBoardStage");
    const shown = (el) => (el && el.getClientRects().length && el.getBoundingClientRect().width > 0 ? el : null);
    const t = shown($("ltAskForm")) || shown(document.querySelector(".lt-chat-min")) || shown($("ltChatMinBtn"));
    if (!stage || !t) return "down";
    const s = stage.getBoundingClientRect(), r = t.getBoundingClientRect();
    const cx = r.left + r.width / 2, cy = r.top + r.height / 2;
    if (cx < s.left + 4) return "left";
    if (cx > s.right - 4) return "right";
    return cy < s.top ? "up" : "down";
  }

  function greetKind(g) {
    return (g.stacked ? "s" : "w") + (g.lines[0] && g.lines[0].x < 300 ? "L" : "R") + (g.dir || "") + (isDesktop() ? "d" : "m");
  }

  function greetLayout() {
    const g = greetLayoutFor(chatDir());
    return g;
  }

  function greetLayoutFor(dir) {
    const v = viewUnits();
    const [w1, w2, w3] = greetWords;
    const stacked = v.h >= 1100; // tall phone board: Graham on top, words underneath
    if (stacked) {
      const heroW = 560;
      const heroH = heroW * 0.72;
      // Center the whole greeting (pie, words, hint, arrow) up and down on the page.
      const groupH = heroH + 150 + (dir === "down" ? 520 : 400);
      const heroTop = Math.max(40, (v.h - groupH) / 2);
      const size = 8.2;
      const y0 = heroTop + heroH + 150;
      const hintY = y0 + 370;
      const hw = (HINT.length * 5.6 * 4.6) / 2; // about half the hint's width, in board units
      // "<-- type it or upload it" is centered as one group (the hint shifts away from its arrow).
      const hx = dir === "left" ? 660 : dir === "right" ? 540 : 600;
      const arrow =
        dir === "left" ? { from: [hx - hw - 30, hintY - 14], to: [Math.max(40, hx - hw - 130), hintY - 14] }
        : dir === "right" ? { from: [hx + hw + 30, hintY - 14], to: [Math.min(1160, hx + hw + 130), hintY - 14] }
        : dir === "up" ? { from: [600, hintY - 50], to: [600, hintY - 50] }
        : { from: [600, y0 + 410], to: [600, Math.min(v.h - 50, y0 + 520)] };
      return {
        dir: dir,
        stacked: true,
        hero: { x: 600 - heroW / 2, y: heroTop, w: heroW },
        lines: [
          { text: w1, x: 600, y: y0, size: size, align: "center" },
          { text: w2, x: 600, y: y0 + 120, size: size, align: "center" },
          { text: w3, x: 600, y: y0 + 240, size: size, align: "center" },
        ],
        hint: { text: HINT, x: hx, y: hintY, size: 5.6, align: "center" },
        arrow: arrow,
      };
    }
    const mid = Math.max(300, Math.min(v.h, PAGE * 1.2) / 2);
    const heroW = 528;
    // The chat sits to the LEFT of the board (app layout on a laptop): mirror the greeting and point left.
    if (dir === "left") {
      const w = 460;
      const heroX = 1200 - 12 - w;
      // The words must end well before Graham's pointer (it reaches a little left of his picture):
      // size them to the room there is, measured from the longest line (about 5.4 board units per letter per size).
      const longest = Math.max(String(w1).length, String(w2).length, String(w3).length, 1);
      const size = Math.max(4.6, Math.min(6.6, (heroX - 40 - 150) / (longest * 5.4)));
      return {
        dir: dir,
        stacked: false,
        hero: { x: heroX, y: mid - w * 0.42, w: w },
        lines: [
          { text: w1, x: 150, y: mid - 90, size: size, align: "left" },
          { text: w2, x: 150, y: mid - 10, size: size, align: "left" },
          { text: w3, x: 150, y: mid + 70, size: size, align: "left" },
        ],
        hint: { text: HINT, x: 150, y: mid + 170, size: 4.0, align: "left" },
        arrow: { from: [130, mid + 155], to: [50, mid + 155] },
      };
    }
    const longestR = Math.max(String(w1).length, String(w2).length, String(w3).length, 1);
    const sizeR = Math.max(4.6, Math.min(6.6, (1200 - 40 - 600) / (longestR * 5.4)));
    return {
      dir: dir,
      stacked: false,
      hero: { x: 30, y: mid - heroW * 0.42, w: heroW },
      lines: [
        { text: w1, x: 600, y: mid - 90, size: sizeR, align: "left" },
        { text: w2, x: 600, y: mid - 10, size: sizeR, align: "left" },
        { text: w3, x: 600, y: mid + 70, size: sizeR, align: "left" },
      ],
      hint: { text: HINT, x: 600, y: mid + 170, size: 4.0, align: "left" },
      // Chat to the right: point right. Phones / tablets: the chat box is below the board.
      arrow: dir === "right"
        ? { from: [985, mid + 155], to: [1060, mid + 155] }
        : { from: [780, mid + 205], to: [780, mid + 300] },
    };
  }

  function greetSteps() {
    const g = greetLayout();
    const items = g.lines.map((l) => lab(l.text, l.x, l.y, Math.max(3, l.size), null, { align: l.align }));
    items.push(lab(g.hint.text, g.hint.x, g.hint.y, Math.max(3, g.hint.size), "orange", { align: g.hint.align }));
    if (g.dir !== "up") items.push({ t: "arrow", from: g.arrow.from, to: g.arrow.to, color: "orange" });
    placeHero(g);
    return [{ say: greetWords.join(" ").replace("want to", "want to"), diagram: marks(0, items), id: "greet", tap: false }];
  }

  function placeHero(g) {
    const el = hero || $("ltObHero");
    if (!el || !g) return;
    const u = viewUnits().u;
    el.style.transition = "none";
    el.style.transform = "";
    el.style.left = g.hero.x * u + "px";
    el.style.top = g.hero.y * u + "px";
    el.style.width = g.hero.w * u + "px";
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
    const tutorNow = api && api.getTutor ? api.getTutor() : "graham";
    heroMascot =
      global.LucidTutorMascot ? global.LucidTutorMascot.create($("ltObHeroHost"), { tutor: tutorNow }) : null;
    // The big greeting mascot talks with the voice (mouth moves on "Hi" / "Welcome back").
    if (heroMascot && api && api.addMascot) api.addMascot(heroMascot);
  }

  function heroExit() {
    setHero(false);
    const wrap = $("ltCanvasWrap");
    if (hero) {
      hero.classList.add("is-out");
      setTimeout(() => {
        if (hero) hero.remove();
        hero = null;
        if (heroMascot && api && api.removeMascot) api.removeMascot(heroMascot);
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
    if (!desk) {
      // Phone: the lesson board fills the same fixed stage (chat sheet open or not).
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
    // Deterministic: re-run the layout for the current board size (resize / collapse).
    if (!heroOn) return;
    if (greetPhase === "idle") return; // not started yet: never show a finished greeting first
    if (greetPhase === "gate") {
      // Layout passes (a phone fires several in its first second) must not skip the drawing: same board shape,
      // leave the pen alone; a real size change while drawing keeps the pen where it is and carries on.
      const gs = gateSig();
      if (gs === gateDrawnSig) { placeHero(greetLayout()); placeGateButton(); return; }
      gateDrawnSig = gs;
      S.steps = gateSteps();
      if (gateDrawing) {
        api.rebuildScript({ preserveTime: true, autoplay: true });
      } else {
        api.rebuildScript({ preserveTime: false, autoplay: false });
        if (S.engine) S.engine.scrub(1);
      }
      placeGateButton();
      return;
    }
    const g0 = greetLayout();
    const sig = greetKind(g0) + "|" + (g0.lines || []).map((l) => Math.round(l.x || 0) + "," + Math.round(l.y || 0) + "," + Math.round((l.size || 0) * 10)).join(";");
    if (penActive && sig === greetSig) {
      placeHero(g0); // same shape: just keep the pie in place, leave the pen alone
      return;
    }
    greetSig = sig;
    S.steps = greetSteps();
    if (penActive) {
      // Mid-greeting: keep the pen where it is and keep going (jumping to the end flashed the whole greeting, and
      // the stop it announced paused the voice).
      api.rebuildScript({ preserveTime: true, autoplay: true });
      return;
    }
    api.rebuildScript({ preserveTime: false, autoplay: false });
    if (S.engine) S.engine.scrub(1);
  }

  function redrawGreeting() {
    centerGreeting();
  }

  // On a slow phone connection the pie art can arrive after the greeting starts (only its pointer showed).
  // Keep the pie hidden until its pictures are ready (at most 3 s), then fade it in and start the greeting.
  function heroArtReady(maxMs) {
    const hero = $("ltObHero");
    if (!hero) return Promise.resolve();
    // Only the resting pose matters for the first look; the talking mouths fill in while he speaks.
    const all = Array.from(hero.querySelectorAll("img"));
    const rest = all.filter((im) => /rest\.webp/.test(im.getAttribute("src") || ""));
    const imgs = rest.length ? rest : all.slice(0, 1);
    const decoded = (im) => (im.decode ? im.decode().catch(() => {}) : Promise.resolve());
    const pending = imgs.filter((im) => !(im.complete && im.naturalWidth));
    if (!pending.length) return Promise.all(imgs.map(decoded));
    hero.classList.add("lt-hero-loading");
    // Loaded is not enough: wait until the picture is decoded, or its pointer paints before its body.
    const each = pending.map((im) => new Promise((res) => {
      im.addEventListener("load", () => decoded(im).then(res), { once: true });
      im.addEventListener("error", res, { once: true });
    }));
    return Promise.race([Promise.all(each), new Promise((r) => setTimeout(r, maxMs))]).then(() => {
      hero.classList.remove("lt-hero-loading");
    });
  }

  async function startBoardGreeting() {
    mountHero();
    await heroArtReady(6000);
    const wrap = $("ltCanvasWrap");
    if (wrap) wrap.dataset.hero = "1";
    fit();
    // The caption bar greets too (it used to stay empty until the pen finished).
    if (api.setCaption) api.setCaption(greetWords.join(" "));
    S.steps = [];
    if (S.engine) {
      S.engine.on("ended", () => {
        const r = endResolve;
        endResolve = null;
        if (r) r();
      });
    }
    // Phones (and first visits on some computers) block sound until the visitor taps. Then Graham draws a
    // "tap me to start!" button instead, and the greeting starts on the tap with his voice and pen together.
    if (!gateDone && (await soundBlocked())) {
      showStartGate();
      return;
    }
    beginGreeting();
  }

  // Do not hold the page on the pen: the shell is revealed right away and the
  // greeting writes itself while the student can already type.
  function beginGreeting() {
    greetPhase = "writing";
    { const g0 = greetLayout(); greetSig = greetKind(g0) + "|" + (g0.lines || []).map((l) => Math.round(l.x || 0) + "," + Math.round(l.y || 0) + "," + Math.round((l.size || 0) * 10)).join(";"); }
    writeSteps(greetSteps(), { fresh: true, rate: 3.2 }).catch(() => {});
    { const g = greetLayout(); lastGreetKind = greetKind(g); }
    followVoiceWithPen(greetWords.slice());
    if (api.sayGreeting) api.sayGreeting(greetWords.join(" "));
  }

  // ---------- "tap me to start!" (sound blocked until a tap) ----------
  let gateDone = false;
  let gateBtn = null;
  let gateDrawing = false;
  let gateDrawnSig = "";
  function gateSig() {
    const q = gateGeometry();
    return [q.x0, q.y0, q.w, q.h].map((n) => Math.round(n)).join(",") + "|" + greetKind(q.g);
  }

  /** True when this page may not play sound yet. Ask the browser with a silent clip (the real answer). */
  function soundBlocked() {
    try {
      if (api.getVoiceEnabled && api.getVoiceEnabled() === false) return Promise.resolve(false); // voice off: just write
      const ua = global.navigator && global.navigator.userActivation;
      if (ua && ua.hasBeenActive) return Promise.resolve(false); // they already tapped this page
    } catch (_) { /* ignore */ }
    return new Promise((resolve) => {
      let done = false;
      const finish = (v) => { if (!done) { done = true; resolve(v); } };
      setTimeout(() => finish(false), 700); // no answer: greet as usual (the pen never waits on a silent voice)
      try {
        const sr = 8000, n = 80;
        const buf = new ArrayBuffer(44 + n * 2);
        const dv = new DataView(buf);
        const w = (o, t) => { for (let i = 0; i < t.length; i++) dv.setUint8(o + i, t.charCodeAt(i)); };
        w(0, "RIFF"); dv.setUint32(4, 36 + n * 2, true); w(8, "WAVE"); w(12, "fmt ");
        dv.setUint32(16, 16, true); dv.setUint16(20, 1, true); dv.setUint16(22, 1, true);
        dv.setUint32(24, sr, true); dv.setUint32(28, sr * 2, true); dv.setUint16(32, 2, true); dv.setUint16(34, 16, true);
        w(36, "data"); dv.setUint32(40, n * 2, true);
        const url = URL.createObjectURL(new Blob([buf], { type: "audio/wav" }));
        const a = new Audio();
        a.setAttribute("playsinline", "true");
        a.src = url;
        const p = a.play();
        const tidy = () => { try { a.pause(); URL.revokeObjectURL(url); } catch (_) { /* ignore */ } };
        if (p && p.then) {
          p.then(() => { tidy(); finish(false); }).catch((err) => { tidy(); finish(!!err && err.name === "NotAllowedError"); });
        } else {
          tidy();
          finish(false);
        }
      } catch (_) {
        finish(false);
      }
    });
  }

  /** The button Graham draws: a pill outlined in ink, colored in after, a play triangle and the words. */
  function gateGeometry() {
    const g = greetLayout();
    const l0 = g.lines[1] || g.lines[0];
    const sz = Math.max(3, l0.size) * 0.88;
    const text = "tap me to start!";
    const tw = text.length * 5.0 * sz, th = 15 * sz;
    const padX = 9 * sz, padY = 7 * sz;
    const w = tw + padX * 2 + 14 * sz, h = th + padY * 2;
    const cx = l0.align === "left" ? l0.x + w / 2 - padX : l0.x;
    const cy = l0.y - th * 0.18;
    return { g: g, l0: l0, sz: sz, text: text, x0: cx - w / 2, y0: cy - h / 2, w: w, h: h, cy: cy, padX: padX };
  }

  function gateSteps() {
    const q = gateGeometry();
    const r = q.h / 2;
    const pts = [];
    for (let k = 0; k <= 10; k++) { const a = -Math.PI / 2 + (Math.PI * k) / 10; pts.push([q.x0 + q.w - r + r * Math.cos(a), q.y0 + r + r * Math.sin(a)]); }
    for (let k = 0; k <= 10; k++) { const a = Math.PI / 2 + (Math.PI * k) / 10; pts.push([q.x0 + r + r * Math.cos(a), q.y0 + r + r * Math.sin(a)]); }
    const tx = q.x0 + q.padX + 1.5 * q.sz;
    const tri = [[tx, q.cy - 4 * q.sz], [tx + 7 * q.sz, q.cy], [tx, q.cy + 4 * q.sz]];
    // The play triangle is filled by the pen itself: outline, then one zigzag stroke across it
    // (a color wash here appeared with no pen anywhere near it).
    const zig = [];
    const tw = 7 * q.sz, half = 4 * q.sz, step = 2.2;
    for (let x = 0, k = 0; x <= tw - 1.5; x += step, k++) {
      const hh = Math.max(0, half * (1 - x / tw) - 1.2);
      zig.push([tx + 1 + x, q.cy + (k % 2 ? hh : -hh)]);
    }
    // Colored in like a marker: three back-and-forth swipes inside the outline (the pen does the coloring).
    const cyM = q.y0 + r, rows = [0.3, 0.5, 0.7];
    const swW = q.h * 0.34; // passes overlap; the color is solid, so no lines show where they meet
    const swipe = [];
    rows.forEach((f, i) => {
      const y = q.y0 + q.h * f;
      const dy = Math.abs(y - cyM);
      // Keep the whole band inside the rounded ends: measure at its outer edge, not its middle.
      const far = Math.min(r * 0.98, dy + swW * 0.5);
      const inset = r - Math.sqrt(Math.max(0, r * r - far * far)) + swW * 0.5 + q.h * 0.06;
      const xa = q.x0 + inset, xb = q.x0 + q.w - inset;
      // One stroke per pass: joined into one line, the turns swung far outside the outline.
      swipe.push(i % 2 === 0 ? [[xa, y], [xb, y]] : [[xb, y], [xa, y]]);
    });
    // Color the edge first (one pass just inside the outline, so the rounded ends fill), then the middle.
    const gap = q.h * 0.06; // clear of the ink outline (the line itself is a few units wide)
    const d = swW * 0.5 + gap, rr = Math.max(1, r - d);
    const ix0 = q.x0 + d, iy0 = q.y0 + d, iw = q.w - 2 * d;
    const edge = [];
    for (let k = 0; k <= 10; k++) { const a = -Math.PI / 2 + (Math.PI * k) / 10; edge.push([ix0 + iw - rr + rr * Math.cos(a), iy0 + rr + rr * Math.sin(a)]); }
    for (let k = 0; k <= 10; k++) { const a = Math.PI / 2 + (Math.PI * k) / 10; edge.push([ix0 + rr + rr * Math.cos(a), iy0 + rr + rr * Math.sin(a)]); }
    edge.push(edge[0]);
    const color = { kind: 2, tint: "#f6b781", opaque: true, wu: swW };
    const items = [
      { t: "polygon", pts: pts },
      Object.assign({ t: "poly", pts: edge }, color),
    ].concat(swipe.map((ln) => Object.assign({ t: "poly", pts: ln }, color))).concat([

      { t: "poly", pts: tri, closed: true },
      { t: "poly", pts: zig },
      lab(q.text, q.x0 + q.padX + 13 * q.sz, q.l0.y, q.sz, null, { align: "left" }),
    ]);
    placeHero(q.g);
    return [{ say: "", diagram: marks(0, items), id: "greet", tap: false }];
  }

  /** A real (invisible) button over the drawn one, so taps, keyboards and screen readers all work. */
  function placeGateButton() {
    if (!gateBtn) return;
    const q = gateGeometry();
    const u = viewUnits().u;
    const pad = 6;
    gateBtn.style.left = q.x0 * u - pad + "px";
    gateBtn.style.top = q.y0 * u - pad + "px";
    gateBtn.style.width = q.w * u + pad * 2 + "px";
    gateBtn.style.height = q.h * u + pad * 2 + "px";
    // Short boards (a phone held sideways): make sure the button itself is in view.
    const wrap = $("ltCanvasWrap");
    if (wrap) {
      const top = q.y0 * u - pad, bottom = top + q.h * u + pad * 2;
      if (bottom > wrap.scrollTop + wrap.clientHeight || top < wrap.scrollTop) {
        wrap.scrollTop = Math.max(0, bottom - wrap.clientHeight + 8);
      }
    }
  }

  // A tap anywhere on the board (the pie included) starts it too; the drawn button is just the invitation.
  function onGateBoardTap(e) {
    if (greetPhase !== "gate") return;
    if (e && e.target && e.target.closest && e.target.closest("button, a, input, textarea, select") && e.target !== gateBtn) return;
    startFromGate();
  }

  function hideGate() {
    if (gateBtn) { gateBtn.remove(); gateBtn = null; }
    const wrap = $("ltCanvasWrap");
    if (wrap) {
      wrap.classList.remove("lt-gate-on");
      wrap.removeEventListener("click", onGateBoardTap);
    }
  }

  function showStartGate() {
    greetPhase = "gate";
    S.steps = [];
    gateDrawing = true;
    gateDrawnSig = gateSig();
    writeSteps(gateSteps(), { fresh: true, rate: 10 })
      .then(() => { gateDrawing = false; if (greetPhase === "gate") placeGateButton(); })
      .catch(() => { gateDrawing = false; });
    const wrap = $("ltCanvasWrap");
    if (!wrap) return;
    gateBtn = document.createElement("button");
    gateBtn.type = "button";
    gateBtn.className = "lt-gate-btn";
    const name = api && api.getTutor && api.getTutor() === "ginger" ? "Ginger" : "Graham";
    gateBtn.setAttribute("aria-label", "Tap to start: " + name + " says hello out loud");
    gateBtn.addEventListener("click", startFromGate);
    wrap.appendChild(gateBtn);
    wrap.classList.add("lt-gate-on");
    wrap.addEventListener("click", onGateBoardTap);
    placeGateButton();
  }

  // The tap is what lets the phone play sound: start the greeting now, voice and pen together.
  function startFromGate() {
    if (greetPhase !== "gate") return;
    gateDone = true;
    hideGate();
    try { if (api.unlockVoice) api.unlockVoice(); } catch (_) { /* ignore */ }
    S.steps = [];
    beginGreeting();
  }

  /**
   * The greeting pen writes each line while that line is being said: the board waits for the voice, then follows
   * its word timings (line 1 is written during the words of line 1, and so on); the orange hint comes after.
   * No voice (muted, or sound still blocked until a click): it writes at a natural speaking pace instead.
   */
  function followVoiceWithPen(lines) {
    const eng = S.engine;
    if (!eng || typeof eng.getScript !== "function" || typeof eng.getState !== "function") return;
    const my = ++penSync;
    const text = lines.join(" ");
    const sc = eng.getScript() || {};
    const T = Number(sc.total) || 0;
    if (!(T > 0)) return;
    // Share of the ink that is each spoken line (the hint and arrow follow them).
    const g = greetLayout();
    const cost = (s) => String(s || "").replace(/\s+/g, "").length;
    const lineCost = lines.map(cost);
    const tail = cost(g.hint && g.hint.text) + (g.dir !== "up" ? 6 : 0);
    const all = lineCost.reduce((a, b) => a + b, 0) + tail;
    let acc = 0;
    const inkAt = lineCost.map((c) => { const a = acc; acc += c; return [a / all * T, acc / all * T]; });
    const linesEnd = acc / all * T;
    // The pen keeps moving smoothly; only its speed changes (0 while the voice pauses). Never jump or pause the
    // engine every frame: that redraws the board and flickers.
    const steer = (target) => {
      const st = eng.getState();
      if (st.t > target + 0.5) {
        // Something (a resize) jumped the board ahead: put it back once.
        try {
          if (typeof eng.seekQuiet === "function") eng.seekQuiet(target / T);
        } catch (_) { /* ignore */ }
        return;
      }
      eng.setRate(Math.max(0, Math.min(30, (target - st.t) / 0.12)));
      if (!st.playing) eng.resume();
    };
    eng.setRate(0); // wait for the voice with an empty page (still "playing", so nothing toggles)
    penActive = true;
    let started = 0;
    let frame = 0;
    const done = () => { if (my === penSync) { penActive = false; greetPhase = "done"; } };
    // Until the voice (or the no-voice pace) starts, keep the page empty without announcing anything.
    const hold = () => {
      if (my !== penSync || started) return;
      try {
        const st = eng.getState();
        if (st.t > 0.01 && typeof eng.seekQuiet === "function") eng.seekQuiet(0);
        eng.setRate(0);
        if (!st.playing) eng.resume();
      } catch (_) { /* ignore */ }
      requestAnimationFrame(hold);
    };
    requestAnimationFrame(hold);
    let tickRun = 0;
    let lastAt = -1;
    let lastAtMove = 0;
    const tickFor = (d, silent) => {
      const t0 = performance.now();
      const run = ++tickRun;
      lastAt = -1;
      lastAtMove = t0;
      const tick = () => {
        if (my !== penSync || run !== tickRun) return;
        const at = Number(d.getTime && d.getTime()) || 0;
        if (!silent) {
          // The voice stopped moving (a phone holding sound until the first tap, or a stalled download):
          // the pen carries on at a natural speaking pace from where it is.
          const now = performance.now();
          if (at !== lastAt) { lastAt = at; lastAtMove = now; }
          else if (at > 0 && now - lastAtMove > 700) { fallback(true); return; }
        }
        if (at <= 0) {
          // Sound has not started yet (still loading, or held until a click): wait a moment, then just write.
          if (performance.now() - t0 > 800 && started !== 2) { fallback(true); return; }
          steer(0);
          frame = requestAnimationFrame(tick);
          return;
        }
        if (!started) started = 1;
        clearTimeout(fallbackTimer);
        const info = (d.getPauses && d.getPauses()) || null;
        const W = (info && Array.isArray(info.words) ? info.words : []).filter((w) => /\w/.test(String(w[0])));
        let wi = 0;
        const spans = lines.map((ln) => {
          const n = String(ln).split(/\s+/).filter(Boolean).length;
          const first = W[wi];
          const last = W[Math.min(W.length - 1, wi + n - 1)];
          wi += n;
          return first && last ? [Number(first[1]), Number(last[2])] : null;
        });
        let target = 0;
        if (!W.length || spans.some((x) => !x)) {
          const dur = Number(d.getDur && d.getDur()) || 3;
          target = Math.min(1, at / dur) * linesEnd;
        } else {
          for (let k = 0; k < spans.length; k++) {
            const [a, b] = spans[k];
            const [ia, ib] = inkAt[k];
            if (at < a) { target = ia; break; }
            // A line's ink finishes a touch before its last word ends (writing leads speech slightly, like a teacher).
            target = ia + (ib - ia) * Math.min(1, (at - a) / Math.max(0.2, (b - a) * 0.9));
            if (at <= b) break;
          }
        }
        const spokenEnd = spans.length && spans[spans.length - 1] ? spans[spans.length - 1][1] : Number(d.getDur && d.getDur()) || 0;
        if (at >= spokenEnd - 0.02 || target >= linesEnd - 1e-3) {
          // Lines done with the voice: the orange hint writes on its own.
          eng.setRate(4);
          if (!eng.getState().playing) eng.resume();
          done();
          return;
        }
        steer(target);
        frame = requestAnimationFrame(tick);
      };
      frame = requestAnimationFrame(tick);
    };
    const fallback = (force) => {
      if (my !== penSync || started === 2 || (started && !force)) return;
      started = 2;
      clearTimeout(fallbackTimer);
      document.removeEventListener("lp:speech", onSpeech);
      global.removeEventListener("lp:speech-held", onHeld);
      // No voice: pace the lines like speech (about 0.33 s a word, a short breath between lines), then the hint.
      let clock = 0;
      const words = [];
      lines.forEach((ln) => {
        const ws = String(ln).split(/\s+/).filter(Boolean);
        ws.forEach((w) => { words.push([w, clock, clock + 0.33]); clock += 0.33; });
        clock += 0.25;
      });
      // Pick up from the ink already on the page (the voice may have started and then stalled).
      let from = 0;
      try { from = Math.max(0, Math.min(1, eng.getState().t / Math.max(1e-6, linesEnd))) * clock; } catch (_) { /* ignore */ }
      const t0 = performance.now() - from * 1000;
      tickFor({ text: text, getTime: () => (performance.now() - t0) / 1000, getDur: () => clock, getPauses: () => ({ words: words }) }, true);
    };
    const onHeld = (e) => {
      const d = e && e.detail;
      if (my !== penSync || !d || String(d.text || "").trim() !== text.trim()) return;
      fallback(true);
    };
    global.addEventListener("lp:speech-held", onHeld);
    const fallbackTimer = setTimeout(() => fallback(false), 800);
    const onSpeech = (e) => {
      const d = e && e.detail;
      if (my !== penSync || !d || String(d.text || "").trim() !== text.trim()) return;
      if (started === 2) return; // already writing at the estimated pace
      document.removeEventListener("lp:speech", onSpeech);
      tickFor(d);
    };
    document.addEventListener("lp:speech", onSpeech);
    // Stop listening after a while (a lesson may have started).
    setTimeout(() => { document.removeEventListener("lp:speech", onSpeech); global.removeEventListener("lp:speech-held", onHeld); if (frame && my !== penSync) cancelAnimationFrame(frame); }, 20000);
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

  function showNewestInk() {
    try {
      const eng = S && S.engine;
      const wrap = $("ltCanvasWrap");
      const cv = wrap && wrap.querySelector("canvas");
      if (!eng || !wrap || !cv || !cv.clientHeight) return;
      const st = eng.getState();
      if (st.nibY == null || !st.contentH) return;
      const tip = (st.nibY * cv.clientHeight) / st.contentH;
      const visH = wrap.clientHeight;
      const top = wrap.scrollTop;
      if (tip > top + visH - 24 || tip < top + 12) wrap.scrollTop = Math.max(0, tip - visH * 0.72);
    } catch (_) { /* ignore */ }
  }

  function dimHistory(on) {
    const l = $("ltChat");
    if (!l) return;
    if (on) l.querySelectorAll(".lt-msg-tutor, .lt-msg-user").forEach((m) => m.classList.add("lt-qcp-dim"));
    else l.querySelectorAll(".lt-qcp-dim").forEach((m) => m.classList.remove("lt-qcp-dim"));
  }

  function hidePinnedCheckIn() {
    qcWaitToken++;
    const panel = ensureQcPanel();
    if (panel) {
      panel.hidden = true;
      panel.classList.remove("is-ok-glow", "is-wrong-glow", "is-spring");
      panel.innerHTML = "";
    }
    dimHistory(false);
    document.body.classList.remove("lt-qcp-focus");
    if (S) S.activeCheckIn = null;
    if (!desk) setTimeout(() => { try { layoutCollapsedBoard(); } catch (_) { /* ignore */ } }, 0);
  }

  // Quick Check waits until the tutor has finished asking the question out loud.
  let qcWaitToken = 0;
  function voiceBusy() {
    const n = S && S.narrator;
    if (!n || typeof n.getState !== "function") return false;
    const st = n.getState();
    if (!st.enabled) return false;
    return !!(st.draining || st.queueLength > 0 || st.currentKey);
  }

  function showPinnedCheckIn(payload, opts) {
    const ci = payload && payload.check_in;
    if (!ci || !ci.prompt) return false;
    if (!(opts && opts.now)) {
      const token = ++qcWaitToken;
      const startedAt = Date.now();
      let quiet = 0;
      const poll = () => {
        if (token !== qcWaitToken) return; // a newer check-in, a new lesson, or it was dismissed
        if (voiceBusy()) quiet = 0;
        else quiet += 1;
        // Two quiet checks in a row (the step's sentence can be queued a moment after the check-in fires),
        // or 30s as a safety net so a stuck voice can never hide the question.
        if (quiet >= 2 || Date.now() - startedAt > 30000) showPinnedCheckIn(payload, { now: true });
        else setTimeout(poll, 150);
      };
      setTimeout(poll, 150);
      return true;
    }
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
      '<div class="lt-qcx-row"><button type="button" class="lt-qcx-help" id="ltQcxHelp"><svg class="lt-qcx-bulb" viewBox="0 0 24 24" aria-hidden="true"><path d="M9 18h6M10 21h4M12 3a6 6 0 0 0-3.6 10.8c.6.5 1 1.2 1 2V16h5.2v-.2c0-.8.4-1.5 1-2A6 6 0 0 0 12 3z"/></svg>Help me</button>' +
      '<button type="button" class="lt-qcx-help is-soft" id="ltQcxSkip">Skip. Keep teaching</button></div>' +
      '<div class="lt-qcx-feedback" aria-live="polite" hidden></div>';
    panel.hidden = false;
    panel.classList.remove("is-spring");
    void panel.offsetWidth;
    panel.classList.add("is-spring");
    dimHistory(true);
    document.body.classList.add("lt-qcp-focus");
    S.activeCheckIn = { index: payload.index, check_in: ci };
    // The board just got shorter: keep the line the question is about in view (the pen stops there).
    [40, 320].forEach((ms) => setTimeout(showNewestInk, ms));
    // Phone: the card docks above the composer; the board gives up just that much room.
    if (!desk) {
      setTimeout(() => { try { layoutCollapsedBoard(); } catch (_) { /* ignore */ } }, 0);
      setTimeout(() => { try { layoutCollapsedBoard(); } catch (_) { /* ignore */ } }, 420);
    }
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
            ? "Close. " + ci.hint
            : "Good try, take another look. You've got this.";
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
          fb.textContent = "Alright, continuing.";
          panel.classList.remove("is-ok-glow", "is-wrong-glow");
        } else {
          fb.className = "lt-qcx-feedback is-amber";
          fb.textContent = "Thanks! I'll keep going from what you wrote.";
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
          fb.textContent = ci.hint || "Let's keep going together. Watch the board.";
        }
        setTimeout(() => finish("__ready__", null), 800);
      });
    if (skip) skip.addEventListener("click", () => finish("__skip__", null));
    return true;
  }

  function hideTutorCaptionCard() {
    // Lessons keep Graham's caption. This only clears a stale bubble.
    const caps = [$("ltCaption"), $("ltCaptionMobile")].filter(Boolean);
    caps.forEach((c) => {
      c.textContent = "";
      c.classList.add("is-faded");
    });
  }

  function wireCaptionFade() {
    document.body.classList.remove("lt-ob-no-caption");
    const caps = [$("ltCaption"), $("ltCaptionMobile")].filter(Boolean);
    let t = 0;
    const kick = () => {
      caps.forEach((c) => c.classList.remove("is-faded"));
      clearTimeout(t);
      // The greeting caption stays up until the first question (it used to fade to blank).
      t = setTimeout(() => {
        if (document.body.classList.contains("lt-ob-chat-empty") || heroOn) return;
        // Phone strip is Graham's subtitle line during lessons: it stays up (no empty strip).
        caps.forEach((c) => {
          if (!desk && c.id === "ltCaptionMobile") return;
          c.classList.add("is-faded");
        });
      }, 1400);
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
    // Reopening a lesson (its own address) never plays the "Hi! I'm Graham" greeting, not even for the
    // moment before the lesson is back on the board.
    S.noGreetVoice = !!lessonIdFromUrl();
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
    if (wrap) wrap.dataset.noFollow = "1";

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
          // Until the student asks something, this is a new lesson (not the last course's name).
          const asked = (S && S.history || []).some((m) => m && m.role === "user");
          if (!asked || heroOn) return "New lesson";
          const courses = loadCourses();
          const cur = courses.find((c) => c.id === activeCourseId);
          return (cur && cur.label) || lessonTopic || lessonTitle() || "Notebook";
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
    ensureTutorPicker();
    wireCaptionFade();
    ensureSubtitles();

    // Hide page status chrome that reads as video UI
    const status = $("ltStatus");
    if (status) status.textContent = "";
    const pageNav = $("ltPageNav");
    if (pageNav) pageNav.hidden = true;

    fit();
    sizeChat();
    if (!desk) {
      try {
        layoutCollapsedBoard();
      } catch (_) { /* ignore */ }
    }
    // Entering / leaving full screen changes the board's space: lay it out again (now and once it settles).
    window.addEventListener("lucidpie:fullscreen", () => {
      lastLayoutSig = "";
      relayoutBoard();
      setTimeout(() => { lastLayoutSig = ""; relayoutBoard(); }, 120);
      setTimeout(() => { lastLayoutSig = ""; relayoutBoard(); }, 400);
    });
    // Resizing: lay the board out now, and again once the layout has settled (the sidebar / chat column
    // animate, and measuring mid-animation left the board stuck at an in-between width).
    window.addEventListener("resize", () => {
      relayoutBoard();
      clearTimeout(relayoutTimer);
      relayoutTimer = setTimeout(relayoutBoard, 160);
      clearTimeout(relayoutTimer2);
      relayoutTimer2 = setTimeout(relayoutBoard, 480);
    });
    // Anything that changes the board's space (sidebar, chat column, window) re-fits it.
    if (typeof ResizeObserver === "function") {
      const stageEl = $("ltBoardStage");
      if (stageEl) {
        let rafId = 0;
        let lastSig = "";
        new ResizeObserver(() => {
          const sig = Math.round(stageEl.clientWidth) + "x" + Math.round(stageEl.clientHeight) + (isDesktop() ? "d" : "m");
          if (sig === lastSig) return;
          lastSig = sig;
          cancelAnimationFrame(rafId);
          rafId = requestAnimationFrame(relayoutBoard);
        }).observe(stageEl);
      }
    }

    // The address decides: /live-tutor is always a new lesson; /live-tutor/lesson/<id> reopens that
    // lesson (this tab's live copy first, so a refresh resumes mid-lesson, else the saved one).
    const urlLesson = lessonIdFromUrl();
    let restored = false;
    if (urlLesson) {
      const snap = readSnapshot(urlLesson);
      const saved = snap ? null : await fetchLessonData(urlLesson);
      // Reopening or reloading a lesson always offers Recap / Continue; the lesson waits for the choice.
      restored = restoreActiveLessonSnapshot(snap || saved || {}, { holdForChoice: true });
      if (restored) {
        const info = saved || {
          history: snap.history || [],
          title: (typeof lessonTitle === "function" && lessonTitle()) || "",
          updatedAt: snap.savedAt ? new Date(snap.savedAt).toISOString() : "",
        };
        setTimeout(() => {
          showWelcomeBack(info);
          // Nothing to choose (no question asked yet): carry straight on.
          if (!$("ltWb")) resumeAfterChoice();
        }, 350);
      }
      if (!restored) {
        S.noGreetVoice = false;
        setNewLessonUrl(false);
        if (api.setStatus) {
          api.setStatus(lastLessonGone
            ? "That lesson was deleted. Restore it from Lessons › Recently deleted."
            : "That lesson could not be opened, so here is a fresh page");
        }
      }
    } else {
      clearActiveLessonSnapshot();
      if (S) S.tutorSessionId = null;
      lessonId = null;
      clearLessonSubject();
    }
    window.addEventListener("popstate", () => location.reload());
    {
      const qp = new URLSearchParams(location.search);
      const subj = qp.get("subject");
      if (subj || qp.get("new_subject")) {
        try { history.replaceState(history.state, "", location.pathname); } catch (_) { /* ignore */ }
        setTimeout(() => {
          if (subj && loadCourses().some((c) => c.id === subj)) openLibrary({ name: "subject", courseId: subj });
          else if (qp.get("new_subject")) window.LucidLiveTutorProduct.newSubject();
        }, 400);
      }
    }
    emitLessons();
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
      // Returning students get the same written greeting + caption (the board used to sit blank).
      document.body.classList.add("lt-ob-returning");
      welcome(greetingLine(true), chipsFromSessions(sessions, courseLabel));
      greetReturning = true;
      greetWords = greetFor(true);
      setHero(true);
      await startBoardGreeting();
    } else {
      greetReturning = false;
      greetWords = greetFor(false);
      welcome(greetingLine(false), chipsFromSessions([], courseLabel));
      setHero(true); // first visit is the intro too (the player bar showed under it, and resizing didn't re-center)
      await startBoardGreeting();
    }
    } else {
      document.body.classList.add("lt-ob-returning");
      document.body.classList.remove("lt-ob-first", "lt-ob-chat-empty");
      setHero(false);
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
        // Out of credits: the question isn't sent (the limit card shows), so keep the greeting up.
        const u = global.LucidUsage && global.LucidUsage.get ? global.LucidUsage.get() : null;
        if (u && u.allowed === false) return;
        // A visitor's own question isn't sent either (the sign-in card shows): keep the greeting up.
        let signedIn = false;
        try { signedIn = !!localStorage.getItem("token"); } catch (_) { /* ignore */ }
        if (!signedIn) return;
        if (document.body.classList.contains("lt-ob-chat-empty") || heroOn) endWelcome();
      },
      true
    );

    // Phones: one fixed screen (no page scroll); lay it out once the greeting is up.
    if (!desk) {
      window.scrollTo(0, 0);
      setTimeout(layoutCollapsedBoard, 50);
      setTimeout(layoutCollapsedBoard, 400);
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
    // Capture this lesson now: by the time the save returns, a new topic may have started another one.
    const savedId = lessonId;
    const savedTitle = lessonTitle();
    const savedCourse = activeCourseId;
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
          messages: (S.history || []).slice(-200),
          steps: S.steps || [],
          notes_text: notesTextFromSteps(),
        }),
      });
      if (!res.ok) return null;
      const data = await res.json();
      const sid = (data && data.id) || savedId;
      const known = serverSessions.find((s) => s.id === sid);
      const summary = { id: sid, course_id: savedCourse, title: savedTitle, updated_at: new Date().toISOString(), pages: pages };
      serverSessions = [summary].concat(serverSessions.filter((s) => s.id !== sid));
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
    const subject = (cur && cur.label) || "";
    const title = (typeof lessonTitle === "function" && lessonTitle()) || subject || "Notes";
    const result = nb.exportPdf(title, { subject: subject && subject !== title ? subject : "" });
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

  /** Save the board as notes (PDF of every page, illustrations included). Returns "saved" or "empty". */
  async function exportNotes() {
    const hasInk = !!(S && S.steps && S.steps.some((st) => st && st.id !== "greet"));
    if (!hasInk && !(S && S.history && S.history.length)) return "empty";
    const saved = await persistLesson();
    // The pen may still be writing: export the whole lesson, not just what is drawn so far.
    const eng = S && S.engine;
    const r = eng && typeof eng.withFullBoard === "function" ? eng.withFullBoard(() => exportNotebookPdf()) : exportNotebookPdf();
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
    if (!r && !saved) return "empty";
    return "saved";
  }

  /* Tutor picker: Graham or Ginger (plus voice, speed, handwriting, paper), one tap from the top bar
     (laptop) or the chat header (phone). It reuses the board settings panel, so every control keeps working. */
  const FACE = { graham: "/static/images/mascot/graham/graham-rest.webp", ginger: "/static/images/mascot/ginger/g-rest.webp" };
  // Subtitles on the board (like CC on a video) replace the tutor strip: a little talking pie in the
  // board's corner, and Graham's words beside it when CC is on. CC also comes on by itself while muted.
  function ensureSubtitles() {
    const stage = $("ltBoardStage");
    const bar = $("ltTbar");
    if (!stage || $("ltCc")) return;
    const LS_CC = "lucidpie-cc";
    let ccOn = true;
    try { ccOn = localStorage.getItem(LS_CC) !== "0"; } catch (_) { /* ignore */ }
    const box = document.createElement("div");
    box.className = "lt-cc";
    box.id = "ltCc";
    box.innerHTML =
      '<div class="lt-cc-pie"><div class="lt-mascot-host" id="ltCcHost"></div></div>' +
      '<div class="lt-cc-text" id="ltCcText" aria-live="polite"></div>';
    stage.appendChild(box);
    document.body.classList.add("lt-cc-ui");
    // TV-style subtitles: the exact words being spoken, a short phrase at a time, timed to the voice.
    let cueTl = null;
    let cues = [];
    let cueShown = -1;
    let wordHideT = 0;
    const escHtml = (x) => String(x).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
    const buildCues = (tl) => {
      const max = isDesktop() ? 66 : 42;
      const out = [];
      let cur = [];
      let len = 0;
      const W = tl.words || [];
      const isEnd = (x) => /[.!?]["')\]]*$/.test(String(x || ""));
      // Characters left until the sentence ends (so a lone last word like "vent." never gets its own card).
      const restOfSentence = (i) => {
        let n = 0;
        for (let k = i + 1; k < W.length; k++) {
          n += String(W[k].s || "").length + 1;
          if (isEnd(W[k].s)) break;
        }
        return n;
      };
      W.forEach((w, i) => {
        const word = String(w.s || "");
        cur.push(i);
        len += word.length + 1;
        const nextLen = W[i + 1] ? String(W[i + 1].s || "").length + 1 : 0;
        const sentenceEnd = isEnd(word);
        const pauseEnd = /[,;:]["')\]]*$/.test(word) || /[—–]$/.test(word);
        const shortTail = !sentenceEnd && restOfSentence(i) <= 14 && len + restOfSentence(i) <= max + 16;
        if (sentenceEnd || (!shortTail && (len + nextLen > max || (pauseEnd && len > max * 0.55)))) {
          out.push(cur);
          cur = [];
          len = 0;
        }
      });
      if (cur.length) out.push(cur);
      return out;
    };
    const onSpokenWord = (word, wi, tl) => {
      if (!tl || typeof wi !== "number" || muted()) return;
      if (tl !== cueTl) {
        cueTl = tl;
        cues = buildCues(tl);
        cueShown = -1;
      }
      let ci = cues.findIndex((c) => wi >= c[0] && wi <= c[c.length - 1]);
      if (ci < 0) return;
      if (ci !== cueShown) {
        cueShown = ci;
        text.innerHTML = escHtml(cues[ci].map((k) => tl.words[k].s).join(" "));
      }
      box.classList.add("has-text");
      clearTimeout(wordHideT);
      clearTimeout(hideT);
      // Clears shortly after Graham stops talking, like a TV caption.
      wordHideT = setTimeout(() => box.classList.remove("has-text"), 1400);
    };
    const mascot = global.LucidTutorMascot
      ? global.LucidTutorMascot.create($("ltCcHost"), {
          tutor: api && api.getTutor ? api.getTutor() : "graham",
          onWord: (w, wi, tl) => onSpokenWord(w, wi, tl),
        })
      : null;
    if (mascot && api && api.addMascot) api.addMascot(mascot);
    document.addEventListener("lp:tutor", (e) => {
      const t = (e && e.detail && e.detail.tutor) || (api && api.getTutor ? api.getTutor() : null);
      if (mascot && t && mascot.setTutor) mascot.setTutor(t);
    });

    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "lt-tb lt-tb-cc";
    btn.id = "ltTbCc";
    btn.innerHTML =
      '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="5.5" width="18" height="13" rx="3"/>' +
      '<path d="M10.2 10.3a2.2 2.2 0 1 0 0 3.4M16.2 10.3a2.2 2.2 0 1 0 0 3.4"/></svg>';
    const mute = $("ltTbMute");
    if (bar && mute && mute.parentElement) mute.parentElement.insertBefore(btn, mute);
    else if (bar) bar.appendChild(btn);

    const muted = () => {
      const m = $("ltTbMute");
      return !!(m && (m.getAttribute("aria-pressed") === "true" || /unmute/i.test(m.getAttribute("aria-label") || "")));
    };
    const text = $("ltCcText");
    const src = $("ltCaptionMobile") || $("ltCaption");
    let hideT = 0;
    let lastHtml = "";
    const paint = () => {
      const show = ccOn || muted();
      box.classList.toggle("is-cc", show);
      btn.classList.toggle("is-on", ccOn);
      btn.setAttribute("aria-pressed", ccOn ? "true" : "false");
      const label = ccOn ? "Turn subtitles off" : "Turn subtitles on";
      btn.setAttribute("aria-label", label);
      btn.title = muted() && !ccOn ? "Subtitles stay on while muted" : label;
    };
    const copy = () => {
      if (!src || !text || !muted()) return;
      const html = src.innerHTML;
      const plain = (src.textContent || "").trim();
      if (!plain || /^Ask (a|\w+ a) question to begin\.?$/i.test(plain)) {
        box.classList.remove("has-text");
        return;
      }
      if (html !== lastHtml) {
        lastHtml = html;
        text.innerHTML = html.replace(/id="ltCaptionWord"/g, 'class="lt-cc-word"');
      }
      box.classList.add("has-text");
      // The line clears a moment after Graham stops talking (each spoken word changes the caption).
      clearTimeout(hideT);
      hideT = setTimeout(() => box.classList.remove("has-text"), 3200);
    };
    if (src) {
      const mo = new MutationObserver(copy);
      mo.observe(src, { childList: true, subtree: true, characterData: true });
    }
    btn.addEventListener("click", () => {
      ccOn = !ccOn;
      try { localStorage.setItem(LS_CC, ccOn ? "1" : "0"); } catch (_) { /* ignore */ }
      paint();
    });
    if (mute && typeof MutationObserver === "function") {
      new MutationObserver(paint).observe(mute, { attributes: true, attributeFilter: ["aria-pressed", "aria-label"] });
    }
    paint();
    // Never cover the board: the subtitles sit in the emptiest strip of the visible page that the pen is not
    // in (bottom first, like TV captions). They used to jump to the top even when the top was full of writing.
    const wrapEl = $("ltCanvasWrap");
    const canvasEl = $("ltCanvas");
    const probe = document.createElement("canvas");
    let probeCx = null;
    let lastCheck = 0;
    let placedTop = null; // null = bottom (default); else px from the top of the board view
    const inkIn = (y0, y1, x1) => {
      // Share of dark/coloured pixels in a strip of the visible page (sampled coarsely).
      try {
        const k = canvasEl.width / Math.max(1, canvasEl.clientWidth);
        const sx = 0, sy = Math.max(0, Math.round((y0 + wrapEl.scrollTop) * k));
        const sw = Math.max(1, Math.round(Math.min(x1, canvasEl.clientWidth) * k));
        const sh = Math.max(1, Math.round((y1 - y0) * k));
        const W = 120, H = Math.max(4, Math.round((120 * sh) / sw));
        probe.width = W; probe.height = H;
        probeCx = probeCx || probe.getContext("2d", { willReadFrequently: true });
        probeCx.clearRect(0, 0, W, H);
        probeCx.drawImage(canvasEl, sx, sy, sw, sh, 0, 0, W, H);
        const d = probeCx.getImageData(0, 0, W, H).data;
        let ink = 0, n = 0;
        for (let i = 0; i < d.length; i += 8) {
          n++;
          if (d[i + 3] < 20) continue;
          const r = d[i], g = d[i + 1], b2 = d[i + 2];
          if (r + g + b2 < 560 || Math.max(r, g, b2) - Math.min(r, g, b2) > 70) ink++;
        }
        return n ? ink / n : 0;
      } catch (_) {
        return null; // unreadable (should not happen): fall back to dodging the pen only
      }
    };
    let lastMoveAt = 0;
    let bottomClearSince = 0;
    let moving = false;
    const place = (topPx) => {
      // Glide, never blink: fade out, move, fade back in. And it moves at most every few seconds.
      if (moving) return;
      moving = true;
      lastMoveAt = performance.now();
      box.style.transition = "opacity 0.16s ease";
      box.style.opacity = "0";
      setTimeout(() => {
        placeNow(topPx);
        box.style.opacity = "1";
        moving = false;
      }, 170);
    };
    const placeNow = (topPx) => {
      if (topPx == null) {
        box.classList.remove("is-top");
        box.style.removeProperty("top");
      } else {
        box.classList.add("is-top");
        box.style.setProperty("top", Math.round((wrapEl.offsetTop || 0) + topPx) + "px", "important");
      }
      placedTop = topPx;
    };
    const dodge = (now) => {
      requestAnimationFrame(dodge);
      if (now - lastCheck < 300) return;
      lastCheck = now;
      const eng = S && S.engine;
      if (!eng || !wrapEl || !canvasEl || !canvasEl.clientHeight) return;
      // Subtitles showing, or just the little talking pie: either way it must never sit on the writing
      // (on a small phone the pie's corner is where new lines are written).
      const hasText = box.classList.contains("has-text");
      if (!box.offsetParent || box.offsetHeight < 8) return;
      const s = eng.getState();
      const viewH = wrapEl.clientHeight;
      const bh = Math.max(40, box.offsetHeight) + 10;
      const pieEl = box.querySelector(".lt-cc-pie");
      const bw = hasText ? Math.min(wrapEl.clientWidth, box.offsetWidth + 20)
        : Math.min(wrapEl.clientWidth, ((pieEl && pieEl.offsetWidth) || 70) + 24);
      const penY = s.nibY != null && s.contentH && s.playing ? (s.nibY * canvasEl.clientHeight) / s.contentH - wrapEl.scrollTop : null;
      const bottomTop = viewH - bh - 4;
      // Candidate strips: bottom, top, then every strip in between.
      const cands = [null, 38];
      for (let t = bottomTop - bh; t > 38 + bh * 0.5; t -= bh) cands.push(Math.round(t));
      const span = (c) => (c == null ? [bottomTop - 8, viewH] : [Math.max(0, c - 10), c + bh + 8]);
      const penIn = (c) => penY != null && penY > span(c)[0] - 50 && penY < span(c)[1] + 40;
      const cur = placedTop;
      const curInk = penIn(cur) ? Infinity : inkIn(span(cur)[0], span(cur)[1], bw);
      if (curInk === null) {
        // Fallback: just keep away from the pen.
        if (penIn(null)) place(38); else place(null);
        return;
      }
      const mustMove = penIn(cur); // the pen is writing right where the subtitles are
      if (!mustMove && now - lastMoveAt < 2500) return; // settle first: no back-and-forth
      // Back to the bottom (the usual subtitle spot) once it has been clear there for a moment.
      if (cur !== null) {
        const clear = !penIn(null) && (inkIn(span(null)[0], span(null)[1], bw) || 0) < 0.002;
        if (clear) {
          if (!bottomClearSince) bottomClearSince = now;
          if (now - bottomClearSince > 900) { bottomClearSince = 0; place(null); return; }
        } else bottomClearSince = 0;
      }
      if (curInk < 0.002) {
        // Where it is now is clear: stay put (no jumping around), and come back if it had faded away.
        if (box.dataset.inkHidden) { delete box.dataset.inkHidden; box.style.opacity = "1"; }
        return;
      }
      let best = cur, bestInk = curInk;
      cands.forEach((c, i) => {
        if (c === cur || penIn(c)) return;
        const ink = inkIn(span(c)[0], span(c)[1], bw);
        const score = ink + i * 0.004; // prefer the bottom, then the top, on a near tie
        if (score < bestInk * 0.6 - 0.002) { best = c; bestInk = score; }
      });
      if (!hasText && bestInk >= 0.002) {
        // Just the little pie, and every spot has writing (a full page on a phone): fade it away rather than
        // cover the notes. It comes back as soon as its spot is clear.
        if (!box.dataset.inkHidden) {
          box.dataset.inkHidden = "1";
          box.style.transition = "opacity 0.2s ease";
          box.style.opacity = "0";
        }
        return;
      }
      if (box.dataset.inkHidden) delete box.dataset.inkHidden;
      if (best !== cur) place(best);
      else box.style.opacity = "1";
    };
    requestAnimationFrame(dodge);
    // The strip left the layout, so the phone board grows into its space.
    lastLayoutSig = "";
    relayoutBoard();
  }

  function ensureTutorPicker() {
    if ($("lpTutorPick")) return;
    const pop = $("ltGearPop");
    const head = document.querySelector("#ltChatPanel .lt-chat-head");
    if (!pop || !head) return;
    const wrap = document.createElement("div");
    wrap.className = "lp-tutor-pick";
    wrap.id = "lpTutorPick";
    wrap.innerHTML = '<button type="button" class="lp-tutor-btn" id="lpTutorBtn" aria-haspopup="dialog" aria-expanded="false" aria-controls="ltGearPop" title="Choose your tutor">' +
      '<img alt="" width="26" height="26"><span></span><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 9l6 6 6-6"/></svg></button>';
    // In the chat box, next to Send (like Claude's model picker).
    const sendBtn = $("ltSend");
    if (sendBtn && sendBtn.parentNode) sendBtn.parentNode.insertBefore(wrap, sendBtn);
    else head.insertBefore(wrap, head.firstChild);
    wrap.appendChild(pop);
    pop.setAttribute("aria-label", "Tutor and voice");
    // Faces on the Graham / Ginger choices.
    pop.querySelectorAll('[data-group="tutor"]').forEach((b) => {
      if (b.querySelector("img")) return;
      const img = document.createElement("img");
      img.src = FACE[b.getAttribute("data-value")] || FACE.graham;
      img.alt = "";
      img.width = 40;
      img.height = 40;
      b.insertBefore(img, b.firstChild);
    });
    const btn = $("lpTutorBtn");
    const paint = () => {
      const t = api && api.getTutor ? api.getTutor() : "graham";
      btn.querySelector("img").src = FACE[t] || FACE.graham;
      btn.querySelector("span").textContent = t === "ginger" ? "Ginger" : "Graham";
    };
    paint();
    const setOpen = (open) => {
      pop.classList.toggle("is-open", open);
      btn.setAttribute("aria-expanded", open ? "true" : "false");
    };
    btn.addEventListener("click", (e) => {
      e.stopPropagation();
      setOpen(!pop.classList.contains("is-open"));
    });
    document.addEventListener("click", (e) => {
      if (pop.classList.contains("is-open") && !wrap.contains(e.target)) setOpen(false);
    });
    document.addEventListener("keydown", (e) => { if (e.key === "Escape") setOpen(false); });
    document.addEventListener("lp:tutor", () => {
      paint();
      // A fresh page greets with the new tutor's name.
      if (heroOn && !(S && S.history || []).some((m) => m && m.role === "user")) {
        const next = greetFor(greetReturning);
        if (greetPhase === "gate") {
          // Picking a tutor was a tap, so sound works now: the new tutor greets out loud.
          gateDone = true;
          hideGate();
          greetWords = next;
          if (api.stopVoice) { try { api.stopVoice(); } catch (_) { /* ignore */ } }
          S.steps = [];
          beginGreeting();
          return;
        }
        if (next.join(" ") !== greetWords.join(" ")) {
          greetWords = next;
          // Stop the previous tutor mid-sentence, then the new one says and writes theirs together.
          if (api.stopVoice) { try { api.stopVoice(); } catch (_) { /* ignore */ } }
          S.steps = [];
          greetPhase = "writing";
          writeSteps(greetSteps(), { fresh: true, rate: 6 }).catch(() => {});
          followVoiceWithPen(greetWords.slice());
          if (api.sayGreeting) api.sayGreeting(greetWords.join(" "));
        }
      }
    });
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
      const r = await exportNotes();
      btn.textContent = r === "saved" ? "Saved" : "Nothing to export";
      setTimeout(() => {
        btn.textContent = "Export notes";
      }, r === "saved" ? 2200 : 1800);
    });
    head.appendChild(btn);
  }

  global.LucidLiveTutorProduct = {
    mount,
    exportNotes,
    freshStart,
    setLessonUrl,
    openLibrary,
    topicLabel: () => lessonTopic,
    openLessonById: (id) => openLesson(id),
    newSubject: () => {
      openLibrary({ name: "home", courseId: null });
      libDialog = { kind: "course-edit", id: null, name: "", color: nextSubjectColor() };
      renderLibrary();
    },
    currentLesson,
    renameLesson: async (id, title) => {
      const t = String(title || "").trim().slice(0, 80);
      if (!id || !t) return false;
      try { await libPatch(id, { title: t }); } catch (_) { libStatus("Couldn't rename that lesson"); return false; }
      if (lib && !lib.hidden) renderLibrary();
      return true;
    },
    moveLesson: async (id, courseId) => {
      const ok = await moveLessonTo(id, courseId || null);
      if (lib && !lib.hidden) renderLibrary();
      return ok;
    },
    deleteLesson: async (id) => {
      try { await doDelete({ kind: "lesson", id: id }); return true; } catch (_) { libStatus("Couldn't delete that lesson"); return false; }
    },
    lessonMenu: (id) => {
      openLibrary({ name: "home", courseId: null });
      libOpenMenu = { lesson: id, mode: "menu" };
      renderLibrary();
      const row = lib && lib.querySelector('.lt-lib-row[data-lesson="' + (window.CSS && CSS.escape ? CSS.escape(id) : id) + '"]');
      const body = $("ltLibBody");
      if (row && body) body.scrollTop = Math.max(0, row.offsetTop - 80);
    },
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
    /** Phones: open the chat sheet (e.g. to show the sign-in card when a visitor asks their own question). */
    openChat: () => { try { setChatCollapsed(false); } catch (_) { /* ignore */ } },
  };
})(typeof window !== "undefined" ? window : globalThis);
