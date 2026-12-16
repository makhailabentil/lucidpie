import model_compat as mc


class _Completions:
    def __init__(self, reject):
        self.reject, self.calls = reject, []

    def create(self, **kw):
        self.calls.append(kw)
        if self.reject and ("max_tokens" in kw or "temperature" in kw):
            raise Exception("Unsupported parameter: 'max_tokens' is not supported with this model. Use 'max_completion_tokens' instead.")
        return "ok"


class _Client:
    def __init__(self, reject):
        self.chat = type("C", (), {})()
        self.chat.completions = _Completions(reject)


def test_old_models_unchanged():
    c = _Client(False)
    assert mc.create_chat(c, model="gpt-4o-mini", messages=[], max_tokens=10, temperature=0.3) == "ok"
    assert c.chat.completions.calls == [dict(model="gpt-4o-mini", messages=[], max_tokens=10, temperature=0.3)]


def test_new_models_adapt_once_then_remember():
    c = _Client(True)
    assert mc.create_chat(c, model="gpt-6-luna-test", messages=[], max_tokens=10, temperature=0.3) == "ok"
    assert c.chat.completions.calls[-1] == dict(model="gpt-6-luna-test", messages=[], max_completion_tokens=10)
    n = len(c.chat.completions.calls)
    mc.create_chat(c, model="gpt-6-luna-test", messages=[], max_tokens=10, temperature=0.3)
    assert len(c.chat.completions.calls) == n + 1  # straight to the form it accepts


def test_other_errors_raise():
    class Boom(_Completions):
        def create(self, **kw):
            raise Exception("rate limit")
    c = _Client(False); c.chat.completions = Boom(False)
    try:
        mc.create_chat(c, model="x", messages=[])
    except Exception as e:
        assert "rate limit" in str(e)
    else:
        raise AssertionError
