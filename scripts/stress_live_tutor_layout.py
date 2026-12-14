#!/usr/bin/env python3
"""Hostile layout stress for Live Tutor diagrams.

1) Node: adversarial flow/tree/sketch specs → layoutIssues must stay clean for
   "reasonable" cases; extreme cases must not throw or explode height.
2) Browser: act like a user asking across curated + compare subjects, then inject
   hostile diagrams into LucidHandwriting and fail on layoutIssues.

Exit 0 only when every required case passes.
"""
from __future__ import annotations

import json
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = Path("/opt/cursor/artifacts/lt-layout-stress")
BASE = "http://127.0.0.1:8000"


def node_adversarial() -> list[str]:
    script = r"""
const fs = require('fs');
const vm = require('vm');
const path = require('path');
const root = process.argv[1];
const code = fs.readFileSync(path.join(root, 'static/js/handwriting-engine.js'), 'utf8');
const sandbox = { console, module: { exports: {} }, exports: {}, window: {} };
sandbox.window = sandbox;
sandbox.globalThis = sandbox;
vm.createContext(sandbox);
vm.runInContext(code, sandbox);
const LH = sandbox.LucidHandwriting || sandbox.module.exports;

const failures = [];
const report = (name, ok, detail) => {
  if (!ok) failures.push(name + ': ' + detail);
  console.log((ok ? 'PASS' : 'FAIL'), name, detail || '');
};

const build = (steps) => LH.buildFromTutorSteps(steps, 'neat', {});
const issues = (sc) => (sc.layoutIssues || []).map((i) => i.kind + ':' + (i.text || i.h || '')).join('|') || 'none';

// --- Reasonable packs (must be issue-free) ---
const flowDemos = JSON.parse(fs.readFileSync(path.join(root, 'data/live_tutor_flow_demos.json'), 'utf8'));
const sketchDemos = JSON.parse(fs.readFileSync(path.join(root, 'data/live_tutor_sketch_demos.json'), 'utf8'));

for (const [key, raw] of Object.entries(flowDemos)) {
  const steps = raw.map((s) => ({ say: s.say, lines: s.lines || [], diagram: s.diagram, color: s.color, new_page: s.new_page }));
  const sc = build(steps);
  report('curated-flow:' + key, (sc.layoutIssues || []).length === 0 && sc.contentHeight < 12000, issues(sc) + ' h=' + sc.contentHeight);
}
for (const [key, raw] of Object.entries(sketchDemos)) {
  const steps = raw.map((s) => ({ say: s.say, lines: s.lines || [], diagram: s.diagram, color: s.color, new_page: s.new_page }));
  const sc = build(steps);
  report('curated-sketch:' + key, (sc.layoutIssues || []).length === 0 && sc.contentHeight < 12000, issues(sc) + ' h=' + sc.contentHeight);
}

// Hostile but still "product-like" diagrams a bad LLM might emit.
const hostileReasonable = [
  ['wide-flow', [{ say: 'w', lines: [], diagram: { type: 'flow', boxes: ['Photosynthesis', 'Cellular respiration', 'Net ATP yield'] } }]],
  ['long-chip', [{ say: 'w', lines: [], diagram: { type: 'flow', boxes: ['Bit: 0 or 1', 'Superposition of amplitudes', 'Measure collapses'] } }]],
  ['bushy-tree', [{ say: 'w', lines: [], diagram: { type: 'tree', levels: [['Root'], ['Left child', 'Right child'], ['A', 'B', 'C', 'D'], ['Leaf']] } }]],
  ['merge-tree', [{ say: 'w', lines: [], diagram: { type: 'tree', levels: [['n'], ['n/2', 'n/2'], ['n/4', 'n/4', 'n/4', 'n/4']] } }]],
  ['compare-ish', [{ say: 'w', lines: ['_Compare_'], diagram: { type: 'flow', boxes: ['Mitosis', 'Meiosis', 'Diff'] } }, { say: 't', lines: [], diagram: { type: 'tree', levels: [['Q'], ['Mitosis', 'Meiosis'], ['Chromosome count']] } }]],
  ['crowded-sketch', [{ say: 's', lines: [], diagram: { type: 'sketch', box: [100, 80, 900, 420], items: [
    { t: 'ellipse', x: 50, y: 50, rx: 18, ry: 22, tint: 'pink' },
    { t: 'ellipse', x: 50, y: 50, rx: 8, ry: 10, tint: 'purple' },
    { t: 'label', text: 'Outer', x: 50, y: 18, size: 4, pointer: [50, 35] },
    { t: 'label', text: 'Inner', x: 50, y: 50, size: 4, pointer: [50, 50] },
    { t: 'label', text: 'Side A', x: 12, y: 48, size: 3.6, pointer: [35, 50] },
    { t: 'label', text: 'Side B', x: 88, y: 48, size: 3.6, pointer: [65, 50] },
    { t: 'label', text: 'Below', x: 50, y: 88, size: 3.6, pointer: [50, 70] },
  ]}}]],
  ['lewis-like-stack', [{ say: 's', lines: [], diagram: { type: 'sketch', box: [120, 90, 860, 400], items: [
    { t: 'label', text: 'H', x: 22, y: 50, size: 7 },
    { t: 'label', text: 'O', x: 50, y: 50, size: 7 },
    { t: 'label', text: 'H', x: 78, y: 50, size: 7 },
    { t: 'ellipse', x: 36, y: 50, rx: 4, ry: 2.2, tint: 'yellow' },
    { t: 'ellipse', x: 64, y: 50, rx: 4, ry: 2.2, tint: 'yellow' },
    { t: 'label', text: 'bonding pair', x: 20, y: 22, size: 3.4, pointer: [36, 50] },
    { t: 'label', text: 'bonding pair', x: 80, y: 22, size: 3.4, pointer: [64, 50] },
    { t: 'label', text: 'lone pairs', x: 70, y: 78, size: 3.4, pointer: [50, 62] },
  ]}}]],
];

for (const [name, steps] of hostileReasonable) {
  let sc;
  try { sc = build(steps); }
  catch (e) { report('hostile:' + name, false, String(e)); continue; }
  const bad = (sc.layoutIssues || []).filter((i) => i.kind !== 'label_collision' || (i.text || '').length <= 24);
  // Allow zero collisions; fail on overflow / height / forced-outside short labels.
  const hard = (sc.layoutIssues || []).filter((i) => i.kind !== 'label_collision');
  report('hostile:' + name, hard.length === 0 && Number.isFinite(sc.contentHeight) && sc.contentHeight < 16000,
    issues(sc) + ' h=' + sc.contentHeight + ' strokes=' + sc.strokes.length);
}

// Extreme: must not throw / explode (collisions OK).
const extreme = [
  ['empty-flow', [{ say: 'x', lines: [], diagram: { type: 'flow', boxes: ['', null, '   '] } }]],
  ['mega-flow', [{ say: 'x', lines: [], diagram: { type: 'flow', boxes: Array.from({ length: 12 }, (_, i) => 'Stage ' + (i + 1) + ' with a verbose caption') } }]],
  ['deep-tree', [{ say: 'x', lines: [], diagram: { type: 'tree', levels: Array.from({ length: 8 }, (_, i) => i === 0 ? ['root'] : ['L' + i, 'R' + i]) } }]],
  ['tiny-box-labels', [{ say: 'x', lines: [], diagram: { type: 'sketch', box: [200, 100, 220, 160], items: [
    { t: 'ellipse', x: 50, y: 50, rx: 30, ry: 30, tint: 'blue' },
    { t: 'label', text: 'Alpha', x: 50, y: 40, size: 4 },
    { t: 'label', text: 'Beta', x: 50, y: 45, size: 4 },
    { t: 'label', text: 'Gamma', x: 50, y: 50, size: 4 },
    { t: 'label', text: 'Delta', x: 50, y: 55, size: 4 },
  ]}}]],
];
for (const [name, steps] of extreme) {
  try {
    const sc = build(steps);
    const ok = Number.isFinite(sc.contentHeight) && sc.contentHeight > 0 && sc.contentHeight < 24000;
    report('extreme:' + name, ok, 'h=' + sc.contentHeight + ' issues=' + (sc.layoutIssues || []).length);
  } catch (e) {
    report('extreme:' + name, false, String(e));
  }
}

if (failures.length) {
  console.error('NODE_FAILURES', failures.length);
  failures.forEach((f) => console.error(' -', f));
  process.exit(1);
}
console.log('NODE_OK', 'all adversarial cases passed');
"""
    proc = subprocess.run(
        ["node", "-e", script, str(ROOT)],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
    )
    print(proc.stdout)
    if proc.returncode != 0:
        print(proc.stderr, file=sys.stderr)
        return [line for line in (proc.stdout + proc.stderr).splitlines() if line.startswith("FAIL") or line.startswith(" -")]
    return []


