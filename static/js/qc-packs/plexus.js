/**
 * LucidPie Quick Check content pack: brachial plexus through clinical cases (med-school demo).
 * Pure content (board steps + questions). Flow lives in qc-flow.js, layout in qc-layout-panel.js.
 * Board units: 1200 wide, 720 per page, ruled every PITCH (80) from y=100 on each page.
 */
(function (global) {
  "use strict";
  const PAGE = 720;
  const PITCH = 80;
  const L = (page, n) => page * PAGE + 100 + PITCH * n;

  /** Absolute-coordinate sketch items on a page (page-local y), never moving the writing cursor. */
  function marks(page, items) {
    const dy = page * PAGE - 40; // marks box is [0,40,100,100] => Y(n) = 40 + n
    const sh = (p) => [p[0], p[1] + dy];
    return {
      type: "sketch", keep_cursor: true, box: [0, 40, 100, 100],
      items: items.map((it) => {
        const o = Object.assign({}, it);
        if (o.y != null) o.y = o.y + dy;
        if (o.from) o.from = sh(o.from);
        if (o.to) o.to = sh(o.to);
        if (o.pointer) o.pointer = sh(o.pointer);
        if (o.pts) o.pts = o.pts.map(sh);
        return o;
      }),
    };
  }
  const lab = (text, x, y, size, color, extra) => Object.assign({ t: "label", text, x, y, size, color }, extra || {});
  const crv = (pts, color) => ({ t: "curve", pts, color });
  const ln = (from, to, color) => ({ t: "line", from, to, color });

  // ---- Page 0: the plexus map (roots -> trunks -> divisions -> cords -> branches) ----
  // Level colours: Roots blue, Trunks teal, Divisions purple, Cords green, Branches ink. Key trace = orange.
  const LESSON = [
    {
      say: "Brachial plexus. Five roots, C5 to T1.",
      lines: ["_Brachial plexus_"],
      diagram: marks(0, [
        lab("R", 214, 180, 5, "blue"),
        lab("C5", 186, 231, 4.6, "blue", { align: "right" }),
        lab("C6", 186, 291, 4.6, "blue", { align: "right" }),
        lab("C7", 186, 351, 4.6, "blue", { align: "right" }),
        lab("C8", 186, 411, 4.6, "blue", { align: "right" }),
        lab("T1", 186, 471, 4.6, "blue", { align: "right" }),
        crv([[195, 215], [240, 220], [270, 245]], "blue"),
        crv([[195, 275], [240, 270], [270, 245]], "blue"),
        ln([195, 335], [270, 335], "blue"),
        crv([[195, 395], [240, 400], [270, 425]], "blue"),
        crv([[195, 455], [240, 450], [270, 425]], "blue"),
      ]),
    },
    {
      say: "They merge into three trunks: upper, middle, lower.",
      diagram: marks(0, [
        lab("T", 300, 180, 5, "teal"),
        ln([270, 245], [350, 245], "teal"), lab("U", 300, 236, 4.2, "teal"),
        ln([270, 335], [350, 335], "teal"), lab("M", 298, 326, 4.2, "teal"),
        ln([270, 425], [350, 425], "teal"), lab("L", 300, 416, 4.2, "teal"),
      ]),
    },
    {
      say: "Each trunk splits into an anterior and a posterior division.",
      diagram: marks(0, [
        lab("D", 382, 180, 5, "purple"),
        ln([350, 245], [430, 222], "purple"), ln([350, 245], [430, 280], "purple"),
        ln([350, 335], [430, 300], "purple"), ln([350, 335], [430, 352], "purple"),
        ln([350, 425], [430, 395], "purple"), ln([350, 425], [430, 452], "purple"),
      ]),
    },
    {
      say: "They regroup into cords: lateral, posterior, medial. All three posterior divisions make the posterior cord.",
      diagram: marks(0, [
        lab("C", 492, 180, 5, "green"),
        ln([430, 222], [490, 240], "green"), ln([430, 300], [490, 240], "green"), ln([490, 240], [560, 240], "green"),
        lab("lat", 500, 230, 3.8, "green"),
        ln([430, 280], [490, 340], "green"), ln([430, 352], [490, 340], "green"), ln([430, 395], [490, 340], "green"),
        ln([490, 340], [560, 340], "green"),
        lab("post", 494, 330, 3.8, "green"),
        ln([430, 452], [560, 452], "green"),
        lab("med", 500, 444, 3.8, "green"),
      ]),
    },
    {
      say: "Five terminal branches. Lateral cord: musculocutaneous. Posterior: axillary and radial. Lateral plus medial roots: median. Medial cord: ulnar.",
      diagram: marks(0, [
        lab("B", 622, 180, 5, null),
        ln([560, 240], [700, 205], null), lab("Musculocutaneous", 712, 220, 4.6, null),
        ln([560, 340], [700, 292], null), lab("Axillary", 712, 308, 4.6, null),
        ln([560, 340], [700, 365], null), lab("Radial", 712, 381, 4.6, null),
        ln([560, 240], [645, 432], null), ln([560, 452], [645, 432], null), ln([645, 432], [700, 435], null),
        lab("Median", 712, 451, 4.6, null),
        ln([560, 452], [700, 508], null), lab("Ulnar", 712, 524, 4.6, null),
      ]),
    },
    {
      say: "Order it with Randy Travis Drinks Cold Beer.",
      diagram: marks(0, [
        lab("Randy", 150, 660, 5.6, "blue"),
        lab("Travis", 340, 660, 5.6, "teal"),
        lab("Drinks", 537, 660, 5.6, "purple"),
        lab("Cold", 730, 660, 5.6, "green"),
        lab("Beer", 877, 660, 5.6, null),
      ]),
    },
    {
      say: "Trace the posterior cord: axillary runs the deltoid, radial runs the extensors down the arm.",
      diagram: marks(0, [
        { t: "ellipse", x: 534, y: 318, rx: 52, ry: 25, color: "orange" },
        ln([492, 343], [560, 343], "orange"),
        ln([560, 343], [700, 295], "orange"),
        ln([560, 343], [700, 368], "orange"),
        lab("-> deltoid", 900, 308, 4.2, "orange"),
        lab("-> extensors", 866, 381, 4.2, "orange"),
      ]),
    },
  ];

  // ---- Page 1: Quick Check vignette (fresh page) ----
  const QC1 = {
    new_page: true,
    say: "Fresh page. Your patient: midshaft humerus fracture, and they can't extend the wrist. Which nerve?",
    lines: ["Midshaft humerus fracture.", "Can't extend the wrist", "(wrist drop).", "Which nerve is injured?"],
    diagram: marks(1, [lab("Quick Check", 900, L(0, 2), 4.4, "orange")]),
  };
  const Q1 = {
    choices: ["Ulnar", "Radial", "Median", "Musculocutaneous"],
    correct: "Radial",
    wrong: {
      Ulnar: { note: "<b>Close!</b> But ulnar injuries give a claw hand, not wrist drop.", say: "Close, but ulnar injuries give a claw hand, not wrist drop. Let me show you." },
      Median: { note: "<b>Close!</b> Median injuries hit the thumb side (ape hand), not wrist drop.", say: "Close! Median hits the thumb side. Let me show you." },
      Musculocutaneous: { note: "<b>Close!</b> Musculocutaneous flexes the elbow. Wrist drop points elsewhere.", say: "Close! That one flexes the elbow. Let me show you." },
    },
  };

  // ---- Page 2: walkthrough (humerus sketch + 3 steps on lines 4-6) ----
  const WALK = [
    {
      new_page: true,
      say: "Here's the humerus. The radial nerve spirals around the back of it.",
      lines: ["", "", "", ""],
      diagram: marks(2, [
        { t: "ellipse", x: 215, y: 205, rx: 52, ry: 58 },
        crv([[262, 182], [400, 190], [600, 192], [820, 188], [905, 175]], null),
        crv([[262, 232], [400, 224], [600, 224], [820, 226], [905, 242]], null),
        crv([[905, 175], [940, 150], [975, 160], [988, 210], [975, 260], [940, 272], [905, 242]], null),
        lab("humerus", 640, 166, 4.6, null),
        lab("radial n.", 318, 134, 4.6, "orange", { align: "right" }),
        crv([[330, 122], [400, 140], [470, 166], [512, 186]], "orange"),
        { t: "dashed", from: [512, 186], to: [612, 230], color: "orange" },
        crv([[612, 230], [660, 248], [760, 258], [860, 258], [930, 250]], "orange"),
        lab("spiral (radial) groove", 640, 322, 4.4, "orange", { pointer: [566, 212] }),
      ]),
    },
    {
      say: "Step one: the radial nerve rides in the spiral groove.",
      lines: ["1) Radial n.: spiral groove"],
    },
    {
      say: "Step two: a midshaft fracture pinches it right there.",
      lines: ["2) Midshaft fx pinches it"],
      diagram: marks(2, [
        crv([[566, 184], [588, 203], [569, 216], [591, 236]], null),
        { t: "ellipse", x: 578, y: 210, rx: 60, ry: 66, color: "orange" },
      ]),
    },
    {
      say: "Step three: it powers the wrist extensors. Lose them, and the wrist drops.",
      lines: ["3) No extensors -> wrist drop"],
      diagram: marks(2, [crv([[742, L(0, 6) + 10], [900, L(0, 6) + 12], [1096, L(0, 6) + 8]], "orange")]),
    },
  ];
  const STEP_ROWS = [
    { n: 1, y: L(2, 4), x1: 1060 },
    { n: 2, y: L(2, 5), x1: 1022 },
    { n: 3, y: L(2, 6), x1: 1132 },
  ];

  const qMark = (page, n) => lab("?", 56, L(0, n), 6, "orange");
  const CHIPS = [
    { k: "radulnar", label: "How do I tell radial vs ulnar fast?" },
    { k: "triceps", label: "Why is triceps spared?" },
    { k: "another", label: "Show me another case" },
  ];
  const STEP_NOTES = {
    1: { say: "The groove runs across the back of the humerus, mid-shaft.", text: "groove = back of the humerus" },
    2: { say: "Right there the nerve lies flat on the bone, so a break catches it.", text: "nerve lies right on the bone" },
    3: { say: "The radial nerve runs the wrist and finger extensors.", text: "radial n. runs the extensors" },
  };

  /**
   * Board answers for the clarify step. ctx tracks space: one margin slot under the
   * walkthrough (page 2, line 7), then a fresh "notes" page (page 3) for everything else.
   */
  function answer(key, ctx) {
    const steps = [];
    const notesPage = 3;
    const openNotes = (say) => {
      if (ctx.notesOpen) return null;
      ctx.notesOpen = true;
      ctx.notesLine = 0;
      return { new_page: true, say: say || "Grabbing a fresh page for this.", lines: [] };
    };
    const writeNotes = (say, lines, opts) => {
      const o = openNotes(opts && opts.flipSay);
      const start = ctx.notesLine;
      const st = { say, lines: lines.map((t, i) => (typeof t === "string" ? { text: t, color: i === 0 && opts && opts.qFirst ? "orange" : null } : t)),
        diagram: marks(notesPage, [qMark(notesPage, start)]) };
      ctx.notesLine += lines.length;
      if (o) { o.say = say; o.lines = st.lines; o.diagram = st.diagram; return [o]; }
      return [st];
    };
    if (key.indexOf("step") === 0) {
      const n = +key.slice(4);
      const note = STEP_NOTES[n];
      if (!ctx.stepSlotUsed) {
        ctx.stepSlotUsed = true;
        return [{ say: note.say, diagram: marks(2, [lab("?", 56, L(0, 7), 6, "orange"), lab(note.text, 140, L(0, 7), 6.4, "orange")]) }];
      }
      return writeNotes(note.say, [{ text: note.text, color: "orange" }]);
    }
    if (key === "radulnar") {
      const flip = openNotes();
      const st = {
        say: "Fastest tell is the hand. Wrist drop, radial. Claw hand, ulnar. Ape hand, median.",
        lines: ["", "", "", ""],
        diagram: marks(notesPage, [
          qMark(notesPage, 0),
          lab("Hand sign", 160, L(0, 0), 6.2, null), lab("Nerve", 640, L(0, 0), 6.2, null),
          ln([150, L(0, 0) + 16], [880, L(0, 0) + 14], null),
          lab("wrist drop", 160, L(0, 1), 6.2, null), { t: "arrow", from: [490, L(0, 1) - 20], to: [600, L(0, 1) - 20], color: "orange" }, lab("radial", 640, L(0, 1), 6.2, "orange"),
          lab("claw hand", 160, L(0, 2), 6.2, null), { t: "arrow", from: [490, L(0, 2) - 20], to: [600, L(0, 2) - 20], color: "orange" }, lab("ulnar", 640, L(0, 2), 6.2, null),
          lab("ape hand", 160, L(0, 3), 6.2, null), { t: "arrow", from: [490, L(0, 3) - 20], to: [600, L(0, 3) - 20], color: "orange" }, lab("median", 640, L(0, 3), 6.2, null),
        ]),
      };
      if (flip) { flip.say = st.say; flip.lines = st.lines; flip.diagram = st.diagram; steps.push(flip); }
      else steps.push(Object.assign(st, { lines: [] }));
      ctx.notesLine = Math.max(ctx.notesLine, 4);
      return steps;
    }
    if (key === "typed") {
      return writeNotes("Great question. Supracondylar fractures: the median nerve and the brachial artery are the classic worry.",
        ["Supracondylar fx?", "Median n. (+ brachial artery)", "= the classic worry"], { qFirst: true });
    }
    if (key === "triceps") return writeNotes("Its triceps branches leave above the groove, so triceps usually still works.", ["triceps branches leave above it"]);
    if (key === "another") return writeNotes("Saturday night palsy, an arm draped over a chair, is radial too.", ["Saturday night palsy: radial too"]);
    return [];
  }

  // ---- Page 4: parallel retry ----
  const QC2 = {
    new_page: true,
    say: "Fresh page. New patient: surgical neck fracture. Can't abduct past fifteen degrees, numb lateral shoulder.",
    lines: ["Fracture: surgical neck", "of the humerus.", "Can't abduct past ~15^o,", "numb patch, lateral shoulder.", "Which nerve?"],
    diagram: marks(4, [lab("Try another", 880, L(0, 1), 4.4, "orange")]),
  };
  const Q2 = {
    choices: ["Axillary", "Radial", "Suprascapular", "Long thoracic"],
    correct: "Axillary",
    wrong: {
      Radial: { note: "<b>Close!</b> Radial is the midshaft one. Surgical neck is a different nerve.", say: "Close! Radial is the midshaft one." },
      Suprascapular: { note: "<b>Close!</b> Suprascapular has no skin patch on the shoulder.", say: "Close! Check that numb patch again." },
      "Long thoracic": { note: "<b>Close!</b> Long thoracic gives a winged scapula.", say: "Close! That one wings the scapula." },
    },
  };
  const WIN = {
    say: "Yes! Axillary nerve, wrapped around the surgical neck. That's a board question, nailed.",
    lines: ["= Axillary n. (deltoid)"],
    diagram: marks(4, [
      ln([900, L(0, 5) - 26], [920, L(0, 5) - 4], "green"),
      ln([920, L(0, 5) - 4], [964, L(0, 5) - 48], "green"),
    ]),
  };

  global.LucidQCPacks = global.LucidQCPacks || {};
  global.LucidQCPacks.plexus = {
    id: "plexus",
    page: PAGE,
    pitch: PITCH,
    profile: {
      title: "How your tutor teaches you",
      rows: [
        { label: "Clinical cases first", sub: "Start from a patient, then the anatomy", on: true, key: true },
        { label: "Diagrams first", sub: "Sketch it before naming it", on: true },
        { label: "Board-style vignettes", sub: "Quick Checks read like Step 1", on: true },
      ],
      foot: "Graham · Natural pace 0.90x · Tap any line to edit",
      say: "You learn best from clinical cases, so: quick map, then straight to patients.",
      ms: 2700,
    },
    intro: { tag: "Lesson", working: "Brachial plexus · Quick Check up next", say: "Let's map the brachial plexus fast." },
    lesson: LESSON,
    lessonRate: 4,
    rate: 2.6,
    qc1: QC1,
    q1: Q1,
    walk: WALK,
    stepRows: STEP_ROWS,
    invite: "Any step feel fuzzy? Tap it or ask me.",
    chips: CHIPS,
    answer: answer,
    retrySay: "Fresh page. Your turn!",
    qc2: QC2,
    q2: Q2,
    win: WIN,
    lineY: L,
  };
})(typeof window !== "undefined" ? window : globalThis);
