import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, List, Optional


_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "how", "i", "in",
    "is", "it", "its", "of", "on", "or", "that", "the", "this", "to", "with", "what",
    "when", "where", "why", "you", "your", "we", "our",
    # common generic doc words
    "notes", "note", "document", "doc", "conversation", "chat", "new",
}


def sanitize_short_title(raw: str, fallback: str = "LucidNotes") -> str:
    t = (raw or "").strip()
    t = t.strip('"\'').strip()
    # Avoid trailing punctuation
    t = re.sub(r"[.!,:;]+$", "", t).strip()
    t = re.sub(r"\s+", " ", t).strip()
    if not t:
        return fallback
    return t[:80]


def _norm_title(t: str) -> str:
    return re.sub(r"\s+", " ", (t or "")).strip().lower()


def _split_camel(s: str) -> str:
    # "LogOdds" -> "Log Odds"
    return re.sub(r"([a-z])([A-Z])", r"\1 \2", s)


def _words(s: str) -> List[str]:
    parts = re.split(r"[^A-Za-z0-9]+", (s or "").strip())
    return [p for p in parts if p]


def _titlecase_phrase(s: str) -> str:
    w = _words(_split_camel(s))
    if not w:
        return ""
    out = []
    for tok in w:
        if tok.isupper() and len(tok) <= 5:
            out.append(tok)
        elif tok.isdigit():
            out.append(tok)
        else:
            out.append(tok[:1].upper() + tok[1:].lower())
    return " ".join(out).strip()


def title_hints_from_file_names(file_names: Optional[Iterable[str]], max_hints: int = 3) -> List[str]:
    if not file_names:
        return []
    hints: List[str] = []
    seen = set()
    for name in file_names:
        if not name:
            continue
        stem = Path(str(name)).stem
        # split on dots too (e.g., "0126.LogOdds" -> ["0126", "LogOdds"])
        for piece in re.split(r"[._\-\s]+", stem):
            piece = piece.strip()
            if not piece or piece.isdigit():
                continue
            phrase = _titlecase_phrase(piece)
            if not phrase:
                continue
            norm = _norm_title(phrase)
            if norm in seen:
                continue
            # avoid very generic stems
            if norm in _STOPWORDS:
                continue
            hints.append(phrase)
            seen.add(norm)
            if len(hints) >= max_hints:
                return hints
    return hints


def title_hints_from_text(text: str, max_hints: int = 3) -> List[str]:
    """
    Heuristic hints for de-duping titles. Intentionally lightweight (no NLP deps).
    """
    if not text:
        return []
    tokens = []
    for w in re.findall(r"[A-Za-z][A-Za-z0-9]{2,}", text):
        lw = w.lower()
        if lw in _STOPWORDS:
            continue
        tokens.append(w)
    # keep first unique words, title-cased
    hints: List[str] = []
    seen = set()
    for w in tokens:
        phrase = _titlecase_phrase(w)
        if not phrase:
            continue
        norm = _norm_title(phrase)
        if norm in seen:
            continue
        hints.append(phrase)
        seen.add(norm)
        if len(hints) >= max_hints:
            break
    return hints


def _compact_unique_hint(unique_hint: Optional[str]) -> str:
    if not unique_hint:
        return ""
    s = re.sub(r"[^A-Za-z0-9]+", "", str(unique_hint)).upper()
    if len(s) >= 4:
        return s[-4:]
    return s


def dedupe_title(
    candidate: str,
    existing_titles: List[str],
    *,
    hints: Optional[List[str]] = None,
    unique_hint: Optional[str] = None,
) -> str:
    """
    Make `candidate` unique vs `existing_titles` without using "(2)" suffixes.
    Prefer meaningful qualifiers (hints), then fall back to a short reference token.
    """
    cand = sanitize_short_title(candidate)
    existing_norm = {_norm_title(x) for x in existing_titles if x}
    if _norm_title(cand) not in existing_norm:
        return cand

    # De-dupe hints
    cleaned_hints: List[str] = []
    if hints:
        seen = set()
        for h in hints:
            hh = sanitize_short_title(_titlecase_phrase(h)).strip()
            if not hh:
                continue
            nh = _norm_title(hh)
            if nh in seen:
                continue
            # skip if already contained in base title
            if nh and nh in _norm_title(cand):
                continue
            cleaned_hints.append(hh)
            seen.add(nh)

    attempts: List[str] = []
    for h in cleaned_hints:
        attempts.append(sanitize_short_title(f"{cand} — {h}"))
    if len(cleaned_hints) >= 2:
        h1, h2 = cleaned_hints[0], cleaned_hints[1]
        attempts.append(sanitize_short_title(f"{cand} — {h1} {h2}"))

    # Date-based fallback (still human-readable)
    now = datetime.now(timezone.utc)
    attempts.append(sanitize_short_title(f"{cand} — {now.strftime('%b %Y')}"))
    attempts.append(sanitize_short_title(f"{cand} — {now.strftime('%b %d %Y')}"))

    # Hard uniqueness fallback (avoid "(2)")
    ref = _compact_unique_hint(unique_hint)
    if ref:
        attempts.append(sanitize_short_title(f"{cand} — {ref}"))

    for a in attempts:
        if _norm_title(a) and _norm_title(a) not in existing_norm:
            return a

    # Extremely unlikely (all attempts collide); return something stable.
    return sanitize_short_title(f"{cand} — {ref or '0000'}")

