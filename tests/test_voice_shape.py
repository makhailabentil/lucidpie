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


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg missing")
def test_reshape_adds_silence_and_moves_word_times():
    mp3 = _tone()
    out, words = d.reshape(mp3, WORDS, 0.0, (400, 200))
    assert _dur(out) == pytest.approx(_dur(mp3) + 0.45, abs=0.08)
    by = {w["text"]: w for w in words}
    assert by["Hi"]["start"] == 0.1  # before any pause: unchanged
    assert by["First"]["start"] == pytest.approx(0.8, abs=0.01)  # +0.3
    assert by["go"]["start"] == pytest.approx(1.45, abs=0.01)  # +0.3 +0.15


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
    assert d.voice_signature("graham") == "am_michael@+1.50~350,150"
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
    assert d.voice_signature("graham") == "am_pucksx0.92+denoise+warm".replace("pucks", "puck")
