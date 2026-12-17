"""Worked math the way people write it, with every number computed here (never by the language model).

  solve_steps("3x + 7 = 22")  -> rows of a both-sides solution:
      [{"eq": "3x + 7 = 22"}, {"move": "-7", "eq": "3x = 15"}, {"move": "÷3", "eq": "x = 5"}]
  column_work("×", "48.60", "15") -> a stacked multiplication with partial products and the total.

Linear equations in one variable only (the common case on a tutoring board). Anything this module can't
handle exactly returns None, and the board falls back to ordinary written lines.
"""
from __future__ import annotations

import re
from fractions import Fraction
from typing import Dict, List, Optional, Tuple

Lin = Tuple[Fraction, Fraction]  # a*x + b


_DEC = [False]  # the problem was written with decimals: answer in decimals too


def _fmt(q: Fraction) -> str:
    if q.denominator == 1:
        return str(q.numerator)
    d = q.denominator
    while d % 2 == 0:
        d //= 2
    while d % 5 == 0:
        d //= 5
    if _DEC[0] and d == 1:
        return format(float(q), "g")
    return f"{q.numerator}/{q.denominator}"


class _P:
    """Tiny recursive-descent parser for linear expressions in one variable (implicit multiplication ok)."""

    def __init__(self, s: str, var: str):
        self.t = re.findall(r"\d+\.\d+|\d+|[A-Za-z]|[()+\-*/×÷·]", s.replace("−", "-"))
        self.i = 0
        self.var = var

    def peek(self) -> str:
        return self.t[self.i] if self.i < len(self.t) else ""

    def take(self) -> str:
        tok = self.peek()
        self.i += 1
        return tok

    def expr(self) -> Lin:
        a, b = self.term()
        while self.peek() in ("+", "-"):
            op = self.take()
            c, d = self.term()
            a, b = (a + c, b + d) if op == "+" else (a - c, b - d)
        return a, b

    def term(self) -> Lin:
        a, b = self.factor()
        while True:
            p = self.peek()
            if p in ("*", "×", "·"):
                self.take()
                a, b = self._mul((a, b), self.factor())
            elif p in ("/", "÷"):
                self.take()
                c, d = self.factor()
                if c != 0 or d == 0:
                    raise ValueError("division by a variable")
                a, b = a / d, b / d
            elif p == "(" or p == self.var or re.fullmatch(r"\d+(\.\d+)?", p or ""):
                a, b = self._mul((a, b), self.factor())  # 3x, 2(x + 1), (x + 1)(2)
            else:
                return a, b

    def factor(self) -> Lin:
        p = self.take()
        if p == "-":
            a, b = self.factor()
            return -a, -b
        if p == "+":
            return self.factor()
        if p == "(":
            v = self.expr()
            if self.take() != ")":
                raise ValueError("bracket")
            return v
        if p == self.var:
            return Fraction(1), Fraction(0)
        if re.fullmatch(r"\d+(\.\d+)?", p or ""):
            return Fraction(0), Fraction(p)
        raise ValueError(f"unexpected {p!r}")

    @staticmethod
    def _mul(x: Lin, y: Lin) -> Lin:
        (a, b), (c, d) = x, y
        if a != 0 and c != 0:
            raise ValueError("not linear")
        return a * d + c * b, b * d


def _lin(s: str, var: str) -> Lin:
    p = _P(s, var)
    v = p.expr()
    if p.i != len(p.t):
        raise ValueError("trailing")
    return v


def _side(a: Fraction, b: Fraction, var: str) -> str:
    parts = []
    if a != 0:
        if a.denominator != 1 and not _DEC[0]:
            num = "" if abs(a.numerator) == 1 else str(abs(a.numerator))
            parts.append(("-" if a < 0 else "") + f"{num}{var}/{a.denominator}")  # x/2, 3x/4 (stacked on the board)
        else:
            coef = "" if a == 1 else "-" if a == -1 else _fmt(a)
            parts.append(f"{coef}{var}")
    if b != 0 or not parts:
        if parts:
            parts.append(("+ " if b > 0 else "- ") + _fmt(abs(b)))
        else:
            parts.append(_fmt(b))
    return " ".join(parts)


