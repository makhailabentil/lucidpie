/**
 * LucidPie Quick Check, Version B2: A's card pinned in the regular chat.
 * Local demo only: /live-tutor?fixture=quickcheck-pinned  (scripted content, no LLM calls).
 *
 * Flow: lesson board -> fresh Quick Check page -> answer / Help me ->
 * wrong = warm amber note + Graham's handwritten walkthrough ->
 * clarify step (invite, coach mark, tappable steps w/ margin answers, chips, Ask Graham bar) ->
 * "I'm good, give me another one" -> fresh retry page -> correct = +25 Brownie Points.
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
    {
      say: "Chain rule: the outside's derivative, times the inside's derivative.",
      lines: ["_Chain rule_", "d/dx f(g(x)) = f'(g(x)) g'(x)"],
      diagram: marks([
        { t: "label", text: "outside'", x: 680, y: L(0, 2) - 8, size: 4.8, color: "teal" },
        { t: "label", text: "inside'", x: 930, y: L(0, 2) - 8, size: 4.8, color: "orange" },
      ]),
    },
  ];
  const QC1 = {
    new_page: true,
    say: "Fresh page! What's the derivative of sin(3x²)?",
    lines: ["d/dx [ sin(3x^2) ] = ?"],
    diagram: marks([{ t: "label", text: "Quick Check", x: 868, y: L(1, 0) - 6, size: 4.6, color: "orange" }]),
  };
  const WALK = [
    {
      say: "Step 1: sin becomes cos. The inside stays put.",
      lines: ["1) sin(u) -> cos(u)"],
      diagram: marks([{ t: "line", from: [506, L(1, 1) + 13], to: [714, L(1, 1) + 11], color: "teal" }]),
    },
    {
      say: "Step 2: the inside is 3x². Its derivative is 6x.",
      lines: ["2) inside: 3x^2     6x"],
      arrows: [{ x0: 588, y0: L(1, 2) - 30, x1: 676, y1: L(1, 2) - 30, bend: 0.3, head: 13, color: "orange" }],
    },
    {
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
    new_page: true,
    say: "Fresh page. Your turn: cos(4x³)!",
    lines: ["d/dx [ cos(4x^3) ] = ?"],
    diagram: marks([{ t: "label", text: "Try another", x: 868, y: L(2, 0) - 6, size: 4.6, color: "orange" }]),
  };
  const WIN = {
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
  let api, S, wrap, canvas, panel, layer;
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
        'Help me</button></div><div class="lt-qcx-feedback" aria-live="polite" hidden></div>'
    );
    springIn();
    panel.querySelectorAll(".lt-qcx-choice").forEach((b) => {
      b.addEventListener("click", () => { userMsg(b.getAttribute("data-c")); onDone(b.getAttribute("data-c"), b); });
    });
    $("ltQcxHelp").addEventListener("click", () => { userMsg("Help me"); onDone("__help__", null); });
  }
  function lockChoices(picked, q, ok) {
    panel.querySelectorAll(".lt-qcx-choice, .lt-qcx-help").forEach((b) => { b.disabled = true; });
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

  // ---------------- Tappable steps + coach mark ----------------
  function k() { return canvas.clientWidth / 1200; }
  function buildLayer() {
    if (!layer) {
      layer = document.createElement("div");
      layer.className = "lt-qcx-layer";
      wrap.appendChild(layer);
    }
    layer.innerHTML = "";
    layer.style.left = canvas.offsetLeft + "px";
    layer.style.top = canvas.offsetTop + "px";
    layer.style.width = canvas.clientWidth + "px";
    layer.style.height = canvas.clientHeight + "px";
    const kk = k();
    STEP_ROWS.forEach((r) => {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "lt-qcx-step";
      b.id = "ltQcxStep" + r.n;
      b.setAttribute("aria-label", "Ask about step " + r.n);
      b.style.left = 120 * kk + "px";
      b.style.top = (r.y - 54) * kk + "px";
      b.style.width = (r.x1 + 24 - 120) * kk + "px";
      b.style.height = 64 * kk + "px";
      const q = document.createElement("span");
      q.className = "lt-qcx-q";
      q.textContent = "?";
      b.appendChild(q);
      b.addEventListener("click", () => onStepTap(r.n, b));
      layer.appendChild(b);
    });
  }
  function showCoach() {
    try { if (localStorage.getItem(COACH_KEY) === "1") return; } catch (_) {}
    const target = $("ltQcxStep2");
    if (!target) return;
    const c = document.createElement("div");
    c.className = "lt-qcx-coach";
    c.id = "ltQcxCoach";
    c.innerHTML = '<span class="pip"></span>Tap any step to ask about it';
    layer.appendChild(c);
    const tr = target.offsetLeft + target.offsetWidth;
    // Sit under step 3 (the empty ruled lines), pip pointing up at step 2's "?".
    const s3 = $("ltQcxStep3");
    c.style.top = (s3 ? s3.offsetTop + s3.offsetHeight + 4 : target.offsetTop + target.offsetHeight + 6) + "px";
    c.style.left = Math.max(6, tr - 196) + "px";
  }
  function hideCoach() {
    const c = $("ltQcxCoach");
    if (c) { c.classList.add("is-out"); setTimeout(() => c.remove(), 260); }
    try { localStorage.setItem(COACH_KEY, "1"); } catch (_) {}
  }

  let busy = false;
  const asked = {};
  async function answerOnBoard(key, opts) {
    if (busy) return;
    busy = true;
    setClarifyBusy(true);
    const a = ANSWERS[key](nextLine);
    if (a.nlines) nextLine += a.nlines;
    if (opts && opts.row) opts.row.classList.add("is-asked");
    if (CHAT[key]) setTimeout(() => tutorMsg(esc(CHAT[key])), 350);
    const wait = writeSteps([a]);
    await wait;
    await sleep(500);
    busy = false;
    setClarifyBusy(false);
  }
  function onStepTap(n, row) {
    if (!clarifyOpen || busy) return;
    hideCoach();
    const key = "step" + n;
    if (asked[key]) return;
    asked[key] = true;
    userMsg(STEP_ASK[n]);
    answerOnBoard(key, { row: row });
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
      if (layer) layer.innerHTML = "";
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
    lesson: "Chain rule refresher is on the board: take the outside's derivative, then multiply by the inside's derivative.",
    qc1: "<b>Quick Check!</b> Find d/dx [ sin(3x²) ] — pick an answer below 👇",
    wrong: "Not quite: you skipped the inside's derivative. Watch step 2 on the board 👇",
    help: "No stress, let's work it out together on the board 👇",
    walk: "<b>The fix:</b> sin(3x²) → cos(3x²), then × the inside's derivative 6x = <b>6x · cos(3x²)</b>.<br>Any step feel fuzzy? Tap it on the board or ask me here.",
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

  async function run() {
    say("Let's do a quick chain rule refresher.");
    tutorMsg(esc(CHAT.lesson));
    await writeSteps(LESSON, { fresh: true });
    await sleep(700);
    await writeSteps([QC1]);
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
      setTimeout(() => tutorMsg(esc(CHAT.wrong)), 700);
      await sleep(2200);
    }
    const wk = document.createElement("div");
    wk.className = "lt-qcx-working";
    wk.innerHTML = '<span class="dot"></span><span class="dot"></span><span class="dot"></span>Graham is working it out on the board';
    panel.appendChild(wk);
    requestAnimationFrame(scrollChat);
    await writeSteps(WALK);
    await sleep(500);
    buildLayer();
    await new Promise((res) => {
      openClarify(res);
      say("Any step feel fuzzy? Tap it or ask me.");
      tutorMsg(CHAT.walk);
      setTimeout(showCoach, 900);
    });
    panel.innerHTML = panelHead("Quick Check · try 2") + '<div class="lt-qcx-working"><span class="dot"></span><span class="dot"></span><span class="dot"></span>Fresh page coming up</div>';
    say("Fresh page. Your turn!");
    tutorMsg(esc(CHAT.qc2));
    await writeSteps([QC2]);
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

  // After the win: card leaves the pinned dock and settles into history as a collapsed message.
  function settle() {
    const h = panel.offsetHeight;
    panel.animate([{ opacity: 1, transform: "none", maxHeight: h + "px" }, { opacity: 0, transform: "translateY(10px)", maxHeight: "0px" }],
      { duration: 420, easing: "ease-in", fill: "forwards" }).finished.then(() => { panel.hidden = true; panel.getAnimations().forEach((a) => a.cancel()); });
    tutorMsg(
      '<div class="lt-qcp-done"><div class="lt-qcp-done-h">Quick Check · try 2 <span class="pts">+25 <img src="' + BROWNIE + '" alt="" width="14" height="14"></span></div>' +
        '<div class="lt-qcp-done-q">d/dx [ cos(4x³) ]</div>' +
        '<div class="lt-qcp-done-a"><span class="lt-qcx-check sm" aria-hidden="true"><svg viewBox="0 0 24 24" width="12" height="12" fill="none" stroke="currentColor" stroke-width="3.2" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12.5l4.5 4.5L19 7"/></svg></span>−12x² · sin(4x³)</div></div>'
    );
    dimHistory(false);
    window.__qcpChatLog = chatLog.slice();
  }

  // Graham's bubble over the board = brief live captions that fade after each line.
  function wireCaptionFade() {
    const caps = [$("ltCaption"), $("ltCaptionMobile")].filter(Boolean);
    let t = 0;
    const kick = () => {
      caps.forEach((c) => c.classList.remove("is-faded"));
      clearTimeout(t);
      t = setTimeout(() => caps.forEach((c) => c.classList.add("is-faded")), 1700);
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
    try { localStorage.removeItem(COACH_KEY); } catch (_) {}
    api.setVoiceEnabled(false);
    S.brownie.score = 170;
    api.persistBrownie();
    api.renderBrownieUi();
    document.body.classList.add("lt-qcx-demo", "lt-qcp-demo");
    wrap = $("ltCanvasWrap");
    canvas = $("ltCanvas");
    wrap.removeAttribute("data-hero");
    wrap.dataset.noFollow = "1";
    const stage = $("ltBoardStage");
    const desk = window.innerWidth >= 960;
    if (desk) document.body.classList.add("lt-qcp-desk");
    // Pinned dock: between the message list and the regular composer.
    panel = document.createElement("section");
    panel.className = "lt-qcx lt-qcp-card";
    panel.id = "ltQcx";
    panel.hidden = true;
    panel.setAttribute("aria-label", "Quick Check");
    const composer = $("ltComposer");
    composer.parentNode.insertBefore(panel, composer);
    const fit = () => {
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
    window.addEventListener("resize", () => { fit(); if (clarifyOpen) buildLayer(); });
    S.steps = [];
    if (S.engine) S.engine.on("step", (info) => { if (info && info.cap) talk(info.cap); });
    if (S.engine) S.engine.on("ended", () => { const r = endResolve; endResolve = null; if (r) r(); });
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

  global.LucidQuickCheckPinnedDemo = { start: start };
})(typeof window !== "undefined" ? window : globalThis);
