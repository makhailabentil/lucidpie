"""Render engine steps to PNG pages with the real handwriting engine (dev tool, no server).

    python3 scripts/board_render.py steps.json out_stem [--width 1000] [--phone]

steps.json is a list of engine steps (what /api/live-tutor streams). One PNG per board page.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent


def render(steps, stem: str, width: int = 1000, phone: bool = False, paper: str = "", at=None, dark: bool = False) -> int:
    page_h = int(width * 720 / 1200)
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=os.environ.get("CHROME", "/usr/bin/google-chrome"))
        ctx = b.new_context(viewport={"width": width, "height": page_h}, device_scale_factor=2 if phone else 1,
                            color_scheme="dark" if dark else "light")
        pg = ctx.new_page()
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.goto((HERE / "board_render.html").as_uri())
        pg.evaluate(f"document.documentElement.style.setProperty('--w','{width}px');document.documentElement.style.setProperty('--h','{page_h}px')")
        pg.wait_for_timeout(200)
        opts = {"board": {"labelScale": 1.45}} if phone else {}
        if paper:
            opts["paper"] = paper
        if at is not None:
            opts["at"] = at
        info = pg.evaluate("([s,o]) => renderSteps(s,o)", [steps, opts])
        pg.wait_for_timeout(1200)  # images load, then the board repaints
        n = int(info.get("pages") or 1)
        for i in range(n):
            pg.evaluate(f"document.getElementById('ltCanvasWrap').scrollTop = {i} * {page_h}")
            pg.wait_for_timeout(250)
            pg.query_selector("#ltCanvasWrap").screenshot(path=f"{stem}-p{i + 1}.png")
        if errs:
            print("page errors:", errs[:5])
        b.close()
        return n


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("steps")
    ap.add_argument("stem")
    ap.add_argument("--width", type=int, default=1000)
    ap.add_argument("--phone", action="store_true")
    a = ap.parse_args()
    print(render(json.loads(Path(a.steps).read_text()), a.stem, a.width, a.phone))
