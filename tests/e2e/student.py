"""A pretend student: drives the real LucidPie pages (phone and desktop) the way people use them, and records
what they would see (screenshots on a contact sheet) plus everything that went wrong (page errors, layout
problems measured from the board itself, overflowing UI, stuck lessons).

    python3 tests/e2e/fake_server.py --port 8777 &
    python3 tests/e2e/student.py --out /tmp/e2e/run1            # every flow, phone + desktop
    python3 tests/e2e/student.py --only reopen_old --sizes phone
"""

from __future__ import annotations

import argparse
import json
import os
import time
import urllib.request
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from playwright.sync_api import Page, sync_playwright

BASE = os.getenv("E2E_BASE", "http://127.0.0.1:8777")
SIZES = {"phone": dict(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True, device_scale_factor=2,
                       user_agent="Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1"),
         "desktop": dict(viewport={"width": 1440, "height": 900})}
LOGIN = ("localStorage.setItem('token','e2e.token');"
         "localStorage.setItem('user', JSON.stringify({email:'student@test.dev', name:'Test Student', user_id:'u-e2e'}));")

# Measured from the board's own record of where every word, box and stroke landed.
LAYOUT_JS = r"""() => {
  const LT = window.LucidLiveTutor, eng = LT && LT._demo && LT._demo.state.engine;
  if (!eng || !eng.getScript) return {none: true};
  const sc = eng.getScript(), HW = window.LucidHandwriting || {};
  const W = HW.W || 1200, PH = sc.pageHeight || HW.PAGE_H || 720, pitch = sc.pitch || 60;
  const cv = document.querySelector('#ltCanvas') || document.querySelector('canvas');
  const css = cv && cv.clientWidth ? cv.clientWidth / W : 1;
  const out = {overlaps: [], tiny: [], off_page: [], gaps: [], items: 0, pages: sc.pages || 1, css_scale: +css.toFixed(3)};
  const txt = (sc.layout || []).filter(b => (b.kind === 'label' || b.kind === 'line') && isFinite(b.x0) && isFinite(b.y0) && b.text && String(b.text).trim());
  out.items = txt.length;
  for (let i = 0; i < txt.length; i++) {
    const a = txt[i];
    const hpx = (a.y1 - a.y0) * css;
    if (a.kind === 'label' && hpx < 8.5) out.tiny.push([String(a.text).slice(0, 30), +hpx.toFixed(1)]);
    if (a.x1 > W + 2 || a.x0 < -2) out.off_page.push(String(a.text).slice(0, 30));
    if (Math.floor(a.y0 / PH) !== Math.floor((a.y1 - 1) / PH)) out.off_page.push('across page: ' + String(a.text).slice(0, 30));
    for (let j = i + 1; j < txt.length; j++) {
      const b = txt[j];
      const ix = Math.min(a.x1, b.x1) - Math.max(a.x0, b.x0), iy = Math.min(a.y1, b.y1) - Math.max(a.y0, b.y0);
      if (ix <= 0 || iy <= 0) continue;
      const small = Math.min((a.x1 - a.x0) * (a.y1 - a.y0), (b.x1 - b.x0) * (b.y1 - b.y0));
      if (small > 0 && (ix * iy) / small > 0.25) out.overlaps.push([String(a.text).slice(0, 24), String(b.text).slice(0, 24)]);
    }
  }
  // Big blank stretches inside a page (ink above and below, nothing between).
  const spans = (sc.strokes || []).map(s => { let y0 = 1e9, y1 = -1e9; for (const y of s.y) { if (y < y0) y0 = y; if (y > y1) y1 = y; } return [y0, y1]; })
    .filter(s => s[1] > s[0] - 1e8).sort((p, q) => p[0] - q[0]);
  let bottom = null;
  for (const [y0, y1] of spans) {
    if (bottom !== null && Math.floor(y0 / PH) === Math.floor(bottom / PH) && y0 - bottom > 3.2 * pitch)
      out.gaps.push({page: Math.floor(y0 / PH) + 1, px: Math.round(y0 - bottom), lines: +((y0 - bottom) / pitch).toFixed(1)});
    bottom = bottom === null ? y1 : Math.max(bottom, y1);
  }
  out.overlaps = out.overlaps.slice(0, 12); out.tiny = out.tiny.slice(0, 12);
  return out;
}"""