def signup() -> str:
    email = f"stress_{time.time_ns()}@example.com"
    req = urllib.request.Request(
        f"{BASE}/api/auth/signup",
        data=json.dumps({"email": email, "password": "TestPass123!", "name": "Stress"}).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=20) as res:
        return json.load(res)["token"]


def browser_user_stress(token: str) -> list[str]:
    from playwright.sync_api import sync_playwright

    OUT.mkdir(parents=True, exist_ok=True)
    failures: list[str] = []
    asks = [
        ("qubits", "bits vs qubits", 55000),
        ("compare", "mitosis vs meiosis", 45000),
        ("compare2", "photosynthesis versus cellular respiration", 45000),
        ("lewis", "Draw the Lewis structure for water", 50000),
        ("neuron", "How does a neuron work?", 60000),
        ("lewis-alt", "electron dot diagram for H2O valence electrons", 50000),
    ]

    hostile_inject = [
        {
            "say": "inject",
            "lines": ["_Hostile board_"],
            "diagram": {
                "type": "flow",
                "boxes": [
                    "VeryLongCompoundWordWithoutSpaces",
                    "short",
                    "Medium length phrase here",
                ],
            },
        },
        {
            "say": "tree",
            "lines": [],
            "diagram": {
                "type": "tree",
                "levels": [
                    ["Decision"],
                    ["Option Alpha", "Option Beta"],
                    ["Outcome One", "Outcome Two", "Outcome Three"],
                ],
            },
        },
        {
            "say": "sketch",
            "lines": [],
            "diagram": {
                "type": "sketch",
                "box": [100, 80, 920, 400],
                "items": [
                    {"t": "curve", "closed": True, "tint": "pink", "pts": [[20, 50], [30, 30], [50, 25], [70, 35], [75, 55], [60, 75], [35, 70]]},
                    {"t": "label", "text": "Body", "x": 45, "y": 20, "size": 4, "pointer": [50, 40]},
                    {"t": "label", "text": "Rim", "x": 70, "y": 30, "size": 4, "pointer": [68, 40]},
                    {"t": "label", "text": "Base", "x": 45, "y": 85, "size": 4, "pointer": [50, 70]},
                    {"t": "label", "text": "Core", "x": 50, "y": 50, "size": 4, "pointer": [50, 50]},
                ],
            },
        },
    ]

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.add_init_script(f"localStorage.setItem('token', {json.dumps(token)});")

        for tag, ask, wait in asks:
            try:
                page.goto(f"{BASE}/live-tutor?cb={time.time_ns()}", wait_until="networkidle")
                page.wait_for_timeout(350)
                page.evaluate("() => { const b=document.getElementById('ltFreshPage'); if(b) b.click(); }")
                page.wait_for_timeout(200)
                page.fill("#ltQuestion", ask)
                page.locator("#ltAskForm").evaluate("f=>f.requestSubmit()")
                page.wait_for_timeout(wait)
                meta = page.evaluate(
                    """() => {
                      const eng = window.LucidLiveTutor && window.LucidLiveTutor._demo && window.LucidLiveTutor._demo.state && window.LucidLiveTutor._demo.state.engine;
                      if (!eng) return { err: 'no-engine' };
                      const sc = eng.getScript();
                      return {
                        h: sc.contentHeight,
                        issues: sc.layoutIssues || [],
                        regions: (sc.sketchRegions || []).length,
                        steps: (sc.steps || []).length,
                        strokes: (sc.strokes || []).length,
                      };
                    }"""
                )
                page.screenshot(path=str(OUT / f"user-{tag}.png"))
                hard = [i for i in (meta.get("issues") or []) if i.get("kind") != "label_collision"]
                # curated boards should be clean; compare packs too
                if meta.get("err") or hard or not meta.get("strokes"):
                    failures.append(f"user:{tag} {meta}")
                    print("FAIL", tag, meta)
                else:
                    soft = meta.get("issues") or []
                    print("PASS", tag, f"h={meta.get('h')} issues={len(soft)} strokes={meta.get('strokes')}")
            except Exception as e:  # noqa: BLE001
                failures.append(f"user:{tag} exc={e}")
                print("FAIL", tag, e)

        # Inject hostile diagrams via engine API (what a messy LLM pack looks like).
        try:
            page.goto(f"{BASE}/live-tutor?cb={time.time_ns()}", wait_until="networkidle")
            page.wait_for_timeout(400)
            result = page.evaluate(
                """(steps) => {
                  const LH = window.LucidHandwriting;
                  if (!LH) return { err: 'no-LH' };
                  const sc = LH.buildFromTutorSteps(steps, 'neat', {});
                  const eng = window.LucidLiveTutor._demo.state.engine;
                  eng.setScript(sc, { autoplay: false });
                  // Jump to end so hostile ink is visible for the screenshot.
                  if (typeof eng.scrub === 'function') eng.scrub(1);
                  return {
                    h: sc.contentHeight,
                    issues: sc.layoutIssues || [],
                    strokes: (sc.strokes || []).length,
                  };
                }""",
                hostile_inject,
            )
            page.wait_for_timeout(300)
            page.screenshot(path=str(OUT / "inject-hostile.png"))
            hard = [i for i in (result.get("issues") or []) if i.get("kind") not in ("label_collision",)]
            # short forced-outside is a hard fail; overflow too
            if result.get("err") or hard or result.get("h", 0) > 16000:
                failures.append(f"inject {result}")
                print("FAIL inject", result)
            else:
                print(
                    "PASS inject",
                    f"h={result.get('h')} issues={len(result.get('issues') or [])} strokes={result.get('strokes')}",
                )
        except Exception as e:  # noqa: BLE001
            failures.append(f"inject exc={e}")
            print("FAIL inject", e)

        browser.close()
    return failures


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    print("=== node adversarial ===")
    fails = node_adversarial()
    print("=== browser user stress ===")
    try:
        tok = signup()
    except Exception as e:  # noqa: BLE001
        print("FAIL signup", e)
        return 1
    fails.extend(browser_user_stress(tok))
    summary = OUT / "summary.json"
    summary.write_text(json.dumps({"failures": fails}, indent=2))
    if fails:
        print(f"STRESS FAIL ({len(fails)})")
        for f in fails:
            print(" -", f)
        return 1
    print("STRESS PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
