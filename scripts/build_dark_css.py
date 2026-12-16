#!/usr/bin/env python3
"""Build static/css/app-dark.css: the dark theme for the app (sidebar, chat, notes, pricing, settings).

The app's light styles hard-code warm colors. Instead of hand-copying every rule, this reads those
stylesheets, keeps only the declarations that carry a color, maps each color to its dark-theme
partner, and writes them under `html body.dark-mode:not(#q#q#q#q)` with !important, so they beat
the old site-wide dark rules (styles.css forces every element's text to white).

Rules that already target dark mode are re-emitted after the generated ones so they still win.
Hand-tuned rules (paper board, page backgrounds, dashboard) live in DARK_EXTRA at the bottom.

Run: python3 scripts/build_dark_css.py
"""
from __future__ import annotations

import colorsys
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CSS = ROOT / "static" / "css"
SOURCES = [
    "app-sidebar.css",
    "app-chat.css",
    "navbar.css",
    "notes-studio.css",
    "pricing.css",
    "live-tutor-bar.css",
    "live-tutor-mobile.css",
    "onboarding-upload.css",
    "dashboard-app.css",
    "live-tutor.css",
    "onboarding.css",
    "notebook-mode.css",
    "quickcheck-clarify.css",
    "quickcheck-pinned.css",
]
OUT = CSS / "app-dark.css"
PREFIX = "html body.dark-mode:not(#q#q#q#q)"

# Selectors that sit on the cream paper of the board: they keep their light colors.
PAPER = re.compile(r"lt-cc|lt-canvas|ltCanvas|lt-board-body|lt-ob-hero|ltObHero|lt-page-|lt-paper|ln-paper|lt-hw|lt-nb-|lt-notebook")

COLOR_PROPS = {
    "color", "background", "background-color", "background-image", "border", "border-color",
    "border-top", "border-bottom", "border-left", "border-right", "border-top-color",
    "border-bottom-color", "border-left-color", "border-right-color", "outline", "outline-color",
    "box-shadow", "fill", "stroke", "caret-color", "text-decoration-color", "accent-color",
    "-webkit-text-fill-color",
}

HEX = re.compile(r"#([0-9a-fA-F]{8}|[0-9a-fA-F]{6}|[0-9a-fA-F]{3,4})\b")
RGB = re.compile(r"rgba?\(\s*([\d.]+)\s*,\s*([\d.]+)\s*,\s*([\d.]+)\s*(?:,\s*([\d.]+%?)\s*)?\)")
NAMED = re.compile(r"(?<![-\w])(white|black)(?![-\w])")

# Dark palette (warm, matches the cream light theme).
INK = (243, 237, 230)        # main text
SOFT = (201, 190, 177)       # secondary text
MUTED = (156, 144, 131)      # tertiary text
RAISED = (38, 34, 30)        # cards, menus, composer, pills (was white)
PANEL = (27, 24, 21)         # sidebar, quiet panels (was cream)
HOVER = (48, 43, 38)         # hover / selected rows
HOVER2 = (60, 54, 47)
LINE = (58, 51, 44)          # borders
LINE_STRONG = (82, 72, 62)
INVERT_BG = (243, 237, 230)  # primary (was near-black) buttons become light
INVERT_INK = (30, 27, 24)


def parse_color(tok: str):
    m = HEX.fullmatch(tok)
    if m:
        h = m.group(1)
        if len(h) in (3, 4):
            h = "".join(c * 2 for c in h)
        r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
        a = int(h[6:8], 16) / 255 if len(h) == 8 else 1.0
        return r, g, b, a
    m = RGB.fullmatch(tok)
    if m:
        a = m.group(4)
        if a is None:
            av = 1.0
        elif a.endswith("%"):
            av = float(a[:-1]) / 100
        else:
            av = float(a)
        return float(m.group(1)), float(m.group(2)), float(m.group(3)), av
    if tok == "white":
        return 255, 255, 255, 1.0
    if tok == "black":
        return 0, 0, 0, 1.0
    return None


def fmt(rgb, a=1.0):
    r, g, b = (int(round(max(0, min(255, v)))) for v in rgb)
    if a >= 0.999:
        return "#%02x%02x%02x" % (r, g, b)
    return "rgba(%d, %d, %d, %s)" % (r, g, b, ("%.3f" % a).rstrip("0").rstrip("."))


