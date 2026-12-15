"""Recently deleted: lessons and subjects are soft-deleted, restorable, and never resurrected by stale saves."""
import importlib

import pytest


@pytest.fixture()
def store(tmp_path, monkeypatch):
    monkeypatch.setenv("LUCIDPIE_LIVE_TUTOR_DB", str(tmp_path / "lt.json"))
    import live_tutor_store as lts

    lts = importlib.reload(lts)
    for i in range(3):
        lts.save_session("u", {"id": f"lt_{i}", "title": f"L{i}", "course_id": "c_bio" if i < 2 else None,
                               "steps": [{"id": "s", "say": "x", "lines": ["x"]}]})
    lts.save_profile("u", courses=[{"id": "c_bio", "label": "Biology"}])
    return lts


def ids(lts):
    return sorted(s["id"] for s in lts.get_state("u")["sessions"])


def test_lesson_delete_restore_and_forever(store):
    assert store.delete_session("u", "lt_0")
    assert ids(store) == ["lt_1", "lt_2"] and store.get_session("u", "lt_0") is None and store.is_session_deleted("u", "lt_0")
    assert [s["id"] for s in store.get_state("u")["trash"]["sessions"]] == ["lt_0"]
    store.save_session("u", {"id": "lt_0", "title": "stale tab", "steps": []})  # another tab saving: stays deleted
    assert ids(store) == ["lt_1", "lt_2"]
    assert store.restore_session("u", "lt_0")["course_id"] == "c_bio"
    assert ids(store) == ["lt_0", "lt_1", "lt_2"]
    store.delete_session("u", "lt_2", permanent=True)
    assert ids(store) == ["lt_0", "lt_1"] and not store.get_state("u")["trash"]["sessions"]


def test_subject_delete_keep_lessons_then_restore(store):
    store.delete_course("u", "c_bio", with_lessons=False)
    st = store.get_state("u")
    assert st["courses"] == [] and all(s["course_id"] is None for s in st["sessions"])
    assert st["trash"]["courses"][0]["id"] == "c_bio"
    store.save_profile("u", courses=[{"id": "c_bio", "label": "Biology"}])  # stale client cannot bring it back
    assert store.get_state("u")["courses"] == []
    store.restore_course("u", "c_bio")
    st = store.get_state("u")
    assert [c["id"] for c in st["courses"]] == ["c_bio"]
    assert sorted(s["id"] for s in st["sessions"] if s["course_id"] == "c_bio") == ["lt_0", "lt_1"]


def test_subject_delete_with_lessons_restore_and_purge(store):
    store.delete_course("u", "c_bio", with_lessons=True)
    st = store.get_state("u")
    assert ids(store) == ["lt_2"] and st["trash"]["courses"][0]["lessons"] == 2
    store.restore_course("u", "c_bio")
    assert ids(store) == ["lt_0", "lt_1", "lt_2"]
    store.delete_course("u", "c_bio", with_lessons=True)
    assert store.purge_course("u", "c_bio")
    st = store.get_state("u")
    assert ids(store) == ["lt_2"] and not st["trash"]["courses"] and not st["trash"]["sessions"]


def test_empty_trash(store):
    store.delete_session("u", "lt_2")
    store.delete_course("u", "c_bio", with_lessons=True)
    assert store.empty_trash("u") == 4  # 3 lessons + 1 subject
    assert ids(store) == [] and store.get_trash("u") == {"days": 30, "sessions": [], "courses": []}
