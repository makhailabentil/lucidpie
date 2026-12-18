"""Plans, weekly limits, metering of real model usage, and applying PayPal plan orders."""
import importlib
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest


@pytest.fixture()
def meter(tmp_path, monkeypatch):
    monkeypatch.setenv("LUCIDPIE_USAGE_DB", str(tmp_path / "usage.json"))
    from lucidpie import usage_meter

    um = importlib.reload(usage_meter)
    yield um
    um.flush()


# ------------------------------------------------------------------ fake OpenAI client
class _Completions:
    def __init__(self):
        self.last = None

    def create(self, **kw):
        self.last = kw
        if kw.get("stream"):
            def gen():
                for t in ("Hello ", "there"):
                    yield SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content=t))], usage=None)
                if (kw.get("stream_options") or {}).get("include_usage"):
                    yield SimpleNamespace(choices=[], usage=SimpleNamespace(prompt_tokens=4000, completion_tokens=2000))
            return gen()
        return SimpleNamespace(model=kw["model"], choices=[SimpleNamespace(message=SimpleNamespace(content="ok"))],
                               usage=SimpleNamespace(prompt_tokens=1000, completion_tokens=100))


class _Images:
    def generate(self, **kw):
        return SimpleNamespace(data=[SimpleNamespace(b64_json="x")], usage=SimpleNamespace(input_tokens=200, output_tokens=400))

    def edit(self, **kw):
        return SimpleNamespace(data=[SimpleNamespace(b64_json="x")], usage=None)


class _Speech:
    def create(self, **kw):
        return SimpleNamespace(content=b"mp3")


def fake_client():
    return SimpleNamespace(chat=SimpleNamespace(completions=_Completions()), images=_Images(),
                           audio=SimpleNamespace(speech=_Speech()))


def week(um, uid):
    return um._load()["users"][uid]["weeks"][um.week_key()]


def test_meters_stream_chat_images_and_voice(meter):
    c = meter.instrument(fake_client())
    meter.set_user("u1")
    text = "".join(ch.choices[0].delta.content for ch in c.chat.completions.create(model="gpt-4o-mini", messages=[], stream=True))
    assert text == "Hello there"  # the usage-only chunk is swallowed
    c.chat.completions.create(model="gpt-4o-mini", messages=[{"role": "user", "content": "hi"}])
    c.images.generate(model="gpt-image-2.5-sunburst", prompt="neuron")
    c.images.edit(model="gpt-image-2.5-sunburst", prompt="neuron", image=b"")
    c.audio.speech.create(model="gpt-4o-mini-tts", voice="ash", input=" ".join(["word"] * 155))
    b = week(meter, "u1")
    assert b["llm_in"] == 5000 and b["llm_out"] == 2100
    assert b["images"] == 2 and abs(b["tts_minutes"] - 1.0) < 1e-6
    exp = (5000 * 0.15 + 2100 * 0.60) / 1e6 + (200 * 5 + 400 * 30) / 1e6 + 0.013 + 0.015 + (len(" ".join(["word"] * 155)) / 4) * 0.6 / 1e6
    assert abs(b["cost"] - exp) < 1e-6
    assert b["models"]["gpt-image-2.5-sunburst"]["estimated"] == 1  # edit had no usage: flat estimate


def test_cancelled_stream_is_estimated(meter):
    c = meter.instrument(fake_client())
    meter.set_user("u2")
    s = c.chat.completions.create(model="gpt-4o-mini", messages=[{"role": "user", "content": "x" * 400}], stream=True)
    for _ in s:
        break
    s.close()
    b = week(meter, "u2")
    assert b["llm_in"] == 100 and b["models"]["gpt-4o-mini"]["estimated"] == 1


def test_user_follows_bind_into_threads(meter):
    from concurrent.futures import ThreadPoolExecutor

    c = meter.instrument(fake_client())
    meter.set_user("u3")
    with ThreadPoolExecutor(1) as pool:
        pool.submit(meter.bind(lambda: c.chat.completions.create(model="gpt-4o-mini", messages=[]))).result()
        pool.submit(lambda: c.chat.completions.create(model="gpt-4o-mini", messages=[])).result()  # not bound
    assert week(meter, "u3")["calls"] == 1
    assert week(meter, "_unattributed")["calls"] == 1


def test_credits_weekly_then_packs_then_old_credits(meter, monkeypatch):
    from lucidpie import plans

    old = {"n": 1}  # one old-pack credit = 10 credits

    def take(uid, n):
        t = min(n, old["n"])
        old["n"] -= t
        return t
    monkeypatch.setattr(meter, "_legacy_balance", lambda uid: old["n"])
    monkeypatch.setattr(meter, "_legacy_take", take)
    free = plans.PLANS["free"]
    assert plans.question_cost() == 10 and plans.question_cost(2) == 10  # files don't cost extra
    for _ in range(10):  # 100 weekly credits
        assert meter.spend("u4", free, 10)
    st = meter.check("u4", free)
    assert st["allowed"] and st["remaining"] == 0 and st["extra"] == 10 and st["percent"] == 100
    assert meter.spend("u4", free, 10) and old["n"] == 0  # the old credit pays for it
    st = meter.check("u4", free)
    assert not st["allowed"] and st["reason"] == "credits"
    assert not meter.spend("u4", free, 10)
    assert meter.add_bonus("u4", 1000, 30, order_id="o1") == 1000
    assert meter.add_bonus("u4", 1000, 30, order_id="o1") == 1000  # same order twice: once
    assert meter.spend("u4", free, 15)
    assert meter.bonus_left("u4") == 985
    b = week(meter, "u4")
    assert b["credits"] == 100 and b["questions"] == 12 and b["extra_used"] == 25
    nxt = datetime.now(timezone.utc) + timedelta(days=7)
    assert meter.check("u4", free, now=nxt)["remaining"] == 100  # next week: fresh allowance


