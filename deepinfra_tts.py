"""
Graham and Ginger's voices through DeepInfra's hosted Kokoro-82M (Puck and Heart).

Switched on by setting DEEPINFRA_API_KEY on the server. Returns the audio plus the time each word
starts and ends, so the subtitles and the mouth follow the real voice exactly.

Never raises: any problem returns None and the caller falls back to the next voice provider.
"""

from __future__ import annotations

import base64
import logging
import os
import re
import time
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

TUTOR_VOICES = {"graham": "am_puck", "ginger": "af_heart"}
MODEL = "hexgrad/Kokoro-82M"
_ASK_TIMES = [True]  # flips off if DeepInfra rejects the word-timing options
_FAILS: List[float] = []  # recent failure times, to skip a provider that is down instead of waiting on it


def api_key() -> str:
    return (os.getenv("DEEPINFRA_API_KEY") or os.getenv("DEEPINFRA_TOKEN") or "").strip()


def available() -> bool:
    return bool(api_key())


def voice_for(tutor: str) -> str:
    t = (tutor or "graham").strip().lower()
    if t.startswith("am_") or t.startswith("af_") or t.startswith("bm_") or t.startswith("bf_"):
        return t
    env = os.getenv("KOKORO_VOICE_" + ("GINGER" if t.startswith("ginger") else "GRAHAM"))
    if env:
        return env.strip()
    return TUTOR_VOICES["ginger" if t.startswith("ginger") else "graham"]


def _healthy() -> bool:
    now = time.time()
    while _FAILS and now - _FAILS[0] > 20:
        _FAILS.pop(0)
    # Three failures inside a minute: rest this provider for the rest of that minute.
    return len(_FAILS) < 3


def _decode_audio(raw: Any) -> Optional[bytes]:
    if not raw:
        return None
    if isinstance(raw, (bytes, bytearray)):
        return bytes(raw)
    s = str(raw)
    m = re.match(r"^data:[^;,]+;base64,(.*)$", s, re.S)
    if m:
        s = m.group(1)
    try:
        return base64.b64decode(s, validate=False)
    except Exception:  # noqa: BLE001
        return None


def pitch_for(tutor: str) -> float:
    """Semitones to raise (or lower) a tutor's voice: KOKORO_PITCH_GRAHAM / KOKORO_PITCH_GINGER (default 0)."""
    t = (tutor or "graham").strip().lower()
    if t.startswith(("am_", "af_", "bm_", "bf_")):
        return 0.0
    raw = os.getenv("KOKORO_PITCH_" + ("GINGER" if t.startswith("ginger") else "GRAHAM")) or "0"
    try:
        return max(-6.0, min(6.0, float(raw)))
    except ValueError:
        return 0.0


def _named(tutor: str) -> Optional[str]:
    t = (tutor or "graham").strip().lower()
    if t.startswith(("am_", "af_", "bm_", "bf_")):
        return None
    return "GINGER" if t.startswith("ginger") else "GRAHAM"


def speed_for(tutor: str) -> float:
    """How fast a tutor speaks, from the voice engine itself (pauses stretch naturally): KOKORO_SPEED_GRAHAM=0.92."""
    n = _named(tutor)
    try:
        return max(0.7, min(1.3, float(os.getenv("KOKORO_SPEED_" + n) or 1))) if n else 1.0
    except ValueError:
        return 1.0


FX_CHAINS = {
    # gentle broadband clean-up of hiss and grit the voice model leaves in some phrases
    "denoise": "afftdn=nr=12:nf=-45:tn=1",
    # chest and body below 180 Hz, softer nasal edge near 3.2 kHz, less hiss and sibilance above 7 kHz
    "warm": "highpass=f=60,lowshelf=g=4:f=180,equalizer=f=3200:t=q:w=1:g=-2.5,highshelf=g=-2:f=7000",
}


def lift_for(tutor: str) -> float:
    """Semitones of rise on the last word before a comma or question mark (Heart does this naturally; it tells the
    listener the thought continues, or that it is a question): KOKORO_LIFT_GRAHAM=2."""
    n = _named(tutor)
    try:
        return max(0.0, min(5.0, float(os.getenv("KOKORO_LIFT_" + n) or 0))) if n else 0.0
    except ValueError:
        return 0.0