def hls(r, g, b):
    return colorsys.rgb_to_hls(r / 255, g / 255, b / 255)


def from_hls(h, l, s):
    r, g, b = colorsys.hls_to_rgb(h, max(0, min(1, l)), max(0, min(1, s)))
    return r * 255, g * 255, b * 255


def map_color(c, role: str) -> str:
    r, g, b, a = c
    h, l, s = hls(r, g, b)
    vivid = s > 0.42 and 0.18 < l < 0.86
    if role == "shadow":
        if l < 0.4:
            return fmt((0, 0, 0), min(0.6, a * 2.4 + 0.08))
        return fmt((0, 0, 0), 0.25)
    if a < 0.999:
        # Translucent tints: dark tints become light tints (and the reverse), at a similar strength.
        if l < 0.35:
            if role == "bg" and a > 0.25:  # scrims stay dark
                return fmt((0, 0, 0), min(0.7, a + 0.25))
            return fmt((255, 244, 232), min(0.5, a * 1.15))
        if vivid:
            return fmt((r, g, b), min(0.55, a * 1.5))
        return fmt((0, 0, 0), min(0.6, a))
    if role == "text":
        if vivid:
            # Keep the hue, lift it so it reads on dark.
            return fmt(from_hls(h, max(l, 0.68), min(s, 0.85)))
        if l > 0.9:
            return fmt(INVERT_INK)
        if l < 0.22:
            return fmt(INK)
        if l < 0.42:
            return fmt(SOFT)
        if l < 0.72:
            return fmt(MUTED)
        return fmt((110, 100, 90))
    if role == "border":
        if vivid:
            return fmt(from_hls(h, min(l, 0.5), s * 0.8))
        if l > 0.86:
            return fmt(LINE)
        if l > 0.6:
            return fmt(LINE_STRONG)
        if l < 0.25:
            return fmt(INVERT_BG)
        return fmt((110, 100, 90))
    # Backgrounds.
    if vivid:
        if l > 0.78:  # pale warm tints (badges, notices) -> deep warm tint
            return fmt(from_hls(h, 0.16, min(0.45, s)))
        return fmt((r, g, b))
    if l >= 0.985:
        return fmt(RAISED)
    if l >= 0.945:
        return fmt(PANEL)
    if l >= 0.9:
        return fmt(HOVER)
    if l >= 0.8:
        return fmt(HOVER2)
    if l < 0.3:
        return fmt(INVERT_BG)
    return fmt(from_hls(h, 1.05 - l, s * 0.5))


def role_for(prop: str) -> str:
    if prop in ("color", "fill", "caret-color", "-webkit-text-fill-color", "text-decoration-color", "accent-color"):
        return "text"
    if prop == "stroke":
        return "text"
    if prop.startswith("border") or prop.startswith("outline"):
        return "border"
    if prop == "box-shadow":
        return "shadow"
    return "bg"


def map_value(prop: str, val: str) -> str | None:
    if "var(" in val or "currentColor" in val and not HEX.search(val):
        if not HEX.search(val) and not RGB.search(val):
            return None
    role = role_for(prop)
    found = [False]

    def sub(m):
        c = parse_color(m.group(0))
        if c is None:
            return m.group(0)
        found[0] = True
        return map_color(c, role)

    out = HEX.sub(sub, val)
    out = RGB.sub(sub, out)
    if prop in ("color", "background", "background-color", "border", "border-color", "fill", "stroke"):
        out = NAMED.sub(sub, out)
    return out if found[0] else None


def strip_comments(css: str) -> str:
    return re.sub(r"/\*.*?\*/", "", css, flags=re.S)


def blocks(css: str):
    """Yield (prelude, body) for top-level blocks, recursing is done by the caller."""
    i, n = 0, len(css)
    while i < n:
        j = css.find("{", i)
        if j < 0:
            return
        prelude = css[i:j].strip()
        depth, k = 1, j + 1
        while k < n and depth:
            if css[k] == "{":
                depth += 1
            elif css[k] == "}":
                depth -= 1
            k += 1
        yield prelude, css[j + 1:k - 1]
        i = k


