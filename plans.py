"""LucidPie plans (Free / Plus / Pro) and weekly usage limits.

Everything is paid in credits, one currency across the Live Tutor and LucidNotes.
Each plan gets a weekly allowance (reset Monday 00:00 UTC). CREDIT_COSTS is what each action costs; it is
shown to people word for word on the pricing page. Each plan also keeps a weekly fair-use cost cap (real
metered API dollars) as a safety net. See usage_meter.py for the metering.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, Optional

# What each action costs, in credits (shown on the pricing page as is).
CREDIT_COSTS = {"question": 10, "attachment": 0, "note": 10, "classic": 10}
# Credits bought in the old packs (1 old credit = 1 generation) are worth this many new credits; they never expire.
LEGACY_CREDIT_VALUE = 10

PLANS: Dict[str, Dict[str, Any]] = {
    "free": {
        "id": "free",
        "name": "Free",
        "tagline": "Try Graham",
        "weekly_credits": 100,
        "weekly_cost_cap": 0.75,
        "price_month": 0.0,
        "price_year": 0.0,
        "features": [
            "100 credits every week",
            "Handwritten lessons, drawings and Graham's voice",
            "Quick Checks and Brownie Points",
            "LucidNotes study library",
        ],
    },
    "plus": {
        "id": "plus",
        "name": "Plus",
        "tagline": "For everyday studying",
        "weekly_credits": 1000,
        "weekly_cost_cap": 6.0,
        "price_month": 19.99,
        "price_year": 199.0,
        "features": [
            "1,000 credits every week",
            "Everything in Free",
            "Subjects, lesson history and Recap",
            "Upload slides, PDFs and homework photos",
        ],
    },
    "pro": {
        "id": "pro",
        "name": "Pro",
        "tagline": "For exam season and heavy courseloads",
        "weekly_credits": 3000,
        "weekly_cost_cap": 9.0,  # real dollars a week: keeps a maxed-out Pro year below its price (Dec 2026)
        "price_month": 49.99,
        "price_year": 499.0,
        "features": [
            "3,000 credits every week (3x Plus)",
            "Everything in Plus",
            "Priority for new features",
        ],
    },
}

# What the old credit packs map to. People who bought them keep these Live Tutor limits (no expiry for now);
# their remaining credits still work for LucidNotes. Change here to adjust the grandfathering.
LEGACY_PLAN_MAP = {"unlimited": "pro", "pro": "plus", "starter": "free", "single": "free"}

# What can be bought: (plan, period) -> price in USD and days of access added.
PURCHASES = {
    "plus_month": {"plan": "plus", "period": "month", "price": PLANS["plus"]["price_month"], "days": 31},
    "plus_year": {"plan": "plus", "period": "year", "price": PLANS["plus"]["price_year"], "days": 366},
    "pro_month": {"plan": "pro", "period": "month", "price": PLANS["pro"]["price_month"], "days": 31},
    "pro_year": {"plan": "pro", "period": "year", "price": PLANS["pro"]["price_year"], "days": 366},
    # Add credits (pay as you go, any plan): used only after the weekly credits run out; they last 12 months.
    # Bigger packs include bonus credits. Subscriptions stay about 2x better value per credit.
    "credits_400": {"topup": 400, "price": 5.00, "days": 365},
    "credits_1000": {"topup": 1000, "price": 10.00, "days": 365},
    "credits_2200": {"topup": 2200, "price": 20.00, "days": 365, "bonus": 200},
    "credits_6000": {"topup": 6000, "price": 50.00, "days": 365, "bonus": 1000},
}
CREDIT_PACKS = ["credits_400", "credits_1000", "credits_2200", "credits_6000"]

PURCHASE_LABELS = {
    "plus_month": "LucidPie Plus, 1 month",
    "plus_year": "LucidPie Plus, 1 year",
    "pro_month": "LucidPie Pro, 1 month",
    "pro_year": "LucidPie Pro, 1 year",
    "credits_400": "LucidPie, 400 credits",
    "credits_1000": "LucidPie, 1,000 credits",
    "credits_2200": "LucidPie, 2,200 credits",
    "credits_6000": "LucidPie, 6,000 credits",
}


def _parse_iso(value: Any) -> Optional[datetime]:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except Exception:  # noqa: BLE001
        return None


def plan_for_user_record(user: Optional[Dict[str, Any]], now: Optional[datetime] = None) -> Dict[str, Any]:
    """The plan a user record is on right now: an active purchased plan, else a grandfathered legacy plan, else Free."""
    now = now or datetime.now(timezone.utc)
    user = user or {}
    plan_id = str(user.get("plan") or "")
    expires = _parse_iso(user.get("plan_expires_at"))
    if plan_id in PLANS and plan_id != "free" and expires and expires > now:
        return dict(PLANS[plan_id], expires_at=expires.isoformat(), source="purchase")
    legacy = LEGACY_PLAN_MAP.get(str(user.get("subscription") or ""))
    if legacy and legacy != "free":
        return dict(PLANS[legacy], expires_at=None, source="legacy")
    return dict(PLANS["free"], expires_at=None, source="free")


def find_user_record(user_id: str) -> Optional[Dict[str, Any]]:
    try:
        from lucidpie.auth import load_users
    except ImportError:  # pragma: no cover
        from auth import load_users  # type: ignore
    for _email, user in (load_users() or {}).items():
        if user.get("user_id") == user_id:
            return user
    return None


def plan_for_user(user_id: str) -> Dict[str, Any]:
    return plan_for_user_record(find_user_record(user_id))


def extend_plan(user: Dict[str, Any], purchase_id: str, now: Optional[datetime] = None) -> Dict[str, Any]:
    """Apply a paid purchase to a user record (in place): switch to its plan and add its days.

    Buying the same plan again extends from the current expiry; switching plans starts the new plan now
    (an upgrade from Plus to Pro takes effect immediately)."""
    from datetime import timedelta

    now = now or datetime.now(timezone.utc)
    p = PURCHASES[purchase_id]
    if "plan" not in p:
        raise ValueError("not a plan purchase: " + purchase_id)
    cur = plan_for_user_record(user, now)
    start = now
    expires = _parse_iso(user.get("plan_expires_at"))
    if cur.get("source") == "purchase" and cur["id"] == p["plan"] and expires and expires > now:
        start = expires
    user["plan"] = p["plan"]
    user["plan_expires_at"] = (start + timedelta(days=p["days"])).isoformat()
    user["plan_period"] = p["period"]
    return user


def public_plans() -> Dict[str, Any]:
    keep = ("id", "name", "tagline", "weekly_credits", "price_month", "price_year", "features")
    out: Dict[str, Any] = {k: dict({f: v[f] for f in keep}, about_questions=v["weekly_credits"] // CREDIT_COSTS["question"])
                           for k, v in PLANS.items()}
    out["packs"] = [{"id": k, "credits": PURCHASES[k]["topup"], "price": PURCHASES[k]["price"], "days": PURCHASES[k]["days"],
                     "bonus": PURCHASES[k].get("bonus", 0), "about_questions": PURCHASES[k]["topup"] // CREDIT_COSTS["question"]}
                    for k in CREDIT_PACKS]
    out["costs"] = dict(CREDIT_COSTS)
    out["legacy_credit_value"] = LEGACY_CREDIT_VALUE
    return out


def question_cost(attachments: int = 0) -> int:
    return CREDIT_COSTS["question"] + CREDIT_COSTS["attachment"] * max(0, int(attachments or 0))
