"""LucidNotes study library: organize, review, and section handoff to the tutor."""

import json
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from starlette.testclient import TestClient

from lucidpie import notes_api
from lucidpie.notes_studio import (
    compose_note_document,
    note_to_markdown,
    organize_source,
    review_from_note,
    section_context,
    try_openai_note,
    tutor_href,
)

LECTURE = """
# Photosynthesis

Photosynthesis converts light energy into chemical energy in plants.

## Light reactions
The light reactions happen in the thylakoid membrane. Chlorophyll absorbs light and splits water, releasing oxygen. ATP and NADPH are produced. Remember: oxygen comes from water, not CO2.

Chlorophyll: the green pigment that captures photons.
Photosystem II: the complex that splits water first.
Photosystem I: the complex that produces NADPH.

## Calvin cycle
The Calvin cycle happens in the stroma. Rubisco fixes CO2 onto RuBP. A common mix-up is thinking one turn makes glucose. It takes six turns for one glucose.

Rubisco: the enzyme that fixes carbon dioxide.
G3P: the sugar precursor exported from the cycle.

## Why it matters
Be able to trace an electron from water to NADPH, and name where ATP is made.
"""


def test_lecture_becomes_sections_terms_and_remember():
    note = organize_source(LECTURE, fallback_title="Study notes", source_kind="paste", source_label="Pasted notes")
    assert note["title"] == "Photosynthesis"
    headings = [section["heading"] for section in note["sections"]]
    assert "Light reactions" in headings
    assert "Calvin cycle" in headings
    assert headings[0] != "Photosynthesis"
    terms = {term["term"] for term in note["key_terms"]}
    assert "Chlorophyll" in terms
    assert "Rubisco" in terms
    assert any("oxygen" in item.lower() and "water" in item.lower() for item in note["remember"])
    assert note["sections"][0]["id"] == "s1"
    blob = " ".join(
        [note["summary"]]
        + [section.get("summary") or "" for section in note["sections"]]
        + [" ".join(section.get("points") or []) for section in note["sections"]]
    ).lower()
    assert "thylakoid" in blob
    assert all("##" not in item for item in note["remember"])


def test_short_headed_lecture_is_not_a_blank_outline():
    text = """# Cells

Cells are the basic unit of life.

## Membrane
The membrane controls what enters. Remember: the membrane is selectively permeable.

Phospholipid: a molecule with a hydrophilic head and hydrophobic tails.
"""
    note = organize_source(text)
    headings = [section["heading"] for section in note["sections"]]
    assert "Membrane" in headings
    assert "What this chapter covers" not in headings
    assert any(term["term"] == "Phospholipid" for term in note["key_terms"])


def test_short_chapter_is_an_outline_not_a_fake_lecture():
    note = compose_note_document("chapter", "Krebs cycle", "")
    assert note["title"] == "Krebs cycle"
    assert note["source_kind"] == "chapter"
    assert len(note["sections"]) >= 3
    joined = note_to_markdown(note).lower()
    assert "krebs cycle" in joined
    assert "paste" in note["summary"].lower()


def test_review_quiz_answers_match_the_note():
    note = organize_source(LECTURE)
    review = review_from_note(note)
    assert len(review["flashcards"]) >= 4
    assert review["quiz"], "a lecture with key terms should produce a quiz"
    for question in review["quiz"]:
        assert question["choices"][question["answer"]] == question["answer_text"]
    again = review_from_note(note)
    assert [q["answer"] for q in again["quiz"]] == [q["answer"] for q in review["quiz"]]


def test_section_context_is_only_that_section():
    note = organize_source(LECTURE)
    light = next(section for section in note["sections"] if section["heading"] == "Light reactions")
    context = section_context(note, light["id"])
    assert "Light reactions" in context
    assert "Calvin cycle" not in context
    assert "Rubisco" not in context
    href = tutor_href("sess-1", light["id"], light["heading"])
    assert "session_id=sess-1" in href
    assert "section=" + light["id"] in href
    assert href.startswith("/live-tutor?")


def test_markdown_round_trip_has_headings():
    note = organize_source(LECTURE)
    markdown = note_to_markdown(note)
    assert markdown.startswith("# Photosynthesis")
    assert "## Light reactions" in markdown
    assert "**Chlorophyll**" in markdown


def test_openai_json_is_normalized_and_failure_returns_none():
    payload = {
        "title": "Mitosis",
        "summary": "Cells divide.",
        "key_terms": [{"term": "Spindle", "definition": "The fiber structure that moves chromosomes."}],
        "remember": ["Sister chromatids split in anaphase."],
        "sections": [
            {"heading": "Phases", "summary": "PMAT", "points": ["Prophase condenses chromosomes."], "detail": ""}
        ],
    }

    class Completions:
        def create(self, **kwargs):
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(payload)))]
            )

    class Client:
        def __init__(self):
            self.chat = SimpleNamespace(completions=Completions())

    note = try_openai_note(Client(), "gpt-4o-mini", "paste", "", "lecture text " * 20, "Pasted notes")
    assert note is not None
    assert note["created_with"] == "openai"
    assert note["title"] == "Mitosis"
    assert note["sections"][0]["id"] == "s1"

    class Broken:
        def create(self, **kwargs):
            raise RuntimeError("offline")

    class BrokenClient:
        def __init__(self):
            self.chat = SimpleNamespace(completions=Broken())

    assert try_openai_note(BrokenClient(), "gpt-4o-mini", "paste", "Title", "body " * 30, "") is None


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(notes_api, "verify_token", lambda token: {"user_id": "user-1", "email": "a@b.c"} if token == "good" else None)
    monkeypatch.setattr(notes_api, "try_openai_note", lambda *args, **kwargs: None)
    saved = {}

    def create_generation(**kwargs):
        saved["create"] = kwargs
        return kwargs

    def update_generation(user_id, session_id, updates):
        saved["update"] = {"user_id": user_id, "session_id": session_id, "updates": updates}
        return True

    monkeypatch.setattr(notes_api, "create_generation", create_generation)
    monkeypatch.setattr(notes_api, "update_generation", update_generation)
    app = FastAPI()
    app.include_router(notes_api.router)
    test_client = TestClient(app)
    test_client.saved = saved  # type: ignore[attr-defined]
    return test_client


