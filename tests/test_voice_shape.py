import shutil
import subprocess

import pytest

import deepinfra_tts as d


def _tone(secs=2.0):
    return subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", f"sine=f=220:d={secs}",
                           "-ar", "24000", "-ac", "1", "-f", "mp3", "pipe:1"], capture_output=True).stdout


def _dur(mp3):
    pcm = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-i", "pipe:0", "-ac", "1", "-ar", "24000",
                          "-f", "s16le", "pipe:1"], input=mp3, capture_output=True).stdout
    return len(pcm) / 2 / 24000


WORDS = [{"text": "Hi", "start": 0.1, "end": 0.4}, {"text": "!", "start": 0.4, "end": 0.45},
         {"text": "First", "start": 0.5, "end": 0.8}, {"text": ",", "start": 0.8, "end": 0.82},
         {"text": "we", "start": 0.85, "end": 1.0}, {"text": "go", "start": 1.0, "end": 1.3}]


def test_pause_plan_reaches_targets_and_skips_the_end():
    plan = d._pause_plan(WORDS, 400, 200)
    assert len(plan) == 2  # after "Hi!" and after "First,"
    (t1, a1), (t2, a2) = plan
    assert abs(a1 - (0.4 - 0.1)) < 1e-6 and 0.4 < t1 < 0.5
    assert abs(a2 - (0.2 - 0.05)) < 1e-6 and 0.8 < t2 < 0.85
    assert d._pause_plan(WORDS, 0, 0) == []


def _speech_like(words, total=1.6, rate=24000):
    """Tone where each word is, true silence in the gaps (like the voice), as mp3."""
    import array
    import math
    pcm = array.array("h", [0] * int(total * rate))
    for w in words:
        if not any(ch.isalnum() for ch in w["text"]):
            continue
        for i in range(int(w["start"] * rate), min(len(pcm), int(w["end"] * rate))):
            pcm[i] = int(8000 * math.sin(2 * math.pi * 180 * i / rate))
    return subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "s16le", "-ar", str(rate), "-ac", "1",
                           "-i", "pipe:0", "-b:a", "96k", "-f", "mp3", "pipe:1"], input=pcm.tobytes(),
                          capture_output=True).stdout


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg missing")
def test_reshape_adds_silence_in_real_gaps_and_moves_word_times():
    mp3 = _speech_like(WORDS)
    out, words = d.reshape(mp3, WORDS, 0.0, (400, 200))
    assert _dur(out) == pytest.approx(_dur(mp3) + 0.45, abs=0.08)
    by = {w["text"]: w for w in words}
    assert by["Hi"]["start"] == 0.1  # before any pause: unchanged
    assert by["First"]["start"] == pytest.approx(0.8, abs=0.03)  # +0.3
    assert by["go"]["start"] == pytest.approx(1.45, abs=0.03)  # +0.3 +0.15


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg missing")
def test_pauses_never_cut_into_sound():
    mp3 = _tone()  # no silent gaps anywhere
    out, words = d.reshape(mp3, WORDS, 0.0, (400, 200))
    assert _dur(out) == pytest.approx(_dur(mp3), abs=0.08) and words == WORDS


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg missing")
def test_pitch_keeps_length():
    mp3 = _tone()
    out, words = d.reshape(mp3, WORDS, 2.0, (0, 0))
    assert out != mp3 and _dur(out) == pytest.approx(_dur(mp3), abs=0.08) and words == WORDS


def test_settings_from_env(monkeypatch):
    monkeypatch.setenv("KOKORO_PITCH_GRAHAM", "1.5")
    monkeypatch.setenv("KOKORO_PAUSE_GRAHAM", "350,150")
    monkeypatch.setenv("KOKORO_VOICE_GRAHAM", "am_michael")
    assert d.pitch_for("graham") == 1.5 and d.pauses_for("graham") == (350, 150)
    assert d.voice_signature("graham") == "am_michael@+1.50~350,150?900"
    assert d.pitch_for("ginger") == 0.0 and d.pauses_for("am_puck") == (0, 0)


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg missing")
def test_polish_keeps_length_and_timings():
    mp3 = _tone()
    out, words = d.reshape(mp3, WORDS, 0.0, (0, 0), "mp3", ["denoise", "warm"])
    assert out != mp3 and _dur(out) == pytest.approx(_dur(mp3), abs=0.08) and words == WORDS


