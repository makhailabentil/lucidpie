"""Per-user usage metering for every OpenAI call (text, pictures, voice) and weekly limits.

How it works
- install() patches openai.OpenAI so every client made anywhere in the app is instrumented. Each call to
  chat.completions.create, images.generate / images.edit and audio.speech.create records its real token
  usage (streams ask for include_usage) and its dollar cost from PRICES.
- Calls are attributed to the user in the contextvar set by begin_question() / for_user(). Work handed to
  thread pools must be wrapped with bind(fn) so the user follows it (contextvars do not cross executors).
- Usage is kept per user per ISO week (Monday 00:00 UTC reset) plus daily site totals, in data/usage.json.

Prices are per 1M tokens (USD), Dec 2026 OpenAI list prices. Unknown models fall back to gpt-4o-mini rates
and are flagged in the record so they can be added here.
"""

from __future__ import annotations

import contextvars
import json
import os
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Dict, Optional

try:
    from lucidpie.database import DB_DIR
except ImportError:  # pragma: no cover
    from database import DB_DIR  # type: ignore

USAGE_PATH = Path(os.environ.get("LUCIDPIE_USAGE_DB") or (DB_DIR / "usage.json"))
KEEP_WEEKS = 12
KEEP_DAYS = 120

# model -> (input $/1M, output $/1M). Images: text input / image output. Speech: text input / audio output.
PRICES: Dict[str, tuple] = {
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-4o": (2.50, 10.00),
    "gpt-6-luna": (0.10, 0.50),
    "gpt-4.1": (2.00, 8.00),
    "gpt-4.1-mini": (0.40, 1.60),
    "gpt-5.6-luna": (0.20, 1.20),
    "gpt-6.1-terra": (1.00, 5.00),
    "gpt-5.4-mini": (0.75, 4.50),
    "gpt-6.2-sol": (2.00, 10.00),
    "gpt-image-2.5-sunburst": (5.00, 30.00),
    "gpt-image-2.5-flare": (5.00, 30.00),
    "gpt-image-2": (5.00, 40.00),
    "gpt-4o-mini-tts": (0.60, 12.00),
}
TTS_PER_MINUTE = {"gpt-4o-mini-tts": 0.015, "tts-1": 0.015}  # used when the API returns no audio token count
SPOKEN_WPM = 155.0
IMAGE_FALLBACK_COST = 0.013  # gpt-image-2.5 medium 1024x1024 when usage is missing

_user: contextvars.ContextVar[Optional[str]] = contextvars.ContextVar("lp_usage_user", default=None)
_lock = threading.RLock()
_data: Optional[Dict[str, Any]] = None
_dirty = False
_flusher: Optional[threading.Thread] = None


# ----------------------------------------------------------------------------- time windows
def week_key(now: Optional[datetime] = None) -> str:
    now = now or datetime.now(timezone.utc)
    y, w, _ = now.isocalendar()
    return f"{y}-W{w:02d}"