def test_compose_requires_auth_and_material(client, monkeypatch):
    calls = {"credits": 0}

    def use_credit(user_id):
        calls["credits"] += 1
        return True

    monkeypatch.setattr(notes_api, "use_credit", use_credit)
    assert client.post("/api/notes/compose", json={"text": "hello lecture"}).status_code == 401
    empty = client.post(
        "/api/notes/compose",
        json={"kind": "paste", "text": "  "},
        headers={"Authorization": "Bearer good"},
    )
    assert empty.status_code == 400
    assert calls["credits"] == 0


def test_compose_saves_a_library_note_and_charges_one_credit(client, monkeypatch):
    calls = {"credits": 0}

    def use_credit(user_id):
        calls["credits"] += 1
        assert user_id == "user-1"
        return True

    monkeypatch.setattr(notes_api, "use_credit", use_credit)
    response = client.post(
        "/api/notes/compose",
        json={"kind": "paste", "text": LECTURE, "title": ""},
        headers={"Authorization": "Bearer good"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["note"]["title"] == "Photosynthesis"
    assert body["review"]["flashcards"]
    assert calls["credits"] == 1
    assert client.saved["create"]["source"] == "editor"
    assert client.saved["update"]["updates"]["studio_note"]["title"] == "Photosynthesis"
    assert "Light reactions" in client.saved["create"]["latex_content"]


def test_compose_refuses_without_credits(client, monkeypatch):
    monkeypatch.setattr(notes_api, "use_credit", lambda user_id: False)
    response = client.post(
        "/api/notes/compose",
        json={"kind": "paste", "text": LECTURE},
        headers={"Authorization": "Bearer good"},
    )
    assert response.status_code == 402
    assert "create" not in client.saved


def test_library_search_hides_cheatsheets(client, monkeypatch):
    monkeypatch.setattr(notes_api, "use_credit", lambda user_id: True)
    note = organize_source(LECTURE)
    generations = [
        {
            "session_id": "note-1",
            "source": "editor",
            "title": note["title"],
            "studio_note": note,
            "studio_review": review_from_note(note),
            "updated_at": "2026-05-02T00:00:00",
            "latex_content": note_to_markdown(note),
        },
        {
            "session_id": "sheet-1",
            "source": "api",
            "title": "Cheatsheet",
            "latex_content": "A long cheatsheet about photosynthesis that should not appear in the library list at all.",
            "updated_at": "2026-05-03T00:00:00",
        },
    ]
    monkeypatch.setattr(notes_api, "get_user_generations", lambda *args, **kwargs: generations)
    response = client.get("/api/notes?q=rubisco", headers={"Authorization": "Bearer good"})
    assert response.status_code == 200
    notes = response.json()["notes"]
    assert [item["session_id"] for item in notes] == ["note-1"]
    missed = client.get("/api/notes?q=zzznomatch", headers={"Authorization": "Bearer good"})
    assert missed.json()["notes"] == []


def test_section_endpoint_returns_only_that_part(client, monkeypatch):
    note = organize_source(LECTURE)
    light = next(section for section in note["sections"] if section["heading"] == "Light reactions")
    monkeypatch.setattr(
        notes_api,
        "get_generation_by_session_id",
        lambda user_id, session_id: {"session_id": session_id, "studio_note": note, "title": note["title"]},
    )
    response = client.get(
        f"/api/notes/sess-1/sections/{light['id']}",
        headers={"Authorization": "Bearer good"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["heading"] == "Light reactions"
    assert "Calvin cycle" not in body["context"]
    assert body["question"].startswith("Explain this part of my notes:")


def test_section_endpoint_and_pages_exist():
    """The library, health, and the tutor stay mounted; the retired Classic editor redirects to LucidNotes."""
    from lucidpie.web_app import app

    client = TestClient(app)
    assert client.get("/api/health").status_code == 200
    assert client.get("/api/notes").status_code == 401
    library = client.get("/lucidnotes")
    assert library.status_code == 200
    assert "notes-studio.js" in library.text
    assert "Study library" in library.text
    classic = client.get("/lucidnotes/classic", follow_redirects=False)
    assert classic.status_code in (302, 307)
    assert classic.headers["location"] == "/lucidnotes"
    old = client.get("/lucidnotes/classic?session=abc 1", follow_redirects=False)
    assert old.headers["location"] == "/lucidnotes?note=abc%201"
    tutor = client.get("/live-tutor")
    assert tutor.status_code == 200
    assert "Live Tutor" in tutor.text