UI_JS = r"""() => {
  const vw = document.documentElement.clientWidth, bad = [];
  for (const e of document.querySelectorAll('button, a, p, span, h1, h2, h3, li, textarea, input, .lt-msg, [class*=card]')) {
    if (!e.offsetParent || e.closest('.lt-hid, .sr-only, .lt-nb-step, [aria-hidden=true], [hidden]')) continue;
    const cs = getComputedStyle(e);
    if (cs.visibility === 'hidden' || +cs.opacity === 0) continue;
    const r = e.getBoundingClientRect();
    // Partly cut off only: a closed drawer slid fully off screen is by design.
    if (r.width > 0 && r.right > 0 && r.left < vw && (r.right > vw + 2 || r.left < -2)) bad.push((e.innerText || e.getAttribute('aria-label') || e.className || e.tagName).toString().trim().slice(0, 40));
  }
  return {offscreen: [...new Set(bad)].slice(0, 10), scroll_x: document.documentElement.scrollWidth > vw + 2};
}"""


def _post(path: str, body: Dict[str, Any]) -> None:
    req = urllib.request.Request(BASE + path, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json"})
    urllib.request.urlopen(req).read()


def _get(path: str) -> Dict[str, Any]:
    return json.loads(urllib.request.urlopen(BASE + path).read())


class Student:
    def __init__(self, page: Page, outdir: Path, size: str, flow: str):
        self.p, self.out, self.size, self.flow = page, outdir, size, flow
        self.frames: List[Dict[str, Any]] = []
        self.errors: List[str] = []
        self.findings: List[str] = []
        self.t0 = time.time()
        page.on("pageerror", lambda e: self.errors.append("page error: " + str(e)[:300]))
        page.on("console", lambda m: m.type == "error" and "Failed to load resource" not in m.text and self.errors.append("console: " + m.text[:300]))

    # ------------------------------------------------------------ seeing
    def snap(self, label: str) -> None:
        k = len(self.frames)
        path = self.out / f"{self.size}_{self.flow}_{k:02d}.jpg"
        try:
            self.p.screenshot(path=str(path), type="jpeg", quality=70)
            self.frames.append({"path": str(path), "label": label, "t": round(time.time() - self.t0, 1)})
        except Exception as exc:  # noqa: BLE001
            self.errors.append(f"screenshot failed at {label}: {exc}")

    def watch(self, seconds: float, every: float = 3.0, label: str = "") -> None:
        end = time.time() + seconds
        while time.time() < end:
            self.p.wait_for_timeout(int(min(every, max(0.1, end - time.time())) * 1000))
            self.snap(label or "watching")

    def board(self) -> Dict[str, Any]:
        try:
            return self.p.evaluate("() => { const e = window.LucidLiveTutor._demo.state.engine; const s = e.getState(); "
                                   "return {playing: s.playing, t: s.t, total: s.total, steps: (s.steps||[]).length, pages: s.pages, "
                                   "streaming: !!window.LucidLiveTutor._demo.state.streaming, checkin: [...document.querySelectorAll('button.lt-qcx-choice:not(.lt-qcx-free-go), #ltCheckInChoices button')].some(b => b.offsetParent && !b.disabled)}; }")
        except Exception:  # noqa: BLE001
            return {}

    def check_layout(self, when: str) -> None:
        try:
            lay = self.p.evaluate(LAYOUT_JS)
        except Exception as exc:  # noqa: BLE001
            self.errors.append(f"layout check failed: {exc}")
            return
        if lay.get("none"):
            return
        for a, b in lay["overlaps"]:
            self.findings.append(f"[{when}] text overlaps: '{a}' / '{b}'")
        for t, h in lay["tiny"]:
            self.findings.append(f"[{when}] text too small to read ({h}px): '{t}'")
        for t in lay["off_page"]:
            self.findings.append(f"[{when}] off the page: '{t}'")
        for g in lay["gaps"]:
            self.findings.append(f"[{when}] blank gap of {g['lines']} lines on page {g['page']}")
        ui = self.p.evaluate(UI_JS)
        for t in ui["offscreen"]:
            self.findings.append(f"[{when}] off screen: '{t}'")
        if ui["scroll_x"]:
            self.findings.append(f"[{when}] page scrolls sideways")

    # ------------------------------------------------------------ doing
    def open(self, path: str = "/") -> None:
        self.p.goto(BASE + path)
        self.p.wait_for_selector("#ltQuestion", timeout=20000)
        self.p.wait_for_timeout(1500)
        self.snap("opened")

    def type_and_send(self, text: str, how: str = "enter") -> None:
        box = self.p.locator("#ltQuestion")
        box.click()
        box.fill(text)
        if how == "enter":
            box.press("Enter")
        else:
            self.p.locator("#ltSend").click()
        self.p.wait_for_timeout(300)
        if self.size == "phone" and self.p.evaluate("() => document.activeElement && document.activeElement.id === 'ltQuestion'"):
            self.findings.append("after sending, the phone keyboard stays up over the lesson (message box still focused)")
        self.snap(f"sent: {text[:28]}")

    def answer_check(self, right: bool = True) -> bool:
        btns = self.p.locator("button.lt-qcx-choice:not(.lt-qcx-free-go):visible, #ltCheckInChoices button:visible")
        if not btns.count():
            return False
        texts = [btns.nth(i).inner_text().strip() for i in range(btns.count())]
        ans = self.p.evaluate("() => { const s = window.LucidLiveTutor._demo.state; const st = (s.steps || []).slice().reverse()"
                              ".find(x => x && x.check_in && x.check_in.answer); return st ? String(st.check_in.answer).trim() : ''; }")
        pick = None
        for i, t in enumerate(texts):
            if ans and (t == ans) == right:
                pick = i
                break
        if pick is None:
            pick = 0 if right else min(1, len(texts) - 1)
        self.snap("quick check shown")
        btns.nth(pick).click()
        self.p.wait_for_timeout(1200)
        self.snap(f"answered {'right' if right else 'wrong'}: {texts[pick][:20]}")
        return True

    def finish_lesson(self, limit: float = 420, answer: Optional[bool] = True, every: float = 4.0) -> None:
        """Watch until the lesson is written and spoken to the end (answering a Quick Check if one comes).
        Stuck = the lesson clock hasn't moved for 20 s while it says it is playing."""
        end = time.time() + limit
        last = time.time()
        idle = 0
        moved_at, last_t = time.time(), -1.0
        while time.time() < end:
            self.p.wait_for_timeout(700)
            b = self.board()
            if b.get("t", 0) != last_t:
                moved_at, last_t = time.time(), b.get("t", 0)
            elif b.get("playing") and not b.get("checkin") and time.time() - moved_at > 20:
                self.findings.append(f"lesson stuck: clock stopped at {last_t:.1f}s of {b.get('total', 0):.0f}s while playing")
                break
            if answer is not None and b.get("checkin"):
                self.answer_check(answer)
            if time.time() - last >= every:
                self.snap(f"step {b.get('steps')} · {b.get('t', 0):.0f}/{b.get('total', 0):.0f}s")
                last = time.time()
            done = b and not b.get("streaming") and b.get("total", 0) > 2 and b.get("t", 0) >= b.get("total", 0) - 0.6
            idle = idle + 1 if (b and not b.get("streaming") and not b.get("playing")) else 0
            if done or idle > 12:
                break
        else:
            self.findings.append(f"lesson still going after {limit:.0f}s (stuck?) board={self.board()}")
        self.snap("lesson end")
        self.check_layout("lesson end")

    def sidebar(self) -> None:
        # Open = the sidebar's own close button is on screen (when closed it sits off the left edge).
        opened = self.p.evaluate("() => [...document.querySelectorAll(\".lp-side-toggle\")].some(b => { const r = b.getBoundingClientRect(); return r.width > 0 && r.left >= 0 && r.right <= innerWidth; })")
        if not opened:
            loc = self.p.locator("button[aria-label='Open sidebar']:visible, #hamburgerMenu:visible")
            if loc.count():
                loc.first.click()
                self.p.wait_for_timeout(700)
        self.snap("sidebar")

    def new_lesson(self) -> None:
        self.sidebar()
        self.p.locator("button:visible", has_text="New lesson").first.click()
        self.p.wait_for_timeout(1200)
        self.snap("new lesson")

    def open_lesson(self, title_part: str, welcome: str = "continue") -> bool:
        self.sidebar()
        loc = self.p.locator("[class*=lp-side] a:visible, [class*=lp-side] button:visible").filter(has_text=title_part)
        if not loc.count():
            self.findings.append(f"lesson '{title_part}' not in the sidebar")
            return False
        loc.first.click()
        self.p.wait_for_timeout(2000)
        self.snap(f"reopened: {title_part}")
        self.welcome(welcome)
        return True

    def welcome(self, choice: str = "continue") -> None:
        """The "Welcome back" card on a reopened lesson: Recap or Continue."""
        opt = self.p.locator(f".lt-wb-opt[data-wb='{choice}']:visible")
        if opt.count():
            self.snap("welcome back card")
            opt.first.click()
            self.p.wait_for_timeout(1500)
            self.snap(f"chose {choice}")

    def click_label(self, label: str, required: bool = True) -> bool:
        loc = self.p.locator(f"[aria-label='{label}']:visible")
        if not loc.count():
            if required:
                self.findings.append(f"no visible control '{label}'")
            return False
        loc.first.click()
        self.p.wait_for_timeout(700)
        return True

    def report(self) -> Dict[str, Any]:
        return {"flow": self.flow, "size": self.size, "frames": self.frames, "errors": self.errors,
                "findings": self.findings, "secs": round(time.time() - self.t0, 1)}


# ---------------------------------------------------------------- flows: what students actually do
def f_new_lesson(s: Student) -> None:
    s.open()
    s.type_and_send("Solve 3x + 7 = 22")
    s.finish_lesson(answer=True)


def f_wrong_answer(s: Student) -> None:
    s.open()
    s.type_and_send("Solve 3x + 7 = 22", how="click")
    s.finish_lesson(answer=False)


def f_follow_up(s: Student) -> None:
    s.open()
    s.type_and_send("Solve 3x + 7 = 22")
    s.finish_lesson()
    s.type_and_send("why do we subtract 7 first?")
    s.finish_lesson()


def f_interrupt(s: Student) -> None:
    s.open()
    s.type_and_send("Explain how a volcano erupts")
    s.watch(5, every=2.5, label="first lesson playing")
    s.type_and_send("the 10 amendments in the bill of rights")
    s.finish_lesson()


def f_double_send(s: Student) -> None:
    s.open()
    box = s.p.locator("#ltQuestion")
    box.click()
    box.fill("Solve 3x + 7 = 22")
    box.press("Enter")
    box.press("Enter")
    if not s.p.locator("#ltSend").is_disabled():
        s.p.locator("#ltSend").click()
    s.p.wait_for_timeout(1500)
    s.snap("after triple send")
    s.finish_lesson()
    lessons = _get("/__test/log")["lessons"]
    if len(lessons) > 1:
        s.findings.append(f"one question sent {len(lessons)} lessons (double send)")


def f_reopen_old(s: Student) -> None:
    s.open()
    s.type_and_send("Solve 3x + 7 = 22")
    s.finish_lesson()
    s.new_lesson()
    s.type_and_send("the 10 amendments in the bill of rights")
    s.finish_lesson()
    if s.open_lesson("3x"):
        s.watch(6, every=2, label="old lesson reopened")
        s.check_layout("reopened")
        s.type_and_send("can you show another example?")
        s.finish_lesson()
    if s.open_lesson("amendment", welcome="recap") or s.open_lesson("Bill", welcome="recap"):
        s.finish_lesson(limit=120)


def f_refresh_mid(s: Student) -> None:
    s.open()
    s.type_and_send("Explain how a volcano erupts")
    s.watch(5, every=2.5)
    s.p.reload()
    s.p.wait_for_timeout(4000)
    s.snap("after refresh mid-lesson")
    s.sidebar()


def f_dropped(s: Student) -> None:
    _post("/__test/fault", {"drop_after": 2})
    s.open()
    s.type_and_send("Solve 3x + 7 = 22")
    s.finish_lesson(limit=60)
    s.snap("after the connection dropped")


def f_odd_input(s: Student) -> None:
    s.open()
    if not s.p.locator("#ltSend").is_disabled():
        s.p.locator("#ltSend").click()
        s.p.wait_for_timeout(800)
        if _get("/__test/log")["lessons"]:
            s.findings.append("an empty message started a lesson")
    s.p.locator("#ltQuestion").fill("   ")
    s.p.locator("#ltQuestion").press("Enter")
    s.p.wait_for_timeout(800)
    if _get("/__test/log")["lessons"]:
        s.findings.append("a message of only spaces started a lesson")
    s.snap("empty and blank messages")
    s.type_and_send("¿Cómo funciona la fotosíntesis? 🌱🌿")
    s.finish_lesson(limit=90)
    s.new_lesson()
    s.type_and_send("explain " + "the water cycle and evaporation " * 120)
    s.finish_lesson(limit=90)


def f_rotate(s: Student) -> None:
    s.open()
    s.type_and_send("Explain how a volcano erupts")
    s.watch(4, every=2)
    if s.size == "phone":
        s.p.set_viewport_size({"width": 844, "height": 390})
    else:
        s.p.set_viewport_size({"width": 900, "height": 700})
    s.watch(4, every=2, label="after rotate/resize")
    s.check_layout("after resize")
    s.finish_lesson()


def f_manage(s: Student) -> None:
    s.open()
    s.type_and_send("Solve 3x + 7 = 22")
    s.finish_lesson()
    s.new_lesson()
    s.sidebar()
    s.snap("sidebar with lessons")


def f_controls(s: Student) -> None:
    """Pause, play, rewind, skip, mute, speed, replay: the lesson player as students use it."""
    s.open()
    s.type_and_send("Solve 3x + 7 = 22")
    s.watch(6, every=3)
    t0 = s.board().get("t", 0)
    if s.click_label("Pause"):
        s.p.wait_for_timeout(2500)
        t1 = s.board().get("t", 0)
        s.snap("paused")
        if t1 - t0 > 1.2:
            s.findings.append(f"Pause didn't stop the lesson ({t0:.1f}s -> {t1:.1f}s)")
        s.click_label("Play")
        s.p.wait_for_timeout(2500)
        if s.board().get("t", 0) <= t1 + 0.2:
            s.findings.append("Play didn't resume the lesson")
        s.snap("playing again")
    s.click_label("Rewind one step", required=False)
    s.snap("rewound one step")
    s.p.wait_for_timeout(1500)
    s.click_label("Play the next step", required=False)
    s.snap("skipped ahead")
    s.click_label("Mute the tutor", required=False)
    s.snap("muted")
    s.click_label("Speed", required=False)
    s.snap("speed")
    s.finish_lesson()
    s.click_label("Replay handwriting", required=False)
    s.watch(4, every=2, label="replaying")


def f_quick_check_help(s: Student) -> None:
    s.open()
    s.type_and_send("Solve 3x + 7 = 22")
    end = time.time() + 120
    while time.time() < end and not s.board().get("checkin"):
        s.p.wait_for_timeout(800)
    s.snap("quick check")
    help_btn = s.p.locator("#ltQcxHelp:visible")
    if help_btn.count():
        help_btn.click()
        s.watch(6, every=2, label="after Help me")
    skip = s.p.locator("#ltQcxSkip:visible")
    if skip.count():
        skip.click()
        s.p.wait_for_timeout(1500)
        s.snap("after Skip")
    s.finish_lesson(answer=None)


def f_tutor_switch(s: Student) -> None:
    s.open()
    btn = s.p.locator("#lpTutorBtn:visible")
    if btn.count():
        btn.click()
        s.p.wait_for_timeout(700)
        s.snap("tutor menu")
        g = s.p.locator("text=Ginger").locator("visible=true")
        if g.count():
            g.first.click()
            s.p.wait_for_timeout(1200)
            s.snap("switched to Ginger")
        done = s.p.locator("button:visible", has_text="Done")
        if done.count():
            done.first.click()
            s.p.wait_for_timeout(600)
    s.type_and_send("Explain how a volcano erupts")
    s.finish_lesson()


def f_lesson_menu(s: Student) -> None:
    """Rename, delete, find it in Recently deleted, restore it."""
    s.open()
    s.type_and_send("Solve 3x + 7 = 22")
    s.finish_lesson()
    s.sidebar()
    more = s.p.locator("button.lp-side-more:visible")
    if not more.count():
        more = s.p.locator("[aria-label^='Options for']")
    if not more.count():
        s.findings.append("no lesson options button in the sidebar")
        return
    more.first.click(force=True)
    s.p.wait_for_timeout(600)
    s.snap("lesson options")
    s.p.locator("[data-pop='rename']:visible").first.click()
    s.p.wait_for_timeout(500)
    inp = s.p.locator("input[aria-label='Lesson name']:visible")
    inp.fill("My algebra practice")
    inp.press("Enter")
    s.p.wait_for_timeout(1200)
    s.snap("renamed")
    titles = [x.get("title") for x in s.p.evaluate("async () => (await (await fetch('/api/live-tutor/sessions', {headers: {Authorization: 'Bearer x'}})).json()).sessions")]
    if "My algebra practice" not in titles:
        s.findings.append(f"rename didn't save (titles: {titles})")
    s.sidebar()
    s.p.locator("button.lp-side-more:visible, [aria-label^='Options for']").first.click(force=True)
    s.p.wait_for_timeout(500)
    s.p.locator("[data-pop='delete']:visible").first.click()
    s.p.wait_for_timeout(500)
    s.snap("delete confirm")
    s.p.locator("button.is-danger:visible", has_text="Delete").last.click()
    s.p.wait_for_timeout(1500)
    s.snap("deleted")
    s.sidebar()
    s.p.locator("button:visible", has_text="Recently deleted").first.click()
    s.p.wait_for_timeout(1200)
    s.snap("recently deleted")
    restore = s.p.locator("button:visible", has_text="Restore")
    if restore.count():
        restore.first.click()
        s.p.wait_for_timeout(1500)
        s.snap("restored")
    else:
        s.findings.append("no Restore button in Recently deleted")
    if not any(x.get("title") == "My algebra practice" for x in
               s.p.evaluate("async () => (await (await fetch('/api/live-tutor/sessions', {headers: {Authorization: 'Bearer x'}})).json()).sessions")):
        s.findings.append("restored lesson isn't back in the lesson list")


def f_search(s: Student) -> None:
    s.open()
    s.type_and_send("Solve 3x + 7 = 22")
    s.finish_lesson()
    s.new_lesson()
    s.type_and_send("Explain how a volcano erupts")
    s.finish_lesson()
    s.sidebar()
    s.p.locator("button:visible", has_text="Search lessons").first.click()
    s.p.wait_for_timeout(600)
    s.p.keyboard.type("volcano")
    s.p.wait_for_timeout(1000)
    s.snap("searched: volcano")
    s.p.keyboard.press("Escape")


def f_fresh_page_and_back(s: Student) -> None:
    s.open()
    s.type_and_send("Solve 3x + 7 = 22")
    s.watch(6, every=3)
    fresh = s.p.locator("#ltFreshPage:visible")
    if fresh.count():
        fresh.click()
        s.p.wait_for_timeout(1500)
        s.snap("fresh page mid-lesson")
    s.finish_lesson()
    s.new_lesson()
    s.p.go_back()
    s.p.wait_for_timeout(2500)
    s.snap("browser back")
    s.welcome("continue")
    s.check_layout("after back")


FLOWS: Dict[str, Callable[[Student], None]] = {
    "new_lesson": f_new_lesson, "wrong_answer": f_wrong_answer, "follow_up": f_follow_up, "interrupt": f_interrupt,
    "double_send": f_double_send, "reopen_old": f_reopen_old, "refresh_mid": f_refresh_mid, "dropped": f_dropped,
    "odd_input": f_odd_input, "rotate": f_rotate, "manage": f_manage, "controls": f_controls,
    "quick_check_help": f_quick_check_help, "tutor_switch": f_tutor_switch, "lesson_menu": f_lesson_menu,
    "search": f_search, "fresh_page_and_back": f_fresh_page_and_back,
}


def contact_sheet(rep: Dict[str, Any], path: Path, cols: int = 6) -> None:
    from PIL import Image, ImageDraw, ImageFont

    frames = rep["frames"]
    if not frames:
        return
    tw = 260 if rep["size"] == "phone" else 360
    ims = []
    for f in frames:
        im = Image.open(f["path"]).convert("RGB")
        im = im.resize((tw, int(im.height * tw / im.width)))
        ims.append(im)
    th = max(i.height for i in ims) + 34
    rows = (len(ims) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * (tw + 10) + 10, rows * (th + 10) + 50), "white")
    d = ImageDraw.Draw(sheet)
    try:
        fb = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 20)
        fs = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 13)
    except Exception:  # noqa: BLE001
        fb = fs = None
    d.text((10, 12), f"{rep['flow']} · {rep['size']} · {len(rep['findings'])} findings · {len(rep['errors'])} errors", fill=(0, 0, 0), font=fb)
    for k, (im, f) in enumerate(zip(ims, frames)):
        x, y = 10 + (k % cols) * (tw + 10), 50 + (k // cols) * (th + 10)
        d.text((x, y), f"{k}. {f['t']}s {f['label'][:34]}", fill=(60, 60, 60), font=fs)
        sheet.paste(im, (x, y + 20))
        d.rectangle([x, y + 20, x + tw - 1, y + 19 + im.height], outline=(200, 200, 200))
    sheet.save(path, quality=80)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="/tmp/e2e/run")
    ap.add_argument("--only", default="")
    ap.add_argument("--sizes", default="phone,desktop")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    flows = [f for f in (a.only.split(",") if a.only else FLOWS)]
    reports = []
    with sync_playwright() as pw:
        br = pw.chromium.launch(args=["--autoplay-policy=no-user-gesture-required"])
        for size in a.sizes.split(","):
            for name in flows:
                _post("/__test/reset", {})
                ctx = br.new_context(**SIZES[size])
                ctx.add_init_script(LOGIN)
                page = ctx.new_page()
                s = Student(page, out, size, name)
                try:
                    FLOWS[name](s)
                except Exception as exc:  # noqa: BLE001
                    s.errors.append(f"flow crashed: {type(exc).__name__}: {str(exc)[:300]}")
                    s.snap("crash")
                rep = s.report()
                rep["server_missing"] = _get("/__test/log")["missing"]
                reports.append(rep)
                contact_sheet(rep, out / f"sheet_{size}_{name}.jpg")
                ctx.close()
                print(f"{size:7s} {name:13s} {rep['secs']:6.1f}s  findings={len(rep['findings'])} errors={len(rep['errors'])}", flush=True)
                (out / "report.json").write_text(json.dumps(reports, indent=1))
        br.close()
    (out / "report.json").write_text(json.dumps(reports, indent=1))


if __name__ == "__main__":
    main()
