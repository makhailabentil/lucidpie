#!/usr/bin/env python3
"""
Drive /live-tutor in headless Chrome (signed-in session) and screenshot the board.

  python scripts/live_tutor_shots.py --base http://127.0.0.1:8765 --out shots/ \
      --sizes desktop,iphone --scenario greeting,fixtures,golden,interrupt,collapsed

On the live site pass --base https://lucidpie.com plus LT_EMAIL / LT_PASSWORD to log in
with a real account (real AI). Locally the dev server injects a signed-in user.
"""
from __future__ import annotations

import argparse
import json
import os
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

SIZES = {"desktop": (1440, 900), "iphone": (390, 844)}

GOLDEN_PROMPTS = [
    ("fractions", "Show 3/4 ÷ 1/2 with a visual model"),
    ("water_cycle", "Explain the water cycle"),
    ("parabola", "Graph y = x^2"),
    ("table", "Compare mitosis and meiosis in a table"),
    ("timeline", "Give me a timeline of the American Revolution"),
    ("molecule", "Draw a water molecule and explain its shape"),
    ("vignette", "A 58-year-old man has crushing chest pain, ST elevation in II, III, aVF and BP 84/50. Next step?"),
    ("plexus", "Trace the brachial plexus to the radial nerve"),
    ("bst", "Insert 5, 3, 8, 1, 4 into a binary search tree"),
    ("lewis", "Draw the Lewis structure of CO2"),
    ("pythagoras", "Prove the Pythagorean theorem with a right triangle"),
    ("incline", "Draw the forces on a block sliding down a 30° incline"),
    ("circuit", "Explain a series circuit with a 9 V battery and two resistors"),
    ("area", "Find the area under y = x^2 from 0 to 2"),
    ("neuron", "Label the parts of a neuron"),
    ("volcano", "Explain how a volcano erupts with a cross-section"),
]

FIXTURES = ["notebook", "quickcheck", "onboarding"]

# Real-image acceptance run (needs the image API key on the server): the two reference boards + hard topics.
HARD_PROMPTS = [
    ("cells", "Plant vs animal cell"),
    ("subduction", "Subduction and volcano"),
    ("nephron", "Explain the kidney nephron"),
    ("dijkstra", "Trace Dijkstra's algorithm on a small weighted graph"),
    ("history", "What happened at the signing of the Declaration of Independence?"),
    ("eye", "How does the human eye focus light?"),
]

SIGNED_IN = """() => {
  if (!localStorage.getItem('token')) {
    localStorage.setItem('token', 'dev.' + btoa(JSON.stringify({sub:'dev-user'})) + '.sig');
    localStorage.setItem('user', JSON.stringify({id:'dev-user', name:'MaKhaila', email:'dev@example.com'}));
  }
}"""


def board_info(page):
    return page.evaluate(
        """() => {
      const c = document.getElementById('ltCanvas');
      const caption = document.getElementById('ltCaption');
      const chat = document.getElementById('ltChat');
      return {
        caption: caption ? caption.textContent.trim() : null,
        chatRows: chat ? chat.querySelectorAll('.lt-msg, .lt-chat-row, [data-role]').length : 0,
        canvasH: c ? c.height : 0,
        dots: document.querySelectorAll('.lt-nb-dots button, .lt-nb-dot').length,
      };
    }"""
    )


def wait_idle(page, timeout=40, stream_only=False):
    """Wait until the stream is done and (unless stream_only) the pen has finished."""
    t0 = time.time()
    while time.time() - t0 < timeout:
        done = page.evaluate(
            """(streamOnly) => {
          const S = window.LucidLiveTutor && window.LucidLiveTutor._demo ? window.LucidLiveTutor._demo.state : null;
          const e = S && S.engine;
          if (!e || !e.getState || !e.getScript) return false;
          const st = e.getState(), sc = e.getScript();
          if (streamOnly) return !S.streaming && sc && sc.steps.length > 1;
          return !S.streaming && st && sc && sc.steps.length > 0 && st.t >= sc.total - 0.05;
        }""",
            stream_only,
        )
        if done:
            return True
        page.wait_for_timeout(400)
    return False


def finish_pen(page):
    page.evaluate(
        """() => {
      const S = window.LucidLiveTutor && window.LucidLiveTutor._demo ? window.LucidLiveTutor._demo.state : null;
      if (S && S.engine && S.engine.scrub) S.engine.scrub(1);
    }"""
    )


def shoot_pages(page, stem):
    """Scroll the notebook to each page and screenshot the board (one PNG per page)."""
    n = page.evaluate(
        """() => { const S = window.LucidLiveTutor._demo.state; const sc = S.engine && S.engine.getScript(); return sc ? sc.pages : 1; }"""
    )
    stage = page.query_selector("#ltBoardStage") or page.query_selector("#ltCanvasWrap")
    for p in range(n):
        page.evaluate(
            """(p) => { const w = document.getElementById('ltCanvasWrap'); const c = document.getElementById('ltCanvas');
                 w.scrollTop = p * c.clientWidth * 720 / 1200; }""",
            p,
        )
        page.wait_for_timeout(700)  # let any smooth page scroll finish, then pin the page top
        page.evaluate("(p) => { const w = document.getElementById('ltCanvasWrap'); const c = document.getElementById('ltCanvas'); w.scrollTop = p * c.clientWidth * 720 / 1200; }", p)
        page.wait_for_timeout(250)
        stage.screenshot(path=f"{stem}-p{p + 1}.png")
    return n


