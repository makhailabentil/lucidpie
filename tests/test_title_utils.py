import re

from lucidpie.title_utils import dedupe_title, title_hints_from_file_names


def test_dedupe_title_uses_hint_instead_of_numeric_suffix() -> None:
    existing = ["Word-Level Metrics in Text Analysis"]
    out = dedupe_title(
        "Word-Level Metrics in Text Analysis",
        existing,
        hints=["Log Odds"],
        unique_hint="abcd-1234",
    )
    assert out != existing[0]
    assert "(2)" not in out
    assert re.search(r"\(\d+\)", out) is None
    assert "Log Odds" in out or re.search(r"\b[A-Z0-9]{4}\b", out) is not None


def test_dedupe_title_falls_back_to_ref_if_hint_collides() -> None:
    cand = "Word-Level Metrics in Text Analysis"
    existing = [cand, f"{cand} — Log Odds"]
    out = dedupe_title(
        cand,
        existing,
        hints=["Log Odds"],
        unique_hint="abcd-1234",
    )
    assert out not in existing
    assert "(2)" not in out
    assert re.search(r"\(\d+\)", out) is None
    # If the semantic hint collides, we should still avoid numeric "(2)" and
    # produce a human-readable unique variant (date-based or reference-based).
    assert (re.search(r"\b[A-Z0-9]{4}\b", out) is not None) or (re.search(r"\b[A-Z][a-z]{2}\s+\d{4}\b", out) is not None)


def test_title_hints_from_file_names_splits_camelcase() -> None:
    hints = title_hints_from_file_names(["0126.LogOdds.pdf"])
    assert any(h == "Log Odds" for h in hints)

