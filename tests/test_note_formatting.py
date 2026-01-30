from lucidpie.note_formatting import (
    demote_leading_h1,
    join_note_batches,
    prepare_new_generation_markdown,
    strip_leading_lucidnotes_title,
    split_markdown_by_file_sections,
    build_combined_markdown_from_notes_by_file,
    extract_file_section_order,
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


def test_split_markdown_by_file_sections_extracts_sections_and_remainder() -> None:
    md = "Intro line\n\n## FILE: A.pdf\n\nalpha\n\n## FILE: B.pdf\n\nbeta\n"
    notes_by_file, remainder = split_markdown_by_file_sections(md)
    assert remainder == "Intro line"
    assert notes_by_file["A.pdf"] == "alpha"
    assert notes_by_file["B.pdf"] == "beta"


def test_extract_file_section_order_preserves_order() -> None:
    md = "## FILE: B.pdf\nx\n\n## FILE: A.pdf\ny\n\n## FILE: B.pdf\nz\n"
    order = extract_file_section_order(md)
    assert order == ["B.pdf", "A.pdf"]


def test_build_combined_markdown_from_notes_by_file_includes_empty_when_requested() -> None:
    notes = {"A.pdf": "alpha", "B.pdf": ""}
    out = build_combined_markdown_from_notes_by_file(notes, ["A.pdf", "B.pdf"], include_empty_files=True)
    assert "## FILE: A.pdf" in out
    assert "alpha" in out
    assert "## FILE: B.pdf" in out