def _lift_cmds(words: List[Dict[str, Any]], lift: float, base_ratio: float) -> str:
    """ffmpeg asendcmd script: a smooth rise across the word before each comma / question mark, then back."""
    cmds: List[str] = []
    real = [i for i, w in enumerate(words) if re.search(r"\w", str(w.get("text", "")))]
    for i, w in enumerate(words):
        tok = str(w.get("text", "")).strip()
        if tok not in (",", "?"):
            continue
        prev = next((words[j] for j in reversed(real) if j < i), None)
        if not prev:
            continue
        a, b = float(prev["start"]), float(prev["end"])
        if b - a < 0.06:
            continue
        steps = 5
        for k in range(steps + 1):
            t = a + (b - a) * (0.35 + 0.65 * k / steps)  # the rise lives in the back of the word
            r = base_ratio * 2 ** (lift * k / steps / 12.0)
            cmds.append(f"{t:.3f} rubberband pitch {r:.5f}")
        cmds.append(f"{b + 0.06:.3f} rubberband pitch {base_ratio:.5f}")
    return ";".join(cmds)


def mirror_for(tutor: str) -> Tuple[str, float]:
    """Follow another voice's intonation: KOKORO_MIRROR_GRAHAM="af_heart:1.0" (voice : strength 0-1.5)."""
    n = _named(tutor)
    raw = (os.getenv("KOKORO_MIRROR_" + n) or "") if n else ""
    if not raw:
        return "", 0.0
    v, _, st = raw.partition(":")
    try:
        return v.strip(), max(0.0, min(1.5, float(st or 1.0)))
    except ValueError:
        return v.strip(), 1.0


def _decode_f32(audio: bytes, rate: int = 24000):
    import subprocess

    import numpy as np

    out = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-i", "pipe:0", "-ac", "1", "-ar", str(rate),
                          "-f", "s16le", "pipe:1"], input=audio, capture_output=True, timeout=12).stdout
    return np.frombuffer(out, dtype=np.int16).astype(np.float32) / 32768.0


def _f0_track(x, rate: int = 24000):
    """(times, Hz or 0 when unvoiced) every 10 ms by normalised autocorrelation, 60-400 Hz."""
    import numpy as np

    hop, win = rate // 100, int(rate * 0.04)
    lo, hi = rate // 400, rate // 60
    times, f0 = [], []
    for s0 in range(0, max(0, len(x) - win), hop):
        fr = x[s0:s0 + win]
        fr = fr - fr.mean()
        e = float(np.dot(fr, fr))
        times.append((s0 + win / 2) / rate)
        if e < 1e-4 * win:
            f0.append(0.0)
            continue
        n = 1 << (2 * win - 1).bit_length()
        sp = np.fft.rfft(fr, n)
        ac = np.fft.irfft(sp * np.conj(sp), n)[:hi + 1]
        lag = lo + int(np.argmax(ac[lo:hi + 1]))
        f0.append(rate / lag if ac[lag] > 0.35 * ac[0] else 0.0)
    return np.array(times), np.array(f0)


def _onset(x, rate: int = 24000) -> float:
    import numpy as np

    idx = np.flatnonzero(np.abs(x) > 400 / 32768.0)
    return float(idx[0]) / rate if len(idx) else 0.0


def _thirds_semitones(times, f0, words, offset: float) -> List[Optional[float]]:
    """Median pitch (semitones vs the voice's own median) of each third of each real word."""
    import numpy as np

    voiced = f0[f0 > 0]
    if not len(voiced):
        return []
    ref = float(np.median(voiced))
    out: List[Optional[float]] = []
    for w in words:
        if not re.search(r"\w", str(w.get("text", ""))):
            continue
        a, b = float(w["start"]) + offset, float(w["end"]) + offset
        for k in range(3):
            lo_t, hi_t = a + (b - a) * k / 3, a + (b - a) * (k + 1) / 3
            sel = f0[(times >= lo_t) & (times < hi_t) & (f0 > 0)]
            out.append(12 * float(np.log2(np.median(sel) / ref)) if len(sel) else None)
    return out


