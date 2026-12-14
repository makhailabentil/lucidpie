#!/usr/bin/env python3
"""True user stress tests for Live Tutor composer on iPhone + desktop."""
from __future__ import annotations

import json
import os
import sys
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = os.environ.get("BASE_URL", "http://127.0.0.1:8000").rstrip("/")
OUT = Path(os.environ.get("OUT_DIR", "/opt/cursor/artifacts/lt-composer-stress"))
OUT.mkdir(parents=True, exist_ok=True)

FAILS: list[str] = []
PASSES: list[str] = []


def signup_token() -> str:
    email = f"stress_{time.time_ns()}@example.com"
    req = urllib.request.Request(
        f"{BASE}/api/auth/signup",
        data=json.dumps({"email": email, "password": "TestPass123!", "name": "Stress"}).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=20) as res:
        return json.load(res)["token"]


FAKE_VV_INIT = """
(() => {
  const listeners = [];
  const fake = {
    width: window.innerWidth || 390,
    height: window.innerHeight || 844,
    offsetTop: 0,
    offsetLeft: 0,
    scale: 1,
    addEventListener: (_t, fn) => { if (typeof fn === 'function') listeners.push(fn); },
    removeEventListener: () => {},
    _set: (h, ot) => {
      fake.height = h;
      fake.offsetTop = ot || 0;
      fake.width = window.innerWidth || fake.width;
      listeners.slice().forEach((fn) => { try { fn(); } catch (e) {} });
    },
    _fire: () => listeners.slice().forEach((fn) => { try { fn(); } catch (e) {} }),
  };
  Object.defineProperty(window, 'visualViewport', {
    configurable: true,
    get: () => fake,
  });
  window.__ltFakeVv = fake;
})();
"""


def set_vv(page, *, kb: float = 336, offset_top: float = 0):
    page.evaluate(
        """({ kb, offsetTop }) => {
          if (!window.__ltFakeVv) return;
          const h = Math.max(160, window.innerHeight - kb);
          window.__ltFakeVv._set(h, offsetTop || 0);
        }""",
        {"kb": kb, "offsetTop": offset_top},
    )


def metrics(page) -> dict:
    return page.evaluate(
        """() => {
          const panel = document.getElementById('ltChatPanel');
          const composer = document.getElementById('ltComposer');
          const ta = document.getElementById('ltQuestion');
          const cs = panel ? getComputedStyle(panel) : null;
          const pr = panel ? panel.getBoundingClientRect() : null;
          const cr = composer ? composer.getBoundingClientRect() : null;
          const vv = window.visualViewport;
          return {
            kbOn: document.body.classList.contains('lt-ob-kb'),
            collapsed: document.body.classList.contains('lt-ob-chat-collapsed'),
            position: cs && cs.position,
            bottom: cs && cs.bottom,
            inset: getComputedStyle(document.documentElement).getPropertyValue('--lt-kb-inset').trim(),
            panelTop: pr && Math.round(pr.top),
            panelBottom: pr && Math.round(pr.bottom),
            composerTop: cr && Math.round(cr.top),
            composerBottom: cr && Math.round(cr.bottom),
            vvHeight: vv && Math.round(vv.height),
            vvOffsetTop: vv && Math.round(vv.offsetTop),
            innerHeight: window.innerHeight,
            scrollY: Math.round(window.scrollY),
            focused: document.activeElement && document.activeElement.id,
            placeholder: ta && ta.placeholder,
            value: ta && ta.value,
          };
        }"""
    )


def check(name: str, ok: bool, detail: str = "") -> None:
    msg = f"{name}: {detail}" if detail else name
    if ok:
        PASSES.append(msg)
        print("PASS", msg)
    else:
        FAILS.append(msg)
        print("FAIL", msg, file=sys.stderr)


def assert_docked(m: dict, label: str, tol: float = 56) -> None:
    """Composer bottom should sit on the visualViewport bottom (keyboard top)."""
    cb = m.get("composerBottom")
    vv = m.get("vvHeight")
    ot = m.get("vvOffsetTop") or 0
    target = (vv or 0) + ot
    ok = (
        m.get("kbOn")
        and m.get("position") == "fixed"
        and cb is not None
        and vv is not None
        and abs(cb - target) <= tol
    )
    check(
        label,
        ok,
        f"kbOn={m.get('kbOn')} pos={m.get('position')} composerBottom={cb} target={target} inset={m.get('inset')}",
    )