def login_live(page, base):
    email, pw = os.environ.get("LT_EMAIL"), os.environ.get("LT_PASSWORD")
    if not (email and pw):
        raise SystemExit("LT_EMAIL / LT_PASSWORD required for a live-site run")
    page.goto(base + "/login", wait_until="networkidle")
    page.fill('input[type="email"], #email', email)
    page.fill('input[type="password"], #password', pw)
    page.click('button[type="submit"]')
    page.wait_for_timeout(2500)


def ask(page, q):
    page.fill("#ltQuestion", q)
    page.dispatch_event("#ltQuestion", "input")
    page.click("#ltSend")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8765")
    ap.add_argument("--out", default="shots")
    ap.add_argument("--sizes", default="desktop,iphone")
    ap.add_argument("--scenario", default="greeting,fixtures,golden,interrupt,collapsed")
    ap.add_argument("--finish", action="store_true", help="jump the pen to the end before the shot")
    ap.add_argument("--only", default="", help="comma list of golden prompt names")
    ap.add_argument("--hard", action="store_true", help="use the real-image acceptance prompts (desktop + 390px dark mode)")
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    scen = set(args.scenario.split(","))
    global GOLDEN_PROMPTS
    if args.hard:
        GOLDEN_PROMPTS = HARD_PROMPTS
        args.sizes = "desktop,iphone-dark"
    live = not args.base.startswith("http://127.0.0.1")
    report = {}
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.environ.get("CHROME", "/usr/bin/google-chrome"), args=["--autoplay-policy=no-user-gesture-required"])
        for size in args.sizes.split(","):
            dark = size.endswith("-dark")
            w, h = SIZES[size.replace("-dark", "")]
            phone = size.startswith("iphone")
            ctx = browser.new_context(viewport={"width": w, "height": h}, device_scale_factor=2 if phone else 1, is_mobile=phone, has_touch=phone,
                                      color_scheme="dark" if dark else "light")
            page = ctx.new_page()
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            if live:
                login_live(page, args.base)
            else:
                page.goto(args.base + "/live-tutor", wait_until="domcontentloaded")
                page.evaluate(SIGNED_IN)

            if "fixtures" in scen:
                for fx in FIXTURES:
                    page.goto(f"{args.base}/live-tutor?fixture={fx}", wait_until="networkidle")
                    page.wait_for_timeout(9000)
                    page.screenshot(path=str(out / f"{size}-fixture-{fx}.png"))

            if "greeting" in scen:
                t0 = time.time()
                page.goto(args.base + "/live-tutor", wait_until="domcontentloaded")
                page.wait_for_timeout(1500)
                page.screenshot(path=str(out / f"{size}-greeting-1500ms.png"))
                page.wait_for_timeout(3500)
                page.screenshot(path=str(out / f"{size}-greeting-5s.png"))
                report[f"{size}-greeting"] = dict(board_info(page), t=round(time.time() - t0, 1))

            if "golden" in scen:
                for name, q in GOLDEN_PROMPTS:
                    if args.only and name not in args.only.split(","):
                        continue
                    # Fresh signed-in session per prompt so lessons never chain together.
                    gctx = browser.new_context(viewport={"width": w, "height": h}, device_scale_factor=2 if phone else 1, is_mobile=phone, has_touch=phone,
                                               color_scheme="dark" if dark else "light")
                    gp = gctx.new_page()
                    gp.on("pageerror", lambda e: errors.append(str(e)))
                    if live:
                        login_live(gp, args.base)
                    else:
                        gp.goto(args.base + "/__reset")  # dev server: start from an empty account
                        gp.goto(args.base + "/live-tutor", wait_until="domcontentloaded")
                        gp.evaluate(SIGNED_IN)
                    gp.goto(args.base + "/live-tutor", wait_until="domcontentloaded")
                    gp.wait_for_timeout(2500)
                    ask(gp, q)
                    ok = wait_idle(gp, 120 if live else 45, stream_only=args.finish)
                    if args.finish:
                        finish_pen(gp)
                        gp.wait_for_timeout(800)
                    gp.screenshot(path=str(out / f"{size}-real-{name}.png"))
                    pages = shoot_pages(gp, out / f"{size}-real-{name}")
                    report[f"{size}-{name}"] = dict(board_info(gp), finished=ok, pages=pages)
                    gctx.close()

            if "interrupt" in scen:
                page.goto(args.base + "/live-tutor", wait_until="domcontentloaded")
                page.wait_for_timeout(2500)
                ask(page, GOLDEN_PROMPTS[1][1])
                page.wait_for_timeout(3500)
                ask(page, GOLDEN_PROMPTS[2][1])
                page.wait_for_timeout(1200)
                page.screenshot(path=str(out / f"{size}-interrupt-1s.png"))
                wait_idle(page, 60)
                page.screenshot(path=str(out / f"{size}-interrupt-done.png"))
                report[f"{size}-interrupt"] = board_info(page)

            if "collapsed" in scen:
                page.goto(args.base + "/live-tutor", wait_until="domcontentloaded")
                page.wait_for_timeout(2500)
                btn = page.query_selector("#ltChatMinBtn")
                if btn and btn.is_visible():
                    btn.click()
                    page.wait_for_timeout(600)
                ask_box = page.query_selector("#ltQuestion")
                if ask_box and ask_box.is_visible():
                    ask(page, GOLDEN_PROMPTS[0][1])
                    wait_idle(page, 45)
                page.screenshot(path=str(out / f"{size}-collapsed.png"))

            report[f"{size}-errors"] = errors[:10]
            ctx.close()
        browser.close()
    (out / "report.json").write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
