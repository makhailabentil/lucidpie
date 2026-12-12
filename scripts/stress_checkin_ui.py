#!/usr/bin/env python3
"""Student-style stress tests for Live Tutor check-ins (desktop + 390 dark)."""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
ART = Path("/opt/cursor/artifacts")
ART.mkdir(parents=True, exist_ok=True)

BASE = "http://127.0.0.1:8000"
TOKEN = Path("/tmp/lt_token.txt").read_text().strip()
USER = {
    "email": "bentilintelligentsystems@gmail.com",
    "name": "Developer Test",
    "user_id": "EK0KNeh1wxqawECZeVIHuw",
}

TOPICS = [
    "Explain how an RLC bandpass filter works",
    "Why is merge sort O(n log n)?",
    "Sketch a neuron and explain signal flow",
    "Bayes theorem with a medical false-positive example",
    "Draw the Lewis structure for water and explain polarity",
]

REPORT: list[str] = []
FAILURES: list[str] = []


def log(msg: str) -> None:
    print(msg, flush=True)
    REPORT.append(msg)


def fail(msg: str) -> None:
    FAILURES.append(msg)
    log("FAIL: " + msg)


def inject_auth(page) -> None:
    page.evaluate(
        """([token, user]) => {
            localStorage.setItem('token', token);
            localStorage.setItem('user', JSON.stringify(user));
        }""",
        [TOKEN, USER],
    )


def wait_checkin(page, timeout_ms: int = 45000):
    panel = page.locator("#ltCheckIn")
    panel.wait_for(state="visible", timeout=timeout_ms)
    skip = page.locator("#ltCheckInSkip")
    skip.wait_for(state="visible", timeout=5000)
    text = skip.inner_text().strip()
    if text != "Skip — just keep teaching":
        fail(f"Skip button text was {text!r}")
    prompt = page.locator("#ltCheckInPrompt").inner_text().strip()
    if not prompt:
        fail("Check-in prompt empty")
    body = page.content().lower()
    if "socratic" in body or "stochastic" in body:
        fail("Jargon found on page while check-in visible")
    return prompt


def enable_dark(page) -> None:
    page.evaluate(
        """() => {
            document.body.classList.add('dark-mode');
            document.documentElement.classList.add('dark-mode');
            try { localStorage.setItem('lucidpie-dark-mode', 'true'); } catch (e) {}
            document.body.classList.add('dark-mode');
        }"""
    )


def shot(page, name: str) -> Path:
    path = ART / name
    page.screenshot(path=str(path), full_page=True)
    log(f"SHOT {path}")
    return path


def test_fixture_answer(page, prefix: str) -> None:
    page.goto(f"{BASE}/live-tutor?fixture=checkin", wait_until="networkidle")
    inject_auth(page)
    page.goto(f"{BASE}/live-tutor?fixture=checkin", wait_until="networkidle")
    if "dark" in prefix:
        enable_dark(page)
        page.wait_for_timeout(200)
    prompt = wait_checkin(page, timeout_ms=60000)
    log(f"{prefix} check-in prompt: {prompt[:80]}")
    if "first move" not in prompt.lower() and "predict" not in prompt.lower():
        fail(f"{prefix} expected first check-in prompt, got: {prompt!r}")
    shot(page, f"{prefix}-checkin-visible.png")
    choice = page.locator("#ltCheckInChoices .lt-checkin-choice").first
    choice.click()
    page.wait_for_timeout(900)
    # panel should hide after feedback beat
    page.locator("#ltCheckIn").wait_for(state="hidden", timeout=8000)
    shot(page, f"{prefix}-after-answer.png")
    log(f"PASS {prefix} answer path")


def test_fixture_skip(page, prefix: str) -> None:
    page.goto(f"{BASE}/live-tutor?fixture=checkin", wait_until="networkidle")
    inject_auth(page)
    page.goto(f"{BASE}/live-tutor?fixture=checkin", wait_until="networkidle")
    if "dark" in prefix:
        enable_dark(page)
        page.wait_for_timeout(200)
    prompt = wait_checkin(page, timeout_ms=60000)
    if "first move" not in prompt.lower() and "predict" not in prompt.lower():
        fail(f"{prefix} skip path expected first check-in, got: {prompt!r}")
    page.locator("#ltCheckInSkip").click()
    page.locator("#ltCheckIn").wait_for(state="hidden", timeout=5000)
    page.wait_for_timeout(1200)
    shot(page, f"{prefix}-after-skip.png")
    # Second check-in should appear after Page 2 writing
    try:
        prompt2 = wait_checkin(page, timeout_ms=45000)
        log(f"{prefix} second check-in: {prompt2[:80]}")
        page.locator("#ltCheckInSkip").click()
        page.locator("#ltCheckIn").wait_for(state="hidden", timeout=5000)
        shot(page, f"{prefix}-after-second-skip.png")
        log(f"{prefix} second check-in skipped")
    except Exception as e:
        fail(f"{prefix} expected second check-in after skip: {e}")
    nav = page.locator("#ltPageNav")
    if nav.is_visible():
        # Both page buttons should be present on narrow screens
        p1 = page.locator('#ltPageNav [data-page="0"]')
        p2 = page.locator('#ltPageNav [data-page="1"]')
        if not p1.is_visible() or not p2.is_visible():
            fail(f"{prefix} page nav buttons not both visible")
        shot(page, f"{prefix}-page-nav.png")
        log(f"{prefix} page nav visible")
    log(f"PASS {prefix} skip path")