def open_live_tutor(page, token: str, tag: str):
    page.add_init_script(f"localStorage.setItem('token', {json.dumps(token)});")
    page.goto(f"{BASE}/live-tutor?cb={time.time_ns()}", wait_until="networkidle")
    page.wait_for_timeout(900)
    page.screenshot(path=str(OUT / f"{tag}-00-open.png"))


def iphone_suite(browser, token: str) -> None:
    context = browser.new_context(
        viewport={"width": 390, "height": 844},
        device_scale_factor=3,
        is_mobile=True,
        has_touch=True,
        user_agent=(
            "Mozilla/5.0 (iPhone; CPU iPhone OS 17_2 like Mac OS X) "
            "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.2 "
            "Mobile/15E148 Safari/604.1"
        ),
    )
    # Fake VV must exist before product JS binds listeners.
    context.add_init_script(FAKE_VV_INIT)
    page = context.new_page()
    open_live_tutor(page, token, "iphone")
    check("iphone-fake-vv-ready", page.evaluate("() => !!window.__ltFakeVv"))

    ta = page.locator("#ltQuestion")

    # 1) Focus + keyboard up → docked.
    ta.tap()
    set_vv(page, kb=336)
    page.wait_for_timeout(500)
    m1 = metrics(page)
    check("iphone-focus-sets-kb-class", m1.get("kbOn") is True, str(m1.get("kbOn")))
    assert_docked(m1, "iphone-dock-kb-336")
    page.screenshot(path=str(OUT / "iphone-02-kb336.png"))

    # 2) Grow/shrink keyboard (dictation bar / predictive text).
    set_vv(page, kb=400)
    page.wait_for_timeout(350)
    assert_docked(metrics(page), "iphone-dock-kb-400")
    page.screenshot(path=str(OUT / "iphone-03-kb400.png"))

    set_vv(page, kb=280)
    page.wait_for_timeout(350)
    assert_docked(metrics(page), "iphone-dock-kb-280")

    # 3) Safari chrome scroll: offsetTop moves while keyboard up.
    set_vv(page, kb=336, offset_top=48)
    page.wait_for_timeout(350)
    assert_docked(metrics(page), "iphone-dock-offsetTop-48", tol=64)
    page.screenshot(path=str(OUT / "iphone-04-offset48.png"))

    # 4) Type while keyboard up.
    set_vv(page, kb=336)
    ta.fill("Explain neurons with a diagram please")
    page.wait_for_timeout(200)
    page.evaluate("() => window.__ltFakeVv && window.__ltFakeVv._fire()")
    page.wait_for_timeout(250)
    m5 = metrics(page)
    assert_docked(m5, "iphone-dock-while-typing")
    check("iphone-typed-value", "neurons" in (m5.get("value") or ""), m5.get("value") or "")

    # 5) Blur should clear kb class and unfix panel.
    page.evaluate("() => document.getElementById('ltQuestion').blur()")
    page.wait_for_timeout(400)
    m6 = metrics(page)
    check("iphone-blur-clears-kb", m6.get("kbOn") is False, str(m6.get("kbOn")))
    check(
        "iphone-blur-unfixes-or-static",
        m6.get("position") != "fixed" or not m6.get("kbOn"),
        f"pos={m6.get('position')} kbOn={m6.get('kbOn')} bottom={m6.get('bottom')}",
    )
    page.screenshot(path=str(OUT / "iphone-05-blur.png"))

    # 6) Rapid focus thrash.
    for _ in range(5):
        ta.tap()
        set_vv(page, kb=336)
        page.wait_for_timeout(100)
        page.evaluate("() => document.getElementById('ltQuestion').blur()")
        page.wait_for_timeout(100)
    ta.tap()
    set_vv(page, kb=336)
    page.wait_for_timeout(400)
    assert_docked(metrics(page), "iphone-dock-after-focus-thrash")
    page.screenshot(path=str(OUT / "iphone-06-thrash.png"))

    # 7) Collapse chat (») then focus again.
    # Product phone boots board-first (already collapsed) — expand first if needed.
    page.evaluate("() => document.getElementById('ltQuestion').blur()")
    page.wait_for_timeout(200)
    if metrics(page).get("collapsed"):
        expand0 = page.locator("#ltObExpandBtn")
        if expand0.count():
            expand0.tap(force=True)
            page.wait_for_timeout(450)
    btn = page.locator("#ltChatMinBtn")
    if btn.count():
        btn.tap(force=True)
        page.wait_for_timeout(500)
        m8 = metrics(page)
        check("iphone-collapsed", m8.get("collapsed") is True, str(m8.get("collapsed")))
        ta.tap()
        set_vv(page, kb=336)
        page.wait_for_timeout(450)
        assert_docked(metrics(page), "iphone-dock-collapsed")
        page.screenshot(path=str(OUT / "iphone-07-collapsed-kb.png"))
        expand = page.locator("#ltObExpandBtn")
        if expand.count() and expand.is_visible():
            page.evaluate("() => document.getElementById('ltQuestion').blur()")
            page.wait_for_timeout(150)
            expand.tap(force=True)
            page.wait_for_timeout(400)

    # 8) Rotate to landscape with keyboard up.
    page.set_viewport_size({"width": 844, "height": 390})
    page.wait_for_timeout(300)
    ta.tap()
    set_vv(page, kb=220)
    page.wait_for_timeout(450)
    assert_docked(metrics(page), "iphone-landscape-dock", tol=72)
    page.screenshot(path=str(OUT / "iphone-08-landscape.png"))

    # Back to portrait
    page.set_viewport_size({"width": 390, "height": 844})
    page.wait_for_timeout(300)
    ta.tap()
    set_vv(page, kb=336)
    page.wait_for_timeout(400)
    assert_docked(metrics(page), "iphone-back-portrait-dock")

    # 9) Send curated ask, then refocus with keyboard.
    ta.fill("How do neurons work?")
    page.locator("#ltAskForm").evaluate("form => form.requestSubmit()")
    page.wait_for_timeout(2500)
    page.screenshot(path=str(OUT / "iphone-09-after-send.png"))
    ta.tap()
    set_vv(page, kb=336)
    page.wait_for_timeout(450)
    assert_docked(metrics(page), "iphone-dock-after-send")
    page.screenshot(path=str(OUT / "iphone-10-refocus-after-send.png"))

    # 10) Wait for Quick Check, then focus — composer must stay on-camera (QC hides while kb up).
    page.evaluate("() => document.getElementById('ltQuestion').blur()")
    page.wait_for_timeout(200)
    try:
        page.wait_for_selector("#ltQcx:not([hidden])", timeout=55000)
    except Exception:
        pass
    page.screenshot(path=str(OUT / "iphone-11-quickcheck.png"))
    qc_visible = page.evaluate(
        """() => {
          const q = document.getElementById('ltQcx');
          if (!q || q.hidden) return false;
          const r = q.getBoundingClientRect();
          return r.height > 20 && getComputedStyle(q).display !== 'none';
        }"""
    )
    check("iphone-quickcheck-appeared", qc_visible is True, f"visible={qc_visible}")
    ta.tap()
    set_vv(page, kb=336)
    page.wait_for_timeout(500)
    m_qc = metrics(page)
    assert_docked(m_qc, "iphone-dock-with-quickcheck", tol=64)
    composer_on_camera = page.evaluate(
        """() => {
          const cr = document.getElementById('ltComposer').getBoundingClientRect();
          const vv = window.visualViewport;
          const top = vv ? vv.offsetTop : 0;
          const bot = top + (vv ? vv.height : window.innerHeight);
          return cr.top >= top - 4 && cr.bottom <= bot + 8 && cr.height > 20;
        }"""
    )
    check("iphone-composer-visible-with-qc-kb", composer_on_camera is True, str(composer_on_camera))
    qc_hidden_while_kb = page.evaluate(
        """() => {
          const q = document.getElementById('ltQcx');
          if (!q) return true;
          return getComputedStyle(q).display === 'none';
        }"""
    )
    check("iphone-qc-hidden-while-kb", qc_hidden_while_kb is True, str(qc_hidden_while_kb))
    page.screenshot(path=str(OUT / "iphone-12-qc-kb-dock.png"))

    context.close()


