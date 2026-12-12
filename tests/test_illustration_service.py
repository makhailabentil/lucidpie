"""Tests for Tier-2 Wikimedia lookup helpers and graceful fallback."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from illustration_service import (  # noqa: E402
    enrich_step_with_tier2,
    needs_tier2,
    normalize_reference_query,
    preflight_quality_ok,
)


def test_normalize_reference_query():
    assert normalize_reference_query("  One Direction  ") == "One Direction"
    assert len(normalize_reference_query("x" * 400)) == 160


def test_needs_tier2_heuristics():
    assert needs_tier2("Tell the story of how One Direction formed")
    assert needs_tier2("Who was Ada Lovelace?", {"tier": 1})
    assert needs_tier2("anything", {"tier": 2})
    assert needs_tier2("anything", {"reference_query": "Big Ben"})
    assert not needs_tier2("Derive the quadratic formula")


def test_enrich_falls_back_without_network_match():
    step = {
        "say": "Here's the cast.",
        "lines": ["Five soloists"],
        "diagram": {"type": "flow", "boxes": ["A", "B"]},
        "tier": 2,
        "reference_query": "",
    }
    out = enrich_step_with_tier2(step, "Derive Dijkstra without people")
    # Empty query + no people cues → soft fallback to Tier 1, diagram preserved
    assert out["diagram"]["type"] == "flow"
    assert out.get("illustration_status") in (
        "fallback_tier1_no_query",
        "fallback_tier1",
        "reference_ready",
    )


def test_preflight_quality_ok():
    assert preflight_quality_ok({"thumburl": "https://upload.wikimedia.org/x.jpg"})
    assert not preflight_quality_ok({})
    assert not preflight_quality_ok({"thumburl": "ftp://nope"})
