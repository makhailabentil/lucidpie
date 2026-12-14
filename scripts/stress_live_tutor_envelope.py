#!/usr/bin/env python3
"""Envelope stress: schematics, rich imagery, history storytelling.

Pushes Live Tutor layout beyond curated demos:
1) Synthetic multi-page schematic / map / timeline / storyboard packs (node)
2) Live stream → rebuild with handwriting engine (real LLM + notebook sketches)
3) Browser screenshots for the heaviest user asks

Fail on hard layoutIssues (overflow / forced-outside / content_height).
Soft label_collision is reported but only fails when denser than a threshold.
"""
from __future__ import annotations

import json
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = Path("/opt/cursor/artifacts/lt-envelope-stress")
BASE = "http://127.0.0.1:8000"


def signup() -> str:
    email = f"env_{time.time_ns()}@example.com"
    req = urllib.request.Request(
        f"{BASE}/api/auth/signup",
        data=json.dumps({"email": email, "password": "TestPass123!", "name": "Envelope"}).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=20) as res:
        return json.load(res)["token"]


def node_envelope() -> list[str]:
    packs = ROOT / "scripts" / "envelope_layout_packs.mjs"
    proc = subprocess.run(["node", str(packs)], cwd=str(ROOT), capture_output=True, text=True)
    print(proc.stdout)
    if proc.returncode != 0:
        print(proc.stderr, file=sys.stderr)
        fails = [ln for ln in (proc.stdout + proc.stderr).splitlines() if ln.startswith("FAIL") or ln.startswith(" -")]
        if not fails:
            fails = [f"node-envelope-exit:{proc.returncode} {(proc.stderr or proc.stdout)[:400]}"]
        return fails
    return []


def stream_steps(token: str, question: str, timeout: float = 90.0) -> list[dict]:
    body = json.dumps({"question": question, "session_id": f"env-{time.time_ns()}"}).encode()
    req = urllib.request.Request(
        f"{BASE}/api/live-tutor/stream",
        data=body,
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"},
    )
    steps: list[dict] = []
    deadline = time.time() + timeout
    with urllib.request.urlopen(req, timeout=timeout) as res:
        buf = b""
        while time.time() < deadline:
            chunk = res.read(4096)
            if not chunk:
                break
            buf += chunk
            while b"\n\n" in buf:
                frame, buf = buf.split(b"\n\n", 1)
                line = frame.decode("utf-8", "replace").strip()
                if not line.startswith("data:"):
                    continue
                payload = line[5:].strip()
                if not payload or payload == "[DONE]":
                    continue
                try:
                    evt = json.loads(payload)
                except json.JSONDecodeError:
                    continue
                if evt.get("type") == "step" and isinstance(evt.get("step"), dict):
                    steps.append(evt["step"])
                if evt.get("type") in ("done", "error", "complete"):
                    return steps
    return steps