def mirror_contour(follow_audio: bytes, follow_words: List[Dict[str, Any]], lead_audio: bytes,
                   lead_words: List[Dict[str, Any]], strength: float = 1.0) -> List[Tuple[float, float]]:
    """[(time in the follower's timeline, semitones)]: how much to move the follower so its rises and falls,
    third of a word by third of a word, follow the lead voice's (each measured against its own usual pitch)."""
    try:
        fx, lx = _decode_f32(follow_audio), _decode_f32(lead_audio)
        ft, ff = _f0_track(fx)
        lt, lf = _f0_track(lx)
        fr = [w for w in follow_words if re.search(r"\w", str(w.get("text", "")))]
        lr = [w for w in lead_words if re.search(r"\w", str(w.get("text", "")))]
        if not fr or len(fr) != len(lr):
            return []  # the two voices split the words differently: don't guess
        f_off = _onset(fx) - float(fr[0]["start"])
        l_off = _onset(lx) - float(lr[0]["start"])
        fs = _thirds_semitones(ft, ff, fr, max(0.0, f_off))
        ls = _thirds_semitones(lt, lf, lr, max(0.0, l_off))
    except Exception:  # noqa: BLE001
        return []
    pts: List[Tuple[float, float]] = []
    for i, w in enumerate(fr):
        a, b = float(w["start"]), float(w["end"])
        for k in range(3):
            j = i * 3 + k
            if j >= len(fs) or j >= len(ls) or fs[j] is None or ls[j] is None:
                continue
            shift = max(-4.0, min(4.0, strength * (ls[j] - fs[j])))
            pts.append((a + (b - a) * (k + 0.5) / 3, shift))
    return pts


def express_for(tutor: str) -> float:
    """Widen a voice's own melody (1 = as is, 1.5 = rises and dips half again as big): KOKORO_EXPRESS_GRAHAM=1.5.
    More animated, like Heart, while staying the voice's own speech pattern."""
    n = _named(tutor)
    try:
        return max(1.0, min(2.5, float(os.getenv("KOKORO_EXPRESS_" + n) or 1))) if n else 1.0
    except ValueError:
        return 1.0


def expand_contour(audio: bytes, words: List[Dict[str, Any]], gain: float) -> List[Tuple[float, float]]:
    """[(time, semitones)]: move each third of each word further from the voice's usual pitch by (gain - 1)."""
    if gain <= 1.0 or not words:
        return []
    try:
        x = _decode_f32(audio)
        t, f = _f0_track(x)
        real = [w for w in words if re.search(r"\w", str(w.get("text", "")))]
        if not real:
            return []
        off = max(0.0, _onset(x) - float(real[0]["start"]))
        rel = _thirds_semitones(t, f, real, off)
    except Exception:  # noqa: BLE001
        return []
    pts: List[Tuple[float, float]] = []
    for i, w in enumerate(real):
        a, b = float(w["start"]), float(w["end"])
        for k in range(3):
            j = i * 3 + k
            if j < len(rel) and rel[j] is not None:
                pts.append((a + (b - a) * (k + 0.5) / 3, max(-4.0, min(4.0, (gain - 1.0) * rel[j]))))
    return pts


def _contour_cmds(points: List[Tuple[float, float]], base_ratio: float) -> str:
    """asendcmd script that glides between the points (small steps every 20 ms), back to base after the last."""
    if not points:
        return ""
    pts = sorted(points)
    cmds: List[str] = []
    for (t0, s0), (t1, s1) in zip(pts, pts[1:] + [(pts[-1][0] + 0.12, 0.0)]):
        steps = max(1, int((t1 - t0) / 0.02))
        for k in range(steps):
            t = t0 + (t1 - t0) * k / steps
            sv = s0 + (s1 - s0) * k / steps
            cmds.append(f"{t:.3f} rubberband pitch {base_ratio * 2 ** (sv / 12.0):.5f}")
    cmds.append(f"{pts[-1][0] + 0.12:.3f} rubberband pitch {base_ratio:.5f}")
    return ";".join(cmds)