def prefix_selector(sel: str) -> str | None:
    parts = []
    for part in _split_commas(sel):
        p = part.strip()
        if not p or p.startswith(":root") or p.startswith("@"):
            continue
        if "dark-mode" in p:
            p = re.sub(r"^html\s+", "", p)
            p = re.sub(r"body\.dark-mode", "body", p, count=1)
        p = re.sub(r"^html(\.[\w-]+)*\s+", lambda m: "", p) if p.startswith("html") else p
        html_cls = ""
        m0 = re.match(r"^html((?:\.[\w-]+|:not\([^)]*\))*)\s*", part.strip())
        if m0 and not part.strip().startswith("html body") and m0.group(1):
            html_cls = m0.group(1)
        m = re.match(r"^body((?:\.[\w-]+|:not\([^)]*\)|\[[^\]]*\])*)(.*)$", p, flags=re.S)
        if m:
            parts.append("html%s body.dark-mode%s:not(#q#q#q#q)%s" % (html_cls, m.group(1), m.group(2)))
        elif p.startswith("html"):
            continue
        else:
            parts.append("%s %s" % (PREFIX if not html_cls else "html%s body.dark-mode:not(#q#q#q#q)" % html_cls, p))
    return ",\n".join(parts) if parts else None


def _split_commas(sel: str):
    out, depth, cur = [], 0, ""
    for ch in sel:
        if ch in "([":
            depth += 1
        elif ch in ")]":
            depth -= 1
        if ch == "," and depth == 0:
            out.append(cur)
            cur = ""
        else:
            cur += ch
    out.append(cur)
    return out


def decls(body: str):
    out, depth, cur = [], 0, ""
    for ch in body:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        if ch == ";" and depth == 0:
            out.append(cur)
            cur = ""
        else:
            cur += ch
    out.append(cur)
    for d in out:
        if ":" not in d:
            continue
        k, v = d.split(":", 1)
        yield k.strip().lower(), v.strip()


def convert(css: str, dark_rules: list, indent="") -> list[str]:
    lines = []
    for prelude, body in blocks(css):
        if prelude.startswith("@media") or prelude.startswith("@supports"):
            inner = convert(body, dark_rules, indent + "  ")
            if inner:
                lines.append("%s%s {" % (indent, prelude))
                lines.extend(inner)
                lines.append("%s}" % indent)
            continue
        if prelude.startswith("@"):
            continue
        if ":not(.dark-mode)" in prelude or "dark-mode)" in prelude:
            continue
        if "dark-mode" in prelude:
            sel = prefix_selector(prelude)
            if sel:
                ds = ["%s: %s !important" % (k, v.replace("!important", "").strip()) for k, v in decls(body) if k]
                if ds:
                    dark_rules.append("%s%s { %s; }" % (indent, sel, "; ".join(ds)))
            continue
        paper = bool(PAPER.search(prelude))
        out = []
        for k, v in decls(body):
            if k not in COLOR_PROPS:
                continue
            raw = v.replace("!important", "").strip()
            # Paper keeps its own (light-theme) colors; they only need !important to survive.
            mv = (raw if (HEX.search(raw) or RGB.search(raw)) else None) if paper else map_value(k, raw)
            if mv is None and raw.lower() in ("transparent", "none", "inherit", "currentcolor", "0"):
                # Keep "no color here" rules too, so the generated rules cascade like the light ones.
                mv = raw
            if mv:
                out.append("%s: %s !important" % (k, mv))
        if not out:
            continue
        sel = prefix_selector(prelude)
        if sel:
            lines.append("%s%s { %s; }" % (indent, sel, "; ".join(out)))
    return lines