def desktop_suite(browser, token: str) -> None:
    context = browser.new_context(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
    page = context.new_page()
    open_live_tutor(page, token, "desktop")

    # Focus should NOT pin fixed panel on desktop (desk branch skips kb dock).
    page.locator("#ltQuestion").click()
    page.wait_for_timeout(400)
    m0 = metrics(page)
    # On desktop, initCollapse returns early — lt-ob-kb may not set. Either way, no gap: panel not fixed mid-air.
    check(
        "desktop-focus-no-fixed-dock",
        m0.get("position") != "fixed" or not m0.get("kbOn"),
        f"pos={m0.get('position')} kbOn={m0.get('kbOn')}",
    )
    page.screenshot(path=str(OUT / "desktop-01-focus.png"))

    # Measure gap under composer to page bottom — should be small page chrome, not a keyboard band.
    gap = page.evaluate(
        """() => {
          const cr = document.getElementById('ltComposer').getBoundingClientRect();
          return Math.round(window.innerHeight - cr.bottom);
        }"""
    )
    check("desktop-composer-near-bottom", gap < 120, f"gap={gap}px")

    # Type + send neuron, ensure composer still usable.
    page.fill("#ltQuestion", "How do neurons work?")
    page.locator("#ltAskForm").evaluate("form => form.requestSubmit()")
    page.wait_for_timeout(3500)
    page.screenshot(path=str(OUT / "desktop-02-neuron.png"))

    # Toggle minimize/expand a few times, then leave chat EXPANDED for composer checks.
    for i in range(4):
        page.evaluate("() => { const b = document.getElementById('ltChatMinBtn'); if (b) b.click(); }")
        page.wait_for_timeout(350)
        page.screenshot(path=str(OUT / f"desktop-03-toggle-{i}.png"))
    # Ensure expanded (is-chat-min off).
    page.evaluate(
        """() => {
          const layout = document.querySelector('.lt-layout');
          if (layout && layout.classList.contains('is-chat-min')) {
            const b = document.getElementById('ltChatMinBtn');
            if (b) b.click();
          }
        }"""
    )
    page.wait_for_timeout(400)
    page.evaluate("() => { const q = document.getElementById('ltQuestion'); if (q) q.focus(); }")
    page.wait_for_timeout(250)
    gap2 = page.evaluate(
        """() => {
          const cr = document.getElementById('ltComposer').getBoundingClientRect();
          return Math.round(window.innerHeight - cr.bottom);
        }"""
    )
    check("desktop-composer-after-toggles", gap2 < 160, f"gap={gap2}px")

    # Plus menu open/close while focused.
    page.evaluate("() => { const b = document.getElementById('ltPlusBtn'); if (b) b.click(); }")
    page.wait_for_timeout(250)
    page.screenshot(path=str(OUT / "desktop-04-plus.png"))
    page.evaluate("() => { const b = document.getElementById('ltPlusBackdrop'); if (b) b.click(); }")
    page.wait_for_timeout(200)

    # Resize desktop narrower toward tablet, focus again.
    page.set_viewport_size({"width": 900, "height": 800})
    page.wait_for_timeout(400)
    page.locator("#ltQuestion").click()
    page.wait_for_timeout(300)
    gap3 = page.evaluate(
        """() => {
          const cr = document.getElementById('ltComposer').getBoundingClientRect();
          return Math.round(window.innerHeight - cr.bottom);
        }"""
    )
    check("desktop-narrow-composer-gap", gap3 < 180, f"gap={gap3}px")
    page.screenshot(path=str(OUT / "desktop-05-narrow.png"))

    context.close()


def main() -> int:
    token = signup_token()
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        print("=== iPhone stress ===")
        iphone_suite(browser, token)
        print("=== Desktop stress ===")
        desktop_suite(browser, token)
        browser.close()

    summary = {"passes": PASSES, "fails": FAILS, "pass_count": len(PASSES), "fail_count": len(FAILS)}
    (OUT / "summary.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps({"pass_count": len(PASSES), "fail_count": len(FAILS)}, indent=2))
    if FAILS:
        print("FAILURES:", file=sys.stderr)
        for f in FAILS:
            print(" -", f, file=sys.stderr)
        return 1
    print("ALL STRESS CHECKS PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
