/* LucidPie site navbar: one consistent, standard layout on every page.
 * Desktop: [pie LucidPie]  Home About Pricing LucidNotes Live Tutor  ............ [points] [avatar ▾]
 * Phone:   [pie LucidPie]  .................................................. [points] [☰]
 * It restyles the existing markup (other scripts keep their element ids) and adds the account menu.
 */
(function () {
  "use strict";

  const DESK = "(min-width: 960px)";

  // While the page loads, the menus take their place without animating: when the navbar styles
  // arrive a moment after the page, the phone menu used to fade across the screen once.
  (function bootNoSlide() {
    const html = document.documentElement;
    html.classList.add("lp-nav-boot");
    const end = () => setTimeout(() => html.classList.remove("lp-nav-boot"), 400);
    if (document.readyState === "complete") end(); else window.addEventListener("load", end, { once: true });
  })();

  function user() {
    try {
      return JSON.parse(localStorage.getItem("user") || "null") || {};
    } catch (_) {
      return {};
    }
  }
  const signedIn = () => !!localStorage.getItem("token");
  const esc = (s) =>
    String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

  function initial(u) {
    const n = String(u.name || u.full_name || u.username || u.email || "").trim();
    return n ? n.charAt(0).toUpperCase() : "U";
  }

  function isActive(href) {
    const p = location.pathname.replace(/\/+$/, "") || "/";
    const h = (href || "").replace(/\/+$/, "") || "/";
    if (h === "/") return p === "/";
    return p === h || p.indexOf(h + "/") === 0;
  }

  function build() {
    const nav = document.querySelector("nav.navbar");
    if (!nav || nav.classList.contains("lp-nav")) return;
    const box = nav.querySelector(".nav-container");
    const links = document.getElementById("navLinks");
    const logo = nav.querySelector(".nav-logo");
    if (!box || !links || !logo) return;
    nav.classList.add("lp-nav");

    // Logo: the pie + wordmark on every size.
    logo.removeAttribute("style");
    const word = logo.querySelector(".nav-logo-text");
    if (word) word.removeAttribute("style");
    if (!logo.querySelector(".logo-icon")) {
      logo.insertAdjacentHTML("afterbegin", '<span class="logo-icon" aria-hidden="true"><img src="/static/favicon.png" alt="" width="32" height="32"></span>');
    }
    if (!word) {
      const t = document.createElement("span");
      t.className = "nav-logo-text";
      t.textContent = "LucidPie";
      logo.appendChild(t);
    }

    // Page links: mark the current page.
    links.setAttribute("aria-label", "Main");
    links.querySelectorAll("a[href]").forEach((a) => {
      if (a.id === "loginLink" || a.id === "signupLink" || a.classList.contains("profile-circle")) return;
      a.classList.add("lp-nav-link");
      const on = isActive(a.getAttribute("href"));
      a.classList.toggle("is-current", on);
      if (on) a.setAttribute("aria-current", "page");
      else a.removeAttribute("aria-current");
    });

    // Right side: Brownie Points (Live Tutor), account, menu button.
    let right = box.querySelector(".lp-nav-right");
    if (!right) {
      right = document.createElement("div");
      right.className = "lp-nav-right";
      box.appendChild(right);
    }
    const bp = document.getElementById("ltBpWrap");
    const appTop = document.querySelector(".lp-app-tr");
    if (bp && appTop && document.body.classList.contains("lp-app") && window.matchMedia(DESK).matches) appTop.appendChild(bp);
    else if (bp) right.appendChild(bp);

    const acct = document.createElement("div");
    acct.className = "lp-nav-acct";
    right.appendChild(acct);

    // Menu button: replace it so old page handlers don't double-toggle; this script owns the menu.
    const oldHam = document.getElementById("hamburgerMenu");
    const ham = document.createElement("button");
    ham.type = "button";
    ham.id = "hamburgerMenu";
    ham.className = "lp-nav-ham";
    ham.setAttribute("aria-label", "Open menu");
    ham.setAttribute("aria-expanded", "false");
    ham.setAttribute("aria-controls", "navLinks");
    ham.innerHTML =
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path class="l1" d="M4 7h16"/><path class="l2" d="M4 12h16"/><path class="l3" d="M4 17h16"/></svg>';
    if (oldHam) oldHam.remove();
    right.appendChild(ham);

    // Phone menu: the page links plus an account section, over a dimmed page.
    let sheetAcct = links.querySelector(".lp-nav-sheet-acct");
    if (!sheetAcct) {
      sheetAcct = document.createElement("div");
      sheetAcct.className = "lp-nav-sheet-acct";
      links.appendChild(sheetAcct);
    }
    const scrim = document.createElement("div");
    scrim.className = "lp-nav-scrim";
    scrim.hidden = true;
    document.body.appendChild(scrim);

    function renderAccount() {
      const u = user();
      if (signedIn()) {
        const name = esc(u.name || u.full_name || (u.email ? String(u.email).split("@")[0] : "Your account"));
        const email = esc(u.email || "");
        acct.innerHTML =
          '<button type="button" class="lp-nav-avatar" aria-haspopup="menu" aria-expanded="false" aria-label="Account menu">' + esc(initial(u)) + "</button>" +
          '<div class="lp-nav-menu" role="menu" hidden><div class="lp-nav-who"><span class="lp-nav-avatar is-big" aria-hidden="true">' + esc(initial(u)) +
          "</span><span><b>" + name + "</b>" + (email ? "<small>" + email + "</small>" : "") + "</span></div>" +
          '<a role="menuitem" href="/dashboard">Dashboard</a><a role="menuitem" href="/live-tutor">Live Tutor</a><a role="menuitem" href="/lucidnotes">LucidNotes</a>' +
          '<button type="button" role="menuitem" class="lp-nav-logout">Log out</button></div>';
        sheetAcct.innerHTML =
          '<div class="lp-nav-who"><span class="lp-nav-avatar is-big" aria-hidden="true">' + esc(initial(u)) + "</span><span><b>" + name + "</b>" +
          (email ? "<small>" + email + "</small>" : "") + '</span></div><a href="/dashboard" class="lp-nav-sheet-btn">Dashboard</a>' +
          '<button type="button" class="lp-nav-sheet-btn lp-nav-logout">Log out</button>';
      } else {
        const back = encodeURIComponent(location.pathname + location.search);
        acct.innerHTML =
          '<a class="lp-nav-login" href="/login?return=' + back + '">Log in</a><a class="lp-nav-signup" href="/signup?return=' + back + '">Sign up</a>';
        sheetAcct.innerHTML =
          '<a class="lp-nav-sheet-btn" href="/login?return=' + back + '">Log in</a><a class="lp-nav-sheet-btn is-primary" href="/signup?return=' + back + '">Sign up free</a>';
      }
      acct.querySelectorAll(".lp-nav-logout").forEach((b) => b.addEventListener("click", doLogout));
      sheetAcct.querySelectorAll(".lp-nav-logout").forEach((b) => b.addEventListener("click", doLogout));
      const av = acct.querySelector("button.lp-nav-avatar");
      const menu = acct.querySelector(".lp-nav-menu");
      if (av && menu) {
        av.addEventListener("click", (e) => {
          e.stopPropagation();
          setAcctMenu(menu.hidden);
        });
      }
    }

    function doLogout() {
      if (typeof window.logout === "function") window.logout();
      else {
        localStorage.removeItem("token");
        localStorage.removeItem("user");
        location.href = "/";
      }
    }

    function setAcctMenu(open) {
      const av = acct.querySelector("button.lp-nav-avatar");
      const menu = acct.querySelector(".lp-nav-menu");
      if (!av || !menu) return;
      menu.hidden = !open;
      av.setAttribute("aria-expanded", open ? "true" : "false");
      if (open) {
        const first = menu.querySelector("a, button");
        if (first) setTimeout(() => first.focus(), 0);
      }
    }

    function setSheet(open) {
      links.classList.toggle("active", open);
      nav.classList.toggle("is-open", open);
      ham.setAttribute("aria-expanded", open ? "true" : "false");
      ham.setAttribute("aria-label", open ? "Close menu" : "Open menu");
      scrim.hidden = !open;
      document.documentElement.classList.toggle("lp-nav-lock", open);
    }

    ham.addEventListener("click", (e) => {
      e.stopPropagation();
      // App pages (Live Tutor, LucidNotes): the menu button opens the lessons sidebar, like ChatGPT.
      if (document.body.classList.contains("lp-app") && window.LucidSidebar) {
        window.LucidSidebar.open();
        return;
      }
      setSheet(!links.classList.contains("active"));
    });
    // Sign-in pages: just the logo, no navigation (like ChatGPT's auth screens).
    if (/^\/(login|signup|forgot-password|reset-password|verify-email)(\/|$)/.test(location.pathname)) {
      nav.classList.add("is-min");
    }
    // About / Terms / Privacy: logo + a way into the app, no tab bar (like Claude's "Learn more" pages).
    if (/^\/(about|terms|privacy)(\/|$)/.test(location.pathname)) {
      nav.classList.add("is-min", "is-info");
      const go = document.createElement("div");
      go.className = "lp-nav-info";
      const back = encodeURIComponent(location.pathname);
      go.innerHTML = signedIn()
        ? '<a class="lp-nav-info-btn is-primary" href="/">Open LucidPie</a>'
        : '<a class="lp-nav-info-btn" href="/login?return=' + back + '">Log in</a><a class="lp-nav-info-btn is-primary" href="/signup?return=' + back + '">Sign up free</a>';
      box.appendChild(go);
    }
    if (document.body.classList.contains("lp-app")) {
      nav.classList.add("is-app");
      nav.classList.toggle("is-guest", !signedIn());
      if (!signedIn()) {
        const lg = document.createElement("a");
        lg.className = "lp-nav-guestbtn";
        lg.href = "/login?return=" + encodeURIComponent(location.pathname + location.search);
        lg.textContent = "Log in";
        right.appendChild(lg);
      }
      box.insertBefore(ham, box.firstChild);
      ham.setAttribute("aria-label", "Open sidebar");
      ham.title = "Open sidebar";
      // Same sidebar icon as on a laptop (not a hamburger): one control, one look, at every size.
      ham.classList.add("is-side");
      ham.innerHTML =
        '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3.5" y="4.5" width="17" height="15" rx="3"/><path d="M9.5 4.5v15"/></svg>';
      const nb = document.createElement("button");
      nb.type = "button";
      nb.className = "lp-nav-newbtn";
      nb.setAttribute("aria-label", "New lesson");
      nb.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z"/></svg>';
      nb.addEventListener("click", () => {
        const nc = document.getElementById("ltNewChat");
        if (nc) nc.click();
        else location.href = "/";
      });
      right.appendChild(nb);
    }
    scrim.addEventListener("click", () => setSheet(false));
    links.addEventListener("click", (e) => {
      if (e.target.closest("a")) setSheet(false);
    });
    document.addEventListener("click", (e) => {
      if (!acct.contains(e.target)) setAcctMenu(false);
    });
    document.addEventListener("keydown", (e) => {
      if (e.key !== "Escape") return;
      if (links.classList.contains("active")) {
        setSheet(false);
        ham.focus();
      }
      const menu = acct.querySelector(".lp-nav-menu");
      if (menu && !menu.hidden) {
        setAcctMenu(false);
        const av = acct.querySelector("button.lp-nav-avatar");
        if (av) av.focus();
      }
    });
    const mq = window.matchMedia(DESK);
    const onMq = () => {
      if (mq.matches) setSheet(false);
    };
    if (mq.addEventListener) mq.addEventListener("change", onMq);
    else if (mq.addListener) mq.addListener(onMq);

    renderAccount();
    window.addEventListener("storage", (e) => {
      if (e.key === "token" || e.key === "user") renderAccount();
    });
    window.LucidNav = { refresh: renderAccount, close: () => setSheet(false) };
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", build);
  else build();
})();
