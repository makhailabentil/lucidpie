/* LucidPie app sidebar (ChatGPT-style) for signed-in app pages: Live Tutor and LucidNotes.
 * Desktop: a left sidebar (collapsible to an icon rail) replaces the top link bar.
 * Phone: the top bar's menu button opens the same sidebar as a drawer.
 * Lessons are like chats, subjects like projects. On the Live Tutor page the tutor keeps the sidebar
 * in sync (lp:lessons event); elsewhere the sidebar loads /api/live-tutor/state itself.
 */
(function () {
  "use strict";

  const LOGO = "/static/images/lp-logo.png";
  const LS_COLLAPSED = "lucidpie-side-collapsed";
  const DESK = "(min-width: 960px)";
  const COLORS = {
    none: "#FFFFFF", red: "#F9B4AE", orange: "#FDD0A8", yellow: "#F6E7A1", green: "#B6E2B0", teal: "#A9E0DC",
    blue: "#B4D3F7", purple: "#CDC3F7", pink: "#F9BCDB", gray: "#D0CBC5",
  };
  const OLD = { mint: "teal", peach: "orange", butter: "yellow", sky: "blue", lavender: "purple", rose: "pink", sage: "green", sand: "gray" };
  const ICON = {
    download: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M12 4v11"/><path d="M7.5 10.5L12 15l4.5-4.5"/><path d="M5 19.5h14"/></svg>',
    more: '<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><circle cx="5.5" cy="12" r="1.7"/><circle cx="12" cy="12" r="1.7"/><circle cx="18.5" cy="12" r="1.7"/></svg>',
    side: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="3.5" y="4.5" width="17" height="15" rx="3"/><path d="M9.5 4.5v15"/></svg>',
    edit: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z"/></svg>',
    search: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><circle cx="11" cy="11" r="6.5"/><path d="M20 20l-4.2-4.2"/></svg>',
    notes: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M6 3h9l4 4v14H6z"/><path d="M14 3v5h5M9 12h7M9 16h5"/></svg>',
    board: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="4" width="18" height="13" rx="2"/><path d="M7 21l5-4 5 4M7 9c2-2 3 2 5 0s3 2 5 0"/></svg>',
    plus: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M12 5v14M5 12h14"/></svg>',
    more: '<svg viewBox="0 0 24 24" fill="currentColor"><circle cx="5" cy="12" r="1.7"/><circle cx="12" cy="12" r="1.7"/><circle cx="19" cy="12" r="1.7"/></svg>',
    trash: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13"/></svg>',
    pen: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M4 20h4L19 9l-4-4L4 16z"/></svg>',
    folder: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M3.5 7.5a2 2 0 0 1 2-2h4l2 2h7a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2z"/></svg>',
    chev: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M6 9l6 6 6-6"/></svg>',
    right: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M9 6l6 6-6 6"/></svg>',
    check: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>',
    gear: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/></svg>',
    spark: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9z"/><path d="M19 15l.8 2.2L22 18l-2.2.8L19 21l-.8-2.2L16 18l2.2-.8z"/></svg>',
    help: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><path d="M9.5 9.5a2.6 2.6 0 0 1 5 .9c0 1.7-2.5 2.2-2.5 3.6M12 17.2v.1"/></svg>',
    home: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M4 11l8-7 8 7v9a1 1 0 0 1-1 1h-4v-6H9v6H5a1 1 0 0 1-1-1z"/></svg>',
    info: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><circle cx="12" cy="12" r="9"/><path d="M12 11v6M12 7.5v.1"/></svg>',
    out: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M15 4h3a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2h-3M10 16l-4-4 4-4M6 12h10"/></svg>',
    close: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M6 6l12 12M18 6L6 18"/></svg>',
  };

  // The root is the Live Tutor (like chatgpt.com); /live-tutor still works.
  const onTutor = () => location.pathname === "/" || /^\/live-tutor(\/|$)/.test(location.pathname);
  const onNotes = () => /^\/lucidnotes(\/|$)/.test(location.pathname);
  const onClassic = () => /^\/lucidnotes\/classic(\/|$)/.test(location.pathname);
  const onAuth = () => /^\/(login|signup|forgot-password|reset-password|verify-email)(\/|$)/.test(location.pathname);
  const here = (href) => (location.pathname.replace(/\/+$/, "") || "/") === href;
  const signedIn = () => !!localStorage.getItem("token");
  const onDash = () => /^\/dashboard(\/|$)/.test(location.pathname);
  // Every page except sign-in screens uses the sidebar layout (signed in or not); there is no top link bar.
  // About / Terms / Privacy open as plain pages with a logo header (like Claude's "Learn more" pages).
  const onInfo = () => /^\/(about|terms|privacy)(\/|$)/.test(location.pathname);
  const isApp = () => !onAuth() && !onInfo();
  const P = () => window.LucidLiveTutorProduct || null;
  const esc = (s) =>
    String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

  let data = { sessions: [], courses: [], trash: { sessions: [], courses: [] }, current: null, activeCourse: null };
  let query = "";
  let side = null;

  function user() {
    try { return JSON.parse(localStorage.getItem("user") || "null") || {}; } catch (_) { return {}; }
  }
  function initial(u) {
    const n = String(u.name || u.full_name || u.email || "").trim();
    return n ? n.charAt(0).toUpperCase() : "U";
  }
  function bg(c) {
    const id = c && c.color ? OLD[c.color] || c.color : "teal";
    return COLORS[id] || COLORS.teal;
  }
  function group(iso) {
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
  const pie = (c) => '<span class="lp-side-pie" style="background:' + bg(c) + '"><img src="' + LOGO + '" alt="" width="15" height="15"></span>';

  function lessons() {
    return (data.sessions || [])
      .filter((x) => x && x.id && /^lt_/.test(String(x.id)))
      .slice()
      .sort((a, b) => String(b.updated_at || "").localeCompare(String(a.updated_at || "")));
  }

  /* This week's usage, in the account menu (like Claude's usage bars). */
  function usageNow() { return window.LucidUsage && window.LucidUsage.get ? window.LucidUsage.get() : null; }
  function planChip() {
    const u = usageNow();
    return u && u.plan_name ? '<i class="lp-side-plan is-' + esc(u.plan) + '">' + esc(u.plan_name) + "</i>" : "";
  }
  function usageRow() {
    const u = usageNow();
    if (!u) return "";
    const pct = Math.max(0, Math.min(100, u.percent | 0));
    return '<a role="menuitem" class="lp-side-usage" href="/dashboard#usage"><span class="lp-side-usage-top"><b>Usage this week</b><em>' + pct +
      '%</em></span><span class="lp-side-usage-bar"><i style="width:' + pct + '%"' + (pct >= 90 ? ' class="is-high"' : "") + "></i></span>" +
      "<small>" + esc("Refills " + (window.LucidUsage ? window.LucidUsage.fmtReset(u.resets_at) : "Monday") +
      (u.extra ? " · " + Number(u.extra).toLocaleString() + " extra credits" : "")) + "</small></a>" + '<div class="lp-side-menu-div"></div>';
  }

  function renderGuest() {
    const back = encodeURIComponent(location.pathname + location.search);
    side.innerHTML =
      '<div class="lp-side-top"><a class="lp-side-brand" href="/" aria-label="LucidPie home"><img src="' + LOGO +
      '" alt="" width="26" height="26"><span>LucidPie</span></a><button type="button" class="lp-side-icon lp-side-toggle" data-act="toggle" aria-label="Close sidebar" title="Close sidebar">' +
      ICON.side + "</button></div>" +
      '<nav class="lp-side-nav" aria-label="App">' +
      '<a class="lp-side-item" href="/">' + ICON.edit + "<span>New lesson</span></a>" +
      '<a class="lp-side-item' + (onTutor() ? " is-here" : "") + '" href="/">' + ICON.board + "<span>Live Tutor</span></a>" +
      '<a class="lp-side-item' + (onNotes() ? " is-here" : "") + '" href="/lucidnotes">' + ICON.notes + "<span>LucidNotes</span></a>" +
      "</nav>" +
      '<div class="lp-side-scroll"></div>' +
      '<div class="lp-side-foot lp-side-guest">' +
      "<b>Keep every lesson</b><p>Sign up to save your lessons, subjects and Brownie Points.</p>" +
      '<a class="lp-side-cta is-primary" href="/signup?return=' + back + '">Sign up free</a>' +
      '<a class="lp-side-cta" href="/login?return=' + back + '">Log in</a>' +
      '<div class="lp-side-menu-legal"><a href="/pricing">Plans</a><span>·</span><a href="/about">About</a><span>·</span><a href="/terms">Terms</a><span>·</span><a href="/privacy">Privacy</a></div>' +
      "</div>";
  }

  function render() {
    if (!side) return;
    if (!signedIn()) { renderGuest(); return; }
    const q = query.trim().toLowerCase();
    const match = (s) => !q || String(s || "").toLowerCase().indexOf(q) >= 0;
    const courses = (data.courses || []).filter((c) => c && c.id && match(c.label));
    const list = lessons().filter((x) => match(x.title));
    const u = user();
    const tn = ((data.trash && data.trash.sessions) || []).filter((x) => !x.deleted_with).length + ((data.trash && data.trash.courses) || []).length;

    let lessonsHtml = "";
    let last = null;
    list.forEach((x) => {
      const g = group(x.updated_at);
      if (g !== last) {
        lessonsHtml += '<div class="lp-side-group">' + esc(g) + "</div>";
        last = g;
      }
      const cur = data.current && x.id === data.current;
      lessonsHtml +=
        '<div class="lp-side-row' + (cur ? " is-cur" : "") + '"><a class="lp-side-link" href="/live-tutor/lesson/' + encodeURIComponent(x.id) +
        '" data-lesson="' + esc(x.id) + '"' + (cur ? ' aria-current="page"' : "") + "><span>" + esc(x.title || "Lesson") + "</span></a>" +
        (onTutor() ? '<button type="button" class="lp-side-more" data-act="lesson-menu" data-lesson="' + esc(x.id) + '" aria-label="Options for ' +
          esc(x.title || "lesson") + '">' + ICON.more + "</button>" : "") + "</div>";
    });
    if (!list.length) lessonsHtml = '<p class="lp-side-empty">' + (q ? "No lessons match." : "Your lessons will show up here.") + "</p>";

    side.innerHTML =
      '<div class="lp-side-top"><a class="lp-side-brand" href="/" aria-label="LucidPie home"><img src="' + LOGO +
      '" alt="" width="26" height="26"><span>LucidPie</span></a><button type="button" class="lp-side-icon lp-side-toggle" data-act="toggle" aria-label="Close sidebar" title="Close sidebar">' +
      ICON.side + "</button></div>" +
      '<nav class="lp-side-nav" aria-label="App">' +
      '<button type="button" class="lp-side-item" data-act="new">' + ICON.edit + "<span>New lesson</span></button>" +
      (query || side.dataset.search === "1"
        ? '<label class="lp-side-search">' + ICON.search + '<input type="search" placeholder="Search lessons" value="' + esc(query) + '" aria-label="Search lessons"></label>'
        : '<button type="button" class="lp-side-item" data-act="search">' + ICON.search + "<span>Search lessons</span></button>") +
      '<a class="lp-side-item' + (onTutor() ? " is-here" : "") + '" href="/">' + ICON.board + "<span>Live Tutor</span></a>" +
      '<a class="lp-side-item' + (onNotes() ? " is-here" : "") + '" href="/lucidnotes">' + ICON.notes + "<span>LucidNotes</span></a>" +
      "</nav>" +
      '<div class="lp-side-scroll">' +
      '<div class="lp-side-head"><span>Subjects</span><button type="button" class="lp-side-icon is-sm" data-act="new-subject" aria-label="New subject" title="New subject">' +
      ICON.plus + "</button></div>" +
      (courses.length
        ? courses.map((c) => '<button type="button" class="lp-side-subj' + (c.id === data.activeCourse ? " is-cur" : "") + '" data-act="subject" data-course="' +
          esc(c.id) + '">' + pie(c) + "<span>" + esc(c.label) + "</span></button>").join("")
        : '<p class="lp-side-empty">' + (q ? "No subjects match." : "Group lessons by class.") + "</p>") +
      '<div class="lp-side-head"><span>Lessons</span></div>' + lessonsHtml +
      "</div>" +
      '<div class="lp-side-foot">' +
      (onTutor() ? '<button type="button" class="lp-side-item is-quiet" data-act="trash">' + ICON.trash + "<span>Recently deleted</span>" + (tn ? "<small>" + tn + "</small>" : "") + "</button>" : "") +
      '<button type="button" class="lp-side-me" data-act="me" aria-haspopup="menu" aria-expanded="false"><span class="lp-side-av">' + esc(initial(u)) +
      "</span><span><b>" + esc(u.name || (u.email ? String(u.email).split("@")[0] : "Account")) + planChip() + "</b>" + (u.email ? "<small>" + esc(u.email) + "</small>" : "") +
      "</span></button>" +
      '<div class="lp-side-menu" role="menu" hidden>' + usageRow() +
      '<a role="menuitem" href="/dashboard"' + (onDash() ? ' aria-current="page"' : "") + ">" + ICON.gear + "<span>Settings</span></a>" +
      '<a role="menuitem" href="/pricing"' + (here("/pricing") ? ' aria-current="page"' : "") + ">" + ICON.spark + "<span>Upgrade plan</span></a>" +
      '<a role="menuitem" href="/dashboard#help">' + ICON.help + "<span>Get help</span></a>" +
      '<button type="button" role="menuitem" class="lp-side-more-btn" data-act="learn" aria-expanded="false">' + ICON.info + "<span>Learn more</span>" + ICON.right + "</button>" +
      '<div class="lp-side-sub" hidden><a role="menuitem" href="/about">About LucidPie</a><a role="menuitem" href="/terms">Terms of service</a><a role="menuitem" href="/privacy">Privacy policy</a></div>' +
      '<div class="lp-side-menu-div"></div>' +
      '<button type="button" role="menuitem" class="is-danger" data-act="logout">' + ICON.out + "<span>Log out</span></button></div>" +
      "</div>";

    const input = side.querySelector(".lp-side-search input");
    if (input) {
      input.addEventListener("input", () => {
        query = input.value;
        const pos = input.selectionStart;
        render();
        const again = side.querySelector(".lp-side-search input");
        if (again) { again.focus(); try { again.setSelectionRange(pos, pos); } catch (_) { /* ignore */ } }
      });
      input.addEventListener("keydown", (e) => {
        if (e.key === "Escape") { query = ""; side.dataset.search = "0"; render(); }
      });
    }
  }

  function setCollapsed(on) {
    document.body.classList.toggle("lp-side-collapsed", !!on);
    if (!onClassic()) { try { localStorage.setItem(LS_COLLAPSED, on ? "1" : "0"); } catch (_) { /* ignore */ } }
    // Re-lay out the board once the sidebar has finished sliding.
    [0, 230, 500].forEach((ms) => setTimeout(() => window.dispatchEvent(new Event("resize")), ms));
  }
  function setDrawer(open) {
    document.body.classList.toggle("lp-side-open", !!open);
    const scrim = document.getElementById("lpSideScrim");
    if (scrim) scrim.hidden = !open;
    document.documentElement.classList.toggle("lp-nav-lock", !!open);
  }
  const desk = () => window.matchMedia(DESK).matches;
  // 960-1179px: the sidebar opens over the page from the icon rail instead of taking room from the board.
  const MID = "(min-width: 960px) and (max-width: 1179px)";
  const mid = () => window.matchMedia(MID).matches;

  function go(href) { location.href = href; }

  function onClick(e) {
    const a = e.target.closest("a.lp-side-link[data-lesson]");
    if (a && onTutor() && P() && typeof P().openLessonById === "function") {
      e.preventDefault();
      setDrawer(false);
      P().openLessonById(a.getAttribute("data-lesson"));
      return;
    }
    const b = e.target.closest("[data-act]");
    if (!b) {
      if (e.target.closest("a")) setDrawer(false);
      return;
    }
    const act = b.getAttribute("data-act");
    const menu = side.querySelector(".lp-side-menu");
    if (act !== "me" && act !== "learn" && menu) menu.hidden = true;
    switch (act) {
      case "toggle":
        if (desk() && !mid()) setCollapsed(!document.body.classList.contains("lp-side-collapsed"));
        else setDrawer(false);
        return;
      case "new":
        setDrawer(false);
        if (onTutor() && document.getElementById("ltNewChat")) document.getElementById("ltNewChat").click();
        else go("/");
        return;
      case "search":
        side.dataset.search = "1";
        render();
        { const i = side.querySelector(".lp-side-search input"); if (i) i.focus(); }
        return;
      case "new-subject":
        setDrawer(false);
        if (onTutor() && P() && P().newSubject) P().newSubject();
        else go("/?new_subject=1");
        return;
      case "subject":
        setDrawer(false);
        if (onTutor() && P() && P().openLibrary) P().openLibrary({ name: "subject", courseId: b.getAttribute("data-course") });
        else go("/?subject=" + encodeURIComponent(b.getAttribute("data-course")));
        return;
      case "lesson-menu":
        e.stopPropagation();
        lessonPop(b.getAttribute("data-lesson"), b);
        return;
      case "trash":
        setDrawer(false);
        if (P() && P().openLibrary) P().openLibrary({ name: "trash", courseId: null });
        return;
      case "me":
        if (menu) {
          menu.hidden = !menu.hidden;
          b.setAttribute("aria-expanded", menu.hidden ? "false" : "true");
        }
        return;
      case "learn": {
        const sub = side.querySelector(".lp-side-sub");
        if (sub) { sub.hidden = !sub.hidden; b.setAttribute("aria-expanded", sub.hidden ? "false" : "true"); }
        if (menu) menu.hidden = false;
        return;
      }
      case "logout":
        if (typeof window.logout === "function") window.logout();
        else { localStorage.removeItem("token"); localStorage.removeItem("user"); go("/"); }
        return;
      default:
    }
  }

  /* ---- Lesson options: a ChatGPT-style dropdown (Rename / Move to subject / Delete) ---- */
  let pop = null;
  function closePop() {
    if (pop) { pop.remove(); pop = null; }
    document.querySelectorAll("[aria-expanded=true].lp-pop-anchor").forEach((x) => { x.setAttribute("aria-expanded", "false"); x.classList.remove("lp-pop-anchor"); });
  }
  function placePop(anchor) {
    const r = anchor.getBoundingClientRect();
    const w = pop.offsetWidth, h = pop.offsetHeight;
    let left = Math.min(window.innerWidth - w - 8, Math.max(8, r.left));
    let top = r.bottom + 6;
    if (top + h > window.innerHeight - 8) top = Math.max(8, r.top - h - 6);
    pop.style.left = left + "px";
    pop.style.top = top + "px";
  }
  function lessonById(id) { return (data.sessions || []).find((x) => x.id === id) || null; }
  function lessonPop(id, anchor, mode) {
    const again = pop && pop.dataset.lesson === id && !mode;
    closePop();
    if (again || !id) return;
    const x = lessonById(id) || { id: id };
    pop = document.createElement("div");
    pop.className = "lp-pop";
    pop.setAttribute("role", "menu");
    pop.dataset.lesson = id;
    if (mode === "move") {
      const cs = data.courses || [];
      pop.innerHTML = '<div class="lp-pop-sec">Move to subject</div>' +
        cs.map((c) => '<button type="button" role="menuitem" data-pop="move-to" data-course="' + esc(c.id) + '">' + pie(c) + "<span>" + esc(c.label) + "</span>" +
          (x.course_id === c.id ? ICON.check : "") + "</button>").join("") +
        (cs.length ? "" : '<p class="lp-pop-empty">No subjects yet.</p>') +
        (x.course_id ? '<button type="button" role="menuitem" data-pop="move-to" data-course=""><span class="lp-pop-ico">' + ICON.close + "</span><span>No subject</span></button>" : "") +
        '<div class="lp-pop-div"></div><button type="button" role="menuitem" data-pop="new-subject"><span class="lp-pop-ico">' + ICON.plus + "</span><span>New subject</span></button>";
    } else {
      pop.innerHTML =
        '<button type="button" role="menuitem" data-pop="rename"><span class="lp-pop-ico">' + ICON.pen + "</span><span>Rename</span></button>" +
        '<button type="button" role="menuitem" data-pop="move"><span class="lp-pop-ico">' + ICON.folder + "</span><span>Move to subject</span>" + ICON.right + "</button>" +
        (onTutor() && P() && P().exportNotes && P().currentLesson && P().currentLesson().id === id
          ? '<button type="button" role="menuitem" data-pop="export"><span class="lp-pop-ico">' + ICON.download + "</span><span>Export notes (PDF)</span></button>"
          : "") +
        '<div class="lp-pop-div"></div>' +
        '<button type="button" role="menuitem" class="is-danger" data-pop="delete"><span class="lp-pop-ico">' + ICON.trash + "</span><span>Delete</span></button>";
    }
    document.body.appendChild(pop);
    anchor.classList.add("lp-pop-anchor");
    anchor.setAttribute("aria-expanded", "true");
    placePop(anchor);
    pop.addEventListener("click", async (e) => {
      e.stopPropagation();
      const b = e.target.closest("[data-pop]");
      if (!b) return;
      const act = b.getAttribute("data-pop");
      if (act === "move") { lessonPop(id, anchor, "move"); return; }
      closePop();
      if (act === "export") { try { await P().exportNotes(); } catch (_) { /* ignore */ } return; }
      if (act === "rename") renameDialog(x);
      else if (act === "delete") deleteDialog(x);
      else if (act === "move-to" && P() && P().moveLesson) await P().moveLesson(id, b.getAttribute("data-course") || null);
      else if (act === "new-subject") { setDrawer(false); if (P() && P().newSubject) P().newSubject(); }
    });
    const first = pop.querySelector("button");
    if (first) first.focus({ preventScroll: true });
  }

  function dialog(html, onSubmit) {
    const wrap = document.createElement("div");
    wrap.className = "lp-dlg-wrap";
    wrap.innerHTML = '<div class="lp-dlg-scrim" data-dlg="cancel"></div><form class="lp-dlg" role="dialog" aria-modal="true">' + html + "</form>";
    document.body.appendChild(wrap);
    const form = wrap.querySelector("form");
    const close = () => { wrap.remove(); document.removeEventListener("keydown", onKey, true); };
    const onKey = (e) => { if (e.key === "Escape") { e.stopPropagation(); close(); } };
    document.addEventListener("keydown", onKey, true);
    wrap.addEventListener("click", (e) => { if (e.target.closest("[data-dlg=cancel]")) close(); });
    // The action runs from the button's own tap as well as from the form, so it never depends on the browser
    // turning a tap into a form submit (on phones the Delete button could do nothing). A failure says so.
    let busy = false;
    const run = async (e) => {
      if (e) e.preventDefault();
      if (busy) return;
      busy = true;
      const btn = form.querySelector("[type=submit]");
      if (btn) btn.disabled = true;
      let ok = false;
      try { ok = await onSubmit(form); } catch (_) { ok = false; }
      busy = false;
      if (ok !== false) { close(); return; }
      if (btn) btn.disabled = false;
      let err = form.querySelector(".lp-dlg-err");
      if (!err) {
        err = document.createElement("p");
        err.className = "lp-dlg-err";
        err.setAttribute("role", "alert");
        form.querySelector(".lp-dlg-btns").before(err);
      }
      err.textContent = "That didn’t work. Check your connection and try again.";
    };
    form.addEventListener("submit", run);
    const sub = form.querySelector("[type=submit]");
    if (sub) sub.addEventListener("click", run);
    const f = form.querySelector("input") || form.querySelector("[type=submit]");
    if (f) { f.focus(); if (f.select) f.select(); }
    return wrap;
  }
  function renameDialog(x) {
    setDrawer(false);
    dialog('<h2>Rename lesson</h2><input name="t" maxlength="80" value="' + esc(x.title || "") + '" aria-label="Lesson name" required>' +
      '<div class="lp-dlg-btns"><button type="button" data-dlg="cancel">Cancel</button><button type="submit" class="is-primary">Save</button></div>',
      async (form) => {
        const t = form.querySelector("input").value.trim();
        if (!t || !P() || !P().renameLesson) return false;
        return await P().renameLesson(x.id, t);
      });
  }
  function deleteDialog(x) {
    setDrawer(false);
    const days = (data.trash && data.trash.days) || 30;
    dialog('<h2>Delete lesson?</h2><p>“' + esc(x.title || "This lesson") + "” moves to Recently deleted. You can restore it for " + days + " days.</p>" +
      '<div class="lp-dlg-btns"><button type="button" data-dlg="cancel">Cancel</button><button type="submit" class="is-danger">Delete</button></div>',
      async () => {
        if (P() && P().deleteLesson) return await P().deleteLesson(x.id);
        // The tutor page isn't ready (or this page has no tutor): delete straight through the API.
        const res = await fetch("/api/live-tutor/sessions/" + encodeURIComponent(x.id), {
          method: "DELETE", headers: { Authorization: "Bearer " + localStorage.getItem("token") } });
        if (!res.ok) return false;
        load();
        return true;
      });
  }

  /* Desktop: the chat column has no header, so its tools (hide chat, export) live in the top bar. Phone: back in the chat head. */
  function placeTools() {
    if (!onTutor()) return;
    const tr = document.querySelector(".lp-app-tr");
    const head = document.querySelector("#ltChatPanel .lt-chat-head");
    if (!tr || !head) return;
    const toTop = document.body.classList.contains("lp-app") && desk();
    ["ltChatMinBtn", "ltNbExport"].forEach((id) => {
      const el = document.getElementById(id);
      if (!el) return;
      if (toTop) {
        if (el.parentNode !== tr) tr.insertBefore(el, tr.firstChild && tr.firstChild.id === "ltChatMinBtn" ? tr.firstChild.nextSibling : tr.firstChild);
        if (id === "ltChatMinBtn") { el.setAttribute("aria-label", "Hide chat"); el.title = "Hide chat"; }
      } else if (el.parentNode !== head) {
        head.appendChild(el);
        if (id === "ltChatMinBtn") { el.setAttribute("aria-label", "Minimize chat"); el.title = "Minimize chat"; }
      }
    });
    // Keep the order: tutor, hide chat, export, then the points pill.
    const min = document.getElementById("ltChatMinBtn"), ex = document.getElementById("ltNbExport");
    const tp = document.getElementById("lpTutorPick");
    if (toTop && min && min.parentNode === tr) tr.insertBefore(min, tr.firstChild);
    if (toTop && ex && ex.parentNode === tr && min && min.parentNode === tr) tr.insertBefore(ex, min.nextSibling);
    // The tutor picker lives in the chat box, next to Send (like Claude's model picker), at every size:
    // always in view, and the top bar keeps just the lesson title.
    const send = document.getElementById("ltSend");
    if (tp && send && send.parentNode && tp.nextSibling !== send) send.parentNode.insertBefore(tp, send);
    placeMore(!toTop);
  }

  /* ---- Top bar of the Live Tutor: "Subject / Lesson title ⌄" (like ChatGPT's project / chat title) ---- */
  // Phones / small windows: a ⋯ button in the top bar opens the lesson menu (Rename, Move, Export, Delete).
  function placeMore(phone) {
    let b = document.getElementById("lpMoreBtn");
    const nb = document.querySelector("nav .lp-nav-newbtn");
    const cur = onTutor() && P() && P().currentLesson ? P().currentLesson() : null;
    const want = phone && nb && cur && cur.id;
    if (!want) { if (b) b.hidden = true; return; }
    if (!b) {
      b = document.createElement("button");
      b.type = "button";
      b.id = "lpMoreBtn";
      b.className = "lp-nav-morebtn";
      b.setAttribute("aria-label", "Lesson options");
      b.title = "Lesson options";
      b.setAttribute("aria-haspopup", "menu");
      b.innerHTML = ICON.more;
      b.addEventListener("click", (e) => {
        e.stopPropagation();
        const c = P() && P().currentLesson ? P().currentLesson() : null;
        if (c && c.id) lessonPop(c.id, b);
      });
    }
    if (b.nextSibling !== nb) nb.parentNode.insertBefore(b, nb);
    b.hidden = false;
  }

  function renderCrumb() {
    const el = document.getElementById("lpCrumb");
    if (!el || !onTutor() || !P() || !P().currentLesson) return;
    const cur = P().currentLesson();
    const c = cur.courseId ? (data.courses || []).find((y) => y.id === cur.courseId) || { id: cur.courseId, label: cur.courseLabel, color: cur.courseColor } : null;
    el.innerHTML =
      (c ? '<button type="button" class="lp-crumb-subj" data-crumb="subject" data-course="' + esc(c.id) + '">' + pie(c) + "<span>" + esc(c.label) + '</span></button><span class="lp-crumb-sep" aria-hidden="true">/</span>' : "") +
      (cur.id
        ? '<button type="button" class="lp-crumb-title" data-crumb="menu" aria-haspopup="menu" aria-expanded="false" title="Lesson options"><span>' + esc(cur.title) + "</span>" + ICON.chev + "</button>"
        : '<span class="lp-crumb-title is-static"><span>' + esc(cur.title) + "</span></span>");
    el.hidden = false;
  }

  async function load() {
    try {
      const res = await fetch("/api/live-tutor/state", { headers: { Authorization: "Bearer " + localStorage.getItem("token") } });
      if (!res.ok) return;
      const st = await res.json();
      data.sessions = st.sessions || [];
      data.courses = st.courses || [];
      data.trash = st.trash || data.trash;
      render();
    } catch (_) { /* ignore */ }
  }

  function mount() {
    if (!isApp()) { document.body.classList.remove("lp-app"); return; }
    if (document.getElementById("lpSide")) return;
    // While the page is still settling, the side menu takes its place without animating
    // (on phones it used to slide across the page once while the page loaded).
    document.documentElement.classList.add("lp-side-boot");
    const endBoot = () => setTimeout(() => document.documentElement.classList.remove("lp-side-boot"), 400);
    if (document.readyState === "complete") endBoot(); else window.addEventListener("load", endBoot, { once: true });
    document.body.classList.add("lp-app");
    try { if (localStorage.getItem(LS_COLLAPSED) === "1") document.body.classList.add("lp-side-collapsed"); } catch (_) { /* ignore */ }
    // The classic editor has its own two panels: start with the slim rail there (the sidebar opens on demand).
    if (onClassic()) document.body.classList.add("lp-side-collapsed", "lp-side-tight");
    document.body.classList.toggle("lp-guest", !signedIn());
    if (!signedIn()) {
      const back = encodeURIComponent(location.pathname + location.search);
      const tr = document.createElement("div");
      tr.className = "lp-guest-tr";
      tr.innerHTML = '<a class="lp-side-cta" href="/login?return=' + back + '">Log in</a><a class="lp-side-cta is-primary" href="/signup?return=' + back + '">Sign up free</a>';
      document.body.appendChild(tr);
    }
    side = document.createElement("aside");
    side.id = "lpSide";
    side.className = "lp-side";
    side.setAttribute("aria-label", "Lessons and subjects");
    document.body.insertBefore(side, document.body.firstChild);
    // Collapsed rail (desktop): open the sidebar, new lesson.
    const rail = document.createElement("div");
    rail.className = "lp-rail";
    rail.innerHTML =
      '<button type="button" class="lp-side-icon" data-act="toggle" aria-label="Open sidebar" title="Open sidebar">' + ICON.side + "</button>" +
      '<button type="button" class="lp-side-icon" data-act="new" aria-label="New lesson" title="New lesson">' + ICON.edit + "</button>" +
      '<a class="lp-side-icon" href="/lucidnotes" aria-label="LucidNotes" title="LucidNotes">' + ICON.notes + "</a>";
    document.body.insertBefore(rail, side.nextSibling);
    const scrim = document.createElement("div");
    scrim.id = "lpSideScrim";
    scrim.className = "lp-side-scrim";
    scrim.hidden = true;
    document.body.appendChild(scrim);
    scrim.addEventListener("click", () => setDrawer(false));
    side.addEventListener("click", onClick);
    rail.addEventListener("click", (e) => {
      const b = e.target.closest("[data-act]");
      if (!b) return;
      if (b.getAttribute("data-act") === "toggle") { if (mid()) setDrawer(true); else setCollapsed(false); }
      else if (onTutor() && document.getElementById("ltNewChat")) document.getElementById("ltNewChat").click();
      else go("/");
    });
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && document.body.classList.contains("lp-side-open")) setDrawer(false);
    });
    document.addEventListener("click", (e) => {
      const menu = side.querySelector(".lp-side-menu");
      if (menu && !menu.hidden && !e.target.closest(".lp-side-foot")) menu.hidden = true;
    });
    window.matchMedia(DESK).addEventListener("change", () => { setDrawer(false); placeTools(); });
    window.matchMedia(MID).addEventListener("change", () => setDrawer(false));
    [0, 400, 1200, 3000].forEach((ms) => setTimeout(() => { placeTools(); renderCrumb(); }, ms));
    const layout = document.getElementById("ltLayout");
    if (layout && window.MutationObserver) {
      new MutationObserver(() => {
        const b = document.getElementById("ltChatMinBtn");
        if (!b || !desk()) return;
        const min = layout.classList.contains("is-chat-min");
        b.setAttribute("aria-label", min ? "Show chat" : "Hide chat");
        b.title = min ? "Show chat" : "Hide chat";
      }).observe(layout, { attributes: true, attributeFilter: ["class"] });
    }
    // The Live Tutor tells us about lesson / subject changes as they happen.
    document.addEventListener("lp:lessons", (e) => {
      const d = e.detail || {};
      if (Array.isArray(d.sessions)) data.sessions = d.sessions;
      if (Array.isArray(d.courses)) data.courses = d.courses;
      if (d.trash) data.trash = d.trash;
      if ("current" in d) data.current = d.current;
      if ("activeCourse" in d) data.activeCourse = d.activeCourse;
      render();
      renderCrumb();
      placeTools();
    });
    const crumb = document.getElementById("lpCrumb");
    if (crumb) {
      crumb.addEventListener("click", (e) => {
        const b = e.target.closest("[data-crumb]");
        if (!b) return;
        e.stopPropagation();
        if (b.getAttribute("data-crumb") === "subject") {
          if (P() && P().openLibrary) P().openLibrary({ name: "subject", courseId: b.getAttribute("data-course") });
        } else if (P() && P().currentLesson) {
          lessonPop(P().currentLesson().id, b);
        }
      });
    }
    document.addEventListener("click", (e) => { if (pop && !pop.contains(e.target)) closePop(); });
    // A question just went out: the top bar title becomes the lesson's topic.
    document.addEventListener("submit", (e) => { if (e.target && e.target.id === "ltAskForm") [80, 600].forEach((ms) => setTimeout(renderCrumb, ms)); }, true);
    document.addEventListener("keydown", (e) => { if (e.key === "Escape" && pop) closePop(); });
    window.addEventListener("resize", closePop);
    side.addEventListener("scroll", closePop, true);
    render();
    if (signedIn()) load();
    if (window.LucidUsage) window.LucidUsage.onChange(() => {
      const open = side.querySelector(".lp-side-menu:not([hidden])");
      if (!open) render();
    });
    // The page just got narrower (sidebar): let the board and the points re-lay out.
    [0, 250, 900].forEach((ms) => setTimeout(() => window.dispatchEvent(new Event("resize")), ms));
    window.LucidSidebar = { open: () => setDrawer(true), close: () => setDrawer(false), refresh: load };
  }

  // While the window is being resized, pause CSS transitions so nothing slides or flies across the screen
  // (the sidebar crossing the phone/laptop width, the chat column, panels). Real resizes only.
  let resizeTimer = 0;
  window.addEventListener("resize", (e) => {
    if (e && e.isTrusted === false) return;
    document.documentElement.classList.add("lp-resizing");
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(() => document.documentElement.classList.remove("lp-resizing"), 220);
  });

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", mount);
  else mount();
})();
