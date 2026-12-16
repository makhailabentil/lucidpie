/**
 * LucidPie notebook mode: the board is a notebook, not a video.
 *  - no scrub bar; pages stay as static notes and scroll vertically with snap (iPhone touch friendly)
 *  - page dots with a "?" on the page holding the active Quick Check (desktop also gets up/down arrows)
 *  - every written step has a stable id; tapping it erases + rewrites just that step (engine.replayStep)
 *  - peek: iPhone sheet over the top ~55% of the screen, desktop flips the board itself
 *  - step links: open the peek on a page and pencil-circle a step
 *  - Export PDF: real PDF built in the browser from the board pages (JPEG pages, no library)
 * Generic: needs only the engine, the board DOM and the tutor steps array (each step may carry .id).
 */
(function (global) {
  "use strict";
  const PAGE = 720, BW = 1200;
  const $ = (id) => document.getElementById(id);
  const el = (tag, cls, html) => { const n = document.createElement(tag); if (cls) n.className = cls; if (html != null) n.innerHTML = html; return n; };

  function attach(o) {
    const engine = o.engine, wrap = o.wrap, canvas = o.canvas, stage = o.stage;
    const steps = o.steps; // () => tutor steps (same order as engine script steps)
    const mobile = !!o.mobile;
    const hooks = { onReplay: o.onReplay || null, onPeek: o.onPeek || null, onClosePeek: o.onClosePeek || null, onPage: o.onPage || null };
    let qPage = null, peekOpen = false, spacer = null, savedH = "", busy = false, lastPage = -1, hintShown = false;

    document.body.classList.add("lt-nb", mobile ? "lt-nb-mobile" : "lt-nb-desk");
    // Layers that scroll with the notes
    const layer = el("div", "lt-nb-layer"); wrap.appendChild(layer);
    const snaps = el("div", "lt-nb-snaps"); wrap.appendChild(snaps);
    // Rail with page dots (+ arrows on desktop)
    const rail = el("nav", "lt-nb-rail"); rail.setAttribute("aria-label", "Notebook pages");
    rail.innerHTML = (mobile ? "" : '<button type="button" class="lt-nb-arrow" data-d="-1" aria-label="Previous page"><svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="M6 15l6-6 6 6"/></svg></button>') +
      '<div class="lt-nb-dots"></div>' +
      (mobile ? "" : '<button type="button" class="lt-nb-arrow" data-d="1" aria-label="Next page"><svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="M6 9l6 6 6-6"/></svg></button>');
    stage.appendChild(rail);
    rail.querySelectorAll(".lt-nb-arrow").forEach((b) => b.addEventListener("click", () => goTo(current() + Number(b.getAttribute("data-d")), true)));
    // Peek chrome
    const head = el("div", "lt-nb-sheet-head", '<span class="grab" aria-hidden="true"></span><span class="ttl">📖 Your notes</span><span class="pg" id="ltNbSheetPg"></span>');
    stage.insertBefore(head, stage.firstChild);
    const back = el("div", "lt-nb-backrow", '<button type="button" class="lt-nb-back" id="ltNbBack"><svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 19V5M6 11l6-6 6 6"/></svg>Back to the question</button>');
    stage.appendChild(back);
    $("ltNbBack").addEventListener("click", () => closePeek());
    // Swipe down on the sheet header closes the peek (iPhone)
    [head, back].forEach((h) => {
      let sy = null;
      h.addEventListener("touchstart", (e) => { sy = e.touches[0].clientY; }, { passive: true });
      h.addEventListener("touchmove", (e) => { if (sy != null && Math.abs(e.touches[0].clientY - sy) > 46) { sy = null; closePeek(); } }, { passive: true });
      h.addEventListener("touchend", () => { sy = null; });
    });
    // Desktop page label in the (now timeline-free) bottom bar
    let label = null;
    const bar = $("ltBottomBar");
    if (bar && !mobile) { label = el("span", "lt-nb-label"); bar.insertBefore(label, bar.firstChild); }
    // Visible title row on the board itself (the bottom bar stays hidden: no scrub/play).
    let titlebar = stage.querySelector(".lt-nb-titlebar");
    if (!titlebar) {
      titlebar = el("div", "lt-nb-titlebar");
      stage.insertBefore(titlebar, stage.firstChild);
    }

    function script() { return (engine.getScript && engine.getScript()) || { steps: [], strokes: [], pages: 1 }; }
    function k() { return canvas.clientWidth / BW; }
    function pageH() { return PAGE * k(); }
    function pages() { return Math.max(1, script().pages || 1); }
    function current() { return Math.max(0, Math.min(pages() - 1, Math.round(wrap.scrollTop / (pageH() || 1)))); }
    function goTo(p, smooth) {
      p = Math.max(0, Math.min(pages() - 1, p | 0));
      wrap.scrollTo({ top: p * pageH(), behavior: smooth ? "smooth" : "auto" });
    }
    function stepIndex(id) { const a = steps(); for (let i = 0; i < a.length; i++) if (a[i] && a[i].id === id) return i; return -1; }
    function stepBox(i) {
      const sc = script(), s = sc.steps[i];
      if (!s) return null;
      const nx = sc.steps[i + 1], a = s.start, b = nx ? nx.start : sc.total;
      let x0 = 1e9, y0 = 1e9, x1 = -1e9, y1 = -1e9, n = 0;
      sc.strokes.forEach((st) => {
        if (st.t0 < a - 1e-6 || st.t0 >= b - 1e-6) return;
        n++;
        for (let j = 0; j < st.x.length; j++) { const x = st.x[j], y = st.y[j]; if (x < x0) x0 = x; if (x > x1) x1 = x; if (y < y0) y0 = y; if (y > y1) y1 = y; }
      });
      return n ? { x0, y0, x1, y1, page: s.page || 0, written: s.end <= ((engine.getState && engine.getState().t) || 0) + 1e-3 } : null;
    }

    function refresh() {
      const kk = k();
      layer.style.left = canvas.offsetLeft + "px";
      layer.style.top = canvas.offsetTop + "px";
      layer.style.width = canvas.clientWidth + "px";
      layer.style.height = canvas.clientHeight + "px";
      // snap points, one per page
      const np = pages();
      if (snaps.childElementCount !== np || snaps.dataset.h !== String(pageH())) {
        snaps.innerHTML = "";
        snaps.dataset.h = String(pageH());
        for (let p = 0; p < np; p++) { const s = el("div", "lt-nb-snap"); s.style.top = p * pageH() + "px"; s.style.height = pageH() + "px"; snaps.appendChild(s); }
      }
      // tap targets for written steps (stable ids)
      const a = steps();
      const keep = {};
      a.forEach((st, i) => {
        if (!st || !st.id || st.tap === false) return;
        const bx = stepBox(i);
        if (!bx || !bx.written) return;
        keep[st.id] = 1;
        let b = layer.querySelector('[data-step-id="' + st.id + '"]');
        if (!b) {
          b = el("button", "lt-nb-step");
          b.type = "button";
          b.setAttribute("data-step-id", st.id);
          b.setAttribute("aria-label", "Replay " + (st.label || st.id));
          b.addEventListener("click", () => replay(st.id));
          layer.appendChild(b);
        }
        b.style.left = Math.max(0, bx.x0 - 18) * kk + "px";
        b.style.top = (bx.y0 - 14) * kk + "px";
        b.style.width = (bx.x1 - bx.x0 + 36) * kk + "px";
        b.style.height = (bx.y1 - bx.y0 + 28) * kk + "px";
      });
      layer.querySelectorAll(".lt-nb-step").forEach((b) => { if (!keep[b.getAttribute("data-step-id")]) b.remove(); });
      renderDots();
    }
    function renderDots() {
      const np = pages(), cur = current();
      const dots = rail.querySelector(".lt-nb-dots");
      let h = "";
      for (let p = 0; p < np; p++) {
        h += '<button type="button" class="lt-nb-dot' + (p === cur ? " is-on" : "") + (p === qPage ? " has-q" : "") + '" data-p="' + p + '" aria-label="Page ' + (p + 1) + (p === qPage ? " (Quick Check)" : "") + '">' +
          (p === qPage ? '<span class="q">?</span>' : "") + "</button>";
      }
      if (dots.innerHTML !== h) {
        dots.innerHTML = h;
        dots.querySelectorAll(".lt-nb-dot").forEach((d) => d.addEventListener("click", () => goTo(Number(d.getAttribute("data-p")), true)));
      }
      rail.classList.toggle("is-single", np < 2);
      const txt = "Page " + (cur + 1) + " of " + np;
      const sp = $("ltNbSheetPg"); if (sp) sp.textContent = txt;
      const titleText = ((typeof o.title === "function" ? o.title() : o.title) || "Notebook");
      if (label) label.innerHTML = '<span class="nb">' + titleText + '</span> · ' + txt;
      if (titlebar) titlebar.innerHTML = '<span class="nb">' + titleText + '</span><span class="sub">' + txt + "</span>";
      if (cur !== lastPage) { lastPage = cur; if (hooks.onPage) hooks.onPage(cur); }
    }
    wrap.addEventListener("scroll", () => requestAnimationFrame(renderDots), { passive: true });
    if (typeof ResizeObserver !== "undefined") new ResizeObserver(() => refresh()).observe(canvas);
    engine.on("step", () => setTimeout(refresh, 30));
    engine.on("ended", () => setTimeout(refresh, 30));
    // Graham turning to a fresh page: rebuild snap points first, then follow him (unless the student is peeking).
    engine.on("page", (e) => setTimeout(() => {
      refresh();
      if (!peekOpen && e && typeof e.page === "number" && e.page !== current() && engine.getState().playing) goTo(e.page, true);
    }, 40));

    async function replay(id) {
      const i = stepIndex(id);
      if (i < 0 || busy || (engine.isReplaying && engine.isReplaying())) return false;
      const st = engine.getState();
      if (st.playing) return false; // only replay finished notes, never mid-lesson
      busy = true;
      hideHint();
      const b = layer.querySelector('[data-step-id="' + id + '"]');
      if (b) b.classList.add("is-replaying");
      if (hooks.onReplay) hooks.onReplay(steps()[i], i);
      await engine.replayStep(i, { erase: 0.6 });
      if (b) b.classList.remove("is-replaying");
      busy = false;
      return true;
    }
    // Pencil circle around a step (~1.5 s)
    function circle(id) {
      const i = stepIndex(id);
      const bx = i >= 0 && stepBox(i);
      if (!bx) return;
      const kk = k();
      const pad = 26;
      const w = (bx.x1 - bx.x0 + pad * 2) * kk, h = (bx.y1 - bx.y0 + pad * 2) * kk;
      const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
      svg.setAttribute("class", "lt-nb-circle");
      svg.setAttribute("width", w + 20); svg.setAttribute("height", h + 20);
      svg.style.left = (bx.x0 - pad) * kk - 10 + "px";
      svg.style.top = (bx.y0 - pad) * kk - 10 + "px";
      const cx = w / 2 + 10, cy = h / 2 + 10, rx = w / 2, ry = h / 2;
      let d = "";
      const N = 64, a0 = -2.6, sweep = Math.PI * 2 + 0.55;
      for (let j = 0; j <= N; j++) {
        const t = a0 + (sweep * j) / N;
        const wob = 1 + 0.035 * Math.sin(j * 0.9) + 0.06 * (j / N);
        d += (j ? "L" : "M") + (cx + rx * wob * Math.cos(t)).toFixed(1) + " " + (cy + ry * wob * Math.sin(t)).toFixed(1);
      }
      const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
      path.setAttribute("d", d);
      svg.appendChild(path);
      layer.appendChild(svg);
      const len = path.getTotalLength();
      path.style.strokeDasharray = len; path.style.strokeDashoffset = len;
      path.animate([{ strokeDashoffset: len }, { strokeDashoffset: 0 }], { duration: 650, easing: "cubic-bezier(.4,0,.2,1)", fill: "forwards" });
      setTimeout(() => { svg.classList.add("is-out"); setTimeout(() => svg.remove(), 450); }, 1650);
      return bx;
    }
    function hint(id, text) {
      if (hintShown) return;
      try { if (localStorage.getItem("lucidpie-nb-replay-hint") === "1") return; } catch (_) {}
      const i = stepIndex(id), bx = i >= 0 && stepBox(i);
      if (!bx) return;
      hintShown = true;
      const kk = k();
      const c = el("div", "lt-nb-hint", '<span class="pip"></span>' + (text || "Tap any step to replay it"));
      c.id = "ltNbHint";
      c.style.left = Math.max(6, bx.x0 * kk) + "px";
      c.style.top = (bx.y1 + 22) * kk + "px";
      layer.appendChild(c);
    }
    function hideHint() {
      const c = $("ltNbHint");
      if (!c) return;
      c.classList.add("is-out"); setTimeout(() => c.remove(), 260);
      try { localStorage.setItem("lucidpie-nb-replay-hint", "1"); } catch (_) {}
    }

    // ---- Peek ----
    function peek(page, opts) {
      opts = opts || {};
      const target = page != null ? page : 0;
      if (!peekOpen) {
        peekOpen = true;
        if (mobile) {
          spacer = el("div", "lt-nb-spacer");
          spacer.style.height = stage.offsetHeight + "px";
          stage.parentNode.insertBefore(spacer, stage);
          savedH = wrap.style.height;
          wrap.style.height = "";
          document.body.classList.add("lt-nb-peek");
          stage.classList.add("lt-nb-sheet");
          stage.animate([{ transform: "translateY(-100%)" }, { transform: "none" }], { duration: 380, easing: "cubic-bezier(.2,.9,.3,1)" });
        } else {
          document.body.classList.add("lt-nb-peek");
        }
        if (hooks.onPeek) hooks.onPeek(target, opts);
      }
      setTimeout(() => {
        // Let every page (incl. the last) snap to the top of the taller sheet, like a PDF viewer.
        if (mobile) wrap.style.setProperty("padding-bottom", Math.max(0, wrap.clientHeight - pageH()) + "px", "important");
        refresh();
        goTo(target, true);
        if (opts.circle) setTimeout(() => { circle(opts.circle); if (opts.hint) setTimeout(() => hint(opts.circle, opts.hint), 700); }, 520);
      }, mobile ? 60 : 0);
    }
    function closePeek() {
      if (!peekOpen) return;
      peekOpen = false;
      hideHint();
      const done = () => {
        document.body.classList.remove("lt-nb-peek");
        stage.classList.remove("lt-nb-sheet");
        if (spacer) { spacer.remove(); spacer = null; }
        if (mobile) { wrap.style.height = savedH; wrap.style.removeProperty("padding-bottom"); }
        setTimeout(() => { refresh(); if (qPage != null) goTo(qPage, false); }, 40);
        if (hooks.onClosePeek) hooks.onClosePeek();
      };
      if (mobile) {
        const an = stage.animate([{ transform: "none" }, { transform: "translateY(-104%)" }], { duration: 300, easing: "ease-in", fill: "forwards" });
        an.finished.then(() => { done(); an.cancel(); });
      } else {
        done();
        if (qPage != null) goTo(qPage, true);
      }
    }
    function setQuestionPage(p) { qPage = p; renderDots(); }

    // ---- Export: real PDF from the board pages ----
    // Each page gets a LucidPie header (logo + name, like the top bar), the lesson title and page number,
    // and a small footer with the date and lucidpie.com.
    const logo = new Image();
    logo.src = "/static/images/lp-logo.png";
    function brandPage(cx, w, top, title, sub, pageNo, np, dateText) {
      const u = w / 1000; // scale everything to the page width
      const hh = Math.round(84 * u);
      // Header and footer match the theme the student is in (the board itself stays cream paper).
      const dark = typeof document !== "undefined" && document.body && document.body.classList.contains("dark-mode");
      const C = dark
        ? { band: "#1f1c19", ink: "#f3ede6", sub: "#a99d90", rule: "#3a332c", foot: "#9a8f84" }
        : { band: "#FFFFFF", ink: "#1E1B18", sub: "#7A6F64", rule: "#EDE6DB", foot: "#9A8F84" };
      cx.fillStyle = C.band; cx.fillRect(0, 0, w, hh);
      cx.fillStyle = "#E07A2E"; cx.fillRect(0, hh - Math.max(2, Math.round(3 * u)), w, Math.max(2, Math.round(3 * u)));
      const font = (wt, px) => wt + " " + Math.round(px * u) + "px Lato, 'Helvetica Neue', Helvetica, Arial, sans-serif";
      const pad = Math.round(32 * u);
      const ls = Math.round(40 * u);
      let x = pad;
      if (logo.complete && logo.naturalWidth) { cx.drawImage(logo, x, Math.round((hh - ls) / 2) - Math.round(2 * u), ls, ls); x += ls + Math.round(10 * u); }
      cx.textBaseline = "middle";
      cx.fillStyle = C.ink; cx.font = font("900", 27);
      cx.fillText("LucidPie", x, hh / 2 - Math.round(2 * u));
      const brandEnd = x + cx.measureText("LucidPie").width;
      // Right side: lesson title over "Subject · Page 2 of 3"
      cx.textAlign = "right";
      const maxT = w - pad - brandEnd - Math.round(40 * u);
      let t = String(title || "Notes");
      cx.font = font("700", 20);
      cx.fillStyle = C.ink;
      while (t.length > 4 && cx.measureText(t).width > maxT) t = t.slice(0, -2);
      if (t !== String(title || "Notes")) t = t.replace(/\s*\S?$/, "") + "…";
      cx.fillText(t, w - pad, hh / 2 - Math.round(12 * u));
      cx.fillStyle = C.sub; cx.font = font("400", 15);
      cx.fillText((sub ? sub + "  ·  " : "") + "Page " + pageNo + " of " + np, w - pad, hh / 2 + Math.round(15 * u));
      // Footer band
      const fh = Math.round(40 * u);
      const fy = top + 0;
      cx.fillStyle = C.band; cx.fillRect(0, fy, w, fh);
      cx.fillStyle = C.rule; cx.fillRect(0, fy, w, Math.max(1, Math.round(u)));
      cx.fillStyle = C.foot; cx.font = font("400", 14);
      cx.textAlign = "left"; cx.fillText(dateText || "", pad, fy + fh / 2);
      cx.textAlign = "right"; cx.fillText("Made with LucidPie  ·  lucidpie.com", w - pad, fy + fh / 2);
      cx.textAlign = "left";
      return hh;
    }
    function exportPdf(title, opts) {
      opts = opts || {};
      const sc = script();
      const np = pages();
      const pxPerUnit = canvas.width / BW;
      const ph = Math.round(PAGE * pxPerUnit);
      const w = canvas.width;
      const u = w / 1000;
      const hh = Math.round(84 * u), fh = Math.round(40 * u);
      const dateText = opts.date || new Date().toLocaleDateString(undefined, { year: "numeric", month: "long", day: "numeric" });
      // Leave out blank pages (a fresh page that was opened but never written on).
      const probe = document.createElement("canvas");
      probe.width = 120; probe.height = Math.max(1, Math.round((120 * ph) / w));
      const pcx = probe.getContext("2d", { willReadFrequently: true });
      const hasInk = (p) => {
        try {
          pcx.fillStyle = "#FCFBF7"; pcx.fillRect(0, 0, probe.width, probe.height);
          pcx.drawImage(canvas, 0, p * ph, w, ph, 0, 0, probe.width, probe.height);
          const d = pcx.getImageData(0, 0, probe.width, probe.height).data;
          let dark = 0;
          for (let i = 0; i < d.length; i += 4) if (d[i] + d[i + 1] + d[i + 2] < 420) dark++;
          return dark > 6;
        } catch (_) { return true; }
      };
      const keep = [];
      for (let p = 0; p < np; p++) if (p === 0 || hasInk(p)) keep.push(p);
      const imgs = [];
      for (let k = 0; k < keep.length; k++) {
        const p = keep[k];
        const c = document.createElement("canvas");
        c.width = w; c.height = hh + ph + fh;
        const cx = c.getContext("2d");
        cx.fillStyle = "#FCFBF7"; cx.fillRect(0, 0, c.width, c.height);
        cx.drawImage(canvas, 0, p * ph, w, ph, 0, hh, w, ph);
        brandPage(cx, w, hh + ph, title, opts.subject || "", k + 1, keep.length, dateText);
        const bin = atob(c.toDataURL("image/jpeg", 0.92).split(",")[1]);
        const bytes = new Uint8Array(bin.length);
        for (let j = 0; j < bin.length; j++) bytes[j] = bin.charCodeAt(j);
        imgs.push({ bytes, w: c.width, h: c.height, branded: true });
      }
      const pdf = buildPdf(imgs, title || "Notebook");
      const blob = new Blob([pdf], { type: "application/pdf" });
      return { blob, pages: keep.length, bytes: pdf.length, steps: sc.steps.length };
    }

    return { refresh, goTo, current, pages, peek, closePeek, isPeeking: () => peekOpen, circle, hint, hideHint, replay, setQuestionPage, exportPdf, stepIndex };
  }

  /** Minimal PDF 1.4: one landscape page per board page (JPEG/DCTDecode), small header line. */
  function buildPdf(imgs, title) {
    const enc = new TextEncoder();
    const chunks = []; let len = 0; const offs = [];
    const push = (x) => { const b = typeof x === "string" ? enc.encode(x) : x; chunks.push(b); len += b.length; };
    const obj = (n, body) => { offs[n] = len; push(n + " 0 obj\n"); body(); push("\nendobj\n"); };
    const safe = (s) => String(s).replace(/[^\x20-\x7e]/g, "-").replace(/([()\\])/g, "\\$1");
    const W = 720, IH = 432, PH = IH + 34;
    const N = imgs.length;
    push("%PDF-1.4\n");
    push(new Uint8Array([37, 226, 227, 207, 211, 10]));
    obj(1, () => push("<< /Type /Catalog /Pages 2 0 R >>"));
    obj(2, () => push("<< /Type /Pages /Kids [" + imgs.map((_, i) => (4 + 3 * i) + " 0 R").join(" ") + "] /Count " + N + " >>"));
    obj(3, () => push("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"));
    imgs.forEach((im, i) => {
      const p = 4 + 3 * i;
      const pgH = im.branded ? Math.round((W * im.h) / im.w) : PH;
      obj(p, () => push("<< /Type /Page /Parent 2 0 R /MediaBox [0 0 " + W + " " + pgH + "] /Resources << /Font << /F1 3 0 R >> /XObject << /Im" + i + " " + (p + 2) + " 0 R >> >> /Contents " + (p + 1) + " 0 R >>"));
      const cs = im.branded ? "q " + W + " 0 0 " + pgH + " 0 0 cm /Im" + i + " Do Q" : "BT /F1 10 Tf 0.45 0.4 0.37 rg 24 " + (IH + 13) + " Td (" + safe("LucidPie  |  " + title + "  |  Page " + (i + 1) + " of " + N) + ") Tj ET\nq " + W + " 0 0 " + IH + " 0 0 cm /Im" + i + " Do Q";
      obj(p + 1, () => push("<< /Length " + enc.encode(cs).length + " >>\nstream\n" + cs + "\nendstream"));
      obj(p + 2, () => { push("<< /Type /XObject /Subtype /Image /Width " + im.w + " /Height " + im.h + " /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode /Length " + im.bytes.length + " >>\nstream\n"); push(im.bytes); push("\nendstream"); });
    });
    const total = 4 + 3 * N;
    const xref = len;
    let x = "xref\n0 " + total + "\n0000000000 65535 f \n";
    for (let n = 1; n < total; n++) x += String(offs[n]).padStart(10, "0") + " 00000 n \n";
    push(x + "trailer\n<< /Size " + total + " /Root 1 0 R >>\nstartxref\n" + xref + "\n%%EOF\n");
    const out = new Uint8Array(len); let o = 0;
    chunks.forEach((c) => { out.set(c, o); o += c.length; });
    return out;
  }

  global.LucidNotebook = { attach: attach, buildPdf: buildPdf };
})(typeof window !== "undefined" ? window : globalThis);