def _terms(side: str) -> List[str]:
    """Top-level signed terms of one side ("3x - 2 + x" -> ["3x", "-2", "x"])."""
    out, depth, cur = [], 0, ""
    for ch in side.replace("−", "-").replace(" ", ""):
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        if ch in "+-" and depth == 0 and cur:
            out.append(cur)
            cur = "-" if ch == "-" else ""
            continue
        cur += ch
    if cur:
        out.append(cur)
    return [t.lstrip("+") for t in out]


def _needs_tidy(side: str, tidy: str) -> bool:
    """True unless the tidy form is the same terms in another order ("3 + 2m" vs "2m + 3")."""
    return sorted(_terms(side)) != sorted(_terms(tidy))


def _flip(eq: str) -> str:
    left, right = [x.strip() for x in eq.split("=")]
    return f"{right} = {left}"


def solve_steps(equation: str) -> Optional[List[Dict[str, str]]]:
    if not isinstance(equation, str):
        return None
    # "2. 3x = 15" in a numbered recap: the "2." is the list number, not part of the equation
    equation = re.sub(r"^\s*(?:step\s*)?\d{1,2}\s*[.):]\s+(?=\S)", "", equation, flags=re.I)
    if equation.count("=") != 1:
        return None
    if re.search(r"\d\s+[xX]\s+\d", equation):
        return None  # "13 x 6 = 78": that x is "times", not a letter to solve for
    if re.search(r"[^0-9A-Za-z\s().+\-*/×÷·=−]", equation):
        return None  # powers, roots, inequalities: not a linear one-variable equation
    if re.search(r"[A-Za-z]\s*\(", equation):
        return None  # f(3), F(x): function notation, not a product
    _DEC[0] = "." in equation
    letters = sorted(set(re.findall(r"(?<![A-Za-z])[A-Za-z](?![A-Za-z])", equation)))
    if len(letters) != 1:
        return None
    var = letters[0]
    left_s, right_s = [x.strip() for x in equation.split("=")]
    try:
        (a, b), (c, d) = _lin(left_s, var), _lin(right_s, var)
    except Exception:  # noqa: BLE001
        return None
    if a == c:
        return None  # no single solution: leave it to the tutor's words
    lv, rv = bool(re.search(var, left_s)), bool(re.search(var, right_s))
    if (left_s.strip() == var and not rv) or (right_s.strip() == var and not lv):
        return None  # "Z = (130 - 100)/15" is working out a value, not solving: keep the tutor's lines
    if rv and not lv:
        # "17 = 3 + 2m": a person keeps the letter on the right (14 = 2m, 7 = m) rather than moving it across
        flipped = solve_steps(f"{right_s} = {left_s}")
        if not flipped:
            return None
        for r in flipped:
            r["eq"] = _flip(r["eq"])
        return flipped
    rows: List[Dict[str, str]] = [{"eq": f"{left_s} = {right_s}"}]
    expanded = f"{_side(a, b, var)} = {_side(c, d, var)}"
    if (re.sub(r"\s+", "", expanded) != re.sub(r"\s+", "", rows[0]["eq"])
            and (_needs_tidy(left_s, _side(a, b, var)) or _needs_tidy(right_s, _side(c, d, var)))):
        rows.append({"move": "expand" if "(" in equation else "combine", "eq": expanded})
    if c != 0:  # variable terms to the left
        mv = f"-{_fmt(c)}{var}" if c > 0 else f"+{_fmt(-c)}{var}"
        mv = mv.replace("-1" + var, "-" + var).replace("+1" + var, "+" + var)
        a, c = a - c, Fraction(0)
        rows.append({"move": mv, "eq": f"{_side(a, b, var)} = {_side(c, d, var)}"})
    if b != 0:  # constants to the right
        mv = f"-{_fmt(b)}" if b > 0 else f"+{_fmt(-b)}"
        d, b = d - b, Fraction(0)
        rows.append({"move": mv, "eq": f"{_side(a, b, var)} = {_side(c, d, var)}"})
    if a != 1:
        if a.denominator != 1 and not _DEC[0]:
            inv = 1 / a  # x/2 = 3 -> ×2 both sides
            mv = f"×{_fmt(inv)}" if inv > 0 else f"×({_fmt(inv)})"
        else:
            mv = f"÷{_fmt(a)}" if a > 0 else f"÷({_fmt(a)})"
        d, a = d / a, Fraction(1)
        rows.append({"move": mv, "eq": f"{var} = {_fmt(d)}"})
    rows[-1]["answer"] = "1"
    for r in rows[1:]:
        r["note"] = move_words(r.get("move", ""))
    return rows


