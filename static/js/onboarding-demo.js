/**
 * LucidPie onboarding + new subject + subject switching demo. Local only: /live-tutor?fixture=onboarding
 * Scripted (no backend). Board content is handwritten by the real notebook engine; UI chrome is clean type.
 * Beats: first visit (Graham waves in the notebook) -> upload + ask -> topic map (new course) ->
 * how-you-learn cards (per course) -> first lesson with quiet style line -> mid-lesson change by chat ->
 * later: welcome back + resume -> topic done -> next topic offer + warm-up -> switch course (drawer) -> session check.
 */
(function (global) {
  "use strict";
  const PAGE = 720, PITCH = 80;
  const L = (page, n) => page * PAGE + 100 + PITCH * n;
  const $ = (id) => document.getElementById(id);
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const BROWNIE = "/static/images/brownie-final-256.png";
  const LOGO = "/static/images/lp-logo.png";

  // ---------- board helpers ----------
  function marks(page, items) {
    const dy = page * PAGE - 40;
    const sh = (p) => [p[0], p[1] + dy];
    return { type: "sketch", keep_cursor: true, box: [0, 40, 100, 100], items: items.map((it) => {
      const o = Object.assign({}, it);
      if (o.y != null) o.y += dy;
      if (o.from) o.from = sh(o.from);
      if (o.to) o.to = sh(o.to);
      if (o.pointer) o.pointer = sh(o.pointer);
      if (o.pts) o.pts = o.pts.map(sh);
      return o;
    }) };
  }
  const lab = (text, x, y, size, color, extra) => Object.assign({ t: "label", text, x, y, size, color }, extra || {});
  const ln = (from, to, color) => ({ t: "line", from, to, color });
  function shiftStep(st, page) {
    const o = Object.assign({}, st);
    if (st.diagram && st.diagram.items) {
      const d = page * PAGE;
      const sh = (p) => [p[0], p[1] + d];
      o.diagram = Object.assign({}, st.diagram, { items: st.diagram.items.map((it) => {
        const c = Object.assign({}, it);
        if (c.y != null) c.y += d;
        if (c.from) c.from = sh(c.from);
        if (c.to) c.to = sh(c.to);
        if (c.pointer) c.pointer = sh(c.pointer);
        if (c.pts) c.pts = c.pts.map(sh);
        return c;
      }) });
    }
    return o;
  }
  // quiet "teaching as" line in the top margin of a page (page-local items)
  const styleItems = (style) => [
    lab("teaching as: " + style, 140, 36, 4.4, "teal"),
    lab("change", 1010, 36, 4.4, "orange"),
    ln([1008, 46], [1158, 45], "orange"),
  ];

  // ---------- state ----------
  let api, S, desk = false, rate = 3.2, nb = null;
  // Cloud upload is the only upload UI (paperclip variant removed).
  let endResolve = null, hero = null, heroMascot = null, card = null;
  let course = null;
  const chats = {};
  // ---------- cloud upload (the only upload UI) ----------
  function SVG(paths, px) { return '<svg viewBox="0 0 24 24" width="' + px + '" height="' + px + '" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + paths + "</svg>"; }
  const IC = {
    camera: '<path d="M3.5 8.2A1.7 1.7 0 0 1 5.2 6.5h2.3l1.5-2.3h6l1.5 2.3h2.3a1.7 1.7 0 0 1 1.7 1.7v9.1a1.7 1.7 0 0 1-1.7 1.7H5.2a1.7 1.7 0 0 1-1.7-1.7z"/><circle cx="12" cy="12.4" r="3.6"/>',
    image: '<rect x="3.5" y="4.5" width="17" height="15" rx="2.2"/><circle cx="9" cy="9.6" r="1.7"/><path d="M4 17.5l5-5 3.6 3.6 3-3 4.4 4.4"/>',
    file: '<path d="M6.5 3.5h7l4.5 4.5v11.5a1 1 0 0 1-1 1h-10.5a1 1 0 0 1-1-1v-15a1 1 0 0 1 1-1z"/><path d="M13.5 3.5V8H18"/><path d="M8.5 12.5h7M8.5 16h5"/>',
    folder: '<path d="M3.5 6.7A1.7 1.7 0 0 1 5.2 5H9.6l2 2.4h7.2a1.7 1.7 0 0 1 1.7 1.7v8.7a1.7 1.7 0 0 1-1.7 1.7H5.2a1.7 1.7 0 0 1-1.7-1.7z"/>',
    bone: '<path d="M17 10c.7-.7 1.7 0 2.5 0a2.5 2.5 0 1 0 0-5 .5.5 0 0 1-.5-.5 2.5 2.5 0 1 0-5 0c0 .8.7 1.8 0 2.5l-7 7c-.7.7-1.7 0-2.5 0a2.5 2.5 0 0 0 0 5c.3 0 .5.2.5.5a2.5 2.5 0 1 0 5 0c0-.8-.7-1.8 0-2.5z"/>',
    laptop: '<rect x="4" y="5" width="16" height="11" rx="1.6"/><path d="M2.5 19.5h19"/>',
    chart: '<path d="M4 20h16"/><path d="M4 15l5-5 4 3 7-8"/><path d="M15.5 5H20v4.5"/>',
    case: '<rect x="3.5" y="7" width="17" height="13" rx="2"/><path d="M9 7V5.5A1.5 1.5 0 0 1 10.5 4h3A1.5 1.5 0 0 1 15 5.5V7"/><path d="M12 10.5v6M9 13.5h6"/>',
    pencil: '<path d="M4 20l1-4L16.5 4.5a2.1 2.1 0 0 1 3 3L8 19z"/><path d="M14.5 6.5l3 3"/>',
    steps: '<path d="M3.5 19.5h4.5V15H13v-4.5h4.5V6h3"/><path d="M3.5 19.5v-4"/>',
    check: '<path d="M5 12.5l4.5 4.5L19 7"/>',
    map: '<path d="M9 4.5 3.5 6.5v13L9 17.5l6 2 5.5-2v-13L15 6.5z"/><path d="M9 4.5v13M15 6.5v13"/>',
    notebook: '<rect x="5" y="3.5" width="14.5" height="17" rx="2"/><path d="M9 3.5v17"/><path d="M12 8.5h4.5M12 12h4.5M12 15.5h3"/>',
    quiz: '<circle cx="12" cy="12" r="8.5"/><path d="M9.6 9.6a2.5 2.5 0 0 1 4.8.9c0 1.7-2.4 2-2.4 3.5"/><path d="M12 17h.01"/>',
  };
  function icon(k, px) { return SVG(IC[k], px || 24); }
  const COURSES = {
    anat: { label: "Gross Anatomy · Upper limb", dot: "#E86A17", tile: "#fff1e6", em: icon("bone", 20), style: "Diagrams first", where: "Brachial plexus · page 3", prog: 25, topics: "1 of 4 topics", tag: "Exam Fri" },
    cs: { label: "CS 226 · Data Structures", dot: "#0D9488", tile: "#e6f6f4", em: icon("laptop", 20), style: "Step by step", where: "Hash tables · page 6", prog: 45, topics: "4 of 9 topics", tag: "2 days ago" },
    calc: { label: "Calculus I", dot: "#7c3aed", tile: "#f1ebff", em: icon("chart", 20), style: "Quiz me a lot", where: "Chain rule · page 2", prog: 30, topics: "3 of 10 topics", tag: "Last week" },
  };

  function talk(text) {
    if (!text) return;
    const t0 = performance.now();
    const clock = () => (performance.now() - t0) / 1000;
    [S.mascot, S.mascotMobile, heroMascot].forEach((m) => { if (m && m.speakTimeline) m.speakTimeline(text, clock); });
  }
  function say(text) { api.setCaption(text); talk(text); }
  function writeSteps(steps, opts) {
    opts = opts || {};
    return new Promise((resolve) => {
      endResolve = resolve;
      steps.forEach((s) => S.steps.push(s));
      api.rebuildScript({ preserveTime: !opts.fresh, autoplay: true });
      S.engine.setRate(opts.rate || rate);
      if (opts.page != null) S.engine.goToPage(opts.page);
    });
  }
  /** Show a notebook instantly (already written), e.g. when switching courses or resuming. */
  function openNotebook(steps, page) {
    S.steps = steps.slice();
    api.rebuildScript({ preserveTime: false, autoplay: false });
    S.engine.scrub(1);
    const wrap = $("ltCanvasWrap");
    requestAnimationFrame(() => { S.engine.goToPage(page); });
    setTimeout(() => { S.engine.goToPage(page); if (nb) nb.refresh(); }, 120);
    [320, 900].forEach((ms) => setTimeout(() => { if (nb) { nb.refresh(); nb.goTo(page, false); } }, ms));
  }
  // Page-flip rule: at rest the board always sits exactly on a page boundary (never a seam in view).
  function settlePage() {
    const wrap = $("ltCanvasWrap"), cv = $("ltCanvas");
    if (!wrap || !cv || !S.engine || S.engine.getState().playing || (S.engine.isReplaying && S.engine.isReplaying())) return;
    if (document.body.classList.contains("lt-nb-peek")) return;
    const pages = Math.max(1, (S.engine.getScript() || {}).pages || 1);
    const ph = cv.clientHeight / Math.max(1, Math.round(cv.clientHeight / ((wrap.clientWidth * PAGE) / 1200)));
    const pg = Math.round(wrap.scrollTop / ph);
    const want = Math.min(Math.max(0, pg), pages - 1) * ph;
    if (Math.abs(wrap.scrollTop - want) > 1.2) wrap.scrollTo({ top: want, behavior: "auto" });
  }

  // ---------- chat ----------
  function avatar() { return '<div class="lt-msg-avatar" aria-hidden="true"><img src="/static/favicon.png" alt=""></div><span class="lt-hid">Graham</span>'; }
  function scrollChat() { const l = $("ltChat"); if (l) l.scrollTo({ top: l.scrollHeight, behavior: "smooth" }); }
  function post(html) {
    const l = $("ltChat");
    const empty = $("ltChatEmpty");
    if (empty) empty.hidden = true;
    { const ch = $("ltObChips"); if (ch) ch.hidden = true; document.body.classList.remove("lt-ob-first", "lt-ob-chat-empty"); }
    const box = document.createElement("div");
    box.innerHTML = html;
    const node = box.firstElementChild;
    node.classList.add("lt-qcb-in");
    l.appendChild(node);
    requestAnimationFrame(scrollChat);
    setTimeout(scrollChat, 300);
    return node;
  }
  const tutorMsg = (inner) => post('<div class="lt-msg-tutor">' + avatar() + '<div class="body">' + inner + "</div></div>");
  const userMsg = (inner) => post('<div class="lt-msg-user"><div class="bubble">' + inner + "</div></div>");
  function waitClick(sel, root) {
    return new Promise((res) => {
      const h = (e) => {
        const t = e.target.closest(sel);
        if (!t || (root && !root.contains(t))) return;
        document.removeEventListener("click", h, true);
        e.preventDefault();
        res(t);
      };
      document.addEventListener("click", h, true);
    });
  }
  // The real composer: intercept its submit so the demo answers instead of the backend.
  let askWaiter = null;
  function nextAsk() { return new Promise((res) => { askWaiter = res; }); }
  function wireComposer() {
    document.addEventListener("submit", (e) => {
      if (!e.target || e.target.id !== "ltAskForm") return;
      e.preventDefault();
      e.stopImmediatePropagation();
      const ta = $("ltQuestion");
      const text = (ta.value || "").trim();
      const mats = (S.materials || []).slice();
      if (!text && !mats.length) return;
      ta.value = "";
      ta.dispatchEvent(new Event("input", { bubbles: true }));
      S.materials.length = 0;
      api.renderAttachChips();
      const w = askWaiter; askWaiter = null;
      if (w) w({ text, mats });
    }, true);
  }

  // ---------- course chip + saved status ----------
  // iPhone: collapse the chat to just the composer bar so the board gets the screen; tap again or tap the composer to restore
  let chatCollapsed = false;
  let openY = null;
  function setChatCollapsed(on) {
    if (desk) return;
    chatCollapsed = !!on;
    const keepScroll = $("ltCanvasWrap").scrollTop;
    if (chatCollapsed) openY = window.scrollY;
    if (chatCollapsed) {
      // Graham card is hidden on returning visits: lock scroll so the board starts just under the nav
      const nav = document.querySelector(".navbar");
      const st0 = $("ltBoardStage");
      openY = Math.max(0, st0.getBoundingClientRect().top + window.scrollY - (nav ? nav.offsetHeight : 64) - 4);
    }
    const keepY = chatCollapsed ? window.scrollY : (openY != null ? openY : window.scrollY);
    if (!chatCollapsed) openY = null;
    document.body.classList.toggle("lt-ob-chat-collapsed", chatCollapsed);
    const btn = $("ltChatMinBtn");
    if (btn) { btn.setAttribute("aria-label", chatCollapsed ? "Show chat" : "Minimize chat"); btn.title = chatCollapsed ? "Show chat" : "Minimize chat"; btn.setAttribute("aria-expanded", chatCollapsed ? "false" : "true"); }
    const stage = $("ltBoardStage"), wrap = $("ltCanvasWrap");
    if (chatCollapsed) {
      // hide the "Live Tutor" intro while collapsed, so the board starts under the nav without scrolling
      const intro = document.querySelector(".lt-hero"); if (intro) intro.style.display = "none";
      const top = stage.getBoundingClientRect().top + window.scrollY;
      const comp = $("ltComposer").getBoundingClientRect().height;
      const h = Math.max(300, Math.round(window.innerHeight - top - comp - 22));
      stage.style.setProperty("height", h + "px", "important");
      $("ltBoardMain").style.setProperty("height", h + "px", "important");
      document.querySelector(".lt-board-body").style.setProperty("height", h + "px", "important");
      $("ltFsRoot").style.setProperty("height", "auto", "important");
      wrap.style.setProperty("height", (h - 2) + "px", "important");
    } else {
      const intro0 = document.querySelector(".lt-hero"); if (intro0) intro0.style.removeProperty("display");
      stage.style.removeProperty("height");
      $("ltBoardMain").style.removeProperty("height");
      document.querySelector(".lt-board-body").style.removeProperty("height");
      $("ltFsRoot").style.removeProperty("height");
      wrap.style.removeProperty("height");
    }
    relayout();
    const restore = () => { const w = $("ltCanvasWrap"); if (Math.abs(w.scrollTop - keepScroll) > 1) w.scrollTop = keepScroll; };
    const restoreY = () => {
      if (chatCollapsed) {
        const nav = document.querySelector(".navbar");
        lockY = Math.max(0, stage.getBoundingClientRect().top + window.scrollY - (nav ? nav.offsetHeight : 64) - 4);
        if (Math.abs(window.scrollY - lockY) > 1) window.scrollTo(0, lockY);
        return;
      }
      lockY = keepY; if (Math.abs(window.scrollY - keepY) > 1) window.scrollTo(0, keepY); };
    restore(); restoreY(); [80, 300, 700, 1200].forEach((ms) => setTimeout(() => { restore(); restoreY(); }, ms));
    if (nb) setTimeout(() => { nb.refresh(); restore(); }, 60);
  }
  function initCollapse() {
    const btn = $("ltChatMinBtn");
    if (!btn || desk) return;
    // while collapsed the chat header is hidden, so the same control sits at the board's bottom-right corner to tap again
    const ex = document.createElement("button");
    ex.type = "button"; ex.id = "ltObExpandBtn"; ex.className = "lt-icon-btn";
    ex.setAttribute("aria-label", "Show chat"); ex.title = "Show chat";
    ex.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M11 6l-6 6 6 6M19 6l-6 6 6 6"/></svg>';
    ex.addEventListener("click", (e) => { e.preventDefault(); e.stopPropagation(); if (chatCollapsed) setChatCollapsed(false); });
    $("ltBoardStage").appendChild(ex);
    btn.addEventListener("click", (e) => { e.preventDefault(); e.stopPropagation(); setChatCollapsed(!chatCollapsed); });
    const comp = $("ltComposer");
    // restore only after the tap finishes: restoring on pointerdown moves the layout under the finger,
    // so the click would land on whatever slid into that spot (e.g. a footer link)
    let downCollapsed = false;
    comp.addEventListener("pointerdown", () => { downCollapsed = chatCollapsed; }, true);
    comp.addEventListener("click", () => { if (downCollapsed && chatCollapsed) { downCollapsed = false; setTimeout(() => setChatCollapsed(false), 0); } }, true);
  }

  function initHead() {
    const pill = $("ltCoursePill");
    pill.setAttribute("role", "button");
    pill.setAttribute("tabindex", "0");
    pill.setAttribute("aria-label", "Switch course");
    pill.setAttribute("aria-haspopup", "true");
    pill.addEventListener("click", () => { if (card && !card.hidden && card.classList.contains("lt-ob-subjects") && performance.now() - drawerAt > 500) { pillOpen(false); hideCard(); } });
    if (!pill.querySelector(".caret")) pill.insertAdjacentHTML("beforeend", '<span class="caret" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"><path d="M6 9l6 6 6-6"/></svg></span>');
    const saved = document.createElement("span");
    saved.className = "lt-ob-saved";
    saved.id = "ltObSaved";
    saved.hidden = true;
    pill.parentNode.insertBefore(saved, pill.nextSibling);
  }
  function setCourse(key, pop) {
    course = key;
    const pill = $("ltCoursePill");
    const c = COURSES[key];
    $("ltCourseLabel").textContent = c ? c.label : "New subject";
    pill.classList.toggle("is-empty", !c);
    const dot = pill.querySelector(".dot");
    if (dot) dot.style.background = c ? c.dot : "#c9bba9";
    if (pop) { pill.classList.remove("is-new"); void pill.offsetWidth; pill.classList.add("is-new"); }
  }
  function saved(text) {
    const s = $("ltObSaved");
    s.hidden = false;
    s.innerHTML = '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="M7 18h10a4 4 0 0 0 .6-7.96A6 6 0 0 0 6.1 9.2 4.5 4.5 0 0 0 7 18z"/><path d="M9.5 13.2l1.8 1.8 3.4-3.5"/></svg>' + '<span class="sv">' + esc(text.split(" · ")[0]) + '</span>' + (text.indexOf(" · ") > 0 ? '<span class="det"> · ' + esc(text.split(" · ").slice(1).join(" · ")) + "</span>" : "");
    s.classList.remove("is-pulse"); void s.offsetWidth; s.classList.add("is-pulse");
  }

  // ---------- layout ----------
  let heroOn = true;
  let returningOn = false;
  function fit() {
    // The visible board is ALWAYS exactly one page tall (1200 x 720 units): no half pages, no seam.
    const wrap = $("ltCanvasWrap"), stage = $("ltBoardStage");
    if (desk) {
      const w = Math.round(Math.min(stage.clientWidth, (stage.clientHeight * 1200) / PAGE));
      const h = (w * PAGE) / 1200;
      wrap.style.width = w + "px"; wrap.style.height = h + "px";
      // first visit has no tutor card under the board: centre the one page on the stage so it reads as a single sheet
      const bar = $("ltBottomBar");
      const free = stage.clientHeight - (bar ? bar.offsetHeight : 0) - Math.round(h);
      wrap.style.margin = "0 auto";
      // continue the ruled paper above and below the page so the first-visit sheet fills the stage with no band
      let ext = stage.querySelector(".lt-ob-paper-ext");
      if (heroOn || returningOn || chatCollapsed) {
        if (!ext) {
          ext = document.createElement("canvas"); ext.className = "lt-ob-paper-ext"; stage.appendChild(ext);
          // the canvas can finish sizing after layout: keep the extension glued to its bottom edge
          if (typeof ResizeObserver !== "undefined") { const rob = new ResizeObserver(() => requestAnimationFrame(() => fit())); rob.observe($("ltCanvas")); rob.observe(wrap); rob.observe(stage); }
        }
        const cv = $("ltCanvas");
        // layout offsets (not client rects): the desktop shell scales client rects, offsets are unscaled
        const top = wrap.offsetTop + wrap.offsetHeight - 1, wpx = cv.clientWidth, hpx = Math.max(0, stage.clientHeight - top);
        ext.style.left = wrap.offsetLeft + "px"; ext.style.top = top + "px";
        ext.style.width = wpx + "px"; ext.style.height = hpx + "px";
        const dpr = Math.min(3, window.devicePixelRatio || 1);
        ext.width = Math.round(wpx * dpr); ext.height = Math.round(hpx * dpr);
        const g = ext.getContext("2d");
        g.setTransform(dpr, 0, 0, dpr, 0, 0);
        // same paper as the engine: cream + subtle wash, continuing the page's own ruling and red margin
        // match the page's rendered paper colour exactly (read one blank pixel from the page canvas)
        let paper = "#FCFBF7";
        try { const cg = cv.getContext("2d"); const d = cg.getImageData(Math.round(cv.width * 0.6), Math.round((returningOn ? wrap.scrollTop + wrap.clientHeight * 0.9 : cv.clientHeight * 0.86) * (cv.width / Math.max(1, cv.clientWidth))), 1, 1).data; if (d[3] > 0) paper = "rgb(" + d[0] + "," + d[1] + "," + d[2] + ")"; } catch (_) {}
        g.fillStyle = paper; g.fillRect(0, 0, wpx, hpx);
        const u = wpx / 1200, pitch = PITCH * u;
        // last ruled line of page 1 is the largest 100 + k*pitch below PAGE-24
        let last = 100; while (last + PITCH < PAGE - 24) last += PITCH;
        const pageTop = wrap.offsetTop;
        let y = pageTop + last * u - top + pitch;
        // stroke widths are in board units on the page canvas, so scale them the same way here
        g.strokeStyle = "rgba(110,130,160,0.18)"; g.lineWidth = Math.max(0.5, 1.2 * u);
        for (; y < hpx; y += pitch) { g.beginPath(); g.moveTo(30 * u, y); g.lineTo(wpx - 30 * u, y); g.stroke(); }
        const dprC = cv.width / Math.max(1, cv.clientWidth);
        const canvasHUnits = (cv.height / dprC) / u;
        const marginEndUnits = canvasHUnits - 20 - wrap.scrollTop / u;
        const pageH = wrap.offsetHeight;
        let my = Math.min(0, marginEndUnits * u - (pageH - 1));
        g.strokeStyle = "rgba(200,110,110,0.22)"; g.lineWidth = Math.max(0.5, 1.5 * u);
        g.beginPath(); g.moveTo(104 * u, my); g.lineTo(104 * u, hpx); g.stroke();
        bridgeMargin(wrap, stage, u, dpr, marginEndUnits, pageH);
      } else if (ext) ext.remove();
    } else if (!chatCollapsed) {
      wrap.style.height = (wrap.clientWidth * PAGE) / 1200 + "px";
    } else {
      fillMobileCollapsed();
    }
  }
  // iPhone collapsed chat: the board fills the screen; continue the ruled paper (lines + red margin) below the page
  // with the same pitch and phase as the visible page, so no page edge or band shows.
  function pageH0(wrap) { return (wrap.clientWidth * PAGE) / 1200; }
  function fillMobileCollapsed() {
    const wrap = $("ltCanvasWrap"), stage = $("ltBoardStage"), cv = $("ltCanvas");
    wrap.style.height = pageH0(wrap) + "px";
    let ext = stage.querySelector(".lt-ob-paper-ext");
    const pageH = (wrap.clientWidth * PAGE) / 1200;
    const top = wrap.offsetTop + pageH - 1;
    const wpx = wrap.clientWidth, hpx = Math.max(0, stage.clientHeight - top - 1);
    if (hpx <= 0) { if (ext) ext.remove(); return; }
    if (!ext) { ext = document.createElement("canvas"); ext.className = "lt-ob-paper-ext"; stage.appendChild(ext); }
    ext.style.left = wrap.offsetLeft + "px"; ext.style.top = top + "px";
    ext.style.width = wpx + "px"; ext.style.height = hpx + "px";
    const dpr = Math.min(3, window.devicePixelRatio || 1);
    ext.width = Math.round(wpx * dpr); ext.height = Math.round(hpx * dpr);
    const g = ext.getContext("2d");
    g.setTransform(dpr, 0, 0, dpr, 0, 0);
    let paper = "rgb(249, 246, 240)";
    try { const d = cv.getContext("2d").getImageData(Math.round(cv.width * 0.6), Math.round((wrap.scrollTop + pageH * 0.9) * cv.width / Math.max(1, cv.clientWidth)), 1, 1).data; if (d[3] > 0) paper = "rgb(" + d[0] + "," + d[1] + "," + d[2] + ")"; } catch (_) {}
    g.fillStyle = paper; g.fillRect(0, 0, wpx, hpx);
    const u = wpx / 1200, pitch = PITCH * u;
    // The engine rules each page at 100 + k*PITCH units (stopping 24 units before the page end) and draws the
    // red margin at 104 units, ending 20 units before the canvas end. Continue exactly that grid, with the
    // stroke widths scaled like the page (line widths are in board units), so the sheet is continuous.
    const pageTopUnits = wrap.scrollTop / u;           // canvas offset of the visible page top, in units
    const pageIdx = Math.round(pageTopUnits / PAGE);
    const base = pageIdx * PAGE - pageTopUnits;        // visible page's own top, units relative to the visible top
    // ruled lines: continue the page grid past the page end
    g.strokeStyle = "rgba(110,130,160,0.18)"; g.lineWidth = Math.max(0.5, 1.2 * u);
    for (let k = 0; ; k++) {
      const yu = base + 100 + k * PITCH;
      const yCss = yu * u - (pageH - 1);
      if (yCss > hpx) break;
      if (yu < base + PAGE - 24 && yu < pageTopUnits + pageH / u) continue; // already drawn on the page
      if (yCss < -2) continue;
      g.beginPath(); g.moveTo(30 * u, yCss); g.lineTo(wpx - 30 * u, yCss); g.stroke();
    }
    // red margin: from where the page's margin stops (canvas end - 20 units) straight down
    const canvasHUnits = (cv.height / (cv.width / Math.max(1, cv.clientWidth))) / u;
    const marginEndUnits = canvasHUnits - 20 - pageTopUnits;  // relative to visible top
    let my = marginEndUnits * u - (wrap.offsetTop - wrap.offsetTop) - (pageH - 1);
    my = Math.min(my, 0);
    g.strokeStyle = "rgba(200,110,110,0.22)"; g.lineWidth = Math.max(0.5, 1.5 * u);
    g.beginPath(); g.moveTo(104 * u, my); g.lineTo(104 * u, hpx); g.stroke();
    // bridge: the page margin stops 20 units above the canvas end, inside the visible wrap; draw that piece on top of the page
    bridgeMargin(wrap, stage, u, dpr, marginEndUnits, pageH);
  }
  // the notebook may scroll after fit(): keep the margin bridge in sync with the wrap's scroll position
  let bridgeHooked = false;
  function hookBridgeScroll() {
    if (bridgeHooked) return;
    bridgeHooked = true;
    $("ltCanvasWrap").addEventListener("scroll", () => { if (stage0HasExt()) requestAnimationFrame(() => fit()); }, { passive: true });
  }
  function stage0HasExt() { return !!$("ltBoardStage").querySelector(".lt-ob-paper-ext"); }
  function bridgeMargin(wrap, stage, u, dpr, marginEndUnits, pageH) {
    hookBridgeScroll();
    let br = stage.querySelector(".lt-ob-margin-bridge");
    const yStart = wrap.offsetTop + marginEndUnits * u;
    const yEnd = wrap.offsetTop + pageH + 1;
    if (yEnd <= yStart) { if (br) br.remove(); return; }
    if (!br) { br = document.createElement("canvas"); br.className = "lt-ob-margin-bridge"; stage.appendChild(br); }
    const w = 6;
    br.style.left = (wrap.offsetLeft + 104 * u - w / 2) + "px"; br.style.top = yStart + "px";
    br.style.width = w + "px"; br.style.height = (yEnd - yStart) + "px";
    br.width = Math.round(w * dpr); br.height = Math.round((yEnd - yStart) * dpr);
    const g = br.getContext("2d"); g.setTransform(dpr, 0, 0, dpr, 0, 0);
    g.strokeStyle = "rgba(200,110,110,0.22)"; g.lineWidth = Math.max(0.5, 1.5 * u);
    g.beginPath(); g.moveTo(w / 2, 0); g.lineTo(w / 2, yEnd - yStart); g.stroke();
  }
  function sizeChat() {
    if (desk) return;
    const chatPanel = $("ltChatPanel");
    if (chatCollapsed) {
      chatPanel.style.setProperty("height", Math.ceil($("ltComposer").getBoundingClientRect().height + 2) + "px", "important");
      chatPanel.style.setProperty("min-height", "0", "important");
      return;
    }
    const t = chatPanel.getBoundingClientRect().top;
    chatPanel.style.setProperty("height", Math.max(260, Math.round(window.innerHeight - t - 4)) + "px", "important");
    chatPanel.style.setProperty("min-height", "0", "important");
  }
  function scrollTop() {
    if (desk) return;
    const nav = document.querySelector(".navbar");
    const navH = nav ? nav.offsetHeight : 64;
    const target = (heroOn || returningOn) ? $("ltBoardStage") : $("ltMobileTutor");
    const top = target.getBoundingClientRect().top + window.scrollY - navH - 4;
    lockY = Math.max(0, top);
    window.scrollTo(0, lockY);
  }
  let lockY = null;
  window.addEventListener("scroll", () => { if (!desk && lockY != null && Math.abs(window.scrollY - lockY) > 2) window.scrollTo(0, lockY); }, { passive: true });
  function relayout() {
    fit(); scrollTop(); sizeChat();
    const t0 = performance.now();
    const tick = () => { scrollTop(); sizeChat(); if (performance.now() - t0 < 800) requestAnimationFrame(tick); };
    requestAnimationFrame(tick);
    setTimeout(() => { fit(); scrollTop(); sizeChat(); }, 650);
  }

  function mountHero() {
    const wrap = $("ltCanvasWrap");
    hero = document.createElement("div");
    hero.className = "lt-ob-hero";
    hero.id = "ltObHero";
    hero.innerHTML = '<div class="lt-mascot-host" id="ltObHeroHost"></div>';
    wrap.appendChild(hero);
    heroMascot = global.LucidTutorMascot ? global.LucidTutorMascot.create($("ltObHeroHost"), { tutor: "graham" }) : null;
  }
  function heroExit() {
    heroOn = false;
    hero.classList.add("is-out");
    // cream veil hides the canvas while it resizes out of hero mode (avoids a blank/black flash)
    const veil = document.createElement("div");
    veil.className = "lt-ob-veil";
    $("ltCanvasWrap").appendChild(veil);
    setTimeout(() => veil.classList.add("is-out"), 750);
    setTimeout(() => veil.remove(), 1150);
    setTimeout(() => { hero.remove(); heroMascot = null; }, 650);
    document.body.classList.remove("lt-ob-first");
    $("ltCanvasWrap").removeAttribute("data-hero");
    relayout();
  }

  // ---------- greeting (first visit) ----------
  function unitsH() { const w = $("ltCanvasWrap"); return (w.clientHeight * 1200) / Math.max(1, w.clientWidth); }
  // First-visit greeting: the group (Graham + handwriting + hint) is centred in the visible board,
  // and the hint arrow always starts a clear gap after the measured end of "type it or upload it".
  const HINT = "type it or upload it", HINT_W4 = 361; // measured rendered width of the hint at size 4.0 (board units)
  const greetShift = { dx: 0, dy: 0 };
  function greetSteps() {
    const dx = greetShift.dx, dy = greetShift.dy;
    const hx = 600 + dx, hy = 520 + dy;
    let size = 4.0, w = HINT_W4;
    const gap = 34, right = 1176;
    const items = [
      lab("Hi! I'm Graham.", 600 + dx, 260 + dy, 6.6, null), lab("What do you want", 600 + dx, 340 + dy, 6.6, null), lab("to learn?", 600 + dx, 420 + dy, 6.6, null),
    ];
    if (desk) {
      // arrow to the right of the hint; shrink the hint a little if the arrow would not fit
      const len = 60;
      if (hx + w + gap + len > right) { size = Math.max(3.0, 4.0 * (right - gap - len - hx) / w); w = HINT_W4 * size / 4.0; }
      const ax = hx + w + gap;
      items.push(lab(HINT, hx, hy, size, "orange"), { t: "arrow", from: [ax, hy - 15], to: [ax + len, hy - 15], color: "orange" });
    } else {
      // iPhone: the arrow points down to the chat, on its own line below the hint, past the end of the words
      items.push(lab(HINT, hx, hy, size, "orange"), { t: "arrow", from: [Math.min(1120, hx + w + gap + 120), hy + 28], to: [Math.min(1120, hx + w + gap + 120), hy + 120], color: "orange" });
    }
    return [{ say: "Hi! I'm Graham. What do you want to learn?", diagram: marks(0, items) }];
  }
  // measure the drawn group and shift it so it is centred in the visible board (stage) area
  function centerGreeting() {
    if (!heroOn) return;
    const stage = $("ltBoardStage"), wrap = $("ltCanvasWrap"), cv = $("ltCanvas"), hero = $("ltObHero");
    if (!stage || !wrap || !cv || !hero) return;
    const sr = stage.getBoundingClientRect(), wr = wrap.getBoundingClientRect();
    const scale = wr.width / Math.max(1, wrap.offsetWidth || wr.width); // desktop shell may scale
    const u = cv.getBoundingClientRect().width / 1200; // px per board unit
    // Graham's visible pixels (the img box has transparent padding)
    let gb = null;
    const img = Array.from(hero.querySelectorAll("img")).find((i) => i.offsetWidth && getComputedStyle(i).opacity !== "0") || hero.querySelector("img");
    try {
      const c = document.createElement("canvas"); c.width = img.naturalWidth; c.height = img.naturalHeight;
      const g = c.getContext("2d"); g.drawImage(img, 0, 0);
      const d = g.getImageData(0, 0, c.width, c.height).data;
      let x0 = 1e9, y0 = 1e9, x1 = -1, y1 = -1;
      for (let y = 0; y < c.height; y++) for (let x = 0; x < c.width; x++) if (d[(y * c.width + x) * 4 + 3] > 24) { if (x < x0) x0 = x; if (x > x1) x1 = x; if (y < y0) y0 = y; if (y > y1) y1 = y; }
      const ir = img.getBoundingClientRect();
      gb = { l: ir.left + x0 / c.width * ir.width, r: ir.left + (x1 + 1) / c.width * ir.width, t: ir.top + y0 / c.height * ir.height, b: ir.top + (y1 + 1) / c.height * ir.height };
    } catch (_) { const hr = hero.getBoundingClientRect(); gb = { l: hr.left, r: hr.right, t: hr.top, b: hr.bottom }; }
    // handwriting ink on the canvas, page 1
    let tb = null;
    try {
      const d = cv.getContext("2d").getImageData(0, 0, cv.width, Math.min(cv.height, Math.round(cv.width * 800 / 1200))).data;
      let x0 = 1e9, y0 = 1e9, x1 = -1, y1 = -1;
      for (let y = 0; y < Math.min(cv.height, Math.round(cv.width * 800 / 1200)); y++) for (let x = 0; x < cv.width; x++) {
        const i = (y * cv.width + x) * 4;
        if (d[i + 3] > 20 && (d[i] + d[i + 1] + d[i + 2] < 600 || d[i] - d[i + 2] > 70)) { if (x < x0) x0 = x; if (x > x1) x1 = x; if (y < y0) y0 = y; if (y > y1) y1 = y; }
      }
      const cr = cv.getBoundingClientRect();
      if (x1 >= 0) tb = { l: cr.left + x0 / cv.width * cr.width, r: cr.left + (x1 + 1) / cv.width * cr.width, t: cr.top + y0 / cv.width * cr.width, b: cr.top + (y1 + 1) / cv.width * cr.width };
    } catch (_) {}
    if (!tb) return;
    const gl = Math.min(gb.l, tb.l), gr = Math.max(gb.r, tb.r), gt = Math.min(gb.t, tb.t), gbm = Math.max(gb.b, tb.b);
    // visible board: inside the stage border
    const bl = sr.left + scale, brr = sr.right - scale, bt = sr.top + scale, bb = sr.bottom - scale;
    const sx = ((bl + brr) / 2 - (gl + gr) / 2) / u, sy = ((bt + bb) / 2 - (gt + gbm) / 2) / u;
    if (Math.abs(sx) < 0.6 && Math.abs(sy) < 0.6) return;
    greetShift.dx += sx; greetShift.dy += sy;
    hero.style.transition = "none";
    hero.style.transform = "translate(" + (greetShift.dx * u / scale) + "px," + (greetShift.dy * u / scale) + "px)";
    redrawGreeting();
  }
  let greetPasses = 0;
  function redrawGreeting() {
    if (++greetPasses > 4) return;
    S.steps = greetSteps();
    api.rebuildScript({ preserveTime: false, autoplay: false });
    S.engine.scrub(1);
    requestAnimationFrame(() => requestAnimationFrame(centerGreeting));
  }
  function readingStep() {
    // pencil doodle: a little document being skimmed with a magnifier
    const y0 = 560;
    const x0 = 600;
    return { say: "Ooh, Lecture 7. Reading it now.", diagram: marks(0, [
      { t: "rect", x: x0, y: y0, w: 78, h: 100 },
      ln([x0 + 14, y0 + 24], [x0 + 62, y0 + 24], null), ln([x0 + 14, y0 + 46], [x0 + 62, y0 + 46], null), ln([x0 + 14, y0 + 68], [x0 + 48, y0 + 68], null),
      { t: "ellipse", x: x0 + 70, y: y0 + 64, rx: 26, ry: 26, color: "orange" },
      ln([x0 + 88, y0 + 84], [x0 + 112, y0 + 110], "orange"),
      lab("reading Lecture 7...", x0 + 140, y0 + 72, 4.8, "orange"),
    ]) };
  }

  // ---------- course notebooks ----------
  const MAP = [
    { say: "Your new course, with a plan that finishes before Friday.",
      lines: ["_Gross Anatomy: Upper limb_", "1) Brachial plexus", "2) Nerve injuries", "3) Muscles of the arm", "4) Cubital fossa", "Exam: Friday"],
      diagram: marks(0, [
        lab("<- today", 780, L(0, 1), 4.6, "orange"),
        { t: "rect", x: 600, y: L(0, 5) - 56, w: 70, h: 60, color: "orange" },
        ln([600, L(0, 5) - 40], [670, L(0, 5) - 40], "orange"),
        ln([618, L(0, 5) - 66], [618, L(0, 5) - 48], "orange"), ln([652, L(0, 5) - 66], [652, L(0, 5) - 48], "orange"),
        lab("F", 625, L(0, 5) - 4, 4, "orange"),
      ]) },
  ];
  const CASE = [
    { new_page: true, say: "You like cases, so we start with a patient.",
      lines: ["_Brachial plexus_", "Case: wrist drop after a", "midshaft humerus fracture.", "Which nerve? Let's trace it."],
      diagram: marks(1, styleItems("cases first")) },
  ];
  const STRIKE = { say: "Got it, diagrams first.", diagram: marks(1, [ln([396, 22], [654, 20], "orange"), lab("diagrams first", 672, 36, 4.4, "orange")]) };
  function plexus(from, to) {
    const P = global.LucidQCPacks && global.LucidQCPacks.plexus;
    const steps = P.lesson.slice(from, to).map((s) => shiftStep(s, 2));
    if (from === 0) {
      steps[0] = Object.assign({}, steps[0], { new_page: true, say: "Diagram first: the whole plexus.",
        diagram: Object.assign({}, steps[0].diagram, { items: marks(2, styleItems("diagrams first")).items.concat(steps[0].diagram.items) }) });
    }
    return steps;
  }
  const MAP_DONE = { say: "Brachial plexus, done. Next up: nerve injuries.", diagram: marks(0, [
    ln([772, L(0, 1) - 18], [946, L(0, 1) - 20], "orange"),
    ln([968, L(0, 1) - 26], [988, L(0, 1) - 4], "green"), ln([988, L(0, 1) - 4], [1032, L(0, 1) - 48], "green"),
    lab("<- next", 720, L(0, 2), 4.6, "orange"),
  ]) };
  const WARM = { new_page: true, say: "Warm-up from last time: which cord gives the radial nerve?",
    lines: ["_Nerve injuries_", "Warm-up: which cord", "gives the radial nerve?"],
    diagram: marks(3, styleItems("diagrams first").concat([lab("from Lecture 7", 680, L(0, 0), 4.4, "orange")])) };
  const WARM_WIN = { say: "Yes! Posterior cord. That's where the radial nerve story starts.", lines: ["= posterior cord"],
    diagram: marks(3, [ln([720, L(0, 3) - 26], [740, L(0, 3) - 4], "green"), ln([740, L(0, 3) - 4], [784, L(0, 3) - 48], "green")]) };
  const CS_NOTE = [
    { lines: ["_Hash tables_", "1) h(k) = k mod m", "2) collision? chain it", "3) avg lookup: O(1)"],
      diagram: marks(0, styleItems("step by step").concat([
        { t: "rect", x: 860, y: L(0, 1) - 50, w: 60, h: 50 }, { t: "rect", x: 860, y: L(0, 1), w: 60, h: 50 }, { t: "rect", x: 860, y: L(0, 1) + 50, w: 60, h: 50 },
        { t: "arrow", from: [930, L(0, 1) + 25], to: [1010, L(0, 1) + 25] }, { t: "ellipse", x: 1040, y: L(0, 1) + 25, rx: 26, ry: 22 },
        { t: "arrow", from: [1070, L(0, 1) + 25], to: [1110, L(0, 1) + 25] }, { t: "ellipse", x: 1136, y: L(0, 1) + 25, rx: 20, ry: 18 },
        lab("p. 6", 1080, 690, 4.4, null),
      ])) },
  ];

  // ---------- docked card (same component as the pinned Quick Check) ----------
  function mountCard() {
    card = document.createElement("section");
    card.className = "lt-qcx lt-qcp-card lt-ob-card";
    card.id = "ltObCard";
    card.hidden = true;
    const composer = $("ltComposer");
    composer.parentNode.insertBefore(card, composer);
  }
  function setCard(html, cls) {
    card.className = "lt-qcx lt-qcp-card lt-ob-card" + (cls ? " " + cls : "");
    card.innerHTML = html;
    card.hidden = false;
    card.classList.remove("is-spring"); void card.offsetWidth; card.classList.add("is-spring");
    setTimeout(() => card.classList.remove("is-spring"), 1500);
    requestAnimationFrame(scrollChat);
  }
  function hideCard() { card.hidden = true; card.innerHTML = ""; }

  const STYLES = [
    { k: "cases", em: icon("case", 22), t: "Clinical cases first", s: "Start from a patient" },
    { k: "diagrams", em: icon("pencil", 22), t: "Diagrams first", s: "Sketch it, then name it" },
    { k: "steps", em: icon("steps", 22), t: "Step by step", s: "One idea at a time" },
    { k: "quiz", em: icon("quiz", 22), t: "Quiz me a lot", s: "Quick Checks as we go" },
  ];
  function styleCard(subject) {
    return new Promise((res) => {
      const tick = '<span class="tick"><svg viewBox="0 0 24 24" width="12" height="12" fill="none" stroke="currentColor" stroke-width="3.4" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12.5l4.5 4.5L19 7"/></svg></span>';
      setCard('<div class="lt-qcx-head"><span class="lt-qcx-tag is-soft">How do you learn best in ' + esc(subject) + "?</span></div>" +
        '<div class="lt-ob-sub">Pick any. <b>You can change this anytime.</b></div>' +
        '<div class="lt-ob-styles">' + STYLES.map((x) => '<button type="button" class="lt-ob-style" data-k="' + x.k + '">' + tick + '<span class="em">' + x.em + "</span><b>" + esc(x.t) + "</b><small>" + esc(x.s) + "</small></button>").join("") + "</div>" +
        '<div class="lt-ob-row2"><button type="button" class="lt-ob-ghost" id="ltObFigure">Let Graham figure it out</button>' +
        '<button type="button" class="lt-ob-go" id="ltObGo" disabled>Start lesson →</button></div>');
      const picked = new Set();
      card.querySelectorAll(".lt-ob-style").forEach((b) => b.addEventListener("click", () => {
        const k = b.getAttribute("data-k");
        if (picked.has(k)) picked.delete(k); else picked.add(k);
        b.classList.toggle("is-on", picked.has(k));
        $("ltObGo").disabled = !picked.size;
      }));
      $("ltObGo").addEventListener("click", () => res(Array.from(picked)));
      $("ltObFigure").addEventListener("click", () => res([]));
    });
  }

  const ICON_CLOUD = '<svg viewBox="0 0 24 24" width="__S__" height="__S__" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M7 17.5A4.5 4.5 0 0 1 6.6 8.6 6 6 0 0 1 18.2 9.3 4.1 4.1 0 0 1 17.5 17.5"/><path d="M12 20.5V11.5"/><path d="M8.7 14.6 12 11.3l3.3 3.3"/></svg>';
  const upIcon = (px) => ICON_CLOUD.replace(/__S__/g, String(px));
  const FILE = { name: "Upper Limb – Lecture 7.pdf", size: "8.4 MB", meta: "42 slides" };
  const TYPES = "PDF, slides, docs, photos";

  // First-visit greeting: only the time-of-day line "<Time>, <Name>. Ready when you are."
  // Morning 4-12, Afternoon 12-5, Evening 5-10, Late night 10pm-4am. ?hour=<0-23> forces the time of day (for screenshots).
  function greetingLine() {
    const hq = new URLSearchParams(location.search).get("hour");
    const hr = hq != null && hq !== "" && isFinite(+hq) ? Math.max(0, Math.min(23, Math.floor(+hq))) : new Date().getHours();
    const tod = hr >= 4 && hr < 12 ? "Morning" : hr >= 12 && hr < 17 ? "Afternoon" : hr >= 17 && hr < 22 ? "Evening" : "Late night";
    return tod + ", MaKhaila. Ready when you are.";
  }
  function welcome(line, chipsFor) {
    const empty = $("ltChatEmpty");
    empty.hidden = false;
    // first-visit empty state: greeting centred in the chat's empty area; starter chips sit right above the composer
    empty.innerHTML = '<div class="lt-ob-hello-group"><img class="lt-ob-hello-logo" src="' + LOGO + '" alt="" aria-hidden="true"><div class="lt-ob-hello">' + esc(line || greetingLine()) + "</div></div>";
    let chips = $("ltObChips");
    if (!chips) {
      chips = document.createElement("div");
      chips.id = "ltObChips"; chips.className = "lt-ob-chips lt-ob-ex";
      chips.innerHTML = (chipsFor || ['Exam Friday on the brachial plexus', 'Big-O, explained simply', 'Check my chain rule homework']).map((t) => '<button type="button">' + esc(t) + "</button>").join("");
      const composer = $("ltComposer");
      composer.parentNode.insertBefore(chips, composer);
    }
    chips.hidden = false;
    document.body.classList.add("lt-ob-chat-empty");
    if (heroOn) document.body.classList.add("lt-ob-first");
    $("ltQuestion").setAttribute("placeholder", "Ask anything…");
  }
  // Returning-visit empty state (?returning=1): same layout as the first visit, but context-aware.
  // Rule: the greeting always offers to pick up where the student left off; the chips carry the specifics
  // (last topic and page, a weak spot from Quick Checks, the upcoming exam).
  async function returning() {
    heroExit();
    returningOn = true;
    fit();
    setCourse("anat");
    saved("Saved · Brachial plexus, 3 pages");
    openNotebook(MAP.concat(CASE, [STRIKE], plexus(0, 5)), 2);
    [0, 300, 1200, 2400].forEach((ms) => setTimeout(() => api.setCaption(""), ms));
    const tod = greetingLine().split(",")[0];
    welcome(tod + ", MaKhaila. Let's pick up where we left off.", ["Finish brachial plexus · page 4", "Redo the ulnar nerve check", "Quiz me for Friday's exam"]);
    document.body.classList.add("lt-ob-returning");
    beat("returning");
  }

  function endWelcome() {
    $("ltChatEmpty").hidden = true;
    const chips = $("ltObChips"); if (chips) chips.hidden = true;
    document.body.classList.remove("lt-ob-first", "lt-ob-chat-empty");
  }

  function plusMenu(on) {
    const menu = $("ltPlusMenu"), back = $("ltPlusBackdrop"), btn = $("ltPlusBtn");
    if (menu) menu.hidden = !on;
    if (back) back.hidden = !on;
    if (btn) { btn.setAttribute("aria-expanded", on ? "true" : "false"); btn.classList.toggle("is-open", !!on); }
  }
  // composer: LucidPie's existing "+" menu is the one way to attach things. Its first row is "Upload files" (cloud icon).
  function initUploadUi() {
    document.body.classList.add("lt-ob-up-cloud");
    const att = $("ltAttachFiles");
    if (att) {
      att.innerHTML = upIcon(20) + "<span>Upload files</span>";
      att.addEventListener("click", (e) => {
        e.preventDefault(); e.stopImmediatePropagation();
        plusMenu(false);
        if (!desk) iosMenu(true); else attachFile({});
      }, true);
    }
    const notes = $("ltFromNotes");
    if (notes) {
      const sv = notes.querySelector("svg"); if (sv) sv.remove();
      notes.insertAdjacentHTML("afterbegin", '<img class="lt-ob-pie" src="' + LOGO + '" alt="" width="19" height="19">');
      if (notes.querySelector("span")) notes.querySelector("span").textContent = "Add from LucidNotes";
      notes.addEventListener("click", (e) => { e.preventDefault(); e.stopImmediatePropagation(); notesPicker(!notesOpen()); }, true);
    }
    // empty-state cloud row = Upload files
    document.addEventListener("click", (e) => {
      if (!e.target.closest || !e.target.closest("#ltObUpload")) return;
      e.preventDefault(); e.stopImmediatePropagation();
      if (!desk) iosMenu(true); else dropFlash();
    }, true);
    // iOS sheet: any choice attaches the file (scripted)
    document.addEventListener("click", (e) => {
      const b = e.target.closest && e.target.closest("[data-ios]");
      if (!b || b.getAttribute("data-ios") === "cancel") return;
      iosMenu(false);
      if (!askStarted) attachFile({});
    }, true);
    // full chat-window drop overlay (cloud) / compact one for clip once the zone is gone
    const panel = $("ltChatPanel");
    panel.classList.add("lt-ob-droppanel");
    const ov = document.createElement("div");
    ov.className = "lt-ob-drop";
    ov.id = "ltObDrop";
    ov.innerHTML = '<div class="in"><span class="big">' + upIcon(54) + "</span><b>Drop files here</b><small>" + TYPES + "</small></div>";
    panel.appendChild(ov);
    let depth = 0;
    panel.addEventListener("dragenter", (e) => { e.preventDefault(); depth++; dropShow(true); });
    panel.addEventListener("dragover", (e) => { e.preventDefault(); });
    panel.addEventListener("dragleave", () => { depth = Math.max(0, depth - 1); if (!depth) dropShow(false); });
    panel.addEventListener("drop", (e) => { e.preventDefault(); depth = 0; dropShow(false); attachFile({}); });
  }
  // LucidNotes picker: saved tutor-session notebooks grouped by class, newest first (pinned in the chat area above the composer)
  let notesEl = null;
  const notesOpen = () => !!(notesEl && !notesEl.hidden);
  const NOTEBOOKS = [
    { cls: "Gross Anatomy · Upper limb", dot: "#E86A17", items: [["Brachial plexus", "3 pages · Today"], ["Lecture 7 · Upper limb nerves", "2 pages · Yesterday"]] },
    { cls: "CS 226 · Data Structures", dot: "#0D9488", items: [["Hash tables", "6 pages · 2 days ago"], ["Binary search trees", "4 pages · Last week"]] },
    { cls: "Calculus I", dot: "#7c3aed", items: [["Chain rule", "2 pages · Last week"]] },
  ];
  function notesPicker(on) {
    if (!notesEl) {
      notesEl = document.createElement("section");
      notesEl.className = "lt-qcx lt-qcp-card lt-ob-card lt-ob-notes";
      notesEl.id = "ltObNotes";
      notesEl.innerHTML = '<div class="lt-qcx-head"><img class="lt-ob-pie" src="' + LOGO + '" alt="" width="18" height="18"><span class="lt-qcx-tag is-soft">Add from LucidNotes</span><span class="lt-ob-hint">Session notebooks · newest first</span></div>' +
        NOTEBOOKS.map((g) => '<div class="lt-ob-ngrp"><span class="dot" style="background:' + g.dot + '"></span>' + esc(g.cls) + "</div>" +
          g.items.map((it) => '<button type="button" class="lt-ob-nrow"><img class="lt-ob-pie" src="' + LOGO + '" alt="" width="20" height="20"><span><b>' + esc(it[0]) + "</b><small>" + esc(it[1]) + "</small></span></button>").join("")).join("");
      document.body.appendChild(notesEl);
    }
    notesEl.hidden = !on;
    if (on) {
      // float the picker above the open "+" menu so both are visible
      const panel = $("ltChatPanel"), menu = $("ltPlusMenu");
      const pr = panel.getBoundingClientRect(), mr = menu.getBoundingClientRect();
      // fixed to the viewport so the phone's chat panel (overflow hidden) never clips it; may float over the board
      notesEl.style.left = Math.round(pr.left + 10) + "px";
      notesEl.style.right = Math.round(window.innerWidth - pr.right + 10) + "px";
      notesEl.style.bottom = Math.round(window.innerHeight - mr.top + 8) + "px";
      const nav = document.querySelector(".navbar");
      notesEl.style.maxHeight = Math.round(mr.top - (nav ? nav.getBoundingClientRect().bottom : 0) - 16) + "px";
    }
    if (on) { notesEl.classList.remove("is-spring"); void notesEl.offsetWidth; notesEl.classList.add("is-spring"); }
  }

  let askStarted = false;
  function dropShow(on) {
    $("ltObDrop").classList.toggle("is-on", on);
  }
  function dropFlash() { dropShow(true); setTimeout(() => dropShow(false), 1100); }

  // iOS-style action menu (iPhone): Photo Library / Take Photo / Choose File
  function iosMenu(on) {
    let m = $("ltObIos");
    if (!on) { if (m) { m.classList.remove("is-in"); setTimeout(() => m.remove(), 320); } return; }
    if (m) return;
    m = document.createElement("div");
    m.id = "ltObIos";
    m.className = "lt-ob-ios";
    const ic = (k) => icon(k, 24);
    m.innerHTML = '<div class="shade"></div><div class="grp">' +
      '<button type="button" data-ios="photo"><span>Photo Library</span>' + ic("image") + "</button>" +
      '<button type="button" data-ios="camera"><span>Take Photo</span>' + ic("camera") + "</button>" +
      '<button type="button" data-ios="file"><span>Choose File</span>' + ic("folder") + "</button>" +
      '</div><button type="button" class="cancel" data-ios="cancel">Cancel</button>';
    document.body.appendChild(m);
    requestAnimationFrame(() => m.classList.add("is-in"));
    m.querySelector(".shade").addEventListener("click", () => iosMenu(false));
    m.querySelector(".cancel").addEventListener("click", () => iosMenu(false));
  }

  // attachment chip above the input: file-type icon, name, size, thin progress bar that fills, then settles
  function attachFile(o) {
    o = o || {};
    const row = $("ltAttachRow");
    row.hidden = false;
    row.innerHTML = '<div class="lt-ob-chip is-up" id="ltObChip"><span class="ft">PDF</span>' +
      '<span class="mt"><b>' + esc(FILE.name) + '</b><small><span class="sz">' + FILE.size + '</span> · <span class="pc">0%</span></small></span>' +
      '<button type="button" class="x" aria-label="Remove file">×</button><i class="bar"><u></u></i></div>';
    const chip = $("ltObChip"), bar = chip.querySelector(".bar u"), pc = chip.querySelector(".pc");
    const target = o.hold != null ? o.hold : 100, dur = o.duration || 1300;
    return new Promise((res) => {
      const t0 = performance.now();
      const step = (now) => {
        const u = Math.min(1, (now - t0) / dur);
        const p = Math.round(target * (1 - Math.pow(1 - u, 2)));
        bar.style.width = p + "%"; pc.textContent = p + "%";
        if (u < 1) return requestAnimationFrame(step);
        if (target >= 100) {
          chip.classList.remove("is-up"); chip.classList.add("is-done");
          chip.querySelector("small").innerHTML = FILE.meta + " · " + FILE.size + " · ready";
        }
        res();
      };
      requestAnimationFrame(step);
    });
  }

  // ---------- subject switcher: pinned in the chat, not a pop-up ----------
  let drawerAt = 0;
  function pillOpen(on) { const p = $("ltCoursePill"); if (p) { p.classList.toggle("is-open", on); p.setAttribute("aria-expanded", on ? "true" : "false"); } }
  const mi = (d) => '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">' + d + "</svg>";
  function openDrawer(opts) {
    opts = opts || {};
    drawerAt = performance.now();
    pillOpen(true);
    setCard('<div class="lt-qcx-head"><span class="lt-qcx-tag is-soft">Your subjects</span><span class="lt-ob-hint">Everything auto-saves</span></div>' +
      ["anat", "cs", "calc"].map((k) => {
        const c = COURSES[k];
        return '<div class="lt-ob-crow"><button type="button" class="lt-ob-course' + (k === course ? " is-cur" : "") + '" data-course="' + k + '">' +
          '<span class="tile" style="background:' + c.tile + '">' + c.em + "</span>" +
          "<span><b>" + esc(c.label) + "</b><small>" + esc(c.where) + " · " + esc(c.topics) + '</small><span class="lt-ob-prog"><i style="width:' + c.prog + "%;background:" + c.dot + '"></i></span></span>' +
          '<span class="right">' + esc(c.style) + "<span>" + esc(c.tag) + "</span></span></button>" +
          '<button type="button" class="lt-ob-more' + (opts.menuFor === k ? " is-on" : "") + '" data-more="' + k + '" aria-label="Options for ' + esc(c.label) + '">⋯</button>' +
          (opts.menuFor === k ? '<div class="lt-ob-cmenu" role="menu">' +
            '<button type="button">' + mi('<path d="M4 20h4L19 9l-4-4L4 16z"/>') + "Rename</button>" +
            '<button type="button">' + mi('<path d="M12 3l2.4 5 5.6.7-4.1 3.9 1 5.5L12 15.3 7.1 18.1l1-5.5L4 8.7 9.6 8z"/>') + "Change learning style</button>" +
            '<button type="button" class="warn">' + mi('<rect x="3" y="4" width="18" height="5" rx="1"/><path d="M5 9v10h14V9M10 13h4"/>') + "Archive</button></div>" : "") +
          "</div>";
      }).join("") +
      '<button type="button" class="lt-ob-newsub">+ New subject</button>', "lt-ob-subjects");
    card.querySelectorAll(".lt-ob-more").forEach((b) => b.addEventListener("click", (e) => { e.stopPropagation(); const k = b.getAttribute("data-more"); openDrawer({ menuFor: card.querySelector(".lt-ob-cmenu") && b.classList.contains("is-on") ? null : k }); }));
    return { el: card, close: () => { pillOpen(false); hideCard(); } };
  }
  function swapChat(to) {
    const l = $("ltChat");
    if (course) chats[course] = l.innerHTML;
    l.innerHTML = chats[to] || "";
    setTimeout(scrollChat, 50);
  }

  // ---------- quick check (warm-up) ----------
  function quickCheck(choices, correct) {
    return new Promise((res) => {
      setCard('<div class="lt-qcx-head"><span class="lt-qcx-tag">Warm-up · from Brachial plexus</span><span class="lt-qcx-pts"><img src="' + BROWNIE + '" alt="" width="16" height="16">+25 Brownie Pts</span></div>' +
        '<div class="lt-qcx-choices">' + choices.map((c) => '<button type="button" class="lt-qcx-choice" data-c="' + esc(c) + '">' + esc(c) + "</button>").join("") + "</div>" +
        '<div class="lt-qcx-row"><button type="button" class="lt-qcx-help">Help me</button></div><div class="lt-qcx-feedback" hidden></div>');
      card.querySelectorAll(".lt-qcx-choice").forEach((b) => b.addEventListener("click", () => {
        const ok = b.getAttribute("data-c") === correct;
        card.querySelectorAll(".lt-qcx-choice, .lt-qcx-help").forEach((x) => { x.disabled = true; });
        b.classList.add(ok ? "is-ok" : "is-amber");
        userMsg(esc(b.getAttribute("data-c")));
        res({ ok, el: b });
      }));
    });
  }
  async function celebrate(fromEl) {
    const pill = $("ltBpPill");
    const from = fromEl.getBoundingClientRect(), to = pill.getBoundingClientRect();
    const fly = document.createElement("div");
    fly.className = "lt-qcx-fly";
    fly.innerHTML = '<img src="' + BROWNIE + '" alt="" width="22" height="22">+25';
    document.body.appendChild(fly);
    const x0 = from.left + from.width / 2 - 34, y0 = from.top + from.height / 2 - 16, x1 = to.left + to.width / 2 - 34, y1 = to.top + to.height / 2 - 16;
    fly.style.left = "0px"; fly.style.top = "0px";
    await fly.animate([
      { transform: "translate(" + x0 + "px," + y0 + "px) scale(.6)", opacity: 0 },
      { transform: "translate(" + x0 + "px," + (y0 - 40) + "px) scale(1.25)", opacity: 1, offset: 0.25 },
      { transform: "translate(" + (x0 + x1) / 2 + "px," + Math.min(y0, y1) / 2 + "px) scale(1.05)", opacity: 1, offset: 0.65 },
      { transform: "translate(" + x1 + "px," + y1 + "px) scale(.55)", opacity: 0.2 },
    ], { duration: 1300, easing: "cubic-bezier(.4,.0,.2,1)", fill: "forwards" }).finished;
    fly.remove();
    const before = S.brownie.score | 0;
    api.bpAward(25, "Warm-up nailed");
    const after = S.brownie.score | 0;
    const count = $("ltBpCount");
    pill.classList.remove("is-pop", "lt-qcx-bump"); void pill.offsetWidth; pill.classList.add("is-pop", "lt-qcx-bump");
    const t0 = performance.now();
    await new Promise((r) => { const tick = () => { const p = Math.min(1, (performance.now() - t0) / 700); if (count) count.textContent = Math.round(before + (after - before) * p) + " Brownie Pts"; if (p < 1) requestAnimationFrame(tick); else r(); }; requestAnimationFrame(tick); });
  }
  function cheer() { document.querySelectorAll(".lt-mascot-host").forEach((h) => { h.classList.remove("lt-qcx-cheer"); void h.offsetWidth; h.classList.add("lt-qcx-cheer"); }); }
  function setBrownie(n) { S.brownie.score = n; api.persistBrownie(); api.renderBrownieUi(); }
  function beat(name) { document.body.dataset.obBeat = name; }

  // ---------- the flow ----------
  async function run() {
    // 1) first visit
    beat("first");
    welcome();
    say("Hi! I'm Graham. What do you want to learn?");
    await writeSteps(greetSteps(), { fresh: true, rate: 2.6 });
    centerGreeting();
    beat("greeted");
    // 2) upload + ask
    if (desk) {
      // desktop: drag Upper Limb – Lecture 7.pdf over the chat window, then drop it
      await sleep(900);
      dropShow(true);
      beat("dragover");
      await sleep(1700);
      dropShow(false);
    } else {
      // iPhone: + menu -> Upload files -> iOS sheet -> Choose File
      await waitClick("#ltPlusBtn");
      beat("plusmenu");
      await sleep(1300);
      await waitClick("#ltAttachFiles");
      iosMenu(true);
      beat("picker");
      await waitClick('[data-ios="file"]');
      iosMenu(false);
    }
    attachFile({});
    beat("attached");
    const ask1 = await nextAsk();
    endWelcome();
    { const row = $("ltAttachRow"); row.innerHTML = ""; row.hidden = true; }
    userMsg('<div class="lt-ob-att"><span class="tile">PDF</span><span>Upper Limb – Lecture 7.pdf<small>42 slides</small></span></div>' + esc(ask1.text));
    const reading = tutorMsg('<span class="lt-ob-reading"><span class="dot"></span><span class="dot"></span><span class="dot"></span>Reading your Lecture 7…</span>');
    say("Ooh, Lecture 7. Reading it now.");
    await writeSteps([readingStep()], { rate: 2.4 });
    await sleep(400);
    reading.querySelector(".body").innerHTML = "Read all 42 slides. I made you a course, <b>Gross Anatomy · Upper limb</b>, with a 4-topic plan that's done before Friday.";
    // new course: Graham steps out of the hero spot, the notebook becomes the course notebook
    heroExit();
    setCourse("anat", true);
    beat("course");
    await sleep(450);
    S.steps = [];
    await writeSteps(MAP, { fresh: true, rate: 3.4 });
    saved("Saved · Topic map");
    // 3) how do you learn best (per course)
    const picks = await styleCard("Anatomy");
    hideCard();
    const names = { cases: "cases first", diagrams: "diagrams first", steps: "step by step", quiz: "lots of Quick Checks" };
    const line = picks.length ? picks.map((k) => names[k]).join(", ") : "I'll figure it out as we go";
    tutorMsg("Got it: <b>" + esc(line) + "</b>." + '<div class="lt-ob-tag">✓ Saved for Anatomy · change anytime</div>');
    say(picks.length ? "Cases first, with lots of Quick Checks. Let's go!" : "I'll figure it out as we go.");
    beat("styled");
    // 4) first lesson, quiet style line on top
    await writeSteps(CASE, { rate: 3.4 });
    saved("Saved · Brachial plexus, 1 page");
    beat("lesson");
    // 5) change mid-session by just saying it
    const ask2 = await nextAsk();
    userMsg(esc(ask2.text));
    tutorMsg("Got it, <b>diagrams first</b> for Anatomy. I'll remember that for this course." + '<div class="lt-ob-tag">✓ Anatomy style: Diagrams first</div>');
    COURSES.anat.style = "Diagrams first";
    say("Got it, diagrams first for Anatomy.");
    await writeSteps([STRIKE], { rate: 3 });
    await writeSteps(plexus(0, 5), { rate: 6.5 });
    saved("Saved · Brachial plexus, 2 pages");
    beat("changed");
    await sleep(900);

    // ---- later: returning visit ----
    const cut = document.createElement("div");
    cut.className = "lt-ob-cut";
    cut.innerHTML = '<img src="' + LOGO + '" alt=""><b>Later that day</b><span>MaKhaila opens LucidPie again</span>';
    document.body.appendChild(cut);
    requestAnimationFrame(() => cut.classList.add("is-in"));
    await sleep(600);
    beat("cut");
    setBrownie(170);
    $("ltChat").innerHTML = "";
    chats.cs = "";
    openNotebook(MAP.concat(CASE, [STRIKE], plexus(0, 5)), 2);
    api.setCaption("Welcome back, MaKhaila!");
    await sleep(1300);
    cut.classList.remove("is-in");
    setTimeout(() => cut.remove(), 500);
    // 8) welcome back, resume (session check rides along quietly)
    tutorMsg("Welcome back, MaKhaila! Pick up at <b>Brachial plexus, page 3</b>?" +
      '<div class="lt-ob-acts"><button type="button" class="lt-ob-act is-primary" id="ltObResume">Pick up here</button><button type="button" class="lt-ob-act">Start at page 1</button></div>' +
      '<div class="lt-ob-check" id="ltObCheckA">Same as last time: <b>diagrams first</b>? <button type="button" class="lt-ob-ok" aria-label="Yes, same as last time">' + icon("check", 16) + '</button><button type="button">Change</button></div>');
    say("Welcome back! Pick up at the brachial plexus, page 3?");
    saved("Saved · Brachial plexus, 2 pages");
    beat("welcome");
    await waitClick("#ltObResume");
    document.querySelectorAll(".lt-ob-act").forEach((b) => { b.disabled = true; });
    const ca = $("ltObCheckA"); if (ca) { ca.classList.add("is-done"); ca.innerHTML = "✓ Diagrams first, like last time"; }
    // 7) finish the topic, then the next topic from the map
    await writeSteps(plexus(5, 7), { rate: 4.2 });
    saved("Saved · Brachial plexus, 2 pages");
    S.engine.goToPage(0);
    await writeSteps([MAP_DONE], { rate: 3.2, page: 0 });
    COURSES.anat.where = "Nerve injuries · page 4"; COURSES.anat.prog = 30;
    tutorMsg("Brachial plexus done ✓ Next up: <b>Nerve injuries</b> (from your Lecture 7). Start now or later?" +
      '<div class="lt-ob-acts"><button type="button" class="lt-ob-act is-primary" id="ltObNext">Start now</button><button type="button" class="lt-ob-act">Later</button></div>');
    beat("nextup");
    await waitClick("#ltObNext");
    document.querySelectorAll(".lt-ob-act").forEach((b) => { b.disabled = true; });
    await writeSteps([WARM], { rate: 3.4, page: 3 });
    const pick = await quickCheck(["Posterior cord", "Lateral cord", "Medial cord"], "Posterior cord");
    beat("warm");
    if (pick.ok) {
      const fb = card.querySelector(".lt-qcx-feedback");
      fb.hidden = false; fb.className = "lt-qcx-feedback is-ok";
      fb.innerHTML = '<span class="lt-qcx-check" aria-hidden="true"><svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12.5l4.5 4.5L19 7"/></svg></span><span>Nailed it! <b>+25 Brownie Points</b></span><img class="lt-qcx-brownie" src="' + BROWNIE + '" alt="" width="34" height="34">';
      cheer();
      setTimeout(() => celebrate(pick.el), 300);
      await writeSteps([WARM_WIN], { rate: 3.4 });
      cheer();
    }
    saved("Saved · Nerve injuries, 1 page");
    await sleep(1200);
    hideCard();
    // 6) switch subjects from the course chip
    beat("switch");
    await waitClick("#ltCoursePill");
    const dr = openDrawer();
    beat("drawer");
    await waitClick('[data-course="cs"]', dr.el);
    dr.close();
    pillOpen(false);
    swapChat("cs");
    setCourse("cs", true);
    openNotebook(CS_NOTE, 0);
    saved("Saved · Hash tables, 6 pages");
    tutorMsg("Welcome back to CS 226! We stopped at <b>Hash tables, page 6</b>." +
      '<div class="lt-ob-check" id="ltObCheckB">Same as last time: <b>step by step</b>? <button type="button" class="lt-ob-ok" id="ltObSame" aria-label="Yes, same as last time">' + icon("check", 16) + '</button><button type="button">Change</button></div>');
    say("Welcome back to CS 226! Same as last time, step by step?");
    beat("cs");
    await waitClick("#ltObSame");
    const cb = $("ltObCheckB"); if (cb) { cb.classList.add("is-done"); cb.innerHTML = "✓ Step by step, like last time"; }
    say("Step by step it is. Collisions, here we go.");
    beat("done");
  }

  // Screenshot helper (?gallery=1): first-visit screen with hooks to hold each upload state still.
  async function gallery() {
    const mode = new URLSearchParams(location.search).get("gallery");
    if (mode === "subjects") {
      // a returning student: Anatomy open, subjects list pinned in the chat
      heroExit(); heroOn = false;
      setCourse("anat");
      saved("Saved · Brachial plexus, 2 pages");
      openNotebook(MAP.concat(CASE, [STRIKE], plexus(0, 5)), 2);
      tutorMsg("Welcome back, MaKhaila! Pick up at <b>Brachial plexus, page 3</b>?");
      setTimeout(() => api.setCaption("Welcome back, MaKhaila!"), 400);
      window.__ob = { subjects: (menuFor) => openDrawer({ menuFor: menuFor || null }), close: () => { pillOpen(false); hideCard(); } };
      beat("gallery");
      return;
    }
    beat("first");
    welcome();
    say("Hi! I'm Graham. What do you want to learn?");
    await writeSteps(greetSteps(), { fresh: true, rate: 8 });
    centerGreeting();
    window.__ob = { notes: notesPicker, plus: plusMenu, drop: dropShow, menu: iosMenu, chip: (p) => attachFile({ hold: p, duration: 300 }) };
    beat("gallery");
  }
  function start(demoApi) {
    api = demoApi; S = api.state;
    S.demoMode = true;
    S.boardOptions = { pitch: PITCH };
    const params = new URLSearchParams(location.search);
    rate = parseFloat(params.get("rate")) || rate;
    const M = global.LucidHandwriting && global.LucidHandwriting.MARKERS;
    if (M) { M.orange = "#E86A17"; M.teal = "#0D9488"; }
    api.setVoiceEnabled(false);
    setBrownie(0);
    desk = window.innerWidth >= 960;
    document.body.classList.add("lt-qcx-demo", "lt-qcp-demo", "lt-ob-demo", "lt-ob-first");
    if (desk) document.body.classList.add("lt-qcp-desk", "lt-ob-desk");
    const wrap = $("ltCanvasWrap");
    wrap.dataset.noFollow = "1";
    initHead();
    initCollapse();
    initUploadUi();
    setCourse(null);
    mountHero();
    mountCard();
    wireComposer();
    relayout();
    window.addEventListener("resize", () => { fit(); sizeChat(); });
    S.steps = [];
    if (S.engine && global.LucidNotebook) {
      // notebook mode: pages are notes with page dots, no playback/scrub bar
      S.engine.setHideIdleNib(true);
      nb = global.LucidNotebook.attach({ engine: S.engine, wrap: wrap, canvas: $("ltCanvas"), stage: $("ltBoardStage"), mobile: !desk,
        steps: () => S.steps, title: () => (course && COURSES[course] ? COURSES[course].label : "New notebook") });
    }
    let settleT = null;
    wrap.addEventListener("scroll", () => { clearTimeout(settleT); settleT = setTimeout(settlePage, 260); }, { passive: true });
    setInterval(settlePage, 700);
    if (S.engine) S.engine.on("step", (info) => { if (info && info.cap) talk(info.cap); });
    if (S.engine) S.engine.on("ended", () => { const r = endResolve; endResolve = null; if (r) r(); });
    const hint = $("ltStatus"); if (hint) hint.textContent = "";
    const t0 = performance.now();
    const ready = () => {
      const imgs = Array.from(document.querySelectorAll("#ltObHero img"));
      const ok = imgs.length && imgs.every((i) => i.complete && i.naturalWidth > 0);
      if (ok || performance.now() - t0 > 6000) { document.body.dataset.obReady = "1"; setTimeout(params.get("returning") === "1" ? returning : params.get("gallery") ? gallery : run, 300); } else setTimeout(ready, 100);
    };
    setTimeout(ready, 400);
  }
  global.LucidOnboardingDemo = { start };
})(typeof window !== "undefined" ? window : globalThis);
