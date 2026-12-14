#!/usr/bin/env python3
"""Headless check: focused Live Tutor composer docks to a simulated iOS keyboard."""
from __future__ import annotations

import json
import os
import sys
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = os.environ.get("BASE_URL", "http://127.0.0.1:8000").rstrip("/")
OUT = Path(os.environ.get("OUT_DIR", "/opt/cursor/artifacts/lt-ios-composer"))
OUT.mkdir(parents=True, exist_ok=True)


def signup_token() -> str:
    email = f"iosgap_{time.time_ns()}@example.com"
    req = urllib.request.Request(
        f"{BASE}/api/auth/signup",
        data=json.dumps({"email": email, "password": "TestPass123!", "name": "iOS Gap"}).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=20) as res:
        return json.load(res)["token"]


def main() -> int:
    token = signup_token()
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            viewport={"width": 390, "height": 844},
            device_scale_factor=2,
            is_mobile=True,
            has_touch=True,
            user_agent=(
                "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
                "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 "
                "Mobile/15E148 Safari/604.1"
            ),
        )
        page = context.new_page()
        page.add_init_script(f"localStorage.setItem('token', {json.dumps(token)});")
        page.goto(f"{BASE}/live-tutor?cb={time.time_ns()}", wait_until="networkidle")
        page.wait_for_timeout(800)

        # Simulate iOS keyboard: shrink visualViewport and leave a large inset.
        page.evaluate(
            """() => {
              const kb = 336;
              const vvH = Math.max(200, window.innerHeight - kb);
              const fake = {
                width: window.innerWidth,
                height: vvH,
                offsetTop: 0,
                offsetLeft: 0,
                scale: 1,
                addEventListener: (type, fn) => window.__ltVvHandlers.push([type, fn]),
                removeEventListener: () => {},
              };
              window.__ltVvHandlers = [];
              Object.defineProperty(window, 'visualViewport', { configurable: true, get: () => fake });
            }"""
        )
        page.reload(wait_until="networkidle")
        page.wait_for_timeout(900)
        # Re-install fake VV after reload and notify listeners once focused.
        page.evaluate(
            """() => {
              const kb = 336;
              const vvH = Math.max(200, window.innerHeight - kb);
              const listeners = [];
              const fake = {
                width: window.innerWidth,
                height: vvH,
                offsetTop: 0,
                offsetLeft: 0,
                scale: 1,
                addEventListener: (type, fn) => listeners.push(fn),
                removeEventListener: () => {},
                _fire: () => listeners.forEach((fn) => { try { fn(); } catch (e) {} }),
              };
              Object.defineProperty(window, 'visualViewport', { configurable: true, get: () => fake });
              window.__ltFakeVv = fake;
            }"""
        )
        page.locator("#ltQuestion").click()
        page.wait_for_timeout(100)
        page.evaluate("() => { if (window.__ltFakeVv) window.__ltFakeVv._fire(); }")
        page.wait_for_timeout(700)

        metrics = page.evaluate(
            """() => {
              const panel = document.getElementById('ltChatPanel');
              const composer = document.getElementById('ltComposer');
              const kbOn = document.body.classList.contains('lt-ob-kb');
              const cs = panel ? getComputedStyle(panel) : null;
              const pr = panel ? panel.getBoundingClientRect() : null;
              const cr = composer ? composer.getBoundingClientRect() : null;
              const vv = window.visualViewport;
              const inset = getComputedStyle(document.documentElement).getPropertyValue('--lt-kb-inset').trim();
              return {
                kbOn,
                position: cs && cs.position,
                bottom: cs && cs.bottom,
                inset,
                panelTop: pr && pr.top,
                panelBottom: pr && pr.bottom,
                composerBottom: cr && cr.bottom,
                vvHeight: vv && vv.height,
                innerHeight: window.innerHeight,
                gapUnderComposer: cr ? (window.innerHeight - cr.bottom) : null,
              };
            }"""
        )
        page.screenshot(path=str(OUT / "composer-kb-focus.png"), full_page=False)
        (OUT / "metrics.json").write_text(json.dumps(metrics, indent=2))
        browser.close()

    print(json.dumps(metrics, indent=2))
    if not metrics.get("kbOn"):
        print("FAIL: lt-ob-kb not set on focus", file=sys.stderr)
        return 1
    if metrics.get("position") != "fixed":
        print("FAIL: chat panel not position:fixed while keyboard open", file=sys.stderr)
        return 1
    # Composer bottom should sit near the simulated keyboard top (vv bottom), not mid-screen.
    gap = metrics.get("gapUnderComposer")
    vv_h = metrics.get("vvHeight") or 0
    # With fake VV, keyboard covers innerHeight - vvHeight. Composer should sit at ~vvHeight.
    if gap is None or gap < 200:
        print("FAIL: expected large keyboard inset under composer (simulated)", file=sys.stderr)
        return 1
    # Critical: no huge dead band BETWEEN composer bottom and keyboard top.
    # composerBottom should be ≈ vvHeight (within ~40px).
    composer_bottom = metrics.get("composerBottom") or 0
    if abs(composer_bottom - vv_h) > 48:
        print(
            f"FAIL: composerBottom {composer_bottom} not docked to vvHeight {vv_h}",
            file=sys.stderr,
        )
        return 1
    print("PASS: composer docked to simulated keyboard")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