def test_topics(page) -> None:
    page.goto(f"{BASE}/live-tutor", wait_until="networkidle")
    inject_auth(page)
    page.goto(f"{BASE}/live-tutor", wait_until="networkidle")
    # prefer Fast speed
    fast = page.locator('button[data-group="speed"][data-value="fast"]')
    if fast.count():
        fast.click()
    for i, topic in enumerate(TOPICS, 1):
        log(f"TOPIC {i}: {topic}")
        page.fill("#ltQuestion", topic)
        # Fresh page each topic
        fresh = page.locator("#ltFreshPage")
        if fresh.count() and not fresh.is_checked():
            fresh.check()
        page.locator("#ltAskForm button[type=submit]").click()
        # Stream finishes quickly (fallback); keep waiting through handwriting for check-in
        deadline = time.time() + 90
        saw_checkin = False
        while time.time() < deadline:
            if page.locator("#ltCheckIn").is_visible():
                saw_checkin = True
                skip_text = page.locator("#ltCheckInSkip").inner_text().strip()
                if skip_text != "Skip — just keep teaching":
                    fail(f"Topic {i} bad skip label: {skip_text!r}")
                shot(page, f"topic-{i}-checkin.png")
                page.locator("#ltCheckInSkip").click()
                page.locator("#ltCheckIn").wait_for(state="hidden", timeout=5000)
                page.wait_for_timeout(500)
                break
            page.wait_for_timeout(400)
        if not saw_checkin:
            fail(f"Topic {i} never showed a check-in within timeout")
        shot(page, f"topic-{i}-board.png")
        log(f"TOPIC {i} checkin={saw_checkin} status={page.locator('#ltStatus').inner_text()[:80]}")
        if page.locator("#ltClear").count():
            page.locator("#ltClear").click()
            page.wait_for_timeout(300)


def test_lucidnotes(page) -> None:
    page.goto(f"{BASE}/lucidnotes", wait_until="networkidle")
    inject_auth(page)
    page.goto(f"{BASE}/lucidnotes", wait_until="networkidle")
    body = page.content().lower()
    if "socratic" in body or "stochastic" in body:
        fail("Jargon on LucidNotes page")
    shot(page, "lucidnotes-spot.png")
    log("PASS LucidNotes spot check")


def main() -> int:
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        # Desktop
        context = browser.new_context(viewport={"width": 1280, "height": 800})
        page = context.new_page()
        page.on("pageerror", lambda err: log(f"PAGEERROR {err}"))
        try:
            test_fixture_answer(page, "desktop")
            test_fixture_skip(page, "desktop")
            test_topics(page)
            test_lucidnotes(page)
        except Exception as e:
            fail(f"desktop suite crashed: {e}")
            try:
                shot(page, "desktop-crash.png")
            except Exception:
                pass
        context.close()

        # iPhone 390 dark
        context = browser.new_context(
            viewport={"width": 390, "height": 844},
            is_mobile=True,
            has_touch=True,
            device_scale_factor=2,
            color_scheme="dark",
        )
        page = context.new_page()
        page.on("pageerror", lambda err: log(f"PAGEERROR {err}"))
        # Record skip path
        page.goto(f"{BASE}/live-tutor?fixture=checkin", wait_until="networkidle")
        inject_auth(page)
        try:
            page.goto(f"{BASE}/live-tutor?fixture=checkin", wait_until="networkidle")
            enable_dark(page)
            # video via context - recreate with record
        except Exception:
            pass
        context.close()

        context = browser.new_context(
            viewport={"width": 390, "height": 844},
            is_mobile=True,
            has_touch=True,
            device_scale_factor=2,
            color_scheme="dark",
            record_video_dir=str(ART),
            record_video_size={"width": 390, "height": 844},
        )
        page = context.new_page()
        try:
            test_fixture_answer(page, "iphone390-dark")
            test_fixture_skip(page, "iphone390-dark")
        except Exception as e:
            fail(f"iphone suite crashed: {e}")
            try:
                shot(page, "iphone390-dark-crash.png")
            except Exception:
                pass
        video_path = page.video.path() if page.video else None
        context.close()
        if video_path:
            dest = ART / "iphone390-dark-checkin-demo.webm"
            Path(video_path).rename(dest)
            log(f"VIDEO {dest}")
        browser.close()

    summary = ART / "stress-checkin-report.json"
    summary.write_text(
        json.dumps({"failures": FAILURES, "log": REPORT}, indent=2),
        encoding="utf-8",
    )
    log(f"REPORT {summary}")
    if FAILURES:
        log(f"{len(FAILURES)} failure(s)")
        return 1
    log("ALL PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