def test_speed_and_fx_settings(monkeypatch):
    monkeypatch.setenv("KOKORO_SPEED_GRAHAM", "0.92")
    monkeypatch.setenv("KOKORO_FX_GRAHAM", "denoise, warm, bogus")
    monkeypatch.delenv("KOKORO_PITCH_GRAHAM", raising=False)
    monkeypatch.delenv("KOKORO_PAUSE_GRAHAM", raising=False)
    monkeypatch.delenv("KOKORO_VOICE_GRAHAM", raising=False)
    assert d.speed_for("graham") == 0.92 and d.fx_for("graham") == ["denoise", "warm"]
    assert d.speed_for("am_puck") == 1.0 and d.fx_for("ginger") == []
    assert d.voice_signature("graham") == "am_pucksx0.92+denoise+warm?900".replace("pucks", "puck")


def test_lift_script_rises_on_word_before_comma():
    sc = d._lift_cmds(WORDS, 2.0, 1.0)
    parts = [p.split() for p in sc.split(";")]
    times = [float(p[0]) for p in parts]
    ratios = [float(p[3]) for p in parts]
    assert all(0.5 <= t <= 0.9 for t in times)  # only around "First," (0.5-0.8) and its settle
    assert ratios[0] == pytest.approx(1.0) and max(ratios) == pytest.approx(2 ** (2 / 12), rel=1e-3)
    assert ratios[-1] == pytest.approx(1.0)


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg missing")
def test_lift_runs_and_keeps_length():
    mp3 = _speech_like(WORDS)
    out, words = d.reshape(mp3, WORDS, 0.0, (0, 0), "mp3", [], 2.0)
    assert out != mp3 and _dur(out) == pytest.approx(_dur(mp3), abs=0.08) and words == WORDS


def _word_db(mp3, words):
    import array
    import math
    pcm = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-i", "pipe:0", "-ac", "1", "-ar", "24000",
                          "-f", "s16le", "pipe:1"], input=mp3, capture_output=True).stdout
    sm = array.array("h"); sm.frombytes(pcm)
    out = []
    for w in words:
        if not any(ch.isalnum() for ch in w["text"]):
            continue
        a, b = int((w["start"] + 0.02) * 24000), int((w["end"] - 0.02) * 24000)
        seg = sm[a:b]
        out.append(20 * math.log10((sum(x * x for x in seg) / max(1, len(seg))) ** 0.5 + 1e-9))
    return out


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg missing")
@pytest.mark.parametrize("kw", [dict(pauses=(500, 180)), dict(pauses=(500, 180), fx=["denoise", "warm"]),
                                dict(pauses=(500, 180), fx=["denoise", "warm"], lift=2.0),
                                dict(semitones=1.5, pauses=(500, 180))])
def test_every_word_is_where_its_timing_says_after_processing(kw):
    mp3 = _speech_like(WORDS)
    out, words = d.reshape(mp3, WORDS, kw.get("semitones", 0.0), kw["pauses"], "mp3", kw.get("fx"), kw.get("lift", 0.0))
    levels = _word_db(out, words)
    assert min(levels) > 40, levels  # sound inside every word window (silence would be ~0 dB on this scale)


