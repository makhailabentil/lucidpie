/**
 * LucidPie talking pie mascot (Graham & Ginger) — viseme lip-sync + Pointer Sweep.
 *
 * Renders stacked preloaded WebP viseme frames in a clean white overflow:hidden
 * container. Only the pie and the approved stick-hand pointer bob/sweep during
 * speech — never generated arms or extra hand poses.
 */
(function (global) {
  "use strict";

  const VIS_LIST = ["REST", "MBP", "FV", "LTH", "AI", "E", "O", "UWQ", "CDGKNST"];

  const GRAHAM_SRC = {
    REST: "/static/images/mascot/graham/graham-rest.webp",
    MBP: "/static/images/mascot/graham/graham-mbp.webp",
    FV: "/static/images/mascot/graham/graham-fv.webp",
    LTH: "/static/images/mascot/graham/graham-lth.webp",
    AI: "/static/images/mascot/graham/graham-ai.webp",
    E: "/static/images/mascot/graham/graham-e.webp",
    O: "/static/images/mascot/graham/graham-o.webp",
    UWQ: "/static/images/mascot/graham/graham-uwq.webp",
    CDGKNST: "/static/images/mascot/graham/graham-cdgknst.webp",
  };

  const GINGER_SRC = {
    REST: "/static/images/mascot/ginger/g-rest.webp",
    MBP: "/static/images/mascot/ginger/g-mbp.webp",
    FV: "/static/images/mascot/ginger/g-fv.webp",
    LTH: "/static/images/mascot/ginger/g-lth.webp",
    AI: "/static/images/mascot/ginger/g-ai.webp",
    E: "/static/images/mascot/ginger/g-e.webp",
    O: "/static/images/mascot/ginger/g-o.webp",
    UWQ: "/static/images/mascot/ginger/g-uwq.webp",
    CDGKNST: "/static/images/mascot/ginger/g-cdgknst.webp",
  };

  const POINTER_SRC = "/static/images/mascot/pointer-sweep.png";

  const PH_V = {
    M: "MBP", B: "MBP", P: "MBP", F: "FV", V: "FV", L: "LTH", TH: "LTH", DH: "LTH",
    AA: "AI", AE: "AI", AH: "AI", AY: "AI", AW: "AI", EY: "E", IY: "E", EH: "E", IH: "E",
    OW: "O", AO: "O", OY: "O", UW: "UWQ", UH: "UWQ", W: "UWQ",
    K: "CDGKNST", G: "CDGKNST", N: "CDGKNST", NG: "CDGKNST", S: "CDGKNST", Z: "CDGKNST",
    T: "CDGKNST", D: "CDGKNST", R: "CDGKNST", ER: "CDGKNST", CH: "CDGKNST", SH: "CDGKNST",
    JH: "CDGKNST", Y: "CDGKNST", ZH: "CDGKNST",
  };
  const GLIDE = { AY: ["AI", "E"], AW: ["AI", "UWQ"], OW: ["O", "UWQ"], OY: ["O", "E"] };
  const VOWELS = new Set(["AA", "AE", "AH", "AO", "AW", "AY", "EH", "ER", "EY", "IH", "IY", "OW", "OY", "UH", "UW"]);
  const PH_DUR = {
    AA: 0.1, AE: 0.1, AH: 0.085, AO: 0.11, AW: 0.13, AY: 0.13, EH: 0.09, ER: 0.1, EY: 0.12,
    IH: 0.08, IY: 0.1, OW: 0.12, OY: 0.13, UH: 0.085, UW: 0.11, B: 0.07, P: 0.075, M: 0.08,
    F: 0.085, V: 0.075, TH: 0.085, DH: 0.06, L: 0.07, R: 0.07, W: 0.065, Y: 0.06, HH: 0.055,
    K: 0.07, G: 0.065, T: 0.065, D: 0.06, N: 0.065, NG: 0.075, S: 0.09, Z: 0.075, SH: 0.095,
    ZH: 0.085, CH: 0.095, JH: 0.09,
  };
  const EXC = {
    the: "th:DH e:AH", to: "t:T o:UW", do: "d:D o:UW", you: "y:Y ou:UW", of: "o:AH f:V",
    one: "o:W n:AH e:N", two: "t:T wo:UW", was: "w:W a:AH s:Z", what: "wh:W a:AH t:T",
    is: "i:IH s:Z", has: "h:HH a:AE s:Z", are: "ar:AA e:R", eight: "eigh:EY t:T",
    four: "f:F ou:AO r:R", said: "s:S ai:EH d:D", there: "th:DH e:EH re:R",
    where: "wh:W e:EH re:R", here: "h:HH e:IY re:R", have: "h:HH a:AE v:V",
    give: "g:G i:IH v:V", some: "s:S o:AH m:M", come: "c:K o:AH m:M", done: "d:D o:AH n:N",
    love: "l:L o:AH v:V", why: "wh:W y:AY", who: "wh:HH o:UW", whole: "wh:HH o:OW le:L",
    log: "l:L o:AO g:G", lets: "l:L e:EH t:T s:S", thats: "th:DH a:AE t:T s:S",
    its: "i:IH t:T s:S", im: "i:AY m:M", work: "w:W or:ER k:K", sorts: "s:S or:AO r:R t:T s:S",
    sort: "s:S or:AO r:R t:T", answer: "a:AE n:N s:S w:ER er:R",
    quarters: "qu:K qu:W ar:AO r:R t:T er:ER s:Z", again: "a:AH g:G ai:EH n:N",
    lucid: "l:L u:UW c:S i:IH d:D", pie: "p:P ie:AY", hi: "h:HH i:AY", o: "o:OW",
  };
  const LETTER = {
    b: "bee", c: "see", d: "dee", e: "ee", f: "ef", g: "jee", h: "aitch", j: "jay",
    k: "kay", l: "el", m: "em", n: "en", p: "pee", q: "kyoo", r: "ar", s: "es",
    t: "tee", u: "yoo", v: "vee", w: "dubbel yoo", x: "ex", y: "why", z: "zee",
  };
  const NUM = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine"];
  const DI = [
    ["eigh", ["EY"], 0], ["ough", ["AO"], 0], ["augh", ["AO"], 0], ["tch", ["CH"], 0],
    ["igh", ["AY"], 0], ["th", ["TH"], 0], ["sh", ["SH"], 0], ["ch", ["CH"], 0],
    ["ph", ["F"], 0], ["wh", ["W"], 0], ["ck", ["K"], 0], ["ng", ["NG"], 0],
    ["qu", ["K", "W"], 0], ["oo", ["UW"], 0], ["ee", ["IY"], 0], ["ea", ["IY"], 0],
    ["ai", ["EY"], 0], ["ay", ["EY"], 0], ["ou", ["AW"], 0], ["ow", ["OW"], 0],
    ["oa", ["OW"], 0], ["aw", ["AO"], 0], ["au", ["AO"], 0], ["oi", ["OY"], 0],
    ["oy", ["OY"], 0], ["ew", ["UW"], 0], ["ue", ["UW"], 0], ["ie", ["IY"], 0],
    ["ey", ["IY"], 2], ["er", ["ER"], 0], ["ir", ["ER"], 0], ["ur", ["ER"], 0],
    ["ar", ["AA", "R"], 0], ["or", ["AO", "R"], 0], ["gh", [], 0], ["kn", ["N"], 1],
    ["wr", ["R"], 1], ["mb", ["M"], 2], ["gn", ["N"], 0],
  ];
  const AWW = new Set(["how", "now", "cow", "wow", "down", "town", "brown", "allow", "power", "tower", "flower", "vowel"]);

  function g2p(raw) {
    const w = raw.toLowerCase().replace(/[^a-z]/g, "");
    if (!w) return [];
    const ex = EXC[w];
    if (ex) {
      return ex.split(" ").map((x) => {
        const a = x.split(":");
        return { g: a[0], p: a[1] };
      });
    }
    if (w === "a") return [{ g: "a", p: "AH" }];
    if (w === "i") return [{ g: "i", p: "AY" }];
    if (w.length === 1 && LETTER[w]) {
      return LETTER[w].split(" ").reduce((acc, part) => acc.concat(g2p(part)), []);
    }
    const out = [];
    let end = w.length;
    let magic = -1;
    if (w.length > 3 && /[^aeiouy]e$/.test(w)) {
      end = w.length - 1;
      if (/[aeiouy][^aeiouy]e$/.test(w) && !/[aeiou]{2}[^aeiouy]e$/.test(w)) magic = w.length - 3;
    }
    let i = 0;
    function single(ch, nx, last, at) {
      const mg = at === magic;
      switch (ch) {
        case "a": return [mg ? "EY" : last ? "AH" : "AE"];
        case "e": return [mg ? "IY" : last && w.length <= 3 ? "IY" : "EH"];
        case "i": return [mg ? "AY" : "IH"];
        case "o": return [mg || last ? "OW" : "AA"];
        case "u": return [mg ? "UW" : "AH"];
        case "y": return [at === 0 ? "Y" : last ? (/[aeiou]/.test(w) ? "IY" : "AY") : "IH"];
        case "c": return [/[eiy]/.test(nx) ? "S" : "K"];
        case "g": return [/[eiy]/.test(nx) && at > 0 ? "JH" : "G"];
        case "s": return [last && at > 0 && /[aeiouybdglmnrvw]/.test(w[at - 1]) ? "Z" : "S"];
        case "h": return ["HH"];
        case "j": return ["JH"];
        case "q": return ["K"];
        case "x": return ["K", "S"];
        default: return [ch.toUpperCase()];
      }
    }
    while (i < end) {
      let hit = false;
      for (let di = 0; di < DI.length; di++) {
        const d = DI[di];
        const gr = d[0];
        if (!w.startsWith(gr, i) || i + gr.length > end) continue;
        if (d[2] === 1 && i !== 0) continue;
        if (d[2] === 2 && i + gr.length !== end) continue;
        let pp = d[1];
        if (gr === "th" && i === 0 && /^th(e|is|at|an|ey|em|en|ose|ese|us|ough|ere|eir)/.test(w)) pp = ["DH"];
        if (gr === "ow" && AWW.has(w)) pp = ["AW"];
        pp.forEach((p) => out.push({ g: gr, p: p }));
        i += gr.length;
        hit = true;
        break;
      }
      if (hit) continue;
      const ch = w[i];
      const nx = i + 1 < end ? w[i + 1] : "";
      const last = i === end - 1;
      if (ch === nx && !"aeiou".includes(ch)) {
        single(ch, "", last, i).forEach((p) => out.push({ g: ch + ch, p: p }));
        i += 2;
        continue;
      }
      single(ch, nx, last, i).forEach((p) => out.push({ g: i === magic ? ch + "_e" : ch, p: p }));
      i++;
    }
    return out;
  }

  function buildTimeline(text) {
    const words = [];
    const evs = [];
    let t = 0;
    const re = /\S+/g;
    let m;
    while ((m = re.exec(text)) !== null) {
      const raw = m[0];
      const wi = words.length;
      words.push({ s: raw, c: m.index, t0: t });
      const parts = raw.match(/[A-Za-z']+|[0-9]/g) || [];
      const phs = [];
      parts.forEach((pt) => {
        g2p(/[0-9]/.test(pt) ? NUM[Number(pt)] : pt).forEach((x) => phs.push(x));
      });
      phs.forEach((x, i) => {
        let v = PH_V[x.p] || "CDGKNST";
        if (x.p === "HH") {
          const nx = phs[i + 1];
          v = nx && VOWELS.has(nx.p) ? (GLIDE[nx.p] ? GLIDE[nx.p][0] : PH_V[nx.p] || "AI") : "AI";
        }
        const d = PH_DUR[x.p] || 0.08;
        const gl = GLIDE[x.p];
        if (gl) {
          evs.push({ p: x.p, g: x.g, v: gl[0], t0: t, d: d * 0.58, wi: wi });
          evs.push({ p: x.p, g: x.g, v: gl[1], t0: t + d * 0.58, d: d * 0.42, wi: wi });
        } else {
          evs.push({ p: x.p, g: x.g, v: v, t0: t, d: d, wi: wi });
        }
        t += d;
      });
      const pz = /[.!?]["')]*$/.test(raw) ? 0.34 : /[,;:]["')]*$/.test(raw) ? 0.2 : 0.025;
      evs.push({
        p: "·",
        g: " ",
        v: pz > 0.1 || !evs.length ? "REST" : evs[evs.length - 1].v,
        t0: t,
        d: pz,
        wi: wi,
      });
      t += pz;
    }
    return { evs: evs, words: words, total: t };
  }

  /**
   * Pair the text's pauses (commas, full stops) with the silences in the real audio, in order, and return
   * [audioTime, timelineTime] anchors for a piecewise-linear map. Null if the audio has not been analysed.
   */
  /** Exact anchors from the voice's own word timings: each word of the text starts when the voice says it. */
  function anchorsFromWords(tl, words) {
    const norm = (x) => String(x || "").toLowerCase().replace(/[^a-z0-9]/g, "");
    const said = words.map((w) => ({ k: norm(w[0]), s: +w[1], e: +w[2] })).filter((w) => w.k && isFinite(w.s));
    if (!said.length) return null;
    const out = [[0, 0]];
    let j = 0;
    tl.words.forEach((w, i) => {
      const k = norm(w.s);
      if (!k) return;
      for (let look = 0; look < 4 && j + look < said.length; look++) {
        const c = said[j + look];
        if (c.k === k || (k.length > 3 && (c.k.indexOf(k) === 0 || k.indexOf(c.k) === 0))) {
          const last = out[out.length - 1];
          if (c.s > last[0] && w.t0 > last[1]) out.push([c.s, w.t0]);
          j += look + 1;
          return;
        }
      }
    });
    if (out.length < 3) return null;
    const lastSaid = said[said.length - 1];
    const lastOut = out[out.length - 1];
    if (lastSaid.e > lastOut[0] && tl.total > lastOut[1]) out.push([lastSaid.e, tl.total]);
    return out;
  }

  function buildAnchors(tl, info) {
    if (tl && info && Array.isArray(info.words) && info.words.length) {
      const exact = anchorsFromWords(tl, info.words);
      if (exact) return exact;
    }
    if (!tl || !info || !info.dur || !tl.total) return null;
    const T = tl.total;
    const speechA0 = info.start || 0;
    const speechA1 = info.end || info.dur;
    const span = Math.max(0.2, speechA1 - speechA0);
    const tp = [];
    tl.evs.forEach((e) => { if (e.p === "·" && e.d > 0.1) tp.push([e.t0, e.t0 + e.d]); });
    const out = [[0, 0], [speechA0, 0]];
    let si = 0;
    const sil = info.silences || [];
    tp.forEach((p) => {
      const expected = speechA0 + ((p[0] + p[1]) / 2 / T) * span;
      let best = -1, bestD = Infinity;
      for (let k = si; k < sil.length; k++) {
        const mid = (sil[k][0] + sil[k][1]) / 2;
        const d = Math.abs(mid - expected);
        if (d < bestD) { bestD = d; best = k; }
        if (mid > expected + 1.2) break;
      }
      if (best >= 0 && bestD <= Math.max(0.45, span * 0.12)) {
        const a = sil[best];
        if (a[0] > out[out.length - 1][0] && p[0] > out[out.length - 1][1]) {
          out.push([a[0], p[0]]);
          out.push([a[1], p[1]]);
        }
        si = best + 1;
      }
    });
    if (speechA1 > out[out.length - 1][0]) out.push([speechA1, T]);
    return out;
  }

  function mapByAnchors(a, t) {
    if (t <= a[0][0]) return a[0][1];
    for (let i = 1; i < a.length; i++) {
      if (t <= a[i][0]) {
        const f = (t - a[i - 1][0]) / Math.max(1e-6, a[i][0] - a[i - 1][0]);
        return a[i - 1][1] + f * (a[i][1] - a[i - 1][1]);
      }
    }
    return a[a.length - 1][1] + (t - a[a.length - 1][0]);
  }

  function preloadImages(urls) {
    return Promise.all(
      urls.map(
        (src) =>
          new Promise((resolve) => {
            const img = new Image();
            img.decoding = "async";
            img.onload = () => resolve(img);
            img.onerror = () => resolve(null);
            img.src = src;
          })
      )
    );
  }

  // Art loading order. On a slow phone, 18 pictures used to download at once and the resting pie
  // (the one you see first) arrived last. Now: the current tutor's resting pose first, then the
  // rest of their mouths, then the other tutor. Every image still gets its picture.
  const artLoaded = Object.create(null); // url -> true once fetched by any mascot on the page
  const artQueue = []; // every mascot picture on the page that has not been given its src yet
  function queueArt(img, url, who, vis) {
    img.dataset.artSrc = url;
    artQueue.push(img);
    img.dataset.artWho = who;
    if (artLoaded[url]) setArt(img);
  }
  function setArt(img) {
    if (!img || img.getAttribute("src")) return Promise.resolve();
    const url = img.dataset.artSrc;
    return new Promise((res) => {
      img.addEventListener("load", () => { artLoaded[url] = true; try { if (img.decode) img.decode().catch(() => {}); } catch (_) { /* ignore */ } res(); }, { once: true });
      img.addEventListener("error", res, { once: true });
      img.src = url;
    });
  }
  function loadArtInOrder(tutor) {
    const other = tutor === "ginger" ? "graham" : "ginger";
    const imgs = artQueue.filter((im) => !im.getAttribute("src"));
    const pick = (who, rest) => imgs.filter((im) => im.dataset.artWho === who && (/rest\.webp$/.test(im.dataset.artSrc) === rest));
    const wave = (list) => Promise.race([Promise.all(list.map(setArt)), new Promise((r) => setTimeout(r, 4000))]);
    wave(pick(tutor, true))
      .then(() => wave(pick(tutor, false)))
      .then(() => wave(pick(other, true).concat(pick(other, false))))
      .then(() => artQueue.filter((im) => !im.getAttribute("src")).forEach(setArt));
  }

  function createMascot(rootEl, opts) {
    opts = opts || {};
    const state = {
      tutor: opts.tutor === "ginger" ? "ginger" : "graham",
      vis: "REST",
      talking: false,
      wi: -1,
      tl: null,
      idx: 0,
      shown: -1,
      raf: 0,
      getTime: null,
      onWord: typeof opts.onWord === "function" ? opts.onWord : null,
      ready: false,
    };

    const wrap = document.createElement("div");
    wrap.className = "lt-mascot";
    wrap.setAttribute("aria-label", "LucidPie talking mascot");
    wrap.innerHTML =
      '<div class="lt-mascot-bob">' +
      '<div class="lt-mascot-scale">' +
      '<div class="lt-mascot-stage"></div>' +
      '<svg class="lt-mascot-hand" viewBox="0 0 760 535" aria-hidden="true">' +
      '<g class="lt-sweep lt-sweep-rest" style="transform-origin:70px 230px">' +
      '<image href="' +
      POINTER_SRC +
      '" x="2" y="95" width="122" height="177"></image>' +
      "</g></svg>" +
      "</div></div>";

    const stage = wrap.querySelector(".lt-mascot-stage");
    const bob = wrap.querySelector(".lt-mascot-bob");
    const sweep = wrap.querySelector(".lt-sweep");
    const frames = { graham: {}, ginger: {} };

    VIS_LIST.forEach((v) => {
      const g = document.createElement("img");
      g.className = "lt-viseme lt-viseme-graham";
      g.alt = "Graham, your pie tutor";
      g.decoding = "sync"; // decoded before it is ever shown: a mouth change can't blink the pie
      queueArt(g, GRAHAM_SRC[v], "graham", v);
      g.dataset.vis = v;
      g.setAttribute("aria-hidden", "true");
      stage.appendChild(g);
      frames.graham[v] = g;

      const gi = document.createElement("img");
      gi.className = "lt-viseme lt-viseme-ginger";
      gi.alt = "Ginger, your pie tutor";
      gi.decoding = "sync"; // decoded before it is ever shown: a mouth change can't blink the pie
      queueArt(gi, GINGER_SRC[v], "ginger", v);
      gi.dataset.vis = v;
      gi.setAttribute("aria-hidden", "true");
      stage.appendChild(gi);
      frames.ginger[v] = gi;
    });
    loadArtInOrder(state.tutor);

    if (rootEl) {
      rootEl.innerHTML = "";
      rootEl.appendChild(wrap);
    }

    const allUrls = VIS_LIST.map((v) => GRAHAM_SRC[v])
      .concat(VIS_LIST.map((v) => GINGER_SRC[v]))
      .concat([POINTER_SRC]);
    preloadImages(allUrls).then(() => {
      state.ready = true;
    });

    // A picture is ready once it has downloaded and decoded; until then that mouth shape is skipped
    // (the resting face stays up) so the pie never blinks out while the art is still arriving.
    function ready(im) {
      return !!(im && im.getAttribute("src") && im.complete && im.naturalWidth && im.dataset.decoded === "1");
    }
    VIS_LIST.forEach((v) => [frames.graham[v], frames.ginger[v]].forEach((im) => {
      if (!im) return;
      const mark = () => {
        const done = () => { im.dataset.decoded = "1"; try { paint(); } catch (_) { /* ignore */ } };
        if (im.decode) im.decode().then(done, done); else done();
      };
      if (im.complete && im.naturalWidth) mark(); else im.addEventListener("load", mark);
    }));
    function shownVis(tutor) {
      const set = frames[tutor] || {};
      if (ready(set[state.vis])) return state.vis;
      if (ready(set.REST)) return "REST";
      return state.vis; // nothing decoded yet: the page keeps the pie hidden meanwhile
    }

    function paint() {
      const tutor = state.tutor;
      const pick = shownVis(tutor);
      VIS_LIST.forEach((v) => {
        const show = v === pick;
        const g = frames.graham[v];
        const gi = frames.ginger[v];
        if (g) {
          g.style.opacity = tutor === "graham" && show ? "1" : "0";
          g.setAttribute("aria-hidden", tutor === "graham" && show ? "false" : "true");
        }
        if (gi) {
          gi.style.opacity = tutor === "ginger" && show ? "1" : "0";
          gi.setAttribute("aria-hidden", tutor === "ginger" && show ? "false" : "true");
        }
      });
      if (bob) bob.classList.toggle("is-talking", !!state.talking);
      if (sweep) {
        sweep.classList.toggle("lt-sweep-rest", !state.talking);
        sweep.classList.toggle("is-moving", !!state.talking);
      }
    }

    function setViseme(vis, wi) {
      const v = VIS_LIST.indexOf(vis) >= 0 ? vis : "REST";
      if (state.vis === v && state.wi === wi) return;
      state.vis = v;
      if (typeof wi === "number") state.wi = wi;
      paint();
      if (state.onWord && typeof wi === "number" && state.tl) {
        try {
          state.onWord(state.tl.words[wi] || null, wi, state.tl);
        } catch (_) { /* ignore */ }
      }
    }

    function rest() {
      state.talking = false;
      state.tl = null;
      state.idx = 0;
      state.shown = -1;
      state.getTime = null;
      if (state.raf) {
        cancelAnimationFrame(state.raf);
        state.raf = 0;
      }
      setViseme("REST", -1);
    }

    function tick() {
      if (!state.tl || !state.getTime) {
        state.raf = 0;
        return;
      }
      let t = Math.max(0, state.getTime());
      // Map the voice's real clock onto the word timeline. Best: snap to the real pauses found in the audio
      // (every comma and full stop), so subtitles and mouth change exactly with the voice. Fallback: stretch
      // the estimate to the real audio length.
      if (!state.anchors && state.getPauses) state.anchors = buildAnchors(state.tl, state.getPauses());
      if (state.anchors) t = mapByAnchors(state.anchors, t);
      else {
        const dur = state.getDur ? state.getDur() : 0;
        if (dur > 0.4 && state.tl.total > 0) t = (t * state.tl.total) / dur;
      }
      const evs = state.tl.evs;
      if (!evs.length || t >= state.tl.total) {
        rest();
        return;
      }
      // The voice clock stopped moving (audio paused, blocked by the browser, or cut off without an
      // end event): close the mouth instead of freezing on a half-said sound. Resumes if the voice does.
      const now = performance.now();
      if (t !== state.lastT) {
        state.lastT = t;
        state.lastMove = now;
      } else if (now - (state.lastMove || now) > 450) {
        if (state.vis !== "REST") {
          state.shown = -1;
          setViseme("REST", state.wi);
        }
        state.raf = requestAnimationFrame(tick);
        return;
      }
      while (state.idx > 0 && state.idx < evs.length && evs[state.idx].t0 > t) state.idx--;
      while (state.idx < evs.length - 1 && evs[state.idx].t0 + evs[state.idx].d <= t) state.idx++;
      if (state.idx !== state.shown && state.idx < evs.length) {
        state.shown = state.idx;
        const ev = evs[state.idx];
        setViseme(ev.v, ev.wi);
      }
      state.raf = requestAnimationFrame(tick);
    }

    function speakTimeline(text, getTime, getDur, getPauses) {
      const tl = buildTimeline(String(text || ""));
      state.getDur = typeof getDur === "function" ? getDur : null;
      state.getPauses = typeof getPauses === "function" ? getPauses : null;
      state.anchors = null;
      state.tl = tl;
      state.idx = 0;
      state.shown = -1;
      state.talking = true;
      state.lastT = -1;
      state.lastMove = performance.now();
      state.getTime = typeof getTime === "function" ? getTime : null;
      paint();
      if (state.raf) cancelAnimationFrame(state.raf);
      if (state.getTime) {
        state.raf = requestAnimationFrame(tick);
      } else {
        // Approximate wall-clock lip-sync when audio clock is unavailable
        const t0 = performance.now();
        state.getTime = () => (performance.now() - t0) / 1000;
        state.raf = requestAnimationFrame(tick);
      }
      return tl;
    }

    function setTutor(tutor) {
      state.tutor = tutor === "ginger" ? "ginger" : "graham";
      // Switched before the other tutor's art arrived: fetch theirs right now.
      artQueue.forEach((im) => { if (im.dataset.artWho === state.tutor && !im.getAttribute("src")) setArt(im); });
      paint();
    }

    paint();

    return {
      el: wrap,
      setTutor: setTutor,
      getTutor: () => state.tutor,
      speakTimeline: speakTimeline,
      setViseme: setViseme,
      rest: rest,
      buildTimeline: buildTimeline,
      VIS_LIST: VIS_LIST,
      isReady: () => state.ready,
    };
  }

  global.LucidTutorMascot = {
    create: createMascot,
    buildTimeline: buildTimeline,
    VIS_LIST: VIS_LIST,
    GRAHAM_SRC: GRAHAM_SRC,
    GINGER_SRC: GINGER_SRC,
    POINTER_SRC: POINTER_SRC,
  };
})(typeof window !== "undefined" ? window : globalThis);
