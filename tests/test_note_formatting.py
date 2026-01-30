from lucidpie.note_formatting import (
    demote_leading_h1,
    join_note_batches,
    prepare_new_generation_markdown,
    strip_leading_lucidnotes_title,
)


def test_strip_leading_lucidnotes_title_removes_h1() -> None:
    md = "# LucidNotes\n\n## Chapter 1\n- a\n"
    out = strip_leading_lucidnotes_title(md)
    assert out.startswith("## Chapter 1")
    assert "LucidNotes" not in out.splitlines()[0]


def test_strip_leading_lucidnotes_title_removes_notes_for_lucidnotes() -> None:
    md = "# Notes for LucidNotes\n\nhello"
    out = strip_leading_lucidnotes_title(md)
    assert out == "hello"


def test_demote_leading_h1_to_h2() -> None:
    md = "# Chapter 6: Neural Networks\n\n- a"
    out = demote_leading_h1(md)
    assert out.splitlines()[0].startswith("## ")


def test_join_note_batches_inserts_divider_once() -> None:
    existing = "## Old\n- a"
    new = "## New\n- b"
    out = join_note_batches(existing, new)
    assert "\n\n---\n\n" in out


def test_join_note_batches_does_not_duplicate_existing_divider() -> None:
    existing = "## Old\n- a\n\n---"
    new = "## New\n- b"
    out = join_note_batches(existing, new)
    assert out.count("\n---\n") <= 1


def test_prepare_new_generation_markdown_strips_lucidnotes_and_demotes_when_appending() -> None:
    md = "# LucidNotes\n\n# Topic Title\n\n## Section\n"
    out = prepare_new_generation_markdown(md, title="LucidNotes", appending=True)
    assert not out.lower().startswith("# lucidnotes")
    # The remaining leading H1 (Topic Title) should be demoted.
    assert out.splitlines()[0].startswith("## ")