def week_resets_at(now: Optional[datetime] = None) -> datetime:
    now = now or datetime.now(timezone.utc)
    monday = (now - timedelta(days=now.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
    return monday + timedelta(days=7)


# ----------------------------------------------------------------------------- storage
def _load() -> Dict[str, Any]:
    global _data
    if _data is None:
        try:
            _data = json.loads(USAGE_PATH.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            _data = {}
        _data.setdefault("users", {})
        _data.setdefault("days", {})
    return _data


def _save_now() -> None:
    global _dirty
    with _lock:
        if not _dirty or _data is None:
            return
        tmp = USAGE_PATH.with_suffix(".json.tmp")
        tmp.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(json.dumps(_data, separators=(",", ":")), encoding="utf-8")
        os.replace(tmp, USAGE_PATH)
        _dirty = False


def _schedule_save() -> None:
    global _dirty, _flusher
    _dirty = True
    if _flusher is None or not _flusher.is_alive():
        def run() -> None:
            while True:
                time.sleep(3.0)
                try:
                    _save_now()
                except Exception as exc:  # noqa: BLE001
                    print(f"[usage] save failed: {exc}")
                if not _dirty:
                    return
        _flusher = threading.Thread(target=run, name="usage-flush", daemon=True)
        _flusher.start()


def flush() -> None:
    _save_now()


def _bucket(user_id: str, now: Optional[datetime] = None) -> Dict[str, Any]:
    d = _load()
    weeks = d["users"].setdefault(user_id, {}).setdefault("weeks", {})
    wk = week_key(now)
    b = weeks.get(wk)
    if b is None:
        b = weeks[wk] = {"credits": 0, "questions": 0, "cost": 0.0, "llm_in": 0, "llm_out": 0, "images": 0, "tts_chars": 0,
                         "tts_minutes": 0.0, "calls": 0, "models": {}}
        for old in sorted(weeks)[:-KEEP_WEEKS]:
            weeks.pop(old, None)
    return b


def _day(now: Optional[datetime] = None) -> Dict[str, Any]:
    d = _load()
    key = (now or datetime.now(timezone.utc)).strftime("%Y-%m-%d")
    b = d["days"].get(key)
    if b is None:
        b = d["days"][key] = {"questions": 0, "cost": 0.0, "llm_in": 0, "llm_out": 0, "images": 0, "tts_minutes": 0.0,
                              "users": []}
        for old in sorted(d["days"])[:-KEEP_DAYS]:
            d["days"].pop(old, None)
    return b


# ----------------------------------------------------------------------------- recording
def record(kind: str, model: str, *, tokens_in: int = 0, tokens_out: int = 0, cost: float = 0.0,
           tts_chars: int = 0, tts_minutes: float = 0.0, images: int = 0, estimated: bool = False,
           user_id: Optional[str] = None) -> None:
    uid = user_id or _user.get() or "_unattributed"
    with _lock:
        for b in (_bucket(uid), _day()):
            b["cost"] = round(b.get("cost", 0.0) + cost, 6)
            b["llm_in"] = b.get("llm_in", 0) + (tokens_in if kind == "chat" else 0)
            b["llm_out"] = b.get("llm_out", 0) + (tokens_out if kind == "chat" else 0)
            b["images"] = b.get("images", 0) + images
            b["tts_minutes"] = round(b.get("tts_minutes", 0.0) + tts_minutes, 4)
        b = _bucket(uid)
        b["tts_chars"] = b.get("tts_chars", 0) + tts_chars
        b["calls"] = b.get("calls", 0) + 1
        m = b["models"].setdefault(model or "?", {"calls": 0, "in": 0, "out": 0, "cost": 0.0})
        m["calls"] += 1
        m["in"] += tokens_in
        m["out"] += tokens_out
        m["cost"] = round(m["cost"] + cost, 6)
        if estimated:
            m["estimated"] = m.get("estimated", 0) + 1
        if (model or "") not in PRICES and kind != "speech":
            m["unpriced"] = True
        day = _day()
        if uid != "_unattributed" and uid not in day["users"]:
            day["users"].append(uid)
        _schedule_save()


def _price(model: str) -> tuple:
    base = str(model or "")
    for k, v in PRICES.items():
        if base == k or base.startswith(k + "-20"):
            return v
    return PRICES["gpt-4o-mini"]


def _usage_numbers(usage: Any) -> tuple:
    if usage is None:
        return None, None
    get = usage.get if isinstance(usage, dict) else (lambda k, d=None: getattr(usage, k, d))
    tin = get("prompt_tokens", None)
    if tin is None:
        tin = get("input_tokens", None)
    tout = get("completion_tokens", None)
    if tout is None:
        tout = get("output_tokens", None)
    return (int(tin) if tin is not None else None), (int(tout) if tout is not None else None)


def _msg_chars(messages: Any) -> int:
    n = 0
    for m in messages or []:
        c = m.get("content") if isinstance(m, dict) else None
        if isinstance(c, str):
            n += len(c)
        elif isinstance(c, list):
            for part in c:
                if isinstance(part, dict) and part.get("type") == "image_url":
                    n += 25500 * 4  # a high-detail 1024px image on gpt-4o-mini is ~25.5k tokens
                elif isinstance(part, dict):
                    n += len(str(part.get("text") or ""))
    return n


def _cached_tokens(usage: Any) -> int:
    """Input tokens the provider reused from an identical earlier prompt (billed at a discount)."""
    if usage is None:
        return 0
    get = usage.get if isinstance(usage, dict) else (lambda k, d=None: getattr(usage, k, d))
    det = get("prompt_tokens_details", None) or get("input_tokens_details", None)
    if det is None:
        return 0
    v = det.get("cached_tokens") if isinstance(det, dict) else getattr(det, "cached_tokens", None)
    try:
        return max(0, int(v or 0))
    except (TypeError, ValueError):
        return 0


def _cached_rate(model: str) -> float:
    """Share of the input price charged for cached input: gpt-4o family 50%, newer families 25%."""
    return 0.5 if str(model or "").startswith("gpt-4o") else 0.25


def _record_chat(model: str, usage: Any, messages: Any, out_chars: int) -> None:
    tin, tout = _usage_numbers(usage)
    est = tin is None or tout is None
    if tin is None:
        tin = _msg_chars(messages) // 4
    if tout is None:
        tout = max(0, out_chars // 4)
    pin, pout = _price(model)
    cached = min(tin, _cached_tokens(usage))
    cost = (tin - cached) * pin / 1e6 + cached * pin * _cached_rate(model) / 1e6 + tout * pout / 1e6
    record("chat", model, tokens_in=tin, tokens_out=tout, cost=cost, estimated=est)


class _MeteredStream:
    """Wraps a streaming chat response: passes content chunks through, records usage at the end."""

    def __init__(self, stream: Any, model: str, messages: Any):
        self._s = stream
        self._model = model
        self._messages = messages
        self._chars = 0
        self._usage = None
        self._done = False

    def __getattr__(self, name: str) -> Any:
        return getattr(self._s, name)

    def __iter__(self):
        try:
            for chunk in self._s:
                u = getattr(chunk, "usage", None)
                if u:
                    self._usage = u
                choices = getattr(chunk, "choices", None)
                if not choices:
                    continue  # the final usage-only chunk
                try:
                    self._chars += len(choices[0].delta.content or "")
                except Exception:  # noqa: BLE001
                    pass
                yield chunk
        finally:
            self._finish()

    def _finish(self) -> None:
        if self._done:
            return
        self._done = True
        try:
            _record_chat(self._model, self._usage, self._messages, self._chars)
        except Exception as exc:  # noqa: BLE001
            print(f"[usage] stream record failed: {exc}")

    def close(self) -> None:
        try:
            closer = getattr(self._s, "close", None)
            if callable(closer):
                closer()
        finally:
            self._finish()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False


def _wrap_chat(create: Callable) -> Callable:
    def metered(*args: Any, **kwargs: Any) -> Any:
        model = str(kwargs.get("model") or "")
        if kwargs.get("stream") and "stream_options" not in kwargs:
            kwargs["stream_options"] = {"include_usage": True}
        try:
            resp = create(*args, **kwargs)
        except TypeError as exc:
            if "stream_options" in str(exc):
                kwargs.pop("stream_options", None)
                resp = create(*args, **kwargs)
            else:
                raise
        if kwargs.get("stream"):
            return _MeteredStream(resp, model, kwargs.get("messages"))
        try:
            text = ""
            try:
                text = resp.choices[0].message.content or ""
            except Exception:  # noqa: BLE001
                pass
            _record_chat(str(getattr(resp, "model", "") or model), getattr(resp, "usage", None), kwargs.get("messages"), len(text))
        except Exception as exc:  # noqa: BLE001
            print(f"[usage] chat record failed: {exc}")
        return resp
    metered.__lp_metered__ = True  # type: ignore[attr-defined]
    return metered


def _wrap_image(fn: Callable) -> Callable:
    def metered(*args: Any, **kwargs: Any) -> Any:
        resp = fn(*args, **kwargs)
        try:
            model = str(kwargs.get("model") or "")
            n = len(getattr(resp, "data", None) or []) or int(kwargs.get("n") or 1)
            usage = getattr(resp, "usage", None)
            tin, tout = _usage_numbers(usage)
            pin, pout = _price(model)
            if tout is None:
                cost, est = IMAGE_FALLBACK_COST * n, True
            else:
                cost, est = (tin or 0) * pin / 1e6 + tout * pout / 1e6, False
            record("image", model, tokens_in=tin or 0, tokens_out=tout or 0, cost=cost, images=n, estimated=est)
        except Exception as exc:  # noqa: BLE001
            print(f"[usage] image record failed: {exc}")
        return resp
    metered.__lp_metered__ = True  # type: ignore[attr-defined]
    return metered


def _wrap_speech(fn: Callable) -> Callable:
    def metered(*args: Any, **kwargs: Any) -> Any:
        resp = fn(*args, **kwargs)
        try:
            model = str(kwargs.get("model") or "")
            text = str(kwargs.get("input") or "")
            minutes = len(text.split()) / SPOKEN_WPM
            pin, _pout = _price(model) if model in PRICES else (0.0, 0.0)
            per_min = TTS_PER_MINUTE.get(model, 0.015)
            cost = (len(text) / 4) * pin / 1e6 + minutes * per_min
            if model.startswith("tts-1"):
                cost = len(text) * 15.0 / 1e6
            record("speech", model, tokens_in=len(text) // 4, cost=cost, tts_chars=len(text), tts_minutes=minutes,
                   estimated=True)
        except Exception as exc:  # noqa: BLE001
            print(f"[usage] speech record failed: {exc}")
        return resp
    metered.__lp_metered__ = True  # type: ignore[attr-defined]
    return metered


def instrument(client: Any) -> Any:
    """Meter one OpenAI client instance (safe to call twice; never raises)."""
    if client is None or getattr(client, "__lp_metered__", False):
        return client
    try:
        comp = client.chat.completions
        if not getattr(comp.create, "__lp_metered__", False):
            comp.create = _wrap_chat(comp.create)
    except Exception as exc:  # noqa: BLE001
        print(f"[usage] could not meter chat: {exc}")
    try:
        imgs = client.images
        for name in ("generate", "edit"):
            fn = getattr(imgs, name, None)
            if fn and not getattr(fn, "__lp_metered__", False):
                setattr(imgs, name, _wrap_image(fn))
    except Exception as exc:  # noqa: BLE001
        print(f"[usage] could not meter images: {exc}")
    try:
        sp = client.audio.speech
        if not getattr(sp.create, "__lp_metered__", False):
            sp.create = _wrap_speech(sp.create)
    except Exception as exc:  # noqa: BLE001
        print(f"[usage] could not meter speech: {exc}")
    try:
        client.__lp_metered__ = True
    except Exception:  # noqa: BLE001
        pass
    return client


_installed = False


def install() -> bool:
    """Meter every openai.OpenAI client created from now on."""
    global _installed
    if _installed:
        return True
    try:
        import openai  # noqa: F401
        from openai import OpenAI
    except Exception:  # noqa: BLE001
        return False
    orig_init = OpenAI.__init__
    if getattr(orig_init, "__lp_metered__", False):
        _installed = True
        return True

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        orig_init(self, *args, **kwargs)
        instrument(self)

    __init__.__lp_metered__ = True  # type: ignore[attr-defined]
    OpenAI.__init__ = __init__  # type: ignore[method-assign]
    _installed = True
    return True


# ----------------------------------------------------------------------------- attribution
def set_user(user_id: Optional[str]) -> contextvars.Token:
    return _user.set(user_id)


def current_user() -> Optional[str]:
    return _user.get()


def bind(fn: Callable) -> Callable:
    """Carry the current user (and other context) into a thread pool / executor."""
    ctx = contextvars.copy_context()

    def run(*args: Any, **kwargs: Any) -> Any:
        return ctx.run(fn, *args, **kwargs)
    return run


# ----------------------------------------------------------------------------- credits and limits
LEGACY_CREDIT_VALUE = 10  # one old-pack credit = 10 credits (kept in sync with plans.LEGACY_CREDIT_VALUE)


def _legacy_balance(user_id: str) -> int:
    """Credits left from the old packs (auth's credit store), in old units."""
    try:
        try:
            from lucidpie.auth import get_user_credits
        except ImportError:  # pragma: no cover
            from auth import get_user_credits  # type: ignore
        return max(0, int(get_user_credits(user_id) or 0))
    except Exception:  # noqa: BLE001
        return 0


def _legacy_take(user_id: str, n: int) -> int:
    """Use up to n old-pack credits; returns how many were used."""
    try:
        try:
            from lucidpie.auth import use_credit
        except ImportError:  # pragma: no cover
            from auth import use_credit  # type: ignore
    except Exception:  # noqa: BLE001
        return 0
    took = 0
    for _ in range(max(0, int(n))):
        if not use_credit(user_id):
            break
        took += 1
    return took


def week_usage(user_id: str, now: Optional[datetime] = None) -> Dict[str, Any]:
    with _lock:
        d = _load()
        b = ((d["users"].get(user_id) or {}).get("weeks") or {}).get(week_key(now)) or {}
        return {"credits": int(b.get("credits", 0)), "questions": int(b.get("questions", 0)), "cost": float(b.get("cost", 0.0))}


def _bonus_list(user_id: str, now: Optional[datetime] = None) -> list:
    """Live (unexpired, unused) extra-credit packs, oldest first."""
    now = now or datetime.now(timezone.utc)
    u = _load()["users"].setdefault(user_id, {})
    keep = []
    for b in u.get("bonus") or []:
        try:
            exp = datetime.fromisoformat(str(b.get("expires")))
        except Exception:  # noqa: BLE001
            continue
        if exp > now and int(b.get("left", 0)) > 0:
            keep.append(b)
    u["bonus"] = keep
    return keep


def bonus_left(user_id: str, now: Optional[datetime] = None) -> int:
    with _lock:
        return sum(int(b.get("left", 0)) for b in _bonus_list(user_id, now))


def add_bonus(user_id: str, credits: int, days: int, order_id: str = "", now: Optional[datetime] = None) -> int:
    """Add an extra-credit pack (once per order). Returns the extra credits now available in packs."""
    now = now or datetime.now(timezone.utc)
    with _lock:
        packs = _bonus_list(user_id, now)
        orders = _load()["users"][user_id].setdefault("bonus_orders", [])
        if order_id and any(o.get("order") == order_id for o in orders):
            return sum(int(b.get("left", 0)) for b in packs)
        packs.append({"left": int(credits), "expires": (now + timedelta(days=days)).isoformat(), "order": order_id})
        if order_id:
            orders.append({"order": order_id, "at": now.isoformat()})
        _schedule_save()
        return sum(int(b.get("left", 0)) for b in packs)


def check(user_id: str, plan: Dict[str, Any], need: int = 10, now: Optional[datetime] = None) -> Dict[str, Any]:
    """Can this user spend `need` credits now? Returns allowed + the numbers the UI shows.

    Weekly credits are used first, then extra-credit packs (oldest first), then old-pack credits."""
    u = week_usage(user_id, now)
    limit = int(plan.get("weekly_credits") or 0)
    cap = float(plan.get("weekly_cost_cap") or 0)
    week_left = max(0, limit - u["credits"])
    packs = bonus_left(user_id, now)
    legacy = _legacy_balance(user_id) * LEGACY_CREDIT_VALUE
    extra = packs + legacy
    cap_eff = cap * (1 + extra / max(1, limit)) if cap else 0
    reason = None
    if week_left + extra < need:
        reason = "credits"
    elif cap_eff and u["cost"] >= cap_eff:
        reason = "cost"
    pct_c = (u["credits"] / limit) if limit else 0.0
    pct_cost = (u["cost"] / cap_eff) if cap_eff else 0.0
    return {
        "allowed": reason is None,
        "reason": reason,
        # One honest number for the usage bar: the larger of weekly credits used and the fair-use cap used.
        "percent": int(round(min(1.0, max(pct_c, pct_cost)) * 100)),
        "heavy": pct_cost > pct_c + 0.1,
        "plan": plan.get("id"),
        "plan_name": plan.get("name"),
        "used": u["credits"],
        "limit": limit,
        "remaining": week_left if reason != "cost" else 0,
        "extra": extra,
        "packs": packs,
        "legacy": legacy,
        "need": need,
        "questions": u["questions"],
        "resets_at": week_resets_at(now).isoformat(),
    }


def spend(user_id: str, plan: Dict[str, Any], amount: int, kind: str = "question", now: Optional[datetime] = None) -> bool:
    """Take `amount` credits: weekly allowance first, then packs, then old-pack credits. All or nothing."""
    amount = max(0, int(amount))
    with _lock:
        st = check(user_id, plan, need=amount, now=now)
        if not st["allowed"]:
            return False
        b = _bucket(user_id, now)
        from_week = min(amount, st["remaining"])
        b["credits"] = b.get("credits", 0) + from_week
        rest = amount - from_week
        for pack in _bonus_list(user_id, now):
            if rest <= 0:
                break
            take = min(rest, int(pack["left"]))
            pack["left"] = int(pack["left"]) - take
            rest -= take
        if rest > 0:
            need_old = -(-rest // LEGACY_CREDIT_VALUE)  # round up
            _legacy_take(user_id, need_old)
            rest = 0
        b["extra_used"] = b.get("extra_used", 0) + (amount - from_week)
        kinds = b.setdefault("spent", {})
        kinds[kind] = kinds.get(kind, 0) + amount
        if kind == "question":
            b["questions"] = b.get("questions", 0) + 1
        day = _day(now)
        day["credits"] = day.get("credits", 0) + amount
        if kind == "question":
            day["questions"] += 1
        if user_id not in day["users"]:
            day["users"].append(user_id)
        _schedule_save()
        return True


def site_summary(days: int = 30) -> Dict[str, Any]:
    """Totals for the owner: questions, users, real API cost and per-question cost over the last N days."""
    with _lock:
        d = _load()
        keys = sorted(d["days"])[-days:]
        tot = {"questions": 0, "credits": 0, "cost": 0.0, "llm_in": 0, "llm_out": 0, "images": 0, "tts_minutes": 0.0}
        users = set()
        for k in keys:
            b = d["days"][k]
            for f in tot:
                tot[f] += b.get(f, 0)
            users.update(b.get("users") or [])
        tot["cost"] = round(tot["cost"], 4)
        tot["active_users"] = len(users)
        tot["cost_per_question"] = round(tot["cost"] / tot["questions"], 4) if tot["questions"] else None
        tot["days"] = {k: d["days"][k] | {"users": len(d["days"][k].get("users") or [])} for k in keys}
        return tot
