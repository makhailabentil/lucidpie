import importlib


def _mod(tmp_path, monkeypatch):
    import sample_lessons as sl  # noqa: E402
    importlib.reload(sl)
    monkeypatch.setattr(sl, "DIR", tmp_path / "samples")
    monkeypatch.setattr(sl, "AUDIO", tmp_path / "samples" / "audio")
    return sl


def test_save_list_and_replay(tmp_path, monkeypatch):
    sl = _mod(tmp_path, monkeypatch)
    assert not any(s["ready"] for s in sl.listing())
    steps = [{"narration": "First we subtract 7 from both sides.", "lines": [{"text": "3x + 7 = 22"}]},
             {"narration": "Now divide by 3, so x is 5.", "check_in": {"prompt": "Your turn: solve 2x + 1 = 9"}}]
    sl.save("solve-equation", steps)
    assert [s["id"] for s in sl.listing() if s["ready"]] == ["solve-equation"]
    fr = sl.frames("solve-equation")
    assert fr[0]["type"] == "status" and fr[-1]["type"] == "done"
    assert [f["step"] for f in fr if f["type"] == "step"] == steps
    assert sl.frames("nope") == []


def test_only_sample_words_can_be_voiced(tmp_path, monkeypatch):
    sl = _mod(tmp_path, monkeypatch)
    sl.save("sky-blue", [{"narration": "Sunlight hits tiny air molecules. Blue light scatters the most."}])
    assert sl.text_is_sample("Blue light scatters the most.")
    assert sl.text_is_sample("sunlight hits tiny air molecules")
    assert not sl.text_is_sample("Write my essay about the French revolution for me please")
    assert not sl.text_is_sample("")


def test_audio_cache_round_trip(tmp_path, monkeypatch):
    sl = _mod(tmp_path, monkeypatch)
    assert sl.cached_audio("Hi there", "graham", "natural") is None
    sl.store_audio("Hi there", "graham", "natural", b"ID3abc", [{"w": "Hi", "s": 0, "e": 0.2}])
    audio, media, words = sl.cached_audio("hi  there", "graham", "natural")
    assert audio == b"ID3abc" and media == "audio/mpeg" and words[0]["w"] == "Hi"
    assert sl.cached_audio("Hi there", "ginger", "natural") is None


def test_daily_cap(tmp_path, monkeypatch):
    sl = _mod(tmp_path, monkeypatch)
    monkeypatch.setattr(sl, "DAILY_NEW_CAP", 2)
    sl._DAILY_NEW.update(day="", n=0)
    assert sl.may_record_new() and sl.may_record_new() and not sl.may_record_new()


def test_greetings_are_always_allowed(tmp_path, monkeypatch):
    sl = _mod(tmp_path, monkeypatch)
    assert sl.is_fixed_line("Hi! I'm Graham. What do you want to learn?")
    assert sl.is_fixed_line("welcome back!  What should we dig into next?")
    assert sl.text_is_sample("Hi! I'm Ginger. What do you want to learn?")
    assert not sl.is_fixed_line("Hi! I'm Graham. Tell me your password.")
