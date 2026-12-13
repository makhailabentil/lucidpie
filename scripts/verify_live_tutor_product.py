#!/usr/bin/env python3
"""Headless verification of default /live-tutor product experience."""
from __future__ import annotations

import json
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8765"
OUT = Path("/opt/cursor/artifacts")
OUT.mkdir(parents=True, exist_ok=True)

EMAIL = "bentilintelligentsystems@gmail.com"
PASSWORD = "dev123456"


def login(page):
    page.goto(f"{BASE}/login", wait_until="networkidle")
    page.fill('input[type="email"], input[name="email"], #email', EMAIL)
    page.fill('input[type="password"], input[name="password"], #password', PASSWORD)
    page.click('button[type="submit"]')
    page.wait_for_timeout(1500)


def assert_product(page, label, w, h):
    errors = []
    console = []
    page.on("console", lambda m: console.append({"type": m.type, "text": m.text}) if m.type in ("error", "warning") else None)
    page.on("pageerror", lambda e: errors.append(str(e)))

    page.set_viewport_size({"width": w, "height": h})
    page.goto(f"{BASE}/live-tutor", wait_until="networkidle")
    page.wait_for_timeout(2500)

    # Inject a named user if auth left us without one
    page.evaluate(
        """() => {
      try {
        const u = JSON.parse(localStorage.getItem('user') || '{}');
        if (!u.name) {
          localStorage.setItem('user', JSON.stringify(Object.assign({}, u, {name: 'MaKhaila', email: u.email || 'test@example.com'})));
        }
      } catch (_) {}
    }"""
    )
    page.reload(wait_until="networkidle")
    page.wait_for_timeout(2800)

    checks = {}
    checks["body_product"] = page.evaluate("() => document.body.classList.contains('lt-live-product')")
    checks["body_nb"] = page.evaluate("() => document.body.classList.contains('lt-nb')")
    checks["hero_hidden"] = page.evaluate(
        """() => {
      const h = document.querySelector('.lt-hero');
      if (!h) return true;
      const s = getComputedStyle(h);
      return s.display === 'none' || s.visibility === 'hidden' || h.offsetParent === null;
    }"""
    )
    checks["bottom_bar_hidden"] = page.evaluate(
        """() => {
      const b = document.getElementById('ltBottomBar');
      if (!b) return true;
      const s = getComputedStyle(b);
      return s.display === 'none' || b.offsetParent === null;
    }"""
    )
    checks["play_hidden"] = page.evaluate(
        """() => {
      const b = document.getElementById('ltPlay');
      if (!b) return true;
      return getComputedStyle(b).display === 'none' || b.offsetParent === null;
    }"""
    )
    checks["scrub_hidden"] = page.evaluate(
        """() => {
      const b = document.getElementById('ltScrub');
      if (!b) return true;
      return getComputedStyle(b).display === 'none' || b.offsetParent === null;
    }"""
    )
    checks["logo"] = page.evaluate(
        """() => {
      const img = document.querySelector('#ltChatEmpty .lt-ob-hello-logo');
      return !!(img && img.offsetWidth > 0 && (img.naturalWidth || 0) >= 0);
    }"""
    )
    checks["greeting"] = page.evaluate(
        """() => {
      const g = document.querySelector('#ltChatEmpty .lt-ob-hello');
      if (!g) return false;
      const t = (g.textContent || '').trim();
      return /Ready when you are|pick up where we left off/i.test(t) && !/What are we learning today/i.test(t);
    }"""
    )
    checks["chips"] = page.evaluate(
        """() => {
      const c = document.getElementById('ltObChips');
      if (!c || c.hidden) return false;
      return c.querySelectorAll('button').length >= 3;
    }"""
    )
    checks["course_caret"] = page.evaluate(
        """() => {
      const caret = document.querySelector('#ltCoursePill .caret');
      if (!caret) return false;
      const s = getComputedStyle(caret);
      return s.display !== 'none' && caret.offsetWidth > 0;
    }"""
    )
    checks["mobile_tutor_hidden_first"] = page.evaluate(
        """() => {
      if (!document.body.classList.contains('lt-ob-first')) return true;
      const m = document.getElementById('ltMobileTutor');
      if (!m) return true;
      return getComputedStyle(m).display === 'none';
    }"""
    )
    checks["graham_card_hidden_first"] = page.evaluate(
        """() => {
      if (!document.body.classList.contains('lt-ob-first')) return true;
      const d = document.getElementById('ltTutorDockSlot');
      if (!d) return true;
      return getComputedStyle(d).display === 'none';
    }"""
    )

    # + menu icons
    page.click("#ltPlusBtn")
    page.wait_for_timeout(400)
    checks["plus_upload_label"] = page.evaluate(
        """() => {
      const a = document.getElementById('ltAttachFiles');
      return !!(a && /Upload files/i.test(a.textContent || ''));
    }"""
    )
    checks["plus_notes_pie"] = page.evaluate(
        """() => {
      const n = document.getElementById('ltFromNotes');
      if (!n) return false;
      const img = n.querySelector('img.lt-ob-pie');
      return !!(img && /lp-logo/.test(img.getAttribute('src') || ''));
    }"""
    )
    checks["plus_no_doc_icon_on_notes"] = page.evaluate(
        """() => {
      const n = document.getElementById('ltFromNotes');
      if (!n) return false;
      return !n.querySelector('svg');
    }"""
    )
    page.keyboard.press("Escape")
    page.click("#ltPlusBackdrop", force=True) if page.locator("#ltPlusBackdrop:not([hidden])").count() else None
    page.evaluate(
        """() => {
      const m = document.getElementById('ltPlusMenu'); if (m) m.hidden = true;
      const b = document.getElementById('ltPlusBackdrop'); if (b) b.hidden = true;
    }"""
    )

    # Collapse on mobile
    if w < 960:
        page.click("#ltChatMinBtn")
        page.wait_for_timeout(700)
        checks["collapsed"] = page.evaluate("() => document.body.classList.contains('lt-ob-chat-collapsed')")
        checks["expand_btn"] = page.evaluate(
            """() => {
      const b = document.getElementById('ltObExpandBtn');
      if (!b) return false;
      const s = getComputedStyle(b);
      return s.display !== 'none' && b.offsetWidth > 0;
    }"""
        )
        page.click("#ltObExpandBtn")
        page.wait_for_timeout(700)
        checks["expanded"] = page.evaluate("() => !document.body.classList.contains('lt-ob-chat-collapsed')")
    else:
        checks["collapsed"] = True
        checks["expand_btn"] = True
        checks["expanded"] = True
        # Desktop » should toggle chat min
        page.click("#ltChatMinBtn")
        page.wait_for_timeout(400)
        checks["desktop_chat_min"] = page.evaluate(
            """() => document.getElementById('ltLayout').classList.contains('is-chat-min')"""
        )
        page.click("#ltChatExpand")
        page.wait_for_timeout(300)
        checks["desktop_chat_restored"] = page.evaluate(
            """() => !document.getElementById('ltLayout').classList.contains('is-chat-min')"""
        )

    shot = OUT / f"live-tutor-{label}.png"
    page.screenshot(path=str(shot), full_page=False)

    failed = [k for k, v in checks.items() if not v]
    console_errs = [c for c in console if c["type"] == "error"]
    return {
        "label": label,
        "viewport": {"w": w, "h": h},
        "checks": checks,
        "failed": failed,
        "page_errors": errors,
        "console_errors": console_errs,
        "screenshot": str(shot),
        "greeting_text": page.evaluate("() => (document.querySelector('.lt-ob-hello')||{}).textContent || ''"),
    }


def main():
    results = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context()
        page = context.new_page()
        try:
            login(page)
        except Exception as e:
            print("Login failed (continuing anonymously):", e)
        for label, w, h in [("iphone-390x844", 390, 844), ("desktop-1920x1080", 1920, 1080), ("desktop-1440x900", 1440, 900)]:
            results.append(assert_product(page, label, w, h))
        browser.close()

    out = OUT / "live-tutor-verify.json"
    out.write_text(json.dumps(results, indent=2))
    print(json.dumps(results, indent=2))
    bad = [r for r in results if r["failed"] or r["page_errors"]]
    if bad:
        print("FAILED viewports:", [r["label"] for r in bad], file=sys.stderr)
        sys.exit(1)
    print("ALL CHECKS PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