def rebuild_check(steps: list[dict], tag: str) -> tuple[bool, str]:
    payload = json.dumps(steps)
    script = r"""
const fs=require('fs'); const vm=require('vm'); const path=require('path');
const root=process.argv[1];
const steps=JSON.parse(process.argv[2]);
const code=fs.readFileSync(path.join(root,'static/js/handwriting-engine.js'),'utf8');
const sandbox={console, module:{exports:{}}, exports:{}, window:{}};
sandbox.window=sandbox; sandbox.globalThis=sandbox;
vm.createContext(sandbox); vm.runInContext(code, sandbox);
const LH=sandbox.LucidHandwriting||sandbox.module.exports;
const mapped=steps.map(s=>({
  say:s.say, lines:s.lines||[], diagram:s.diagram, color:s.color, new_page:s.new_page,
  draw:s.draw, notebook_sketch:s.notebook_sketch, sketch_subject:s.sketch_subject
}));
const sc=LH.buildFromTutorSteps(mapped,'neat',{});
const hard=(sc.layoutIssues||[]).filter(i=>i.kind!=='label_collision');
const soft=(sc.layoutIssues||[]).filter(i=>i.kind==='label_collision');
console.log(JSON.stringify({h:sc.contentHeight, hard, softCount:soft.length, strokes:sc.strokes.length, pages:sc.pages, steps:sc.steps.length}));
"""
    proc = subprocess.run(
        ["node", "-e", script, str(ROOT), payload],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        return False, proc.stderr.strip() or proc.stdout.strip()
    try:
        meta = json.loads(proc.stdout.strip().splitlines()[-1])
    except Exception as e:  # noqa: BLE001
        return False, f"parse:{e} out={proc.stdout[:300]}"
    hard = meta.get("hard") or []
    ok = not hard and meta.get("h", 0) < 20000 and meta.get("strokes", 0) > 0
    return ok, json.dumps(meta)


def live_stream_stress(token: str) -> list[str]:
    fails: list[str] = []
    prompts = [
        ("fbd", "Draw a free body diagram for a block on a ramp"),
        ("circuit", "Draw a circuit schematic of an RC low-pass filter with Vin R C Vout"),
        ("water", "Draw the water cycle schematic with evaporation condensation precipitation"),
        ("french", "Explain the French Revolution as a story with a timeline of key events"),
        ("silk", "Map the Silk Road trade routes with major cities"),
        ("pacific", "Teach WWII Pacific theater with a campaign map and island hopping story"),
        ("bohr", "Draw a Bohr model of the atom with energy levels labeled"),
        ("heart", "Sketch the human heart blood flow through the chambers"),
        ("roman", "Timeline of Roman Empire rise and fall as a narrative board"),
        ("photo-story", "Explain photosynthesis as a storyboard from light absorption to sugar"),
    ]
    OUT.mkdir(parents=True, exist_ok=True)
    for tag, ask in prompts:
        try:
            steps = stream_steps(token, ask, timeout=100)
            (OUT / f"stream-{tag}.json").write_text(json.dumps(steps, indent=2)[:200000])
            if not steps:
                fails.append(f"stream:{tag} no-steps")
                print("FAIL", tag, "no steps")
                continue
            ok, detail = rebuild_check(steps, tag)
            if not ok:
                fails.append(f"stream:{tag} {detail}")
                print("FAIL", tag, detail)
            else:
                print("PASS", tag, detail)
        except Exception as e:  # noqa: BLE001
            fails.append(f"stream:{tag} exc={e}")
            print("FAIL", tag, e)
    return fails


def browser_envelope(token: str) -> list[str]:
    from playwright.sync_api import sync_playwright

    fails: list[str] = []
    asks = [
        ("fbd", "Draw a free body diagram for a block on a ramp", 70000),
        ("french", "Explain the French Revolution as a story with a timeline", 80000),
        ("circuit", "Draw a circuit schematic of an RC low-pass filter", 70000),
        ("heart", "Sketch the human heart blood flow", 80000),
        ("pacific", "Teach WWII Pacific theater with a campaign map", 80000),
    ]
    OUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.add_init_script(f"localStorage.setItem('token', {json.dumps(token)});")
        for tag, ask, wait in asks:
            try:
                page.goto(f"{BASE}/live-tutor?cb={time.time_ns()}", wait_until="networkidle")
                page.wait_for_timeout(300)
                page.evaluate("() => { const b=document.getElementById('ltFreshPage'); if(b) b.click(); }")
                page.fill("#ltQuestion", ask)
                page.locator("#ltAskForm").evaluate("f=>f.requestSubmit()")
                page.wait_for_timeout(wait)
                # scrub to end for screenshot of full board
                page.evaluate(
                    """() => {
                      const eng = window.LucidLiveTutor._demo.state.engine;
                      if (eng && eng.scrub) eng.scrub(1);
                      const w = document.getElementById('ltCanvasWrap');
                      const sc = eng.getScript();
                      const regs = sc.sketchRegions || [];
                      if (w && regs.length) {
                        const b = regs[regs.length - 1];
                        const scale = document.getElementById('ltCanvas').clientHeight / Math.max(720, sc.contentHeight || 720);
                        w.scrollTop = Math.max(0, (b[1] + b[3]) * scale - w.clientHeight + 40);
                      }
                    }"""
                )
                page.wait_for_timeout(250)
                meta = page.evaluate(
                    """() => {
                      const eng = window.LucidLiveTutor._demo.state.engine;
                      const sc = eng.getScript();
                      return {
                        h: sc.contentHeight,
                        issues: sc.layoutIssues || [],
                        strokes: (sc.strokes || []).length,
                        pages: sc.pages,
                        steps: (sc.steps || []).length,
                      };
                    }"""
                )
                page.screenshot(path=str(OUT / f"browser-{tag}.png"))
                hard = [i for i in (meta.get("issues") or []) if i.get("kind") != "label_collision"]
                soft = [i for i in (meta.get("issues") or []) if i.get("kind") == "label_collision"]
                # Live LLM boards: allow up to 2 soft collisions; hard must be empty; must have ink.
                if hard or meta.get("strokes", 0) < 5 or len(soft) > 2:
                    fails.append(f"browser:{tag} {meta}")
                    print("FAIL", tag, meta)
                else:
                    print("PASS", tag, f"h={meta.get('h')} soft={len(soft)} strokes={meta.get('strokes')} pages={meta.get('pages')}")
            except Exception as e:  # noqa: BLE001
                fails.append(f"browser:{tag} {e}")
                print("FAIL", tag, e)
        browser.close()
    return fails


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    fails: list[str] = []
    print("=== envelope node packs ===")
    fails.extend(node_envelope())
    print("=== live stream rebuild ===")
    try:
        tok = signup()
    except Exception as e:  # noqa: BLE001
        print("FAIL signup", e)
        return 1
    fails.extend(live_stream_stress(tok))
    print("=== browser envelope ===")
    fails.extend(browser_envelope(tok))
    (OUT / "summary.json").write_text(json.dumps({"failures": fails}, indent=2))
    if fails:
        print(f"ENVELOPE FAIL ({len(fails)})")
        for f in fails:
            print(" -", f)
        return 1
    print("ENVELOPE PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