DARK_EXTRA = r"""
/* ---------- Hand-tuned ---------- */
html body.dark-mode:not(#q#q#q#q) { background: #171512 !important; background-image: none !important; color: #f3ede6 !important; color-scheme: dark; }
html body.dark-mode.lp-app:not(#q#q#q#q) .lp-main,
html body.dark-mode.lp-app:not(#q#q#q#q) .lt-shell { background: transparent !important; }
html body.dark-mode:not(#q#q#q#q) input::placeholder,
html body.dark-mode:not(#q#q#q#q) textarea::placeholder { color: #8f8478 !important; opacity: 1; }
html body.dark-mode:not(#q#q#q#q) input, html body.dark-mode:not(#q#q#q#q) textarea, html body.dark-mode:not(#q#q#q#q) select { color: #f3ede6 !important; }
html body.dark-mode:not(#q#q#q#q) ::selection { background: rgba(228, 139, 61, 0.45); }

/* Lesson bar and board panel use the same warm dark as the chat box (they were a cool black with a light edge). */
html body.dark-mode:not(#q#q#q#q) #ltTbar { background: #26221e !important; border-color: #52483e !important; color: #f3ede6 !important; }
html body.dark-mode:not(#q#q#q#q) #ltTbar .lt-tb.lt-tb-play { background: #f3ede6 !important; color: #26221e !important; }
html body.dark-mode:not(#q#q#q#q) #ltFsRoot { background: #1f1c19 !important; border-color: #3a332c !important; }

html body.dark-mode:not(#q#q#q#q) #ltObExpandBtn#ltObExpandBtn { background: #26221e !important; border: 1px solid #52483e !important; color: #f3ede6 !important; box-shadow: 0 4px 14px rgba(0, 0, 0, 0.35) !important; }

/* Icon buttons light up softly on hover (they used to turn into a darker hole). */
html body.dark-mode:not(#q#q#q#q) .lt-icon-btn:hover,
html body.dark-mode:not(#q#q#q#q) .lt-icon-btn:focus-visible { background: rgba(243, 237, 230, 0.09) !important; color: #f3ede6 !important; }

/* Top bar: the same warm dark as the app (it was a see-through black). */
html body.dark-mode:not(#q#q#q#q) nav.navbar.lp-nav { background: rgba(27, 24, 21, 0.94) !important; box-shadow: 0 1px 0 #2e2823 !important; }

/* Plan badge next to the name (Free / Plus / Pro): its own colours win over the sidebar's text colour. */
html body.dark-mode.lp-app:not(#q#q#q#q):not(#q#q#q#q) .lp-side i.lp-side-plan.lp-side-plan { background: #3c362f !important; color: #d9cfc3 !important; }
html body.dark-mode.lp-app:not(#q#q#q#q):not(#q#q#q#q) .lp-side i.lp-side-plan.lp-side-plan.is-plus { background: #3a2a1d !important; color: #f0a874 !important; }
html body.dark-mode.lp-app:not(#q#q#q#q):not(#q#q#q#q) .lp-side i.lp-side-plan.lp-side-plan.is-pro { background: #f3ede6 !important; color: #1e1b18 !important; }

/* Subtitles: white bubble in light mode, dark bubble in dark mode. */
html body.dark-mode:not(#q#q#q#q) #ltCc .lt-cc-text { background: #24201c !important; color: #f3ede6 !important; border-color: #3d362f !important; box-shadow: 0 6px 18px rgba(0, 0, 0, 0.35) !important; }
html body.dark-mode:not(#q#q#q#q) #ltCc .lt-cc-text .lt-cc-word { background: #5a4518 !important; box-shadow: 0 0 0 2px #5a4518 !important; color: #ffe7a8 !important; }

/* The board is cream paper in both themes: its labels keep dark ink. */
html body.dark-mode:not(#q#q#q#q) #ltBoardStage .lt-board-head,
html body.dark-mode:not(#q#q#q#q) #ltBoardStage .lt-board-head *,
html body.dark-mode:not(#q#q#q#q) .lt-board-body .lt-page-label,
html body.dark-mode:not(#q#q#q#q) #ltBoardStage [class*="page-num"],
html body.dark-mode:not(#q#q#q#q) #ltBoardStage [class*="lt-page"] { color: #3b342d !important; }
html body.dark-mode:not(#q#q#q#q) #ltBoardStage { background: #1f1c19 !important; border-color: #3a332c !important; }

/* Tutor picker + board settings */
html body.dark-mode:not(#q#q#q#q) .lp-tutor-pick .lt-gear-pop { background: #26221e !important; border-color: #3a332c !important; color-scheme: dark; }
html body.dark-mode:not(#q#q#q#q) .lp-tutor-pick .lt-seg { background: #1b1815 !important; }
html body.dark-mode:not(#q#q#q#q) .lp-tutor-pick .lt-seg button { color: #b5aa9d !important; background: transparent !important; }
html body.dark-mode:not(#q#q#q#q) .lp-tutor-pick .lt-seg button.active { background: #3a342e !important; color: #f3ede6 !important; box-shadow: none !important; }
html body.dark-mode:not(#q#q#q#q) .lp-tutor-pick .lt-gear-pop .lt-done { background: #f3ede6 !important; color: #1e1b18 !important; }

/* Brownie points pill */
html body.dark-mode:not(#q#q#q#q) .lp-app-tr [class*="points"],
html body.dark-mode:not(#q#q#q#q) .lp-app-tr [class*="brownie"] { color: #f3c99c !important; }

/* Brownie points pill */
/* Brownie Points pill: the same warm cream pill in both themes (a brand mark, like the board paper). */
html body.dark-mode.lp-app:not(#q#q#q#q):not(#q#q#q#q) .lt-bp-pill,
html body.dark-mode:not(#q#q#q#q) .lt-bp-pill { background: #FFF6E8 !important; border-color: #D9C2A3 !important; color: #3B2418 !important; }
html body.dark-mode.lp-app:not(#q#q#q#q):not(#q#q#q#q) .lt-bp-pill *,
html body.dark-mode:not(#q#q#q#q) .lt-bp-pill * { color: #3B2418 !important; }
html body.dark-mode.lp-app:not(#q#q#q#q):not(#q#q#q#q) .lt-bp-pill .lt-bp-sep,
html body.dark-mode:not(#q#q#q#q) .lt-bp-pill .lt-bp-sep { background: #e8cfae !important; }
html body.dark-mode.lp-app:not(#q#q#q#q):not(#q#q#q#q) .lt-bp-pill .lt-bp-fire.is-cold b,
html body.dark-mode:not(#q#q#q#q) .lt-bp-pill .lt-bp-fire.is-cold b { color: #9a8a78 !important; }

/* Sidebar avatar + plan chips */
html body.dark-mode:not(#q#q#q#q) .lp-side-av { background: #f3ede6 !important; color: #1e1b18 !important; }

/* Settings (/dashboard): the generated rules cover the cards; these pick the button styles. */
html body.dark-mode.lp-app:not(#q#q#q#q):not(#q#q#q#q) .dashboard-card .btn-primary, html body.dark-mode.lp-app:not(#q#q#q#q):not(#q#q#q#q) .dashboard-card .btn-primary *,
html body.dark-mode.lp-app:not(#q#q#q#q):not(#q#q#q#q) .lp-usage-card .lp-usage-up { background: #f3ede6 !important; border-color: #f3ede6 !important; color: #1e1b18 !important; }
html body.dark-mode.lp-app:not(#q#q#q#q):not(#q#q#q#q) .logout-btn, html body.dark-mode.lp-app:not(#q#q#q#q):not(#q#q#q#q) #logoutBtn { background: transparent !important; border: 1px solid #7f2b20 !important; color: #f5a097 !important; }
html body.dark-mode.lp-app:not(#q#q#q#q):not(#q#q#q#q) .toggle-input:checked + .toggle-slider { background: #c4561a !important; }

/* Pricing */
html body.dark-mode:not(#q#q#q#q) .pr-card, html body.dark-mode:not(#q#q#q#q) .pr-faq details { color: #f3ede6 !important; }
"""