def _voice(words, hz_of, total=1.6, rate=24000):
    """Tone per word whose frequency follows hz_of(word_index, fraction_through_word); silence between."""
    import array
    import math
    pcm = array.array("h", [0] * int(total * rate))
    real = [w for w in words if any(ch.isalnum() for ch in w["text"])]
    for i, w in enumerate(real):
        a, b = int(w["start"] * rate), min(len(pcm), int(w["end"] * rate))
        ph = 0.0
        for n in range(a, b):
            ph += 2 * math.pi * hz_of(i, (n - a) / max(1, b - a)) / rate
            pcm[n] = int(8000 * math.sin(ph))
    return subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "s16le", "-ar", str(rate), "-ac", "1",
                           "-i", "pipe:0", "-b:a", "96k", "-f", "mp3", "pipe:1"], input=pcm.tobytes(),
                          capture_output=True).stdout


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg missing")
def test_mirror_follows_the_lead_rise():
    follow = _voice(WORDS, lambda i, f: 120.0)
    lead = _voice(WORDS, lambda i, f: 220.0 * (2 ** (4 * f / 12) if i == 3 else 1.0))  # rises 4 st on "go"
    pts = d.mirror_contour(follow, WORDS, lead, WORDS, 1.0)
    assert pts, "no contour"
    go = [s for t, s in pts if t >= 1.0]
    rest = [s for t, s in pts if t < 1.0]
    assert max(go) > 1.5 and go[-1] > go[0]  # follower now rises through "go"
    assert all(abs(s) < 1.2 for s in rest)  # elsewhere both are flat: (almost) no change


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg missing")
def test_mirror_contour_applies_and_keeps_words_in_place():
    follow = _voice(WORDS, lambda i, f: 120.0)
    out, words = d.reshape(follow, WORDS, 0.0, (0, 0), "mp3", [], 0.0, [(1.1, 2.0), (1.25, 3.0)])
    assert out != follow and words == WORDS
    assert min(_word_db(out, words)) > 40


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg missing")
def test_expressive_widens_own_melody():
    # word 0 high (150 Hz), word 1 low (110 Hz), others in between: widening pushes high higher, low lower
    hz = {0: 150.0, 1: 110.0, 2: 128.0, 3: 128.0}
    v = _voice(WORDS, lambda i, f: hz[i])
    pts = d.expand_contour(v, WORDS, 1.6)
    hi = [s for t, s in pts if t < 0.4]
    lo = [s for t, s in pts if 0.5 <= t < 0.8]
    assert hi and lo and min(hi) > 0.8 and max(lo) < -0.8
    assert d.expand_contour(v, WORDS, 1.0) == []


def test_backup_host_off_without_key(monkeypatch):
    monkeypatch.delenv("TOGETHER_API_KEY", raising=False)
    assert not d.backup_available() and d.synthesize_backup("Hello there", "graham") is None


def test_backup_host_uses_same_voice_and_retries_without_speed(monkeypatch):
    import io
    import json
    import urllib.error
    import urllib.request
    monkeypatch.setenv("TOGETHER_API_KEY", "k")
    monkeypatch.delenv("KOKORO_FX_GRAHAM", raising=False)
    monkeypatch.delenv("KOKORO_VOICE_GRAHAM", raising=False)
    seen = []

    def fake(req, timeout=0):
        body = json.loads(req.data.decode())
        seen.append(body)
        if "speed" in body:
            raise urllib.error.HTTPError(req.full_url, 400, "bad", {}, io.BytesIO(b""))
        return io.BytesIO(b"ID3" + b"\x00" * 800)

    monkeypatch.setattr(urllib.request, "urlopen", fake)
    got = d.synthesize_backup("Hello there", "graham")
    assert got and got[1] == "audio/mpeg" and got[2] == []
    assert seen[0]["voice"] == "am_puck" and "speed" in seen[0] and "speed" not in seen[1]


def test_a_question_the_tutor_answers_gets_think_time():
    import deepinfra_tts as dd
    w = [{"text": "What's", "start": 0.0, "end": 0.2}, {"text": "in", "start": 0.2, "end": 0.3},
         {"text": "the", "start": 0.3, "end": 0.4}, {"text": "way?", "start": 0.4, "end": 0.6},
         {"text": "The", "start": 0.65, "end": 0.8}, {"text": "plus", "start": 0.8, "end": 1.0},
         {"text": "7.", "start": 1.0, "end": 1.2}]
    spans = dd._pause_spans(w, 0, 0, dd.think_ms())
    assert len(spans) == 1 and spans[0][2] == 0.6 and abs(spans[0][1] - 0.85) < 1e-6
    assert not dd._has_question(w[:4])  # a question with nothing after it (the student answers) is left alone
