/**
 * LucidNotes study library.
 * A place to keep organized notes, search them, and review before an exam.
 * The Live Tutor is a separate conversation, opened from one section at a time.
 */
(function () {
  "use strict";

  const EXAMPLE = {
    id: "example",
    title: "Photosynthesis",
    source_kind: "paste",
    source_label: "Example lecture",
    summary:
      "Photosynthesis turns light energy into chemical energy. The light reactions in the thylakoid make ATP and NADPH and release oxygen from water. The Calvin cycle in the stroma fixes carbon dioxide into sugar.",
    key_terms: [
      { term: "Chlorophyll", definition: "The green pigment that captures photons in the light reactions." },
      { term: "Photosystem II", definition: "The complex that splits water first and starts the electron flow." },
      { term: "Rubisco", definition: "The enzyme that fixes carbon dioxide onto RuBP in the Calvin cycle." },
      { term: "G3P", definition: "The sugar precursor that leaves the Calvin cycle." },
    ],
    remember: [
      "Oxygen comes from water, not from CO2.",
      "It takes six turns of the Calvin cycle to make one glucose.",
    ],
    sections: [
      {
        id: "s1",
        heading: "Light reactions",
        summary: "Light-driven reactions in the thylakoid membrane produce ATP, NADPH, and oxygen.",
        points: [
          "Chlorophyll absorbs light and water is split.",
          "Electrons move from Photosystem II toward Photosystem I.",
          "ATP is made as protons flow back across the thylakoid.",
        ],
        detail: "Oxygen released here is the oxygen we breathe. NADPH carries reducing power to the Calvin cycle.",
      },
      {
        id: "s2",
        heading: "Calvin cycle",
        summary: "Carbon fixation in the stroma builds sugar from CO2, using ATP and NADPH.",
        points: [
          "Rubisco attaches CO2 to RuBP.",
          "The cycle's output is G3P, not a finished glucose molecule each turn.",
          "The cycle does not require light directly, but it needs the products of the light reactions.",
        ],
        detail: "",
      },
    ],
    created_with: "organizer",
  };

  const EXAMPLE_REVIEW = {
    flashcards: [
      { id: "c1", front: "Chlorophyll", back: "The green pigment that captures photons in the light reactions.", section_id: "" },
      { id: "c2", front: "Explain: Light reactions", back: "Light-driven reactions in the thylakoid produce ATP, NADPH, and oxygen.", section_id: "s1" },
      { id: "c3", front: "Before the exam", back: "Oxygen comes from water, not from CO2.", section_id: "" },
    ],
    quiz: [
      {
        id: "q1",
        prompt: "In your notes, what is Rubisco?",
        choices: [
          "The enzyme that fixes carbon dioxide onto RuBP in the Calvin cycle.",
          "The green pigment that captures photons.",
          "The sugar precursor that leaves the Calvin cycle.",
          "The complex that splits water first.",
        ],
        answer: 0,
        answer_text: "The enzyme that fixes carbon dioxide onto RuBP in the Calvin cycle.",
        explain: "From your notes: Rubisco fixes carbon dioxide onto RuBP.",
      },
    ],
  };

  const app = document.getElementById("lnApp");
  const state = {
    notes: [],
    note: null,
    review: null,
    classicContent: "",
    loading: true,
    error: "",
    busy: false,
    confirmDelete: false,
    renaming: false,
    composeKind: "paste",
    draftTitle: "",
    draftText: "",
    fileName: "",
    file: null,
    cardIndex: 0,
    flipped: false,
    quizIndex: 0,
    quizScore: 0,
    quizPicked: null,
    quizDone: false,
    tab: "cards",
  };

  function $(id) { return document.getElementById(id); }

  function getToken() {
    return localStorage.getItem("token") || "";
  }

  function esc(value) {
    return String(value == null ? "" : value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  const ICO = {
    plus: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><path d="M12 5v14M5 12h14"/></svg>',
    cards: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="7" width="14" height="13" rx="2.5"/><path d="M7 4h11.5A2.5 2.5 0 0 1 21 6.5V16"/></svg>',
    more: '<svg viewBox="0 0 24 24" fill="currentColor"><circle cx="5" cy="12" r="1.8"/><circle cx="12" cy="12" r="1.8"/><circle cx="19" cy="12" r="1.8"/></svg>',
    back: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M15 6l-6 6 6 6"/></svg>',
    pen: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M4 20h4L19 9l-4-4L4 16z"/></svg>',
    doc: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M6 3h9l4 4v14H6z"/><path d="M14 3v5h5M9 12h7M9 16h5"/></svg>',
    trash: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13"/></svg>',
    paste: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="6" y="4" width="12" height="17" rx="2"/><path d="M9 4V3h6v1M9 10h6M9 14h6M9 18h3"/></svg>',
    upload: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M7 17.5A4.5 4.5 0 0 1 6.6 8.6 6 6 0 0 1 18.2 9.3 4.1 4.1 0 0 1 17.5 17.5"/><path d="M12 20.5v-9M8.7 14.6 12 11.3l3.3 3.3"/></svg>',
    chapter: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M4 5.5A2.5 2.5 0 0 1 6.5 3H20v15H6.5A2.5 2.5 0 0 0 4 20.5z"/><path d="M4 20.5A2.5 2.5 0 0 0 6.5 23H20v-5"/></svg>',
  };
  const PIE = '<img class="ln-pie" src="/static/images/lp-logo.png" alt="" width="18" height="18" decoding="async">';

  function params() {
    return new URLSearchParams(window.location.search);
  }

  function authHeaders(json) {
    const headers = { Authorization: "Bearer " + getToken() };
    if (json) headers["Content-Type"] = "application/json";
    return headers;
  }

  function requireLogin(returnTo) {
    const back = returnTo || (window.location.pathname + window.location.search);
    window.location.href = "/login?return=" + encodeURIComponent(back);
  }

  function initNav() {
    const token = getToken();
    let user = null;
    try { user = JSON.parse(localStorage.getItem("user") || "null"); } catch (_) {}
    const login = $("loginLink");
    const signup = $("signupLink");
    const profile = $("profileContainer");
    const circle = $("profileCircle");
    if (token && user) {
      if (login) login.style.setProperty("display", "none", "important");
      if (signup) signup.style.setProperty("display", "none", "important");
      if (profile) profile.style.setProperty("display", "block", "important");
      if (circle) circle.textContent = (user.name || user.email || "U").charAt(0).toUpperCase();
      const nav = document.querySelector(".nav-container");
      if (nav) {
        nav.classList.add("logged-in");
        nav.classList.remove("logged-out");
      }
    }
  }

  function kindLabel(kind) {
    return {
      paste: "Pasted notes",
      upload: "File",
      chapter: "Chapter",
      classic: "Classic editor",
    }[kind] || "Notes";
  }

  function formatWhen(iso) {
    if (!iso) return "";
    const date = new Date(iso);
    if (Number.isNaN(date.getTime())) return "";
    return date.toLocaleDateString(undefined, { month: "short", day: "numeric" });
  }

  function masteryKey(id) {
    return "lucidnotes-mastery:" + id;
  }

  function loadMastery(id) {
    try {
      return JSON.parse(localStorage.getItem(masteryKey(id)) || "{}") || {};
    } catch (_) {
      return {};
    }
  }

  function saveMastery(id, data) {
    try { localStorage.setItem(masteryKey(id), JSON.stringify(data || {})); } catch (_) {}
  }

  function knownCount(id, cards) {
    const mastery = loadMastery(id);
    return (cards || []).filter((card) => mastery[card.id] === "know").length;
  }

  function tutorHref(sessionId, section) {
    const question = "Explain this part of my notes: " + (section.heading || "this section");
    if (sessionId && sessionId !== "example") {
      const query = new URLSearchParams({
        session_id: sessionId,
        section: section.id,
        q: question,
      });
      return "/live-tutor?" + query.toString();
    }
    const bits = [section.summary || "", ...(section.points || [])].filter(Boolean).join(" ");
    const query = new URLSearchParams({
      q: question,
      context: ("Section: " + section.heading + "\n" + bits).slice(0, 1500),
    });
    const url = "/live-tutor?" + query.toString();
    if (!getToken()) return "/login?return=" + encodeURIComponent(url);
    return url;
  }

  function libraryHref() {
    const query = params();
    const next = new URLSearchParams();
    if (query.get("q")) next.set("q", query.get("q"));
    if (query.get("kind")) next.set("kind", query.get("kind"));
    const suffix = next.toString();
    return suffix ? "/lucidnotes?" + suffix : "/lucidnotes";
  }

  async function loadLibrary() {
    if (!getToken()) {
      state.notes = [];
      state.loading = false;
      render();
      return;
    }
    state.loading = true;
    state.error = "";
    render();
    const query = params();
    const search = new URLSearchParams();
    if (query.get("q")) search.set("q", query.get("q"));
    if (query.get("kind")) search.set("kind", query.get("kind"));
    try {
      const res = await fetch("/api/notes?" + search.toString(), { headers: authHeaders(false) });
      if (res.status === 401) return requireLogin();
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.detail || "Couldn't load your notes");
      state.notes = data.notes || [];
    } catch (err) {
      state.error = err.message || "Couldn't load your notes";
    } finally {
      state.loading = false;
      render();
    }
  }

  async function loadNote(sessionId) {
    if (sessionId === "example") {
      state.note = EXAMPLE;
      state.review = EXAMPLE_REVIEW;
      state.classicContent = "";
      state.loading = false;
      state.error = "";
      render();
      return;
    }
    if (!getToken()) return requireLogin();
    state.loading = true;
    state.error = "";
    render();
    try {
      const res = await fetch("/api/notes/" + encodeURIComponent(sessionId), { headers: authHeaders(false) });
      if (res.status === 401) return requireLogin();
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.detail || "Note not found");
      state.note = data.note;
      state.review = data.review || { flashcards: [], quiz: [] };
      state.classicContent = data.content || "";
      state.noteTitle = data.title;
      state.classic = !!data.classic;
      if (data.classic && !data.note) {
        state.note = {
          title: data.title || "Classic note",
          source_kind: "classic",
          source_label: "Classic editor",
          summary: "",
          key_terms: [],
          remember: [],
          sections: [],
        };
      }
      document.title = (state.note.title || "Note") + " · LucidNotes";
    } catch (err) {
      state.error = err.message || "Note not found";
      state.note = null;
    } finally {
      state.loading = false;
      render();
    }
  }

  function resetReviewPosition() {
    state.cardIndex = 0;
    state.flipped = false;
    state.quizIndex = 0;
    state.quizScore = 0;
    state.quizPicked = null;
    state.quizDone = false;
    state.tab = "cards";
    state.confirmDelete = false;
    state.renaming = false;
  }

  function render() {
    const query = params();
    const sessionId = query.get("note") || (query.get("example") ? "example" : "");
    const reviewMode = query.get("review") === "1";
    const composing = query.get("new") === "1";
    if (state.loading && !state.note && !composing) {
      app.innerHTML = '<p class="ln-status">Opening your library…</p>';
      return;
    }
    if (composing) return renderComposer();
    if (sessionId && reviewMode && state.note) return renderReview(sessionId);
    if (sessionId && state.note) return renderNote(sessionId);
    if (sessionId && state.error) {
      app.innerHTML = '<p class="ln-error">' + esc(state.error) + '</p><p><a class="ln-back" href="/lucidnotes">Back to library</a></p>';
      return;
    }
    renderLibrary();
  }

  function renderLibrary() {
    const query = params();
    const q = query.get("q") || "";
    const kind = query.get("kind") || "all";
    const signedIn = !!getToken();
    const chips = [
      ["all", "All"],
      ["paste", "Pasted"],
      ["upload", "Files"],
      ["chapter", "Chapters"],
      ["classic", "Classic"],
    ].map(([id, label]) => {
      const next = new URLSearchParams();
      if (q) next.set("q", q);
      if (id !== "all") next.set("kind", id);
      const href = next.toString() ? "/lucidnotes?" + next.toString() : "/lucidnotes";
      return '<a class="ln-chip' + (kind === id ? " is-on" : "") + '" href="' + href + '">' + label + "</a>";
    }).join("");

    let body;
    if (!signedIn) {
      body = emptyBlock(
        "A library for the notes you keep",
        "Sign in to save a lecture, a PDF, or a chapter. You can search it later and quiz yourself before the exam.",
        '<a class="ln-btn ln-btn-primary" href="/login?return=' + encodeURIComponent("/lucidnotes") + '">Sign in</a> <a class="ln-btn" href="/lucidnotes?example=1">See an example note</a>'
      );
    } else if (state.error) {
      body = '<p class="ln-error">' + esc(state.error) + "</p>";
    } else if (!state.notes.length) {
      const filtered = !!(q || (kind && kind !== "all"));
      body = filtered
        ? emptyBlock("No notes match that search", "Try a different word, or clear the filter and look through the whole library.", '<a class="ln-btn" href="/lucidnotes">Clear search</a>')
        : emptyBlock(
          "Nothing saved yet",
          "Paste a lecture, upload a PDF, or name a chapter. LucidNotes organizes it into a note that stays in this library.",
          '<a class="ln-btn ln-btn-primary" href="/lucidnotes?new=1">New note</a> <a class="ln-btn" href="/lucidnotes?example=1">See an example note</a>'
        );
    } else {
      body = '<div class="ln-grid">' +
        '<a class="ln-card ln-card-new" href="/lucidnotes?new=1"><span class="ln-card-new-ico">' + ICO.plus + "</span><b>New note</b><small>Paste, upload, or name a chapter</small></a>" +
        state.notes.map(cardHtml).join("") + "</div>";
    }

    const newHref = signedIn ? "/lucidnotes?new=1" : "/login?return=" + encodeURIComponent("/lucidnotes?new=1");
    app.innerHTML =
      '<header class="ln-hero ln-libhead">' +
        '<div class="ln-libhead-text">' +
          '<p class="ln-kicker">Study library</p>' +
          "<h1>LucidNotes</h1>" +
          '<p class="ln-lead">Bring a lecture, a PDF, or a chapter. Leave with notes you can search, revisit, and quiz yourself on before an exam.</p>' +
        "</div>" +
        '<div class="ln-libhead-actions">' +
          '<a class="ln-btn ln-btn-quiet" href="/lucidnotes/classic">Classic editor</a>' +
          '<a class="ln-btn ln-btn-primary" href="' + newHref + '">' + ICO.plus + "<span>New note</span></a>" +
        "</div>" +
      "</header>" +
      '<p class="ln-distinction">' + PIE + '<span>LucidNotes keeps the material you bring (lectures, PDFs, chapters) as notes you can search and review. Your <a href="/live-tutor">Live Tutor</a> lessons are kept separately, under Lessons in the tutor. From any section, one tap has Graham explain just that part.</span></p>' +
      '<div class="ln-toolbar">' +
        '<form class="ln-search" id="searchForm" action="/lucidnotes" method="get">' +
          (kind && kind !== "all" ? '<input type="hidden" name="kind" value="' + esc(kind) + '">' : "") +
          '<input type="search" name="q" value="' + esc(q) + '" placeholder="Search your notes" aria-label="Search your notes">' +
        "</form>" +
        '<div class="ln-chips" role="tablist">' + chips + "</div>" +
      "</div>" +
      body;
  }

  function emptyBlock(title, copy, actions) {
    return '<div class="ln-empty"><h2>' + esc(title) + "</h2><p>" + esc(copy) + "</p><div class=\"ln-toolbar\">" + actions + "</div></div>";
  }

  function cardHtml(card) {
    const href = card.classic && !card.section_count
      ? "/lucidnotes?note=" + encodeURIComponent(card.session_id)
      : "/lucidnotes?note=" + encodeURIComponent(card.session_id);
    const when = formatWhen(card.updated_at);
    const bits = [];
    if (card.section_count) bits.push(card.section_count + (card.section_count === 1 ? " section" : " sections"));
    if (card.term_count) bits.push(card.term_count + (card.term_count === 1 ? " term" : " terms"));
    if (card.card_count) {
      const known = knownCount(card.session_id, fakeCards(card.card_count, card.session_id));
      bits.push(known ? known + " of " + card.card_count + " cards known" : card.card_count + " cards");
    }
    if (when) bits.push(when);
    return (
      '<a class="ln-card" href="' + href + '">' +
        '<div class="ln-page" aria-hidden="true"><span class="ln-page-title">' + esc(card.title) + "</span>" +
          '<span class="ln-page-text">' + esc(String(card.summary || "").replace(/^\s*[^.]{0,60}\.\s*/, "").slice(0, 140)) + "</span></div>" +
        '<div class="ln-card-body">' +
          '<span class="ln-pill">' + esc(card.source_label || kindLabel(card.source_kind)) + "</span>" +
          "<h2>" + esc(card.title) + "</h2>" +
          "<p>" + esc(card.summary || "") + "</p>" +
          '<div class="ln-meta">' + bits.map((bit) => "<span>" + esc(bit) + "</span>").join("") + "</div>" +
        "</div>" +
      "</a>"
    );
  }

  function fakeCards(count) {
    const cards = [];
    for (let i = 0; i < count; i++) cards.push({ id: "c" + (i + 1) });
    return cards;
  }

  /* New note: one box. Paste text, drop or pick a file, or type a chapter name; we work out which it is. */
  function detectKind() {
    if (state.file) return "upload";
    const t = (state.draftText || "").trim();
    if (!t) return "";
    if (t.length <= 120 && !/\n/.test(t) && t.split(/\s+/).length <= 12) return "chapter";
    return "paste";
  }

  function composeHint() {
    const k = detectKind();
    const t = (state.draftText || "").trim();
    if (k === "upload") return ICO.upload + "<span>We'll read <b>" + esc(state.fileName) + "</b> and organize it into a note.</span>";
    if (k === "chapter") return ICO.chapter + "<span>Looks like a topic. We'll build a study outline for <b>" + esc(t) + "</b> that you can add to later.</span>";
    if (k === "paste") {
      const words = t.split(/\s+/).length;
      return ICO.paste + "<span>We'll organize about <b>" + words.toLocaleString() + " words</b> into a summary, sections and key terms.</span>";
    }
    return "<span>Paste your notes, add a file, or just type a topic. We'll figure out the rest.</span>";
  }

  function paintCompose() {
    const hint = $("composeHint");
    if (hint) hint.innerHTML = composeHint();
    const k = detectKind();
    const btn = $("composeGo");
    if (btn && !state.busy) btn.disabled = !k;
    const title = $("composeTitleWrap");
    if (title) title.hidden = k === "chapter" || !k;
    const ex = $("composeExamples");
    if (ex) ex.hidden = !!k;
    const box = $("composeBox");
    if (box) box.classList.toggle("has-file", !!state.file);
  }

  function renderComposer() {
    const fileChip = state.file
      ? '<div class="ln-filechip">' + ICO.doc + "<span>" + esc(state.fileName) + '</span><button type="button" data-action="file-clear" aria-label="Remove file">×</button></div>'
      : "";
    app.innerHTML =
      '<a class="ln-back" href="/lucidnotes">' + ICO.back + "<span>Library</span></a>" +
      '<section class="ln-panel ln-compose">' +
        "<h2>New note</h2>" +
        '<p class="ln-help">Turn a lecture, a PDF or a chapter into notes you can come back to, with flashcards and a quiz.</p>' +
        (state.error ? '<p class="ln-error">' + formatError(state.error) + "</p>" : "") +
        '<form id="composeForm">' +
          '<div class="ln-cbox" id="composeBox">' +
            fileChip +
            '<textarea id="noteText" name="text" aria-label="Your notes, a lecture transcript, or a topic" placeholder="' +
              (state.file ? "Add anything you want Graham to focus on (optional)" : "Paste your lecture notes or transcript, or type a topic like \u201cKrebs cycle\u201d") + '">' +
              esc(state.draftText) + "</textarea>" +
            '<div class="ln-cbox-bar">' +
              '<label class="ln-attach" for="noteFile">' + ICO.upload + "<span>" + (state.file ? "Change file" : "Add a file") + "</span></label>" +
              '<input id="noteFile" name="file" type="file" accept=".pdf,.docx,.pptx,.txt,.md,.markdown,.text" hidden>' +
              "<small>PDF, Word, PowerPoint or text · or drop it here</small>" +
            "</div>" +
            '<div class="ln-dropmask" aria-hidden="true">' + ICO.upload + "<b>Drop your file to add it</b></div>" +
          "</div>" +
          '<p class="ln-chint" id="composeHint" aria-live="polite">' + composeHint() + "</p>" +
          '<div class="ln-examples" id="composeExamples"><span>Try a topic:</span>' +
            ["Krebs cycle", "The French Revolution", "Derivatives"].map((t) => '<button type="button" class="ln-chip" data-action="example" data-text="' + esc(t) + '">' + esc(t) + "</button>").join("") +
          "</div>" +
          '<details class="ln-ctitle" id="composeTitleWrap"' + (state.draftTitle ? " open" : "") + "><summary>Add a title (optional)</summary>" +
            '<input class="ln-title-input" id="noteTitle" name="title" value="' + esc(state.draftTitle) + '" placeholder="We\u2019ll name it for you if you leave this blank" maxlength="120"></details>' +
          '<div class="ln-cgo"><button class="ln-btn ln-btn-primary" id="composeGo" type="submit"' + (state.busy ? " disabled" : "") + ">" +
            (state.busy ? "Creating your note…" : "Create note") + "</button>" +
            '<span class="ln-ccost">Uses 10 credits</span></div>' +
          '<ul class="ln-cget" aria-label="What you get"><li>Summary</li><li>Sections</li><li>Key terms</li><li>Flashcards</li><li>Quiz</li><li>Ask Graham about any part</li></ul>' +
        "</form>" +
      "</section>";
    paintCompose();
  }

  function kindButton(id, label) {
    return '<button type="button" class="ln-kind' + (state.composeKind === id ? " is-on" : "") + '" data-action="kind" data-kind="' + id + '">' + (ICO[id] || "") + "<span>" + label + "</span></button>";
  }

  function formatError(message) {
    const text = esc(message);
    if (/credit/i.test(message)) {
      return text + ' <a href="/pricing">Get more credits</a>';
    }
    return text;
  }

  function renderNote(sessionId) {
    const note = state.note;
    const example = sessionId === "example";
    const classic = state.classic && !(note.sections && note.sections.length);
    const actions = classic
      ? '<a class="ln-btn ln-btn-primary" href="/lucidnotes/classic?session=' + encodeURIComponent(sessionId) + '">Open in classic editor</a>' +
        '<button type="button" class="ln-btn" data-action="organize-classic">Organize into a study note</button>'
      : '<a class="ln-btn ln-btn-primary" href="/lucidnotes?note=' + encodeURIComponent(sessionId) + '&review=1">' + ICO.cards + "<span>Review before the exam</span></a>" +
        (example ? "" :
          '<div class="ln-more"><button type="button" class="ln-btn ln-btn-icon" data-action="more" aria-haspopup="menu" aria-expanded="' + (state.moreOpen ? "true" : "false") + '" aria-label="More options">' + ICO.more + "</button>" +
          (state.moreOpen
            ? '<div class="ln-menu" role="menu">' +
              '<button type="button" role="menuitem" data-action="rename">' + ICO.pen + "<span>Rename</span></button>" +
              '<a role="menuitem" href="/lucidnotes/classic?session=' + encodeURIComponent(sessionId) + '">' + ICO.doc + "<span>Classic editor</span></a>" +
              '<div class="ln-menu-div"></div>' +
              '<button type="button" role="menuitem" class="is-danger" data-action="delete">' + ICO.trash + "<span>Delete</span></button></div>"
            : "") +
          "</div>");

    const titleBlock = state.renaming
      ? '<form id="renameForm" class="ln-field" style="flex:1 1 220px"><span>Title</span><input class="ln-title-input" id="renameTitle" value="' + esc(note.title) + '" maxlength="80"></form>'
      : "<h1>" + esc(note.title || "Untitled") + "</h1>";

    let main;
    if (classic) {
      main = '<article class="ln-sheet"><div class="ln-block-title">Classic note</div>' + simpleMarkdown(state.classicContent) + "</article>";
    } else {
      const terms = (note.key_terms || []).map((term) =>
        "<li><strong>" + esc(term.term) + "</strong><span>" + esc(term.definition) + "</span></li>"
      ).join("");
      const remember = (note.remember || []).map((item) => "<li>" + esc(item) + "</li>").join("");
      const sections = (note.sections || []).map((section, index) => sectionHtml(sessionId, section, index)).join("");
      main =
        '<div class="ln-read">' +
          '<section class="ln-summary ln-sheet"><div class="ln-block-title">Summary</div><p>' + esc(note.summary || "") + "</p></section>" +
          '<aside class="ln-margin">' +
            (remember
              ? '<div class="ln-remember"><div class="ln-script">remember</div><ul>' + remember + "</ul></div>"
              : "") +
            ((note.sections || []).length > 1
              ? '<nav class="ln-toc" aria-label="Sections"><div class="ln-block-title">In this note</div>' +
                (note.sections || []).map((sec, i) => '<a href="#' + esc(sec.id) + '"><span>' + (i + 1) + "</span>" + esc(sec.heading) + "</a>").join("") + "</nav>"
              : "") +
            '<a class="ln-btn ln-btn-primary" href="/lucidnotes?note=' + encodeURIComponent(sessionId) + '&review=1">' + ICO.cards + "<span>Review before the exam</span></a>" +
          "</aside>" +
          (terms
            ? '<section class="ln-terms ln-sheet"><div class="ln-block-title">Key terms</div><ul class="ln-term-list">' + terms + "</ul></section>"
            : '<section class="ln-terms"></section>') +
          '<section class="ln-sections ln-sheet">' + sections + "</section>" +
        "</div>";
    }

    const confirm = state.confirmDelete
      ? '<div class="ln-confirm" role="alertdialog" aria-label="Delete this note?"><span><b>Delete this note?</b> It will be removed from your library.</span>' +
        '<button type="button" class="ln-btn" data-action="delete-cancel">Cancel</button><button type="button" class="ln-btn ln-btn-danger" data-action="delete">Delete forever</button></div>'
      : "";
    app.innerHTML =
      '<a class="ln-back" href="' + libraryHref() + '">' + ICO.back + "<span>Library</span></a>" +
      (state.error ? '<p class="ln-error">' + formatError(state.error) + "</p>" : "") + confirm +
      '<header class="ln-top">' +
        '<div class="ln-title-row">' + titleBlock +
          '<div class="ln-actions">' + actions + "</div>" +
        "</div>" +
        '<p class="ln-source">' + esc(note.source_label || kindLabel(note.source_kind)) +
          ((note.sections || []).length ? " · " + note.sections.length + (note.sections.length === 1 ? " section" : " sections") : "") +
          ((note.key_terms || []).length ? " · " + note.key_terms.length + (note.key_terms.length === 1 ? " key term" : " key terms") : "") +
          (example ? " · This example is not saved" : "") +
        "</p>" +
      "</header>" +
      main;
  }

  function sectionHtml(sessionId, section, index) {
    const points = (section.points || []).map((point) => "<li>" + esc(point) + "</li>").join("");
    return (
      '<article class="ln-section" id="' + esc(section.id) + '">' +
        '<div class="ln-sec-head"><span class="ln-sec-kicker">' + (index + 1) + "</span>" +
        "<h3>" + esc(section.heading) + "</h3></div>" +
        (section.summary ? '<p class="ln-summary-line">' + esc(section.summary) + "</p>" : "") +
        (points ? '<ul class="ln-points">' + points + "</ul>" : "") +
        (section.detail ? "<p>" + esc(section.detail) + "</p>" : "") +
        '<div class="ln-ask">' +
          '<a class="ln-btn" href="' + esc(tutorHref(sessionId, section)) + '">' + PIE + "<span>Ask the tutor about this</span></a>" +
          "<small>Opens the Live Tutor on this section only. Your note stays in the library.</small>" +
        "</div>" +
      "</article>"
    );
  }

  function simpleMarkdown(markdown) {
    const lines = String(markdown || "").split(/\r?\n/);
    const html = [];
    let list = false;
    function closeList() {
      if (list) { html.push("</ul>"); list = false; }
    }
    lines.forEach((line) => {
      const trimmed = line.trim();
      if (!trimmed) { closeList(); return; }
      if (/^#{1,3}\s+/.test(trimmed)) {
        closeList();
        html.push("<h3>" + esc(trimmed.replace(/^#{1,3}\s+/, "")) + "</h3>");
      } else if (/^[-*]\s+/.test(trimmed)) {
        if (!list) { html.push('<ul class="ln-points">'); list = true; }
        html.push("<li>" + esc(trimmed.replace(/^[-*]\s+/, "").replace(/\*\*/g, "")) + "</li>");
      } else {
        closeList();
        html.push("<p>" + esc(trimmed) + "</p>");
      }
    });
    closeList();
    return html.join("") || "<p>This note is empty.</p>";
  }

  function renderReview(sessionId) {
    const note = state.note;
    const review = state.review || { flashcards: [], quiz: [] };
    const cards = review.flashcards || [];
    const quiz = review.quiz || [];
    const mastery = loadMastery(sessionId);
    const known = cards.filter((card) => mastery[card.id] === "know").length;
    const tabs =
      '<div class="ln-tabs">' +
        '<button type="button" class="ln-chip' + (state.tab === "cards" ? " is-on" : "") + '" data-action="tab" data-tab="cards">Cards</button>' +
        '<button type="button" class="ln-chip' + (state.tab === "quiz" ? " is-on" : "") + '" data-action="tab" data-tab="quiz">Quiz</button>' +
      "</div>";

    let panel;
    if (state.tab === "quiz") panel = quizHtml(quiz);
    else panel = cardsHtml(sessionId, cards, known);

    app.innerHTML =
      '<a class="ln-back" href="/lucidnotes?note=' + encodeURIComponent(sessionId) + '">' + ICO.back + "<span>" + esc(note.title || "Note") + "</span></a>" +
      '<header class="ln-top"><p class="ln-kicker">Review</p><h1>' + esc(note.title || "Note") + "</h1>" +
        '<p class="ln-lead">Cards and questions come from this note, so you are reviewing what you saved, not starting a new conversation.</p>' +
      "</header>" +
      tabs +
      panel;
  }

  function cardsHtml(sessionId, cards, known) {
    if (!cards.length) {
      return '<div class="ln-empty"><h2>No cards yet</h2><p>This note does not have enough terms or sections to review. Add more of the lecture and organize it again.</p></div>';
    }
    const index = Math.min(state.cardIndex, cards.length - 1);
    const card = cards[index];
    const mark = loadMastery(sessionId)[card.id];
    return (
      '<p class="ln-progress">' + (index + 1) + " of " + cards.length + " · " + known + " known</p>" +
      '<div class="ln-flip' + (state.flipped ? " is-flipped" : "") + '">' +
        '<div class="ln-flip-inner">' +
          '<button type="button" class="ln-face" data-action="flip"><small>Prompt</small><strong>' + esc(card.front) + "</strong><span>Tap to show the answer</span></button>" +
          '<button type="button" class="ln-face ln-face-back" data-action="flip"><small>From your notes</small><strong>' + esc(card.back) + "</strong></button>" +
        "</div>" +
      "</div>" +
      '<div class="ln-review-nav">' +
        '<button type="button" class="ln-btn" data-action="mark" data-mark="learn">Still learning</button>' +
        '<button type="button" class="ln-btn ln-btn-primary" data-action="mark" data-mark="know">Know it</button>' +
        (mark ? '<span class="ln-status">' + (mark === "know" ? "Marked known" : "Marked still learning") + "</span>" : "") +
      "</div>"
    );
  }

  function quizHtml(quiz) {
    if (!quiz.length) {
      return '<div class="ln-empty"><h2>No quiz for this note yet</h2><p>Quizzes are built from key terms or from section headings. A fuller lecture produces more questions.</p></div>';
    }
    if (state.quizDone) {
      return (
        '<div class="ln-sheet"><p class="ln-score">' + state.quizScore + " / " + quiz.length + "</p>" +
        "<p>That score is from this note. The cards are still there if you want another pass.</p>" +
        '<div class="ln-toolbar"><button type="button" class="ln-btn ln-btn-primary" data-action="tab" data-tab="cards">Practice cards</button>' +
        '<button type="button" class="ln-btn" data-action="quiz-reset">Try the quiz again</button></div></div>'
      );
    }
    const index = Math.min(state.quizIndex, quiz.length - 1);
    const item = quiz[index];
    const picked = state.quizPicked;
    const choices = (item.choices || []).map((choice, choiceIndex) => {
      let cls = "ln-choice";
      if (picked != null && choiceIndex === item.answer) cls += " is-right";
      else if (picked != null && choiceIndex === picked) cls += " is-wrong";
      return '<button type="button" class="' + cls + '" data-action="choice" data-index="' + choiceIndex + '"' +
        (picked != null ? " disabled" : "") + ">" + esc(choice) + "</button>";
    }).join("");
    return (
      '<p class="ln-progress">Question ' + (index + 1) + " of " + quiz.length + "</p>" +
      '<div class="ln-sheet"><h2>' + esc(item.prompt) + "</h2>" + choices +
        (picked != null ? '<p class="ln-help">' + esc(item.explain || "") + "</p>" : "") +
        (picked != null
          ? '<button type="button" class="ln-btn ln-btn-primary" data-action="quiz-next">' +
            (index + 1 >= quiz.length ? "See score" : "Next") + "</button>"
          : "") +
      "</div>"
    );
  }

  async function submitCompose(event) {
    event.preventDefault();
    if (!getToken()) return requireLogin("/lucidnotes?new=1");
    const titleEl = $("noteTitle");
    const textEl = $("noteText");
    const fileEl = $("noteFile");
    if (titleEl) state.draftTitle = titleEl.value;
    if (textEl) state.draftText = textEl.value;
    if (fileEl && fileEl.files && fileEl.files[0]) state.file = fileEl.files[0];
    state.error = "";
    state.busy = true;
    render();
    try {
      let res;
      state.composeKind = detectKind() || "paste";
      const isTopic = state.composeKind === "chapter";
      if (state.composeKind === "upload") {
        const file = state.file;
        if (!file) throw new Error("Choose a PDF, Word, PowerPoint, or text file.");
        const body = new FormData();
        body.set("kind", "upload");
        body.set("title", state.draftTitle || "");
        body.set("file", file);
        res = await fetch("/api/notes/compose", { method: "POST", headers: authHeaders(false), body });
      } else {
        // A short one-line entry is a topic: it becomes the title of an outline.
        const text = isTopic ? "" : (state.draftText || "").trim();
        const title = isTopic ? (state.draftTitle || state.draftText || "").trim() : (state.draftTitle || "").trim();
        if (state.composeKind === "paste" && text.length < 1) throw new Error("Paste your notes, add a file, or type a topic first.");
        if (state.composeKind === "chapter" && !title && !text) throw new Error("Name the chapter, or paste some of it.");
        res = await fetch("/api/notes/compose", {
          method: "POST",
          headers: authHeaders(true),
          body: JSON.stringify({ kind: state.composeKind, title: title, text: text }),
        });
      }
      const data = await res.json().catch(() => ({}));
      if (res.status === 401) return requireLogin("/lucidnotes?new=1");
      if (!res.ok) {
        const detail = data.detail;
        throw new Error(typeof detail === "string" ? detail : "Couldn't organize that into a note.");
      }
      state.draftText = "";
      state.draftTitle = "";
      state.fileName = "";
      window.location.href = "/lucidnotes?note=" + encodeURIComponent(data.session_id);
    } catch (err) {
      state.error = err.message || "Couldn't organize that into a note.";
      state.busy = false;
      render();
    }
  }

  function advanceCard(sessionId, mark) {
    const cards = (state.review && state.review.flashcards) || [];
    if (!cards.length) return;
    const card = cards[Math.min(state.cardIndex, cards.length - 1)];
    const mastery = loadMastery(sessionId);
    mastery[card.id] = mark;
    saveMastery(sessionId, mastery);
    state.flipped = false;
    state.cardIndex = (state.cardIndex + 1) % cards.length;
    render();
  }

  async function renameNote(sessionId, title) {
    const res = await fetch("/api/notes/" + encodeURIComponent(sessionId), {
      method: "PATCH",
      headers: authHeaders(true),
      body: JSON.stringify({ title: title }),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.detail || "Couldn't rename the note");
    if (state.note) state.note.title = data.title || title;
    state.renaming = false;
    render();
  }

  async function deleteNote(sessionId) {
    if (!state.confirmDelete) {
      state.confirmDelete = true;
      render();
      return;
    }
    const res = await fetch("/api/notes/" + encodeURIComponent(sessionId), {
      method: "DELETE",
      headers: authHeaders(false),
    });
    if (res.status === 401) return requireLogin();
    if (!res.ok) {
      const data = await res.json().catch(() => ({}));
      state.error = data.detail || "Couldn't delete the note";
      state.confirmDelete = false;
      render();
      return;
    }
    window.location.href = "/lucidnotes";
  }

  async function organizeClassic(sessionId) {
    if (!getToken()) return requireLogin();
    state.busy = true;
    state.error = "";
    render();
    try {
      const res = await fetch("/api/notes/compose", {
        method: "POST",
        headers: authHeaders(true),
        body: JSON.stringify({
          kind: "paste",
          title: (state.note && state.note.title) || "",
          text: state.classicContent || "",
        }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Couldn't organize that note");
      window.location.href = "/lucidnotes?note=" + encodeURIComponent(data.session_id);
    } catch (err) {
      state.error = err.message;
      state.busy = false;
      render();
    }
  }

  app.addEventListener("click", (event) => {
    const trigger = event.target.closest("[data-action]");
    if (!trigger) return;
    const action = trigger.getAttribute("data-action");
    const query = params();
    const sessionId = query.get("note") || (query.get("example") ? "example" : "");
    if (action === "example") {
      state.draftText = trigger.getAttribute("data-text") || "";
      render();
      const t = $("noteText");
      if (t) { t.focus(); t.setSelectionRange(t.value.length, t.value.length); }
      return;
    }
    if (action === "file-clear") {
      state.file = null;
      state.fileName = "";
      render();
      return;
    }
    if (action === "kind") {
      state.composeKind = trigger.getAttribute("data-kind") || "paste";
      state.error = "";
      render();
      return;
    }
    if (action === "flip") {
      state.flipped = !state.flipped;
      render();
      return;
    }
    if (action === "mark" && sessionId) {
      advanceCard(sessionId, trigger.getAttribute("data-mark") || "learn");
      return;
    }
    if (action === "tab") {
      state.tab = trigger.getAttribute("data-tab") || "cards";
      state.flipped = false;
      render();
      return;
    }
    if (action === "choice") {
      if (state.quizPicked != null) return;
      const quiz = (state.review && state.review.quiz) || [];
      const item = quiz[state.quizIndex];
      if (!item) return;
      const picked = Number(trigger.getAttribute("data-index"));
      state.quizPicked = picked;
      if (picked === item.answer) state.quizScore += 1;
      render();
      return;
    }
    if (action === "quiz-next") {
      const quiz = (state.review && state.review.quiz) || [];
      if (state.quizIndex + 1 >= quiz.length) state.quizDone = true;
      else {
        state.quizIndex += 1;
        state.quizPicked = null;
      }
      render();
      return;
    }
    if (action === "quiz-reset") {
      state.quizIndex = 0;
      state.quizScore = 0;
      state.quizPicked = null;
      state.quizDone = false;
      state.tab = "quiz";
      render();
      return;
    }
    if (action === "more") {
      state.moreOpen = !state.moreOpen;
      render();
      return;
    }
    if (action === "delete-cancel") {
      state.confirmDelete = false;
      render();
      return;
    }
    state.moreOpen = false;
    if (action === "rename") {
      state.renaming = true;
      state.confirmDelete = false;
      render();
      const input = $("renameTitle");
      if (input) input.focus();
      return;
    }
    if (action === "delete" && sessionId && sessionId !== "example") {
      deleteNote(sessionId);
      return;
    }
    if (action === "organize-classic" && sessionId) {
      organizeClassic(sessionId);
    }
  });

  document.addEventListener("click", (event) => {
    if (state.moreOpen && !event.target.closest(".ln-more")) {
      state.moreOpen = false;
      render();
    }
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && (state.moreOpen || state.confirmDelete)) {
      state.moreOpen = false;
      state.confirmDelete = false;
      render();
    }
  });

  // Drop a file anywhere on the New note box.
  const OK_FILE = /\.(pdf|docx|pptx|txt|md|markdown|text)$/i;
  app.addEventListener("dragover", (event) => {
    const box = event.target.closest && event.target.closest("#composeBox");
    if (!box) return;
    event.preventDefault();
    box.classList.add("is-drag");
  });
  app.addEventListener("dragleave", (event) => {
    const box = event.target.closest && event.target.closest("#composeBox");
    if (box && !box.contains(event.relatedTarget)) box.classList.remove("is-drag");
  });
  app.addEventListener("drop", (event) => {
    const box = event.target.closest && event.target.closest("#composeBox");
    if (!box) return;
    event.preventDefault();
    box.classList.remove("is-drag");
    const f = event.dataTransfer && event.dataTransfer.files && event.dataTransfer.files[0];
    if (!f) return;
    if (!OK_FILE.test(f.name)) {
      state.error = "That file type isn't supported yet. Use a PDF, Word, PowerPoint or text file.";
      render();
      return;
    }
    state.error = "";
    state.file = f;
    state.fileName = f.name;
    render();
  });

  app.addEventListener("input", (event) => {
    if (event.target.id === "noteText") { state.draftText = event.target.value; paintCompose(); }
    if (event.target.id === "noteTitle") state.draftTitle = event.target.value;
  });

  app.addEventListener("change", (event) => {
    if (event.target.id === "noteFile" && event.target.files && event.target.files[0]) {
      state.file = event.target.files[0];
      state.fileName = state.file.name;
      render();
    }
  });

  app.addEventListener("submit", (event) => {
    if (event.target.id === "composeForm") {
      submitCompose(event);
      return;
    }
    if (event.target.id === "renameForm") {
      event.preventDefault();
      const sessionId = params().get("note");
      const title = ($("renameTitle") && $("renameTitle").value || "").trim();
      if (!sessionId || !title) return;
      renameNote(sessionId, title).catch((err) => {
        state.error = err.message;
        render();
      });
    }
  });

  function boot() {
    initNav();
    const query = params();
    const sessionId = query.get("note") || (query.get("example") ? "example" : "");
    resetReviewPosition();
    if (query.get("new") === "1") {
      state.loading = false;
      if (!getToken()) return requireLogin("/lucidnotes?new=1");
      render();
      return;
    }
    if (sessionId) loadNote(sessionId);
    else loadLibrary();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
})();