def main():
    gen, dark = [], []
    for name in SOURCES:
        p = CSS / name
        if not p.exists():
            continue
        css = strip_comments(p.read_text())
        lines = convert(css, dark)
        if lines:
            gen.append("/* ---- from %s ---- */" % name)
            gen.extend(lines)
    head = ("/* GENERATED by scripts/build_dark_css.py from the app's light styles. Do not edit by hand;\n"
            "   change the light CSS or DARK_EXTRA in the script and re-run it. */\n"
            "/* The old site-wide rule painted every element's text white; in the app, text inherits instead.\n"
            "   (First, so every rule below with the same weight wins over it.) */\n"
            "html body.dark-mode.lp-app:not(#q#q#q#q) * { color: inherit !important; }\n"
            "/* The board is cream paper in both themes. */\n"
            "html body.dark-mode:not(#q#q#q#q) .lt-nb-titlebar, html body.dark-mode:not(#q#q#q#q) .lt-board-body { color: #1e1b18 !important; }\n")
    body = "\n".join(gen) + "\n\n/* ---- dark rules already in the source files (kept, so they still win) ---- */\n" + "\n".join(dark) + "\n" + DARK_EXTRA
    OUT.write_text(head + body)
    print("wrote", OUT, len(body.splitlines()), "lines")


if __name__ == "__main__":
    main()