def fx_for(tutor: str) -> List[str]:
    """Sound polish for a tutor: KOKORO_FX_GRAHAM="denoise,warm" (applied in that order)."""
    n = _named(tutor)
    raw = os.getenv("KOKORO_FX_" + n, "") if n else ""
    return [x.strip() for x in raw.split(",") if x.strip() in FX_CHAINS]


def voice_signature(tutor: str) -> str:
    """What the voice actually is (speaker + pitch + pauses): stored recordings are filed under this, so changing
    any of them never replays recordings made with the old voice."""
    p = pitch_for(tutor)
    a, b = pauses_for(tutor)
    sp = speed_for(tutor)
    fx = fx_for(tutor)
    lf = lift_for(tutor)
    mv, mst = mirror_for(tutor)
    xg = express_for(tutor)
    return (voice_for(tutor) + (f"@{p:+.2f}" if p else "") + (f"~{a},{b}" if (a or b) else "")
            + (f"x{sp:.2f}" if sp != 1.0 else "") + ("+" + "+".join(fx) if fx else "")
            + (f"^{lf:.1f}" if lf else "") + (f"~{mv}:{mst:.2f}" if mv and mst else "")
            + (f"*{xg:.2f}" if xg > 1.0 else "") + (f"?{think_ms()}" if think_ms() else ""))


def shift_pitch(audio: bytes, semitones: float, fmt: str = "mp3") -> bytes:
    """Raise/lower pitch without changing speed or length (word timings stay exact). Keeps the voice's
    character (formants preserved) so a small lift sounds like a lighter voice, not a chipmunk.
    Returns the original audio if the shift can't be done."""
    if not audio or not semitones or fmt != "mp3":
        return audio
    import subprocess

    ratio = 2 ** (float(semitones) / 12.0)
    for af in (f"rubberband=pitch={ratio:.5f}:formant=preserved",
               f"asetrate=24000*{ratio:.5f},aresample=24000,atempo={1 / ratio:.5f}"):
        try:
            out = subprocess.run(
                ["ffmpeg", "-hide_banner", "-loglevel", "error", "-i", "pipe:0", "-af", af,
                 "-ac", "1", "-ar", "24000", "-b:a", "96k", "-f", "mp3", "pipe:1"],
                input=audio, capture_output=True, timeout=12,
            )
            if out.returncode == 0 and len(out.stdout) > 1000:
                return out.stdout
        except Exception:  # noqa: BLE001
            continue
    return audio


def pauses_for(tutor: str) -> Tuple[int, int]:
    """Least silence (ms) after a sentence and after a comma: KOKORO_PAUSE_GRAHAM="sentence,comma" (default off).
    Heart pauses naturally; some male voices run sentences together, which sounds rushed for a tutor."""
    t = (tutor or "graham").strip().lower()
    if t.startswith(("am_", "af_", "bm_", "bf_")):
        return 0, 0
    raw = os.getenv("KOKORO_PAUSE_" + ("GINGER" if t.startswith("ginger") else "GRAHAM")) or ""
    try:
        a, b = (raw.split(",") + ["0"])[:2]
        return max(0, min(1500, int(float(a)))), max(0, min(800, int(float(b))))
    except ValueError:
        return 0, 0


_SENT_END = re.compile(r"^[.!?]+$")
_CLAUSE = re.compile(r"^[,;:]+$")


def _pause_plan(words: List[Dict[str, Any]], sentence_ms: int, comma_ms: int) -> List[Tuple[float, float]]:
    """(time in seconds, seconds of silence to add) so the gap after each sentence/comma reaches the target."""
    return [(t, add) for t, add, _a, _b in _pause_spans(words, sentence_ms, comma_ms)]


def think_ms() -> int:
    """Silence after a question the tutor answers himself ("What's in the way? ... The plus 7."): time to think.
    KOKORO_THINK_MS, default 900."""
    try:
        return max(0, min(2000, int(float(os.getenv("KOKORO_THINK_MS") or 900))))
    except ValueError:
        return 900


