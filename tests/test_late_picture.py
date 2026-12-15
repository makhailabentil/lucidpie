"""A picture the classifier asked for but that finished after the words streamed is still sent."""
import asyncio
import threading
import time

import board_contract as bc
import live_tutor as lt


class Resolver:
    def __init__(self, ready_after: float, ok: bool = True):
        self.t0, self.after, self.ok = time.monotonic(), ready_after, ok

    def wants(self):
        return True

    def subject(self):
        return "the human brain"

    def ready(self, subject, q):
        return self.ok and time.monotonic() - self.t0 >= self.after

    def settled(self):
        return time.monotonic() - self.t0 >= self.after


def photo_figure(v, question="", state=None):
    return {"type": "figure", "kind": "notebook_sketch", "items": [{"t": "photo", "src": "/x.png"}],
            "_notebook_sketch": {"subject": v["subject"], "strokes": []}}


def run(resolver, emitted, monkeypatch, wait=5.0):
    monkeypatch.setattr(bc, "compile_notebook", photo_figure)
    monkeypatch.setattr(lt, "LATE_PICTURE_WAIT_S", wait)
    guard = bc.LessonGuard("Can you teach me about neuroanatomy")
    return asyncio.run(lt._late_picture(bc, guard, resolver, "Can you teach me about neuroanatomy", emitted, len(emitted),
                                        lambda st, i: st, threading.Event(), time.monotonic()))


def test_late_picture_is_sent_when_it_finishes_after_the_words(monkeypatch):
    words = [{"say": "Neurons", "lines": ["Neurons"], "diagram": None}]
    step = run(Resolver(0.6), words, monkeypatch)
    assert step and step["diagram"]["items"][0]["t"] == "photo" and not step["new_page"] and step.get("notebook_sketch")
    assert len(step["lines"]) == 1


def test_no_late_picture_when_lesson_already_has_one_or_drawing_failed(monkeypatch):
    has = [{"diagram": {"type": "figure", "items": [{"t": "photo"}]}}]
    assert run(Resolver(0), has, monkeypatch) is None
    t0 = time.monotonic()
    assert run(Resolver(0.3, ok=False), [{"diagram": None}], monkeypatch) is None
    assert time.monotonic() - t0 < 2  # a failed drawing does not hold the lesson open


def test_gives_up_after_the_wait(monkeypatch):
    assert run(Resolver(10), [{"diagram": None}], monkeypatch, wait=0.5) is None