def move_words(mv: str) -> str:
    """The note a teacher writes beside the line: "-7" -> "subtract 7 from both sides"."""
    mv = (mv or "").strip()
    if mv == "expand":
        return "expand brackets"
    if mv == "combine":
        return "combine like terms"
    m = re.match(r"^([-+×÷])\(?(.+?)\)?$", mv)
    if not m:
        return ""
    op, val = m.group(1), m.group(2)
    return {"-": f"subtract {val}", "+": f"add {val}", "×": f"multiply by {val}", "÷": f"divide by {val}"}[op]


def _dec(s: str) -> Optional[Tuple[int, int]]:
    s = str(s).strip().replace(",", "")
    m = re.fullmatch(r"(\d+)(?:\.(\d+))?", s)
    if not m:
        return None
    frac = m.group(2) or ""
    return int(m.group(1) + frac), len(frac)


def _show(n: int, places: int) -> str:
    if places == 0:
        return str(n)
    s = str(abs(n)).rjust(places + 1, "0")
    return ("-" if n < 0 else "") + s[:-places] + "." + s[-places:]


def column_work(op: str, a: str, b: str) -> Optional[Dict[str, object]]:
    """Stacked column arithmetic for + − × with non-negative decimals; every digit computed here."""
    op = {"*": "×", "x": "×", "-": "−", "−": "−", "+": "+", "×": "×"}.get(str(op).strip(), None)
    pa, pb = _dec(a), _dec(b)
    if not op or not pa or not pb:
        return None
    (ia, da), (ib, db) = pa, pb
    if op in ("+", "−"):
        p = max(da, db)
        x, y = ia * 10 ** (p - da), ib * 10 ** (p - db)
        if op == "−" and y > x:
            return None
        res = x + y if op == "+" else x - y
        return {"op": op, "rows": [_show(x, p), _show(y, p)], "result": _show(res, p)}
    # ×: one partial product per digit of the bottom number (no decimal points inside the work)
    digits = str(ib)
    partials = []
    for k, dch in enumerate(reversed(digits)):
        if dch == "0" and len(digits) > 1:
            continue
        partials.append({"value": str(ia * int(dch)), "shift": k})
    total = ia * ib
    return {"op": "×", "rows": [_show(ia, da), _show(ib, db)], "partials": partials if len(partials) > 1 else [],
            "result": _show(total, da + db)}


def value_of(expr: str) -> Optional[str]:
    """The exact value of a numbers-only expression ("15 ÷ 3" -> "5"), or None."""
    if not isinstance(expr, str) or re.search(r"[A-Za-z^]", expr):
        return None
    try:
        a, b = _lin(expr, "x")
    except Exception:  # noqa: BLE001
        return None
    if a != 0:
        return None
    _DEC[0] = "." in expr
    return _fmt(b)