def _has_question(words: List[Dict[str, Any]]) -> bool:
    toks = [str(w.get("text", "")).strip() for w in (words or [])]
    return any("?" in t and any(re.search(r"\w", x) for x in toks[i + 1:]) for i, t in enumerate(toks))


def _pause_spans(words: List[Dict[str, Any]], sentence_ms: int, comma_ms: int,
                 question_ms: int = 0) -> List[Tuple[float, float, float, float]]:
    """(middle of the gap, seconds to add, gap start, gap end) for each sentence/comma that needs a longer pause."""
    plan: List[Tuple[float, float, float, float]] = []
    real = [i for i, w in enumerate(words) if re.search(r"\w", str(w.get("text", "")))]
    for i, w in enumerate(words):
        tok = str(w.get("text", "")).strip()
        target = sentence_ms if _SENT_END.match(tok) else comma_ms if _CLAUSE.match(tok) else 0
        if question_ms and "?" in tok:
            target = max(target, question_ms)
        if not target:
            continue
        # "alone?" as one token: the pause goes right after that word
        prev = w if re.search(r"\w", tok) else next((words[j] for j in reversed(real) if j < i), None)
        nxt = next((words[j] for j in real if j > i), None)
        if not prev or not nxt:
            continue  # nothing follows: no pause needed at the very end
        gap = float(nxt["start"]) - float(prev["end"])
        add = target / 1000.0 - max(0.0, gap)
        if add > 0.02:
            a, b = float(prev["end"]), float(nxt["start"])
            plan.append(((a + b) / 2.0, add, a, b))
    return plan


def _align(pcm: bytes, rate: int, words: List[Dict[str, Any]]) -> bytes:
    """Line the audio up with the word timings again. Decoding mp3 (encoder delay) and pitch shifting (processing
    latency) both push the voice a little later than its timings; measured here from the first sound."""
    import array

    first = next((w for w in words or [] if re.search(r"\w", str(w.get("text", "")))), None)
    if not first or len(pcm) < rate:
        return pcm
    sm = array.array("h")
    sm.frombytes(pcm[: min(len(pcm), int((float(first["start"]) + 0.6) * rate) * 2)])
    onset = next((i for i, x in enumerate(sm) if abs(x) > 400), None)
    if onset is None:
        return pcm
    off = onset / rate - float(first["start"])
    if 0.004 < off < 0.3:
        cut = min(int(off * rate), onset)  # only ever trims the silence before the first word
        return pcm[cut * 2:]
    return pcm


