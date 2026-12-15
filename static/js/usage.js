/* LucidPie usage: this week's credits, shown openly (Settings, account menu, a low-allowance note by the
 * chat box, and a clear message when the weekly limit is reached). Data comes from GET /api/usage/me. */
(function () {
  "use strict";

  const PLAN_NEXT = { free: "plus", plus: "pro", pro: null };
  const NAMES = { free: "Free", plus: "Plus", pro: "Pro" };
  let last = null;
  const listeners = [];

  const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
  const token = () => localStorage.getItem("token");

  /** "Monday 7:00 PM" in the reader's own time zone. */
  function fmtReset(iso) {
    const d = new Date(iso || "");
    if (isNaN(d)) return "Monday";
    const day = d.toLocaleDateString(undefined, { weekday: "long" });
    const time = d.toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" });
    return day + " " + time;
  }

  function summary(u) {
    if (!u) return "";
    return u.used.toLocaleString() + " of " + u.limit.toLocaleString() + " credits used";
  }

  async function refresh() {
    if (!token()) return null;
    try {
      const r = await fetch("/api/usage/me", { headers: { Authorization: "Bearer " + token() } });
      if (!r.ok) return null;
      update(await r.json());
    } catch (_) { /* ignore */ }
    return last;
  }

  function update(info) {
    if (!info || typeof info !== "object" || info.limit == null) return;
    last = info;
    renderNote();
    listeners.forEach((fn) => { try { fn(info); } catch (_) { /* ignore */ } });
  }

  /** Small line above the chat box once the week's allowance is running low (ChatGPT-style). */
  function renderNote() {
    const comp = document.getElementById("ltComposer");
    if (!comp || !last) return;
    const slot = document.getElementById("lpLimitSlot");
    if (slot && last.allowed) slot.hidden = true;
    let el = document.getElementById("lpUsageNote");
    const left = (last.remaining || 0) + (last.extra || 0);
    // Weekly credits gone but extra credits left: keep going, and say so quietly (like Claude's "Now using credits").
    const onExtra = last.allowed && !(last.remaining > 0) && (last.extra || 0) > 0;
    const low = last.allowed && (last.percent >= 80 || left < 30);
    if (!low && !onExtra) { if (el) el.hidden = true; return; }
    if (!el) {
      el = document.createElement("div");
      el.id = "lpUsageNote";
      el.className = "lp-usage-note";
      comp.insertBefore(el, comp.querySelector(".lt-ask-box"));
    }
    el.hidden = false;
    el.classList.toggle("is-extra", onExtra);
    el.innerHTML = onExtra
      ? "<span>Now using extra credits · " + Number(last.extra).toLocaleString() + " left · weekly credits refill " + esc(fmtReset(last.resets_at)) +
        '</span><a href="/dashboard#usage">See usage</a>'
      : "<span>You've used " + (last.percent | 0) + "% of this week's credits · refills " + esc(fmtReset(last.resets_at)) +
        '</span><a href="/dashboard#usage">See usage</a>';
  }

  /** The chat message shown when a question was not sent because the week's limit is reached. */
  function limitCardHtml(info) {
    if (!info) return "";
    const plan = info.plan || "free";
    const next = PLAN_NEXT[plan];
    const cost = info.reason === "cost";
    const title = cost
      ? "You've reached this week's fair-use limit"
      : "You've used this week's " + (NAMES[plan] || "") + " credits";
    const body = cost
      ? "Very large uploads and extra-long lessons cost more to run. Your credits refill " + fmtReset(info.resets_at) + "."
      : "Your credits refill " + fmtReset(info.resets_at) + ". Your lessons, notes and Brownie Points are all still here.";
    return '<div class="lt-limit-card" role="status"><button type="button" class="lt-limit-x" aria-label="Close" onclick="var s=document.getElementById(\'lpLimitSlot\');if(s)s.hidden=true;">×</button><img src="/static/images/lp-logo.png" alt="" width="28" height="28">' +
      "<div><b>" + esc(title) + "</b><p>" + esc(body) + '</p><div class="lt-limit-btns">' +
      // One clear action: upgrade if there's a bigger plan, otherwise extra credits (the pricing page shows both).
      (next ? '<a class="is-primary" href="/pricing?plan=' + next + '">Upgrade to ' + NAMES[next] + "</a>"
        : '<a class="is-primary" href="/pricing#topup">Get 1,000 more credits</a>') +
      '<a class="is-quiet" href="/pricing#usage">How usage works</a></div></div></div>';
  }

  function onChange(fn) { listeners.push(fn); if (last) fn(last); }

  window.LucidUsage = { refresh, update, fmtReset, summary, limitCardHtml, onChange, get: () => last };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", refresh);
  else refresh();
})();
