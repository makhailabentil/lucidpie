/**
 * LucidPie Live Tutor — production default experience (no ?fixture=).
 * Promotes onboarding empty state, notebook mode, course switcher, collapse,
 * and pinned Quick Check onto the real /live-tutor page using real user data.
 * Fixtures remain available for demos via Lucid*Demo.start().
 */
(function (global) {
  "use strict";

  const PAGE = 720;
  const PITCH = 80;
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
    const tail = returning ? "Let's pick up where we left off." : "Ready when you are.";
    return name ? tod + ", " + name + ". " + tail : tod + ". " + tail;
  }

  function loadCourses() {
    try {
      const raw = localStorage.getItem(LS_COURSES);
      const list = raw ? JSON.parse(raw) : [];
      return Array.isArray(list) ? list : [];
    } catch (_) {
      return [];
    }
  }

  function saveCourses(list) {
    try {
      localStorage.setItem(LS_COURSES, JSON.stringify(list || []));
    } catch (_) { /* ignore */ }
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

  function chipsFromSessions(sessions) {
    return (sessions || [])
      .slice(0, 3)
      .map((s) => {
        const title = (s.title || "Untitled").trim();
        return title.length > 42 ? title.slice(0, 40) + "…" : title;
      })
      .filter(Boolean);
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
    if (heroOn) heroExit();
  }

  // ---------- collapse (iPhone: composer-only; board fills screen) ----------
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
      btn.setAttribute("aria-label", chatCollapsed ? "Show chat" : "Minimize chat");
      btn.title = chatCollapsed ? "Show chat" : "Minimize chat";
      btn.setAttribute("aria-expanded", chatCollapsed ? "false" : "true");
    }
    const stage = $("ltBoardStage");
    const wrap = $("ltCanvasWrap");
    if (!stage || !wrap) return;
    if (chatCollapsed) {
      const intro = document.querySelector(".lt-hero");
      if (intro) intro.style.display = "none";
      const top = stage.getBoundingClientRect().top + window.scrollY;
      const comp = $("ltComposer") ? $("ltComposer").getBoundingClientRect().height : 64;
      const h = Math.max(300, Math.round(window.innerHeight - top - comp - 22));
      stage.style.setProperty("height", h + "px", "important");
      if ($("ltBoardMain")) $("ltBoardMain").style.setProperty("height", h + "px", "important");
      const body = document.querySelector(".lt-board-body");
      if (body) body.style.setProperty("height", h + "px", "important");
      if ($("ltFsRoot")) $("ltFsRoot").style.setProperty("height", "auto", "important");
      wrap.style.setProperty("height", h - 2 + "px", "important");
    } else {
      const intro0 = document.querySelector(".lt-hero");
      if (intro0) intro0.style.removeProperty("display");
      stage.style.removeProperty("height");
      if ($("ltBoardMain")) $("ltBoardMain").style.removeProperty("height");
      const body0 = document.querySelector(".lt-board-body");
      if (body0) body0.style.removeProperty("height");
      if ($("ltFsRoot")) $("ltFsRoot").style.removeProperty("height");
      wrap.style.removeProperty("height");
    }
    sizeChat();
    fit();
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
    [80, 300, 700, 1200].forEach((ms) => setTimeout(() => { restore(); restoreY(); }, ms));
    if (nb) setTimeout(() => { nb.refresh(); restore(); }, 60);
  }

  function initCollapse() {
    const btn = $("ltChatMinBtn");
    if (!btn) return;
    if (desk) {
      // Desktop: use existing is-chat-min strip via live-tutor setChatMin (already wired).
      // Ensure » toggles rather than only minimizing.
      btn.addEventListener(
        "click",
        (e) => {
          e.preventDefault();
          e.stopImmediatePropagation();
          if (api && typeof api.toggleDesktopChat === "function") api.toggleDesktopChat();
          else if (api && typeof api.setChatMin === "function") {
            api.setChatMin(!S.chatMin);
          }
        },
        true
      );
      return;
    }
    if ($("ltObExpandBtn")) return;
    const ex = document.createElement("button");
    ex.type = "button";
    ex.id = "ltObExpandBtn";
    ex.className = "lt-icon-btn";
    ex.setAttribute("aria-label", "Show chat");
    ex.title = "Show chat";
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
    const comp = $("ltComposer");
    if (comp) {
      let downCollapsed = false;
      comp.addEventListener("pointerdown", () => { downCollapsed = chatCollapsed; }, true);
      comp.addEventListener(
        "click",
        () => {
          if (downCollapsed && chatCollapsed) {
            downCollapsed = false;
            setTimeout(() => setChatCollapsed(false), 0);
          }
        },
        true
      );
    }
  }

  function sizeChat() {
    if (desk) return;
    const chatPanel = $("ltChatPanel");
    if (!chatPanel) return;
    if (chatCollapsed) {
      const h = $("ltComposer") ? Math.ceil($("ltComposer").getBoundingClientRect().height + 2) : 70;
      chatPanel.style.setProperty("height", h + "px", "important");
      chatPanel.style.setProperty("min-height", "0", "important");
      return;
    }
    const t = chatPanel.getBoundingClientRect().top;
    chatPanel.style.setProperty("height", Math.max(260, Math.round(window.innerHeight - t - 4)) + "px", "important");
    chatPanel.style.setProperty("min-height", "0", "important");
  }

  function fit() {
    const wrap = $("ltCanvasWrap");
    const stage = $("ltBoardStage");
    const cv = $("ltCanvas");
    if (!wrap || !stage) return;
    if (desk) {
      const w = Math.round(Math.min(stage.clientWidth || 800, ((stage.clientHeight || 600) * 1200) / PAGE));
      const h = (w * PAGE) / 1200;
      wrap.style.width = w + "px";
      wrap.style.height = h + "px";
      wrap.style.margin = "0 auto";
      // First visit: continue cream ruled paper below the page so the stage is one sheet (no white/black seam).
      let ext = stage.querySelector(".lt-ob-paper-ext");
      if (heroOn && cv) {
        if (!ext) {
          ext = document.createElement("canvas");
          ext.className = "lt-ob-paper-ext";
          stage.appendChild(ext);
        }
        const sr = stage.getBoundingClientRect();
        const wr = wrap.getBoundingClientRect();
        const top = Math.max(0, wr.bottom - sr.top - 1);
        const wpx = Math.round(wr.width);
        const hpx = Math.max(0, Math.round(sr.height - top));
        // Keep the page canvas clipped to the wrap — opaque (alpha:false) overflow reads as a black band.
        if (cv.style.height && parseFloat(cv.style.height) > wrap.clientHeight + 1) {
          cv.style.height = wrap.clientHeight + "px";
        }
        wrap.style.overflow = "hidden";
        ext.style.left = Math.round(wr.left - sr.left) + "px";
        ext.style.top = top + "px";
        ext.style.width = wpx + "px";
        ext.style.height = hpx + "px";
        const dpr = Math.min(3, window.devicePixelRatio || 1);
        ext.width = Math.max(1, Math.round(wpx * dpr));
        ext.height = Math.max(1, Math.round(hpx * dpr));
        const g = ext.getContext("2d");
        g.setTransform(dpr, 0, 0, dpr, 0, 0);
        const paper = "#FCFBF7";
        g.fillStyle = paper;
        g.fillRect(0, 0, wpx, hpx);
        const u = wpx / 1200;
        const pitch = PITCH * u;
        let last = 100;
        while (last + PITCH < PAGE - 24) last += PITCH;
        let y = last * u - (wr.height - 1) + pitch;
        g.strokeStyle = "rgba(110,130,160,0.18)";
        g.lineWidth = Math.max(0.5, 1.2 * u);
        for (; y < hpx; y += pitch) {
          g.beginPath();
          g.moveTo(30 * u, y);
          g.lineTo(wpx - 30 * u, y);
          g.stroke();
        }
        g.strokeStyle = "rgba(200,110,110,0.22)";
        g.lineWidth = Math.max(0.5, 1.5 * u);
        g.beginPath();
        g.moveTo(104 * u, 0);
        g.lineTo(104 * u, hpx);
        g.stroke();
      } else if (ext) {
        ext.remove();
        wrap.style.removeProperty("overflow");
      }
    } else if (!chatCollapsed) {
      wrap.style.height = (wrap.clientWidth * PAGE) / 1200 + "px";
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
  }

  async function openNotesPicker() {
    const menu = $("ltPlusMenu");
    if (menu) menu.hidden = true;
    const back = $("ltPlusBackdrop");
    if (back) back.hidden = true;
    const sessions = await fetchRecentSessions();
    let el = $("ltObNotes");
    if (!el) {
      el = document.createElement("section");
      el.className = "lt-qcx lt-qcp-card lt-ob-card lt-ob-notes";
      el.id = "ltObNotes";
      document.body.appendChild(el);
    }
    if (!sessions.length) {
      el.innerHTML =
        '<div class="lt-qcx-head"><img class="lt-ob-pie" src="' +
        LOGO +
        '" alt="" width="18" height="18"><span class="lt-qcx-tag is-soft">Add from LucidNotes</span></div>' +
        '<p style="margin:8px 4px;font:600 0.9rem Lato,system-ui;color:#8c7f70">No saved LucidNotes sessions yet. Create notes in LucidNotes, then they will show up here.</p>' +
        '<button type="button" class="lt-ob-browse" id="ltObNotesClose">Close</button>';
    } else {
      el.innerHTML =
        '<div class="lt-qcx-head"><img class="lt-ob-pie" src="' +
        LOGO +
        '" alt="" width="18" height="18"><span class="lt-qcx-tag is-soft">Add from LucidNotes</span><span class="lt-ob-hint">Newest first</span></div>' +
        sessions
          .slice(0, 12)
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
              "</b><small>" +
              esc(meta) +
              "</small></span></button>"
            );
          })
          .join("");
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
        const sid = b.getAttribute("data-sid");
        el.hidden = true;
        if (!sid || !api || typeof api.addMaterialEntry !== "function") return;
        try {
          const token = getToken();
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
          if (api.setStatus) api.setStatus("Could not load that LucidNotes session");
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
    }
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
        pillOpen(false);
        hideCard();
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
  }

  function selectCourse(id) {
    const courses = loadCourses();
    const cur = courses.find((c) => c.id === id);
    activeCourseId = id;
    try {
      localStorage.setItem(LS_ACTIVE, id || "");
    } catch (_) { /* ignore */ }
    if (cur) setCourseLabel(cur.label, false);
  }

  function startNewSubject() {
    const label = window.prompt("Name this subject (e.g. CS 226 · Data Structures)", "");
    if (label == null) return;
    const trimmed = label.trim();
    if (!trimmed) return;
    const id = "c_" + Date.now().toString(36);
    const courses = loadCourses();
    courses.unshift({ id, label: trimmed, where: "Just started", created_at: Date.now() });
    saveCourses(courses);
    selectCourse(id);
    pillOpen(false);
    hideCard();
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
    if (hero) {
      hero.classList.add("is-out");
      setTimeout(() => {
        if (hero) hero.remove();
        hero = null;
        heroMascot = null;
      }, 650);
    }
    document.body.classList.remove("lt-ob-first");
    const wrap = $("ltCanvasWrap");
    if (wrap) wrap.removeAttribute("data-hero");
    fit();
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
    const choices = Array.isArray(ci.choices) ? ci.choices : [];
    panel.innerHTML =
      '<div class="lt-qcx-head"><span class="lt-qcx-tag">Quick Check</span><span class="lt-qcx-pts"><img src="' +
      BROWNIE +
      '" alt="" width="16" height="16">+25 Brownie Pts</span></div>' +
      '<div class="lt-qcx-choices">' +
      choices
        .map((c) => '<button type="button" class="lt-qcx-choice" data-c="' + esc(c) + '">' + esc(c) + "</button>")
        .join("") +
      (choices.length
        ? ""
        : '<button type="button" class="lt-qcx-choice" data-c="__ready__">I\'m ready — continue</button>') +
      '</div><div class="lt-qcx-row"><button type="button" class="lt-qcx-help" id="ltQcxHelp">Help me</button></div>' +
      '<div class="lt-qcx-feedback" aria-live="polite" hidden></div>';
    panel.hidden = false;
    panel.classList.remove("is-spring");
    void panel.offsetWidth;
    panel.classList.add("is-spring");
    dimHistory(true);
    S.activeCheckIn = { index: payload.index, check_in: ci };

    const finish = (choice, btn) => {
      const ok =
        choice === "__ready__" ||
        !ci.answer ||
        String(choice).trim().toLowerCase() === String(ci.answer).trim().toLowerCase();
      panel.querySelectorAll(".lt-qcx-choice, .lt-qcx-help").forEach((b) => {
        b.disabled = true;
      });
      if (btn) btn.classList.add(ok ? "is-ok" : "is-amber");
      const fb = panel.querySelector(".lt-qcx-feedback");
      if (fb) {
        fb.hidden = false;
        if (ok) {
          fb.className = "lt-qcx-feedback is-ok";
          fb.innerHTML =
            '<span class="lt-qcx-check" aria-hidden="true"><svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12.5l4.5 4.5L19 7"/></svg></span>' +
            "<span>Nailed it! <b>+25 Brownie Points</b></span><img class=\"lt-qcx-brownie\" src=\"" +
            BROWNIE +
            '" alt="" width="30" height="30">';
          if (choice !== "__ready__" && api.bpAward) api.bpAward(25, "Quick check nailed");
        } else {
          fb.className = "lt-qcx-feedback is-amber";
          fb.textContent = ci.hint
            ? "Close — " + ci.hint
            : "Good try — watch the next board move. You've got this.";
        }
      }
      setTimeout(() => {
        dimHistory(false);
        panel.hidden = true;
        if (S.engine && typeof S.engine.resumeAfterCheckIn === "function") {
          S.engine.resumeAfterCheckIn(payload.index);
        }
        S.activeCheckIn = null;
      }, ok ? 900 : 1400);
    };

    panel.querySelectorAll(".lt-qcx-choice").forEach((b) => {
      b.addEventListener("click", () => finish(b.getAttribute("data-c"), b));
    });
    const help = $("ltQcxHelp");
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
    return true;
  }

  function wireCaptionFade() {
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
    mountCard();
    initCoursePill();
    ensureQcPanel();
    wireCaptionFade();

    // Hide page status chrome that reads as video UI
    const status = $("ltStatus");
    if (status) status.textContent = "";
    const pageNav = $("ltPageNav");
    if (pageNav) pageNav.hidden = true;

    fit();
    sizeChat();
    window.addEventListener("resize", () => {
      desk = isDesktop();
      fit();
      sizeChat();
      if (nb) nb.refresh();
    });

    // Empty state: returning if real sessions exist
    const sessions = await fetchRecentSessions();
    const returning = sessions.length > 0;
    if (returning) {
      document.body.classList.add("lt-ob-returning");
      document.body.classList.remove("lt-ob-first");
      heroOn = false;
      welcome(greetingLine(true), chipsFromSessions(sessions));
      if (wrap) wrap.removeAttribute("data-hero");
      // Hide empty Graham card on returning
      const caps = [$("ltCaption"), $("ltCaptionMobile")];
      caps.forEach((c) => {
        if (c) c.textContent = "";
      });
    } else {
      welcome(greetingLine(false), DEFAULT_CHIPS);
      await startBoardGreeting();
    }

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

    return {
      notebook: nb,
      endWelcome,
      welcome,
      setChatCollapsed,
      showPinnedCheckIn,
      ensureStepIds,
    };
  }

  global.LucidLiveTutorProduct = {
    mount,
    greetingLine,
    endWelcome,
    welcome,
    showPinnedCheckIn,
  };
})(typeof window !== "undefined" ? window : globalThis);