def _quiet_spot(pcm: bytes, rate: int, a: float, b: float) -> Optional[int]:
    """Byte offset of the quietest 10 ms strictly inside the gap [a, b] (audio already lined up with the timings),
    or None if nothing there is actually quiet. Pauses go only where the voice is already silent."""
    import array

    n = len(pcm) // 2
    lo = max(0, int((a + 0.012) * rate))
    hi = min(n, int((b - 0.012) * rate))
    win = max(1, rate // 100)
    if hi - lo < win:
        return None
    sm = array.array("h")
    sm.frombytes(pcm[lo * 2:hi * 2])
    best, best_i = None, None
    for i in range(0, len(sm) - win, win // 2):
        e = sum(abs(x) for x in sm[i:i + win]) / win
        if best is None or e < best:
            best, best_i = e, i
    if best is None or best > 200:  # louder than about -44 dBFS: that is voice, not a gap
        return None
    return (lo + best_i + win // 2) * 2


def reshape(audio: bytes, words: List[Dict[str, Any]], semitones: float = 0.0,
            pauses: Tuple[int, int] = (0, 0), fmt: str = "mp3",
            fx: Optional[List[str]] = None, lift: float = 0.0,
            contour: Optional[List[Tuple[float, float]]] = None) -> Tuple[bytes, List[Dict[str, Any]]]:
    """Pitch and pauses in one pass. Silence is added inside the existing gaps (never inside a word) and every
    later word timing moves by the same amount, so subtitles and the mouth stay exact."""
    qms = think_ms() if words and _has_question(words) else 0
    spans = _pause_spans(words, pauses[0], pauses[1], qms) if words and (any(pauses) or qms) else []
    plan = [(t, add) for t, add, _a, _b in spans]
    fx = [x for x in (fx or []) if x in FX_CHAINS]
    lift_script = _lift_cmds(words or [], float(lift), 2 ** (float(semitones) / 12.0)) if lift else ""
    if contour:  # following another voice's intonation replaces the simple lift
        lift_script = _contour_cmds(contour, 2 ** (float(semitones) / 12.0))
    if (not semitones and not plan and not fx and not lift_script) or fmt != "mp3" or not audio:
        return audio, words
    import subprocess

    rate = 24000
    filt = []
    if semitones or lift_script:
        ratio = 2 ** (float(semitones) / 12.0)
        if lift_script:
            filt.append(f"asendcmd=c='{lift_script}'")
        filt.append(f"rubberband=pitch={ratio:.5f}:formant=preserved")
    filt += [FX_CHAINS[x] for x in fx]
    try:
        cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-i", "pipe:0"]
        if filt:
            cmd += ["-af", ",".join(filt)]
        dec = subprocess.run(cmd + ["-ac", "1", "-ar", str(rate), "-f", "s16le", "pipe:1"],
                             input=audio, capture_output=True, timeout=12)
        pcm = dec.stdout
        if dec.returncode == 0 and len(pcm) >= 1000:
            pcm = _align(pcm, rate, words or [])
        if dec.returncode != 0 or len(pcm) < 1000:
            if semitones or lift_script:  # this ffmpeg can't shift pitch: everything but the pitch
                return reshape(audio, words, 0.0, pauses, fmt, fx, 0.0, None)
            return audio, words
        out = bytearray()
        pos = 0
        done: List[Tuple[float, float]] = []
        for t, add, a, b in sorted(spans):
            cut = _quiet_spot(pcm, rate, a, b)
            if cut is None or cut < pos:
                continue  # no truly silent spot in this gap: leave it as the voice made it (never cut into a word)
            out += pcm[pos:cut]
            out += b"\x00\x00" * int(add * rate)
            pos = cut
            done.append((cut / 2 / rate, add))
        out += pcm[pos:]
        plan = done
        enc = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "s16le", "-ar", str(rate), "-ac", "1",
                              "-i", "pipe:0", "-b:a", "96k", "-f", "mp3", "pipe:1"],
                             input=bytes(out), capture_output=True, timeout=12)
        if enc.returncode != 0 or len(enc.stdout) < 1000:
            return audio, words
    except Exception:  # noqa: BLE001
        return audio, words
    moved = []
    for w in words or []:
        shift = sum(add for t, add in plan if t <= float(w.get("start", 0)))
        moved.append(dict(w, start=round(float(w["start"]) + shift, 3), end=round(float(w["end"]) + shift, 3)))
    return enc.stdout, moved


def synthesize(text: str, tutor: str = "graham", speed: float = 1.0, fmt: str = "mp3",
               timeout: float = 9.0, force: bool = False, pitch: Optional[float] = None,
               pauses: Optional[Tuple[int, int]] = None,
               fx: Optional[List[str]] = None,
               lift: Optional[float] = None,
               mirror: Optional[Tuple[str, float]] = None,
               express: Optional[float] = None) -> Optional[Tuple[bytes, str, List[Dict[str, Any]]]]:
    """Return (audio bytes, media type, words[{text,start,end}]) or None. force=True tries even while resting.
    pitch: semitones; pauses: (sentence ms, comma ms). None = the tutor's configured setting."""
    sp = float(speed or 1.0) * speed_for(tutor)
    mv, mst = mirror_for(tutor) if mirror is None else mirror
    lead = None
    if mv and mst > 0 and fmt == "mp3":
        import concurrent.futures as _cf

        with _cf.ThreadPoolExecutor(max_workers=2) as ex:
            f_main = ex.submit(_synthesize, text, tutor, sp, fmt, timeout, force)
            f_lead = ex.submit(_synthesize, text, mv, 1.0, fmt, timeout, force)
            got, lead = f_main.result(), f_lead.result()
    else:
        got = _synthesize(text, tutor, sp, fmt, timeout, force)
    if not got:
        return got
    contour = None
    if lead and got[2] and lead[2]:
        contour = mirror_contour(got[0], got[2], lead[0], lead[2], mst)
    xg = express_for(tutor) if express is None else max(1.0, min(2.5, float(express)))
    if not contour and xg > 1.0 and got[2] and fmt == "mp3":
        contour = expand_contour(got[0], got[2], xg)
    semis = pitch_for(tutor) if pitch is None else float(pitch)
    pz = pauses_for(tutor) if pauses is None else pauses
    fxs = fx_for(tutor) if fx is None else [x for x in fx if x in FX_CHAINS]
    lf = lift_for(tutor) if lift is None else max(0.0, min(5.0, float(lift)))
    if semis or any(pz) or fxs or lf or contour or (think_ms() and _has_question(got[2] or [])):
        audio, media, words = got
        audio, words = reshape(audio, words, semis, pz, fmt, fxs, lf, contour)
        return audio, media, words
    return got


def _synthesize(text: str, tutor: str = "graham", speed: float = 1.0, fmt: str = "mp3",
                timeout: float = 9.0, force: bool = False,
                _no_times: bool = False) -> Optional[Tuple[bytes, str, List[Dict[str, Any]]]]:
    key = api_key()
    if not key or not text or (not force and not _healthy()):
        return None
    base = (os.getenv("DEEPINFRA_BASE_URL") or "https://api.deepinfra.com").rstrip("/")
    body = {
        "text": text,
        "preset_voice": [voice_for(tutor)],
        "speed": max(0.5, min(2.0, float(speed or 1.0))),
        "output_format": fmt,
    }
    # Ask for the time each word is spoken (exact subtitles). If DeepInfra ever rejects the option,
    # retry without it and stop asking, so the voice itself never breaks over timings.
    if _ASK_TIMES[0] and not _no_times:
        body["return_timestamps"] = True
        body["timestamp_granularities"] = ["word"]
    try:
        import json as _json
        import urllib.error
        import urllib.request

        req = urllib.request.Request(
            f"{base}/v1/inference/{MODEL}",
            data=_json.dumps(body).encode("utf-8"),
            headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
            method="POST",
        )
        try:
            resp = urllib.request.urlopen(req, timeout=timeout)  # noqa: S310 (fixed https host)
            status, raw_body, ctype = resp.status, resp.read(), (resp.headers.get("Content-Type") or "").lower()
        except urllib.error.HTTPError as he:
            status, raw_body, ctype = he.code, he.read() or b"", ""

        class _R:  # tiny response shim
            status_code = status
            content = raw_body
            text = raw_body[:400].decode("utf-8", "replace")
            headers = {"content-type": ctype}

            @staticmethod
            def json():
                return _json.loads(raw_body.decode("utf-8"))

        r = _R()
        if r.status_code in (400, 422) and _ASK_TIMES[0] and not _no_times:
            # Retry this one call without word timings. Only if THAT works were the timings the problem;
            # a bad voice name or bad text must never switch timings off for everyone.
            logger.warning("deepinfra tts rejected a request (%s); retrying once without word timings", r.status_code)
            retry = _synthesize(text, tutor, speed, fmt, timeout, force, _no_times=True)
            if retry:
                _ASK_TIMES[0] = False
            return retry
        if r.status_code != 200:
            print("[tts] deepinfra http %s: %s" % (r.status_code, r.text[:200]))
            _FAILS.append(time.time())
            return None
        ctype = (r.headers.get("content-type") or "").lower()
        if ctype.startswith("audio/"):
            return r.content, ctype.split(";")[0], []
        data = r.json()
        audio = _decode_audio(data.get("audio"))
        if not audio:
            logger.warning("deepinfra tts: no audio in response")
            _FAILS.append(time.time())
            return None
        out_fmt = (data.get("output_format") or fmt or "mp3").lower()
        media = {"mp3": "audio/mpeg", "wav": "audio/wav", "opus": "audio/ogg", "flac": "audio/flac"}.get(out_fmt, "audio/mpeg")
        words = []
        if not data.get("words"):
            print("[tts] deepinfra: no word timings returned (keys: %s)" % ",".join(sorted(data.keys()))[:200])
        for w in data.get("words") or []:
            try:
                words.append({"text": str(w.get("text", "")), "start": float(w.get("start")), "end": float(w.get("end"))})
            except Exception:  # noqa: BLE001
                continue
        try:  # meter it like every other voice call (cheap: about $1 per million characters)
            from lucidpie import usage_meter

            cost = float((data.get("inference_status") or {}).get("cost") or 0.0) or len(text) * 0.99 / 1e6
            usage_meter.record("speech", "kokoro-82m-deepinfra", tokens_in=len(text) // 4, cost=cost,
                               tts_chars=len(text), tts_minutes=len(text.split()) / getattr(usage_meter, "SPOKEN_WPM", 150))
        except Exception:  # noqa: BLE001
            pass
        return audio, media, words
    except Exception as exc:  # noqa: BLE001
        print("[tts] deepinfra failed: %s" % exc)
        _FAILS.append(time.time())
        return None


def words_header(words: List[Dict[str, Any]], limit: int = 7000) -> str:
    """Compact word timings for a response header: JSON [[text,start,end],...] in plain ASCII."""
    import json

    out = []
    size = 2
    for w in words:
        item = [w["text"][:24], round(w["start"], 2), round(w["end"], 2)]
        enc = json.dumps(item, ensure_ascii=True, separators=(",", ":"))
        size += len(enc) + 1
        if size > limit:
            break
        out.append(item)
    return json.dumps(out, ensure_ascii=True, separators=(",", ":"))


# ---------------------------------------------------------------------------------------------------------------
# Backup host for the SAME voices (Kokoro on Together AI). If DeepInfra fails, Graham and Ginger still sound like
# themselves. Switched on by TOGETHER_API_KEY. No word timings from this host (subtitles and the mouth estimate),
# so pauses are left as the voice makes them; speed and the clean-up/warmth still apply.

TOGETHER_URL = "https://api.together.ai/v1/audio/speech"
TOGETHER_MODEL = os.getenv("TOGETHER_KOKORO_MODEL", "hexgrad/Kokoro-82M")


def together_key() -> str:
    return (os.getenv("TOGETHER_API_KEY") or "").strip()


def backup_available() -> bool:
    return bool(together_key())


def synthesize_backup(text: str, tutor: str = "graham", speed: float = 1.0,
                      timeout: float = 12.0) -> Optional[Tuple[bytes, str, List[Dict[str, Any]]]]:
    if not backup_available() or not (text or "").strip():
        return None
    import json as _json
    import urllib.error
    import urllib.request

    sp = max(0.5, min(2.0, float(speed or 1.0) * speed_for(tutor)))
    body = {"model": TOGETHER_MODEL, "input": text[:3000], "voice": voice_for(tutor), "response_format": "mp3",
            "speed": round(sp, 3)}
    for attempt in (body, {k: v for k, v in body.items() if k != "speed"}):
        try:
            req = urllib.request.Request(
                TOGETHER_URL, data=_json.dumps(attempt).encode("utf-8"), method="POST",
                headers={"Authorization": "Bearer " + together_key(), "Content-Type": "application/json"})
            resp = urllib.request.urlopen(req, timeout=timeout)  # noqa: S310 (fixed https host)
            audio = resp.read()
            if len(audio) < 500:
                return None
            fx = fx_for(tutor)
            if fx:
                audio, _ = reshape(audio, [], 0.0, (0, 0), "mp3", fx)
            return audio, "audio/mpeg", []
        except urllib.error.HTTPError as he:
            if he.code in (400, 422) and "speed" in attempt:
                continue  # this host may not take a speed: try once without it
            logger.warning("together kokoro failed: %s", he.code)
            return None
        except Exception as exc:  # noqa: BLE001
            logger.warning("together kokoro failed: %s", exc)
            return None
    return None
