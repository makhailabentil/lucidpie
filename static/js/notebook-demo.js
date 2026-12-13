/**
 * LucidPie notebook mode demo (B2 pinned Quick Check + notebook board).
 * Local demo only: /live-tutor?fixture=notebook  (scripted content, no LLM calls).
 * Board = notebook pages (no scrub bar), tap a step to replay it, peek at earlier notes during a
 * Quick Check, Graham's step links, auto-saved notebook + real PDF export. Uses LucidNotebook.
 */
(function (global) {
  "use strict";

  const PAGE = 720;
  const PITCH = 80; // bigger ruling so phone-width handwriting stays readable
  const L = (page, n) => page * PAGE + 100 + PITCH * n; // ruled baseline n on a page
  const $ = (id) => document.getElementById(id);
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const BROWNIE = "/static/images/brownie-final.svg";
  const COACH_KEY = "lucidpie-qc-coach-seen";

  /** Absolute-coordinate callouts that never move the writing cursor. */
  function marks(items) {
    return { type: "sketch", keep_cursor: true, box: [0, 40, 100, 100], items: items.map((it) => fixY(it)) };
  }
  function fixY(it) {
    const o = Object.assign({}, it);
    const sh = (p) => [p[0], p[1] - 40];
    if (o.y != null) o.y = o.y - 40;
    if (o.from) o.from = sh(o.from);
    if (o.to) o.to = sh(o.to);
    if (o.pointer) o.pointer = sh(o.pointer);
    if (o.pts) o.pts = o.pts.map(sh);
    return o;
  }

  // ---------------- Scripted board content ----------------
  // Board units: 1200 wide, 720 per page, ruled every PITCH from y=100 on each page.
  const LESSON = [
    { id: "nb-p1-title", label: "the title", say: "Chain rule, with an example: sin(x²).", replay: "Chain rule: sin(x²).",
      lines: ["_Chain rule_: sin(x^2)"] },
    { id: "nb-p1-s1", label: "step 1", say: "Step 1: spot the inside. Here it's x².", replay: "The inside is x².",
      lines: ["1) inside = x^2"],
      diagram: marks([{ t: "label", text: "outside = sin", x: 700, y: L(0, 1) - 8, size: 4.6, color: "teal" }]) },
    { id: "nb-p1-s2", label: "step 2", say: "Step 2: the outside's derivative. sin becomes cos.", replay: "sin becomes cos.",
      lines: ["2) outside' = cos(x^2)"] },
    { id: "nb-p1-s3", label: "step 3", say: "Step 3: times the inside's derivative, 2x. Don't skip this one!", replay: "Times the inside's derivative: 2x.",
      lines: ["3) × inside' = 2x"],
      diagram: marks([{ t: "label", text: "don't skip!", x: 760, y: L(0, 3) - 8, size: 4.6, color: "orange" }]) },
    { id: "nb-p1-ans", label: "the answer", say: "So sin(x²) gives 2x cos(x²).", replay: "2x cos(x²).",
      lines: ["= 2x cos(x^2)"],
      diagram: marks([{ t: "line", from: [150, L(0, 4) + 14], to: [560, L(0, 4) + 12], color: "teal" }]) },
  ];
  const QC1 = {
    id: "nb-p2-q", label: "the question", replay: "sin(3x²): what's its derivative?",
    new_page: true,
    say: "Fresh page! What's the derivative of sin(3x²)?",
    lines: ["d/dx [ sin(3x^2) ] = ?"],
    diagram: marks([{ t: "label", text: "Quick Check", x: 868, y: L(1, 0) - 6, size: 4.6, color: "orange" }]),
  };
  const WALK = [
    {
      id: "nb-p2-s1", label: "fix step 1", replay: "sin becomes cos.",
      say: "Step 1: sin becomes cos. The inside stays put.",
      lines: ["1) sin(u) -> cos(u)"],
      diagram: marks([{ t: "line", from: [506, L(1, 1) + 13], to: [714, L(1, 1) + 11], color: "teal" }]),
    },
    {
      id: "nb-p2-s2", label: "fix step 2", replay: "Inside 3x², slope 6x.",
      say: "Step 2: the inside is 3x². Its derivative is 6x.",
      lines: ["2) inside: 3x^2     6x"],
      arrows: [{ x0: 588, y0: L(1, 2) - 30, x1: 676, y1: L(1, 2) - 30, bend: 0.3, head: 13, color: "orange" }],
    },
    {
      id: "nb-p2-s3", label: "fix step 3", replay: "6x times cos(3x²).",
      say: "Step 3: multiply them. 6x times cos(3x²).",
      lines: ["3) 6x cos(3x^2)"],
      diagram: marks([
        { t: "line", from: [330, L(1, 3) + 11], to: [602, L(1, 3) + 9], color: "teal" },
        { t: "ellipse", x: 428, y: L(1, 3) - 27, rx: 200, ry: 40, color: "orange" },
      ]),
    },
  ];
  const STEP_ROWS = [
    { n: 1, y: L(1, 1), x1: 752 },
    { n: 2, y: L(1, 2), x1: 792 },
    { n: 3, y: L(1, 3), x1: 676 },
  ];
  const qMark = (n) => ({ t: "label", text: "?", x: 56, y: L(1, n), size: 6, color: "orange" });
  // Line-based answers are written on the next free ruled line (nextLine), with a "?" in the margin.
  const ANSWERS = {
    step2: () => ({
      say: "3x² is the inside, so we multiply by its derivative, 6x.",
      diagram: marks([
        { t: "label", text: "3x^2 is the inside,", x: 836, y: L(1, 2) - 6, size: 4.5, color: "orange" },
        { t: "label", text: "so × its slope, 6x", x: 836, y: L(1, 3) - 6, size: 4.6, color: "orange" },
      ]),
    }),
    step1: () => ({
      say: "sin's derivative is cos. Only the outside changes.",
      diagram: marks([
        { t: "label", text: "sin -> cos, swap only", x: 790, y: L(1, 1) - 6, size: 4.4, color: "orange", pointer: [720, L(1, 1) - 32] },
      ]),
    }),
    step3: () => ({
      say: "Multiply the outside's derivative by the inside's.",
      diagram: marks([
        { t: "label", text: "outside' × inside'", x: 800, y: L(1, 4) - 6, size: 4.4, color: "orange", pointer: [640, L(1, 3) - 30] },
      ]),
    }),
    why6x: (n) => ({
      say: "We need the inside's slope, not the inside. 3x² gives 6x.",
      lines: ["(3x^2)' = 2 × 3x = 6x"],
      diagram: marks([qMark(n)]),
      nlines: 1,
    }),
    example: (n) => ({
      say: "Another one: sin(5x). The inside's slope is 5.",
      lines: ["sin(5x) -> 5 cos(5x)"],
      diagram: marks([qMark(n)]),
      nlines: 1,
    }),
    slower: (n) => ({
      say: "Slower: outside first, then inside, then multiply.",
      lines: ["outside -> inside -> multiply"],
      diagram: marks([qMark(n)]),
      nlines: 1,
    }),
    typed: (n) => ({
      say: "Great question! sin turns into cos, but the inside, 3x², rides along.",
      lines: ["sin(3x^2) -> cos(3x^2)", "outside changes, inside stays"],
      diagram: marks([qMark(n)]),
      nlines: 2,
    }),
  };
  let nextLine = 4;
  const QC2 = {
    id: "nb-p3-q", label: "the question", replay: "cos(4x³).",
    new_page: true,
    say: "Fresh page. Your turn: cos(4x³)!",
    lines: ["d/dx [ cos(4x^3) ] = ?"],
    diagram: marks([{ t: "label", text: "Try another", x: 868, y: L(2, 0) - 6, size: 4.6, color: "orange" }]),
  };
  const WIN = {
    id: "nb-p3-a", label: "the answer", replay: "−12x² sin(4x³).",
    say: "Yes! −12x² sin(4x³). You ate that!",
    lines: ["= -12x^2 sin(4x^3)"],
    diagram: marks([
      { t: "line", from: [672, L(2, 1) - 26], to: [692, L(2, 1) - 4], color: "green" },
      { t: "line", from: [692, L(2, 1) - 4], to: [736, L(2, 1) - 48], color: "green" },
    ]),
  };

  const Q1 = {
    choices: ["cos(3x²)", "6x · cos(3x²)", "6x · sin(3x²)"],
    correct: "6x · cos(3x²)",
    amber: "Close! cos(3x²) is only the outside part. We still owe the inside's derivative.",
  };
  const Q2 = {
    choices: ["−sin(4x³)", "−12x² · sin(4x³)", "12x² · sin(4x³)"],
    correct: "−12x² · sin(4x³)",
    amber: "Almost! Don't forget the inside's derivative, 12x², and cos flips to −sin.",
  };

  // ---------------- Engine / mascot glue ----------------
  let api, S, wrap, canvas, panel;
  let endResolve = null;
  let rate = 1.9;
  let qcCount = 0;

  function talk(text) {
    if (!text) return 0;
    const t0 = performance.now();
    const clock = () => (performance.now() - t0) / 1000;
    [S.mascot, S.mascotMobile].forEach((m) => { if (m && m.speakTimeline) m.speakTimeline(text, clock); });
    return Math.max(1200, text.split(/\s+/).length * 330);
  }
  function say(text) {
    api.setCaption(text);
    return talk(text);
  }
  function writeSteps(steps, opts) {
    opts = opts || {};
    return new Promise((resolve) => {
      endResolve = resolve;
      steps.forEach((s) => S.steps.push(s));
      api.rebuildScript({ preserveTime: !opts.fresh, autoplay: true });
      S.engine.setRate(rate);
    });
  }

  // ---------------- Pinned Quick Check card (A's card component, docked in the chat) ----------------
  function panelHead(label) {
    return '<div class="lt-qcx-head"><span class="lt-qcx-tag">' + esc(label) + '</span>' +
      '<span class="lt-qcx-pts"><img src="' + BROWNIE + '" alt="" width="16" height="16">+25 Brownie Pts</span></div>';
  }
  function setPanel(html, cls) {
    panel.className = "lt-qcx lt-qcp-card" + (cls ? " " + cls : "");
    panel.innerHTML = html;
    panel.hidden = false;
    requestAnimationFrame(scrollChat);
  }
  function springIn() {
    panel.classList.remove("is-spring"); void panel.offsetWidth; panel.classList.add("is-spring");
    setTimeout(() => panel.classList.remove("is-spring"), 1500);
  }
  function askQuestion(q, onDone) {
    qcCount++;
    setPanel(
      panelHead(qcCount === 1 ? "Quick Check" : "Quick Check · try 2") +
        '<div class="lt-qcx-choices">' +
        q.choices.map((c) => '<button type="button" class="lt-qcx-choice" data-c="' + esc(c) + '">' + esc(c) + "</button>").join("") +
        '</div><div class="lt-qcx-row"><button type="button" class="lt-qcx-help" id="ltQcxHelp">' +
        '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="12" cy="12" r="9"/><path d="M9.5 9.3a2.6 2.6 0 0 1 5 .9c0 1.7-2.5 2.2-2.5 3.6"/><circle cx="12" cy="17" r=".6" fill="currentColor"/></svg>' +
        'Help me</button><button type="button" class="lt-qcx-help lt-nb-notes" id="ltNbNotes">📖 Notes</button></div><div class="lt-qcx-feedback" aria-live="polite" hidden></div>'
    );
    $("ltNbNotes").addEventListener("click", () => openNotes(null));
    springIn();
    panel.querySelectorAll(".lt-qcx-choice").forEach((b) => {
      b.addEventListener("click", () => { userMsg(b.getAttribute("data-c")); onDone(b.getAttribute("data-c"), b); });
    });
    $("ltQcxHelp").addEventListener("click", () => { userMsg("Help me"); onDone("__help__", null); });
  }
  function lockChoices(picked, q, ok) {
    panel.querySelectorAll(".lt-qcx-choice, .lt-qcx-help:not(.lt-nb-notes)").forEach((b) => { b.disabled = true; });
    if (picked) picked.classList.add(ok ? "is-ok" : "is-amber");
  }
  function feedback(html, cls) {
    const fb = panel.querySelector(".lt-qcx-feedback");
    if (!fb) return;
    fb.hidden = false;
    fb.className = "lt-qcx-feedback " + (cls || "");
    fb.innerHTML = html;
    requestAnimationFrame(scrollChat);
  }

  // ---------------- Chat (one takeaway message per beat) ----------------
  function avatar() {
    return '<div class="lt-msg-avatar" aria-hidden="true"><img src="/static/favicon.png" alt=""></div><span class="lt-hid">Graham</span>';
  }
  function scrollChat() {
    const l = $("ltChat");
    if (l) l.scrollTo({ top: l.scrollHeight, behavior: "smooth" });
  }
  function post(html) {
    const l = $("ltChat");
    const empty = $("ltChatEmpty");
    if (empty) empty.hidden = true;
    const box = document.createElement("div");
    box.innerHTML = html;
    const node = box.firstElementChild;
    node.classList.add("lt-qcb-in");
    l.appendChild(node);
    requestAnimationFrame(scrollChat);
    setTimeout(scrollChat, 280);
    chatLog.push((node.classList.contains("lt-msg-user") ? "You: " : "Graham: ") + node.textContent.replace(/\s+/g, " ").trim());
    return node;
  }
  const chatLog = [];
  function tutorMsg(innerHtml) {
    return post('<div class="lt-msg-tutor">' + avatar() + '<div class="body">' + innerHtml + "</div></div>");
  }
  function userMsg(text) {
    return post('<div class="lt-msg-user"><div class="bubble">' + esc(text) + "</div></div>");
  }
  function dimHistory(on) {
    const l = $("ltChat");
    if (!l) return;
    if (on) l.querySelectorAll(".lt-msg-tutor, .lt-msg-user").forEach((m) => m.classList.add("lt-qcp-dim"));
    else l.querySelectorAll(".lt-qcp-dim").forEach((m) => m.classList.remove("lt-qcp-dim"));
  }

  // Step taps now replay the step (LucidNotebook); B2's coach mark is replaced by the replay hint.
  function hideCoach() {}

  let busy = false;
  const asked = {};
  async function answerOnBoard(key, opts) {
    if (busy) return;
    busy = true;
    setClarifyBusy(true);
    const a = ANSWERS[key](nextLine);
    a.id = "nb-p2-" + key; a.label = "my question"; a.replay = a.say;
    if (a.nlines) nextLine += a.nlines;
    if (opts && opts.row) opts.row.classList.add("is-asked");
    if (CHAT[key]) setTimeout(() => tutorMsg(esc(CHAT[key])), 350);
    const wait = writeSteps([a]);
    await wait;
    await sleep(500);
    busy = false;
    setClarifyBusy(false);
  }
  // ---------------- Clarify: chips inside the pinned card, questions in the regular chat box ----------------
  let clarifyOpen = false;
  let submitHooked = false;
  function openClarify(onContinue) {
    clarifyOpen = true;
    wrap.classList.add("lt-qcx-clarify");
    setPanel(
      '<div class="lt-qcx-head"><span class="lt-qcx-tag is-soft">Questions before the next one?</span>' +
        '<span class="lt-qcx-free">Asking is free</span></div>' +
        '<div class="lt-qcx-chips">' +
        '<button type="button" class="lt-qcx-chip" data-k="why6x">Why 6x and not 3x²?</button>' +
        '<button type="button" class="lt-qcx-chip" data-k="example">Show me another example</button>' +
        '<button type="button" class="lt-qcx-chip" data-k="slower">Go slower</button>' +
        "</div>" +
        '<button type="button" class="lt-qcx-next" id="ltQcxNext">I\'m good, give me another one<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12h14M13 6l6 6-6 6"/></svg></button>',
      "is-clarify"
    );
    const ta = $("ltQuestion");
    if (ta) ta.placeholder = "Ask Graham about this step…";
    panel.querySelectorAll(".lt-qcx-chip").forEach((c) => {
      c.addEventListener("click", () => {
        const key = c.getAttribute("data-k");
        if (busy || asked[key]) return;
        asked[key] = true;
        c.classList.add("is-used");
        hideCoach();
        userMsg(c.textContent);
        answerOnBoard(key);
      });
    });
    if (!submitHooked) {
      submitHooked = true;
      // Typed questions use the app's own chat box (intercepted before the live API call).
      document.addEventListener("submit", (e) => {
        if (!e.target || e.target.id !== "ltAskForm" || !clarifyOpen) return;
        e.preventDefault();
        e.stopPropagation();
        const q = (ta.value || "").trim();
        if (!q || busy) return;
        ta.value = "";
        ta.dispatchEvent(new Event("input", { bubbles: true }));
        hideCoach();
        userMsg(q);
        answerOnBoard("typed");
      }, true);
    }
    $("ltQcxNext").addEventListener("click", () => {
      if (busy) return;
      clarifyOpen = false;
      wrap.classList.remove("lt-qcx-clarify");
      if (ta) ta.placeholder = "Ask Graham about your notes...";
      userMsg("I'm good, give me another one");
      onContinue();
    });
  }
  function setClarifyBusy(on) {
    panel.classList.toggle("is-busy", !!on);
  }

  // ---------------- Celebrations ----------------
  async function celebrate(fromEl) {
    const pill = $("ltBpPill");
    const from = (fromEl || panel).getBoundingClientRect();
    const to = pill.getBoundingClientRect();
    const fly = document.createElement("div");
    fly.className = "lt-qcx-fly";
    fly.innerHTML = '<img src="' + BROWNIE + '" alt="" width="22" height="22">+25';
    document.body.appendChild(fly);
    const x0 = from.left + from.width / 2 - 34, y0 = from.top + from.height / 2 - 16;
    const x1 = to.left + to.width / 2 - 34, y1 = to.top + to.height / 2 - 16;
    fly.style.left = "0px"; fly.style.top = "0px";
    const anim = fly.animate(
      [
        { transform: "translate(" + x0 + "px," + y0 + "px) scale(.6)", opacity: 0 },
        { transform: "translate(" + x0 + "px," + (y0 - 40) + "px) scale(1.25)", opacity: 1, offset: 0.25 },
        { transform: "translate(" + (x0 + x1) / 2 + "px," + Math.min(y0, y1) / 2 + "px) scale(1.05)", opacity: 1, offset: 0.65 },
        { transform: "translate(" + x1 + "px," + y1 + "px) scale(.55)", opacity: 0.2 },
      ],
      { duration: 1300, easing: "cubic-bezier(.4,.0,.2,1)", fill: "forwards" }
    );
    await anim.finished;
    fly.remove();
    const before = S.brownie.score | 0;
    api.bpAward(25, "Quick Check nailed");
    const after = S.brownie.score | 0;
    const count = $("ltBpCount");
    pill.classList.remove("is-pop", "lt-qcx-bump");
    void pill.offsetWidth;
    pill.classList.add("is-pop", "lt-qcx-bump");
    const t0 = performance.now();
    await new Promise((res) => {
      const tick = () => {
        const p = Math.min(1, (performance.now() - t0) / 700);
        if (count) count.textContent = Math.round(before + (after - before) * p) + " Brownie Pts";
        if (p < 1) requestAnimationFrame(tick); else res();
      };
      requestAnimationFrame(tick);
    });
  }
  function cheer() {
    document.querySelectorAll(".lt-mascot-host").forEach((h) => {
      h.classList.remove("lt-qcx-cheer"); void h.offsetWidth; h.classList.add("lt-qcx-cheer");
    });
  }

  // ---------------- Flow (same beats and timing as Version A) ----------------
  const CHAT = {
    lesson: "Worked example on page 1: sin(x²) → 2x · cos(x²). Outside's derivative, then × the inside's derivative.",
    qc1: "<b>Quick Check!</b> Find d/dx [ sin(3x²) ] — pick an answer below 👇",
    wrong: "Not quite: cos(3x²) is only the outside's derivative. You skipped × the inside's derivative, like " + link("nb-p1-s3", 0, "step 3 · page 1") + " in your notes.",
    help: "No stress, let's work it out together on the board 👇",
    walk: "<b>The fix:</b> sin(3x²) → cos(3x²), then × the inside's derivative 6x = <b>6x · cos(3x²)</b>.<br>Tap any step on the board to replay it, or ask me here.",
    step1: "sin's derivative is cos. Only the outside changes.",
    step2: "3x² is the inside, so we multiply by its derivative, 6x.",
    step3: "Multiply the outside's derivative by the inside's.",
    why6x: "We need the inside's slope, not the inside itself: (3x²)' = 2 · 3x = 6x.",
    example: "Same pattern: sin(5x) → 5 · cos(5x). The inside's slope is 5.",
    slower: "Slower: outside first, then the inside, then multiply.",
    typed: "Only the outside changes (sin → cos). The inside, 3x², rides along unchanged; we pay for it with the 6x.",
    qc2: "Your turn: find d/dx [ cos(4x³) ] 👇",
    win: "You ate that! Outside first, then the inside's slope, every time 🎉",
  };
  const STEP_ASK = { 1: "Explain step 1", 2: "Explain step 2", 3: "Explain step 3" };

  // ---------------- Notebook glue ----------------
  let nb = null;
  const peeks = [];
  let peekWaiter = null;
  function link(stepId, page, text) {
    return '<button type="button" class="lt-nb-link" data-step="' + stepId + '" data-page="' + page + '">' +
      '<svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 5.5A2.5 2.5 0 0 1 6.5 3H20v15H6.5A2.5 2.5 0 0 0 4 20.5z"/><path d="M4 20.5A2.5 2.5 0 0 0 6.5 23H20v-5"/></svg>' +
      esc(text) + ' 👆</button>';
  }
  let peekOpenedSinceWrong = false;
  function openNotes(stepId, page) {
    if (!nb) return;
    peekOpenedSinceWrong = true;
    peeks.push(stepId ? STEP_NAME[stepId] || stepId : "notes");
    nb.peek(page != null ? page : 0, stepId ? { circle: stepId, hint: "Tap any step to replay it" } : {});
  }
  const STEP_NAME = { "nb-p1-s3": "step 3" };
  document.addEventListener("click", (e) => {
    const b = e.target && e.target.closest && e.target.closest(".lt-nb-link");
    if (!b) return;
    e.preventDefault();
    openNotes(b.getAttribute("data-step"), Number(b.getAttribute("data-page")) || 0);
  });

  async function run() {
    say("Let's do a quick chain rule refresher.");
    tutorMsg(esc(CHAT.lesson));
    await writeSteps(LESSON, { fresh: true });
    await sleep(700);
    await writeSteps([QC1]);
    nb.setQuestionPage(1);
    await sleep(250);
    dimHistory(true);
    tutorMsg(CHAT.qc1);
    const pick1 = await new Promise((res) => askQuestion(Q1, (c, el) => res({ c, el })));
    const ok1 = pick1.c === Q1.correct;
    lockChoices(pick1.el, Q1, ok1);
    if (pick1.c === "__help__") {
      feedback("No stress. Let's work it out together.", "is-amber");
      say("No stress! Let's work it out together.");
      tutorMsg(esc(CHAT.help));
      await sleep(1600);
    } else if (!ok1) {
      feedback("<b>Close!</b> cos(3x²) is only the outside part.", "is-amber");
      say("Close! That's only the outside part.");
      setTimeout(() => tutorMsg(CHAT.wrong), 700);
      // Graham waits for the student: if they follow the step link / open their notes, he continues once
      // they're back at the question; otherwise he starts the fix after a short pause.
      await new Promise((res) => {
        let done = false;
        const fin = () => { if (!done) { done = true; res(); } };
        peekWaiter = fin;
        setTimeout(() => { if (!nb.isPeeking() && !peekOpenedSinceWrong) fin(); }, 9000);
      });
      await sleep(400);
    }
    const wk = document.createElement("div");
    wk.className = "lt-qcx-working";
    wk.innerHTML = '<span class="dot"></span><span class="dot"></span><span class="dot"></span>Graham is working it out on the board';
    panel.appendChild(wk);
    requestAnimationFrame(scrollChat);
    nb.goTo(1, true);
    await writeSteps(WALK);
    await sleep(500);
    await new Promise((res) => {
      openClarify(res);
      say("Any step feel fuzzy? Tap it to replay.");
      tutorMsg(CHAT.walk);
    });
    panel.innerHTML = panelHead("Quick Check · try 2") + '<div class="lt-qcx-working"><span class="dot"></span><span class="dot"></span><span class="dot"></span>Fresh page coming up</div>';
    say("Fresh page. Your turn!");
    tutorMsg(esc(CHAT.qc2));
    await writeSteps([QC2]);
    nb.setQuestionPage(2);
    await sleep(250);
    for (;;) {
      const pick = await new Promise((res) => askQuestion(Q2, (c, el) => res({ c, el })));
      const ok = pick.c === Q2.correct;
      lockChoices(pick.el, Q2, ok);
      if (ok) {
        feedback('<span class="lt-qcx-check" aria-hidden="true"><svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12.5l4.5 4.5L19 7"/></svg></span>' +
          '<span>Nailed it! <b>+25 Brownie Points</b></span><img class="lt-qcx-brownie" src="' + BROWNIE + '" alt="" width="34" height="34">', "is-ok");
        const w = writeSteps([WIN]);
        cheer();
        setTimeout(() => celebrate(pick.el), 350);
        setTimeout(() => tutorMsg(esc(CHAT.win)), 900);
        await w;
        cheer();
        await sleep(2000);
        settle();
        break;
      }
      feedback(esc(Q2.amber), "is-amber");
      await sleep(2400);
      qcCount--;
    }
  }

  // After the win: card settles into history; the notebook shows as auto-saved with Export PDF.
  function settle() {
    nb.setQuestionPage(null);
    const h = panel.offsetHeight;
    panel.animate([{ opacity: 1, transform: "none", maxHeight: h + "px" }, { opacity: 0, transform: "translateY(10px)", maxHeight: "0px" }],
      { duration: 420, easing: "ease-in", fill: "forwards" }).finished.then(() => { panel.hidden = true; panel.getAnimations().forEach((a) => a.cancel()); showSaved(); });
    const peekLine = peeks.filter((p) => p !== "notes").length ? "📖 peeked at " + peeks.filter((p) => p !== "notes")[0] : (peeks.length ? "📖 peeked at notes" : "");
    tutorMsg(
      '<div class="lt-qcp-done"><div class="lt-qcp-done-h">Quick Check · try 2 <span class="pts">+25 <img src="' + BROWNIE + '" alt="" width="14" height="14"></span></div>' +
        '<div class="lt-qcp-done-q">d/dx [ cos(4x³) ]</div>' +
        '<div class="lt-qcp-done-a"><span class="lt-qcx-check sm" aria-hidden="true"><svg viewBox="0 0 24 24" width="12" height="12" fill="none" stroke="currentColor" stroke-width="3.2" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12.5l4.5 4.5L19 7"/></svg></span>−12x² · sin(4x³)</div>' +
        (peekLine ? '<div class="lt-nb-peeked">' + esc(peekLine) + "</div>" : "") + "</div>"
    );
    dimHistory(false);
    window.__qcpChatLog = chatLog.slice();
  }
  function showSaved() {
    const box = document.createElement("div");
    box.className = "lt-nb-saved";
    box.id = "ltNbSaved";
    const np = nb.pages();
    box.innerHTML = '<span class="ic" aria-hidden="true"><svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12.5l4.5 4.5L19 7"/></svg></span>' +
      '<span class="tx">Saved to <b>Calculus notebook</b> · ' + np + " pages</span>" +
      '<button type="button" class="lt-nb-export" id="ltNbExport"><svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 4v11M7 10l5 5 5-5M5 20h14"/></svg>Export PDF</button>';
    const composer = $("ltComposer");
    composer.parentNode.insertBefore(box, composer);
    box.animate([{ opacity: 0, transform: "translateY(14px)" }, { opacity: 1, transform: "none" }], { duration: 380, easing: "cubic-bezier(.2,1.2,.4,1)" });
    $("ltNbExport").addEventListener("click", () => {
      const btn = $("ltNbExport");
      btn.disabled = true;
      btn.textContent = "Exporting…";
      setTimeout(() => {
        const out = nb.exportPdf("Calculus notebook - Chain rule");
        window.__nbPdf = { pages: out.pages, bytes: out.bytes };
        const a = document.createElement("a");
        a.href = URL.createObjectURL(out.blob);
        a.download = "Calculus notebook.pdf";
        document.body.appendChild(a); a.click(); a.remove();
        box.classList.add("is-done");
        box.querySelector(".tx").innerHTML = "<b>Calculus notebook.pdf</b> · " + out.pages + " pages · " + Math.round(out.bytes / 1024) + " KB";
        btn.innerHTML = '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12.5l4.5 4.5L19 7"/></svg>Downloaded';
      }, 450);
    });
  }

  // Graham's bubble over the board = brief live captions that fade after each line.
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

  function start(demoApi) {
    api = demoApi;
    S = api.state;
    S.demoMode = true;
    S.boardOptions = { pitch: PITCH };
    const params = new URLSearchParams(location.search);
    if (params.get("rate")) rate = parseFloat(params.get("rate")) || rate;
    const M = global.LucidHandwriting && global.LucidHandwriting.MARKERS;
    if (M) { M.orange = "#E86A17"; M.teal = "#0D9488"; }
    try { localStorage.removeItem(COACH_KEY); localStorage.removeItem("lucidpie-nb-replay-hint"); } catch (_) {}
    api.setVoiceEnabled(false);
    S.brownie.score = 170;
    api.persistBrownie();
    api.renderBrownieUi();
    document.body.classList.add("lt-qcx-demo", "lt-qcp-demo", "lt-nb-demo");
    wrap = $("ltCanvasWrap");
    canvas = $("ltCanvas");
    // data-hero stays on: the engine fix (hero fill only when notes are shorter than the stage) makes pages scroll.
    wrap.dataset.noFollow = "1";
    const stage = $("ltBoardStage");
    const desk = window.innerWidth >= 960;
    if (desk) document.body.classList.add("lt-qcp-desk");
    panel = document.createElement("section");
    panel.className = "lt-qcx lt-qcp-card";
    panel.id = "ltQcx";
    panel.hidden = true;
    panel.setAttribute("aria-label", "Quick Check");
    const composer = $("ltComposer");
    composer.parentNode.insertBefore(panel, composer);
    const fit = () => {
      if (document.body.classList.contains("lt-nb-peek") && !desk) return;
      if (desk) {
        const w = Math.round(Math.min(stage.clientWidth, (stage.clientHeight * 1200) / PAGE));
        wrap.style.width = w + "px";
        wrap.style.margin = "0 auto";
        wrap.style.height = Math.round((w * PAGE) / 1200) + "px";
      } else {
        wrap.style.height = Math.round((wrap.clientWidth * PAGE) / 1200) + "px";
      }
    };
    fit();
    setTimeout(fit, 350);
    window.addEventListener("resize", () => { fit(); if (nb) nb.refresh(); });
    S.steps = [];
    if (S.engine) {
      S.engine.setHideIdleNib(true);
      S.engine.on("step", (info) => { if (info && info.cap) talk(info.cap); });
      S.engine.on("ended", () => { const r = endResolve; endResolve = null; if (r) r(); });
    }
    nb = global.LucidNotebook.attach({
      engine: S.engine, wrap: wrap, canvas: canvas, stage: stage, mobile: !desk,
      steps: () => S.steps,
      onReplay: (st) => { if (st && st.replay) say(st.replay); },
      onClosePeek: () => { const r = peekWaiter; peekWaiter = null; if (r) setTimeout(r, 200); },
    });
    global.__nb = nb;
    wireCaptionFade();
    const hint = $("ltStatus");
    if (hint) hint.textContent = "";
    const mt = $("ltMobileTutor");
    const chatPanel = $("ltChatPanel");
    if (mt && !desk) {
      const nav = document.querySelector(".navbar");
      const navH = nav ? nav.offsetHeight : 64;
      const top = mt.getBoundingClientRect().top + window.scrollY - navH - 4;
      window.scrollTo(0, Math.max(0, top));
      const sizeChat = () => {
        const t = chatPanel.getBoundingClientRect().top;
        chatPanel.style.setProperty("height", Math.max(300, Math.round(window.innerHeight - t - 4)) + "px", "important");
        chatPanel.style.setProperty("min-height", "0", "important");
      };
      setTimeout(sizeChat, 50);
      setTimeout(sizeChat, 450);
    }
    setTimeout(run, 400);
  }

  global.LucidNotebookDemo = { start: start };
})(typeof window !== "undefined" ? window : globalThis);
