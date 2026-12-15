/* Plans and pricing: Free / Plus / Pro by month or year, extra-credit packs, PayPal checkout. */
(function () {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
  const CHECK = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>';
  const FALLBACK = {
    free: { id: "free", name: "Free", tagline: "Try Graham", weekly_credits: 100, about_questions: 10, price_month: 0, price_year: 0,
      features: ["100 credits every week", "Handwritten lessons, drawings and Graham's voice", "Quick Checks and Brownie Points", "LucidNotes study library"] },
    plus: { id: "plus", name: "Plus", tagline: "For everyday studying", weekly_credits: 1000, about_questions: 100, price_month: 19.99, price_year: 199,
      features: ["1,000 credits every week", "Everything in Free", "Subjects, lesson history and Recap", "Upload slides, PDFs and homework photos"] },
    pro: { id: "pro", name: "Pro", tagline: "For exam season and heavy courseloads", weekly_credits: 3000, about_questions: 300, price_month: 49.99, price_year: 499,
      features: ["3,000 credits every week (3x Plus)", "Everything in Plus", "Priority for new features"] },
  };

  let plans = FALLBACK;
  let period = new URLSearchParams(location.search).get("period") === "year" ? "year" : "month";
  let current = null; // the signed-in user's plan id

  function money(v) {
    return "$" + (Math.round(v * 100) / 100).toFixed(2).replace(/\.00$/, "");
  }

  function card(p) {
    const yearly = period === "year";
    const price = yearly ? p.price_year : p.price_month;
    const per = p.price_month ? (yearly ? money(p.price_year / 12) : money(p.price_month)) : "$0";
    const sub = !p.price_month ? "Free forever" : yearly ? "per month, " + money(price) + " billed once a year" : "per month";
    const mine = current === p.id;
    const want = new URLSearchParams(location.search).get("plan") === p.id;
    let cta;
    if (p.id === "free") {
      cta = mine ? '<span class="pr-btn is-ghost" aria-disabled="true">Your plan</span>' : '<a class="pr-btn is-ghost" href="/">Start learning</a>';
    } else {
      cta = '<button type="button" class="pr-btn' + (p.id === "plus" ? " is-primary" : "") + '" data-buy="' + p.id + "_" + period + '">' +
        (mine ? "Add " + (yearly ? "a year" : "a month") : "Get " + esc(p.name)) + "</button>";
    }
    return '<article class="pr-card' + (p.id === "plus" ? " is-pop" : "") + (want ? " is-want" : "") + '">' +
      (p.id === "plus" ? '<span class="pr-pop">Most popular</span>' : "") +
      (mine ? '<span class="pr-mine">Your plan</span>' : "") +
      "<h2>" + esc(p.name) + "</h2><p class=\"pr-tag\">" + esc(p.tagline) + "</p>" +
      '<div class="pr-price"><b>' + per + "</b><small>" + esc(sub) + "</small></div>" +
      '<div class="pr-q"><b>' + Number(p.weekly_credits).toLocaleString("en-US") + "</b> credits a week" +
      "<small>about " + p.about_questions + " questions</small></div>" +
      cta +
      '<ul class="pr-feat">' + (p.features || []).map((f) => "<li>" + CHECK + "<span>" + esc(f) + "</span></li>").join("") + "</ul></article>";
  }

  const PACKS_FALLBACK = [
    { id: "credits_400", credits: 400, price: 5, bonus: 0, about_questions: 40 },
    { id: "credits_1000", credits: 1000, price: 10, bonus: 0, about_questions: 100 },
    { id: "credits_2200", credits: 2200, price: 20, bonus: 200, about_questions: 220 },
    { id: "credits_6000", credits: 6000, price: 50, bonus: 1000, about_questions: 600 },
  ];
  function renderPacks() {
    const el = $("prPacks");
    if (!el) return;
    const packs = (plans.packs && plans.packs.length ? plans.packs : PACKS_FALLBACK);
    el.innerHTML = packs.map((k) =>
      '<button type="button" class="pr-pack" data-buy="' + esc(k.id) + '">' +
        (k.bonus ? '<span class="pr-pack-bonus">+' + Number(k.bonus).toLocaleString("en-US") + " bonus</span>" : "") +
        "<b>" + Number(k.credits).toLocaleString("en-US") + "</b><small>credits</small>" +
        '<span class="pr-pack-q">about ' + k.about_questions + " questions</span>" +
        '<span class="pr-pack-price">' + money(k.price) + "</span></button>").join("");
  }

  function render() {
    renderPacks();
    const grid = $("prGrid");
    if (!grid) return;
    grid.innerHTML = ["free", "plus", "pro"].map((k) => plans[k] && card(plans[k])).join("");
    document.querySelectorAll(".pr-toggle [data-period]").forEach((b) => b.setAttribute("aria-checked", b.dataset.period === period ? "true" : "false"));
  }

  function say(text, kind) {
    const m = $("prMsg");
    if (!m) return;
    m.hidden = !text;
    m.className = "pr-msg" + (kind ? " is-" + kind : "");
    m.innerHTML = text || "";
  }

  async function buy(purchaseId, btn) {
    const token = localStorage.getItem("token");
    if (!token) {
      location.href = "/signup?return=" + encodeURIComponent("/pricing?period=" + period);
      return;
    }
    const label = btn ? btn.textContent : "";
    if (btn) { btn.disabled = true; btn.textContent = "Opening PayPal…"; }
    try {
      const r = await fetch("/api/payment/create-order", {
        method: "POST",
        headers: { Authorization: "Bearer " + token, "Content-Type": "application/x-www-form-urlencoded" },
        body: "plan_id=" + encodeURIComponent(purchaseId),
      });
      const data = await r.json().catch(() => ({}));
      if (r.status === 401) { location.href = "/login?return=" + encodeURIComponent("/pricing"); return; }
      if (!r.ok || !data.approval_url) throw new Error(data.detail || "Checkout could not start");
      location.href = data.approval_url;
    } catch (e) {
      say(esc(e.message || "Checkout could not start") + ". No charge was made. Please try again in a moment.", "bad");
      if (btn) { btn.disabled = false; btn.textContent = label; }
    }
  }

  document.addEventListener("click", (e) => {
    const t = e.target.closest(".pr-toggle [data-period]");
    if (t) { period = t.dataset.period; render(); return; }
    const b = e.target.closest("[data-buy]");
    if (b) buy(b.dataset.buy, b);
  });

  async function boot() {
    render();
    const q = new URLSearchParams(location.search);
    const pay = q.get("payment");
    if (pay === "failed" || pay === "error") {
      say("We couldn't confirm that payment. If you were charged, email <a href=\"mailto:contact@lucidpie.com\">contact@lucidpie.com</a> with your PayPal receipt and we'll fix it right away.", "bad");
    } else if (q.get("cancelled")) {
      say("Checkout was cancelled. No charge was made.", "");
    }
    try {
      const r = await fetch("/api/plans");
      if (r.ok) { plans = Object.assign({}, FALLBACK, await r.json()); render(); }
    } catch (_) { /* fallback stays */ }
    if (window.LucidUsage) {
      window.LucidUsage.onChange((u) => {
        current = u.plan || null;
        render();
        document.querySelectorAll("[data-reset]").forEach((el) => { el.textContent = window.LucidUsage.fmtReset(u.resets_at); });
      });
    }
    if (location.hash) {
      const el = document.querySelector(location.hash);
      if (el) setTimeout(() => el.scrollIntoView({ block: "start" }), 60);
    }
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot);
  else boot();
})();