def test_cost_safety_cap(meter, monkeypatch):
    from lucidpie import plans

    monkeypatch.setattr(meter, "_legacy_balance", lambda uid: 0)
    meter.record("chat", "gpt-4o-mini", cost=0.80, user_id="u5")
    st = meter.check("u5", plans.PLANS["free"])
    assert not st["allowed"] and st["reason"] == "cost"


def test_plan_resolution_and_purchases():
    from lucidpie import plans

    now = datetime(2026, 12, 15, tzinfo=timezone.utc)
    assert plans.plan_for_user_record({}, now)["id"] == "free"
    assert plans.plan_for_user_record({"subscription": "unlimited"}, now)["id"] == "pro"
    assert plans.plan_for_user_record({"subscription": "pro"}, now)["id"] == "plus"
    assert plans.plan_for_user_record({"subscription": "single"}, now)["id"] == "free"
    u = {}
    plans.extend_plan(u, "plus_month", now)
    assert plans.plan_for_user_record(u, now)["id"] == "plus"
    first = u["plan_expires_at"]
    plans.extend_plan(u, "plus_month", now)  # buying again stacks
    assert u["plan_expires_at"] > first
    plans.extend_plan(u, "pro_year", now)  # upgrade starts now
    assert plans.plan_for_user_record(u, now)["id"] == "pro"
    assert plans.plan_for_user_record(u, now + timedelta(days=400))["id"] == "free"


def test_apply_plan_order_once(meter, monkeypatch):
    import sys
    import types

    if "httpx" not in sys.modules:
        try:
            import httpx  # noqa: F401
        except ImportError:
            monkeypatch.setitem(sys.modules, "httpx", types.ModuleType("httpx"))
    from lucidpie import auth, payments

    users = {"a@b.c": {"user_id": "u6", "email": "a@b.c", "name": "A"}}
    monkeypatch.setattr(auth, "load_users", lambda: users)
    monkeypatch.setattr(auth, "save_users", lambda u: None)
    import lucidpie.email_service as es

    monkeypatch.setattr(es, "send_upgrade_confirmation_email", lambda *a, **k: True)

    def order(pid, uid="u6", amount="19.99", status="COMPLETED"):
        return {"status": status, "purchase_units": [{"reference_id": f"lp|{pid}|{uid}",
                "payments": {"captures": [{"status": "COMPLETED", "amount": {"value": amount}}]}}]}

    assert not payments.apply_plan_order("u6", "o1", order("plus_month", uid="someone"))["ok"]
    assert not payments.apply_plan_order("u6", "o1", order("plus_month", amount="1.00"))["ok"]
    out = payments.apply_plan_order("u6", "o1", order("plus_month"))
    assert out["ok"] and out["plan"] == "plus"
    exp = users["a@b.c"]["plan_expires_at"]
    again = payments.apply_plan_order("u6", "o1", order("plus_month"))
    assert again["ok"] and again.get("already") and users["a@b.c"]["plan_expires_at"] == exp
    top = payments.apply_plan_order("u6", "o2", order("credits_1000", amount="10.00"))
    assert top["ok"] and meter.bonus_left("u6") == 1000


def test_reused_prompt_tokens_are_charged_at_the_discount(meter):
    """Prompt caching: the shared start of the tutor prompt is billed cheaper, and the meter counts that."""
    full = {"prompt_tokens": 5000, "completion_tokens": 1000}
    cached = {"prompt_tokens": 5000, "completion_tokens": 1000, "prompt_tokens_details": {"cached_tokens": 4608}}
    tok = meter.set_user("u-full")
    meter._record_chat("gpt-4.1-mini", full, [], 0)
    meter._user.reset(tok)
    tok = meter.set_user("u-cached")
    meter._record_chat("gpt-4.1-mini", cached, [], 0)
    meter._user.reset(tok)
    a = meter.week_usage("u-full")["cost"]
    b = meter.week_usage("u-cached")["cost"]
    pin, pout = meter._price("gpt-4.1-mini")
    assert a == pytest.approx((5000 * pin + 1000 * pout) / 1e6, rel=1e-3)
    assert b == pytest.approx(((5000 - 4608) * pin + 4608 * pin * 0.25 + 1000 * pout) / 1e6, rel=1e-3)
    assert b < a
    assert meter._cached_rate("gpt-4o-mini") == 0.5
    assert meter._cached_tokens(SimpleNamespace(prompt_tokens_details=SimpleNamespace(cached_tokens=128))) == 128
    assert meter._cached_tokens(None) == 0
