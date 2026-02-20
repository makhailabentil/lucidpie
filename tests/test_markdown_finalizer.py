import unittest

from lucidpie.markdown_finalizer import (
    canonicalize_generated_markdown,
    collapse_newlines_in_math,
)


class TestCollapseNewlinesInMath(unittest.TestCase):
    """Tests for collapse_newlines_in_math to prevent vertical stacking of equations."""

    def test_inline_math_newlines_become_space(self):
        md = "Definition: $O\n_{w_i}\n= \\frac{1}{f}$ here"
        out = collapse_newlines_in_math(md)
        self.assertNotIn("$\n", out)
        self.assertNotIn("\n_", out)
        self.assertIn("$O _{w_i} = \\frac{1}{f}$", out)

    def test_double_dollar_newlines_become_space(self):
        md = "$$\nO_{w_i} = \\frac{1}{f}\n$$"
        out = collapse_newlines_in_math(md)
        self.assertIn("$$", out)
        self.assertNotIn("\n", out[out.index("$$") : out.rindex("$$") + 2])

    def test_display_bracket_newlines_become_space(self):
        md = "\\[\n\\log(O_i) - \\log(O_j)\n\\]"
        out = collapse_newlines_in_math(md)
        self.assertIn("\\[", out)
        self.assertIn("\\]", out)
        inner = out[out.index("\\[") + 2 : out.index("\\]")]
        self.assertNotIn("\n", inner)

    def test_text_outside_math_unchanged(self):
        md = "Line one\n\nLine two. $x$\n\nLine three."
        out = collapse_newlines_in_math(md)
        # Paragraph breaks (double newline) are preserved even adjacent to math
        self.assertIn("$x$", out)
        self.assertIn("Line two. $x$\n\nLine three.", out)

    def test_single_newline_after_math_collapsed(self):
        md = "We have $x$\nwhere $y$ is defined."
        out = collapse_newlines_in_math(md)
        self.assertIn("$x$ where", out)

    def test_log_odds_style_equation_single_line(self):
        # Real-world case: log(O_{w_i}) - log(O_{w_j}) broken across lines
        md = "• Log-Odds Ratio: $\\log(O\n_{w_i}) - \\log(O_{w_j})$"
        out = collapse_newlines_in_math(md)
        self.assertIn("$\\log(O _{w_i})", out)
        self.assertNotIn(")\n_", out)

    def test_empty_and_none(self):
        self.assertEqual(collapse_newlines_in_math(""), "")
        self.assertEqual(collapse_newlines_in_math(None), None)

    def test_does_not_collapse_inside_code_fence(self):
        md = "```\nBad: $\\frac{a$}{b}$\nAlso: $$E=mc^2$$\n```"
        out = collapse_newlines_in_math(md)
        self.assertEqual(md, out, "content inside ``` must be left unchanged")


class TestMarkdownFinalizerTables(unittest.TestCase):
    def test_rebuilds_malformed_table_columns(self):
        md = "\n".join(
            [
                "## Example",
                "| A | B | C |",
                "|---|---|---|",
                "| 1 | 2 |",
                "| 3 | 4 | 5 | 6 |",
            ]
        )
        out = canonicalize_generated_markdown(md)
        # Should include a normalized delimiter row with consistent columns
        self.assertIn("| --- | --- | --- |", out)
        # Body rows should be padded/truncated to 3 cols
        self.assertIn("| 1 | 2 | — |", out)
        self.assertIn("| 3 | 4 | 5 |", out)

    def test_unrolls_single_line_table(self):
        # Simulates the common “all in one line” table output.
        md = (
            "| Top Republican Words | Score | Top Democrat Words | Scores ||"
            "----------------------|-------|-------------------|--------||"
            "spending | -66.26 | obamacare | -59.90 ||"
            "republican | 56.63 | wealthiest | 40.78 |"
        )
        out = canonicalize_generated_markdown(md)
        # Should be multi-line after canonicalization
        self.assertGreaterEqual(out.count("\n"), 2)
        # Should have a valid GFM delimiter row
        self.assertIn("| --- | --- | --- | --- |", out)
        # Should not keep the raw inline delimiter format
        self.assertNotIn("||----------------", out)

    def test_user_examples_1_word_odds_ratio_inline(self):
        md = (
            "Example Table: | Word | Odds-Ratio | Frequency in Republican Speech | Frequency in Democratic Speech | "
            "|---------------|------------|-------------------------------|-------------------------------| "
            "| government | -4.902392 | 50 | 200 | "
            "| capandtax | -4.984774 | 30 | 150 | "
            "| partialbirth | -4.69971 | 20 | 100 | "
            "| kansan | -4.4731 | 10 | 80 | "
            "| corinthian | 5.261217 | 200 | 10 | "
            "| antihunger | 5.081180 | 180 | 20 | "
            "| trayvon | 4.871146 | 150 | 30 | "
            "| vermonters | 4.814554 | 160 | 40 |"
        )
        out = canonicalize_generated_markdown(md)
        self.assertIn("Example Table:", out)
        self.assertIn("| Word | Odds-Ratio | Frequency in Republican Speech | Frequency in Democratic Speech |", out)
        self.assertIn("| --- | --- | --- | --- |", out)
        self.assertIn("| government | -4.902392 | 50 | 200 |", out)

    def test_user_examples_2_multiple_prefixed_tables_not_merged(self):
        md = "\n".join(
            [
                "AND: | x1 | x2 | y | |----|----|---| | 0 | 0 | 0 | | 0 | 1 | 0 | | 1 | 0 | 0 | | 1 | 1 | 1 |",
                "OR: | x1 | x2 | y | |----|----|---| | 0 | 0 | 0 | | 0 | 1 | 1 | | 1 | 0 | 1 | | 1 | 1 | 1 |",
                "XOR: | x1 | x2 | y | |----|----|---| | 0 | 0 | 0 | | 0 | 1 | 1 | | 1 | 0 | 1 | | 1 | 1 | 0 |",
            ]
        )
        out = canonicalize_generated_markdown(md)
        # Expect 3 separate delimiter rows (one per table)
        self.assertGreaterEqual(out.count("| --- | --- | --- |"), 3)
        self.assertIn("AND:", out)
        self.assertIn("OR:", out)
        self.assertIn("XOR:", out)

    def test_user_examples_6_logic_gate_inline_with_placeholder_header(self):
        # Production failure: model emitted a placeholder header row of em-dashes, then delimiter,
        # then the real header row. The finalizer should promote the real header.
        md = (
            "AND, OR, XOR functions: | — | — | — | — | — | | --- | --- | --- | --- | --- | "
            "| x1 | x2 | AND | OR | XOR | | 0 | 0 | 0 | 0 | 0 | | 0 | 1 | 0 | 1 | 1 | "
            "| 1 | 0 | 0 | 1 | 1 | | 1 | 1 | 1 | 1 | 0 |"
        )
        out = canonicalize_generated_markdown(md)
        self.assertIn("AND, OR, XOR functions:", out)
        # Header should be the semantic header row, not the placeholder dashes.
        self.assertIn("| x1 | x2 | AND | OR | XOR |", out)
        self.assertIn("| --- | --- | --- | --- | --- |", out)
        # Placeholder header row should not survive.
        self.assertNotIn("| — | — | — | — | — |", out)
        # Body should contain at least one expected row.
        self.assertIn("| 0 | 1 | 0 | 1 | 1 |", out)

    def test_promotes_real_header_when_placeholder_header_is_empty(self):
        # Production failure: model emitted an empty header row, then delimiter,
        # then the real header. The finalizer should promote the real header.
        md = "\n".join(
            [
                "|  |  |  |  |",
                "|---|---|---|---|",
                "| Word | Odds-Ratio | Frequency in Republican Speech | Frequency in Democratic Speech |",
                "| government | -4.902 | 392 | 0 |",
            ]
        )
        out = canonicalize_generated_markdown(md)
        self.assertIn("| Word | Odds-Ratio | Frequency in Republican Speech | Frequency in Democratic Speech |", out)
        # Placeholder header should not survive as em-dashes
        self.assertNotIn("| — | — | — | — |", out)

    def test_promotes_second_row_header_when_first_row_looks_like_data(self):
        # Production failure: model emitted a data row first, then the real header row,
        # but omitted the delimiter row. The finalizer should promote the header-looking row.
        md = "\n".join(
            [
                "| government | -4.902392 | 239 | 2 |",
                "| Word | Odds-Ratio | Frequency in Republican Speech | Frequency in Democratic Speech |",
                "| capandtax | -4.984774 | 477 | 0 |",
            ]
        )
        out = canonicalize_generated_markdown(md)
        self.assertIn("| Word | Odds-Ratio | Frequency in Republican Speech | Frequency in Democratic Speech |", out)
        self.assertIn("| --- | --- | --- | --- |", out)
        # The first line should be treated as a body row (not the header).
        self.assertIn("| government | -4.902392 | 239 | 2 |", out)

    def test_picks_header_from_third_row_when_first_two_are_data(self):
        # Robust: header can be in any row; pick the one that best looks like a header.
        md = "\n".join(
            [
                "| spending | -66.26 | republican | 56.63 |",
                "| government | -4.902 | 392 | N/A |",
                "| Top Republican Words | Score | Top Democrat Words | Scores |",
                "| --- | --- | --- | --- |",
                "| obamacare | -59.90 | wealthiest | 40.78 |",
                "| government | -47.92 | rhode | 39.43 |",
            ]
        )
        out = canonicalize_generated_markdown(md)
        self.assertIn("| Top Republican Words | Score | Top Democrat Words | Scores |", out)
        self.assertIn("| --- | --- | --- | --- |", out)
        # First two rows should be body rows, not header
        self.assertIn("| spending | -66.26 | republican | 56.63 |", out)
        self.assertIn("| government | -4.902 | 392 | N/A |", out)
        idx_header = out.find("| Top Republican Words | Score | Top Democrat Words | Scores |")
        idx_delim = out.find("| --- | --- | --- | --- |")
        self.assertGreater(idx_header, -1)
        self.assertLess(idx_header, idx_delim, "header row should come before delimiter row")

    def test_strips_title_from_first_header_cell(self):
        # Model merges title into first header cell: "Congressional Data Example| Word | ..." -> strip so header is Word, Odds-Ratio, ...
        md = "\n".join(
            [
                "Congressional Data Example| Word | Odds-Ratio | Frequency in Republican Speech | Frequency in Democratic Speech |",
                "|------------------|------------|-------------------------------|-------------------------------|",
                "| government | -4.902392 | 239 | 2 |",
                "| capandtax | -4.984774 | 77 | 0 |",
                "| partialbirth | -4.69971 | 71 | 0 |",
            ]
        )
        out = canonicalize_generated_markdown(md)
        self.assertIn("| Word | Odds-Ratio | Frequency in Republican Speech | Frequency in Democratic Speech |", out)
        self.assertIn("| --- | --- | --- | --- |", out)
        self.assertIn("| government | -4.902392 | 239 | 2 |", out)
        self.assertNotIn("Congressional Data Example", out)

    def test_delimiter_first_uses_row_after_as_header(self):
        # Safety net: model sometimes outputs delimiter row first, then header, then data.
        # We must use the row after the delimiter as header, never the delimiter itself.
        md = "\n".join(
            [
                "| --- | --- | --- | --- |",
                "| Word | Odds-Ratio | Freq R | Freq D |",
                "| government | -4.902 | 392 | N/A |",
                "| cap and tax | -4.984 | 774 | N/A |",
            ]
        )
        out = canonicalize_generated_markdown(md)
        self.assertIn("| Word | Odds-Ratio | Freq R | Freq D |", out)
        self.assertIn("| --- | --- | --- | --- |", out)
        self.assertIn("| government | -4.902 | 392 | N/A |", out)
        # Header row (column names) must appear before the delimiter row in the table
        idx_header = out.find("| Word | Odds-Ratio | Freq R | Freq D |")
        idx_delim = out.find("| --- | --- | --- | --- |")
        self.assertGreater(idx_header, -1)
        self.assertLess(idx_header, idx_delim, "header row should come before delimiter row")

    def test_promotes_header_for_gfm_tables_without_outer_pipes(self):
        # Production failure: model emitted a GFM table without leading/trailing pipes, and put a data row first.
        md = "\n".join(
            [
                "government | -4.90 | 239 | 2",
                "---|---|---|---",
                "Word | Odds-Ratio | Frequency in Republican Speech | Frequency in Democratic Speech",
                "capandtax | -4.98 | 477 | 0",
            ]
        )
        out = canonicalize_generated_markdown(md)
        self.assertIn("| Word | Odds-Ratio | Frequency in Republican Speech | Frequency in Democratic Speech |", out)
        self.assertIn("| --- | --- | --- | --- |", out)
        self.assertIn("| government | -4.90 | 239 | 2 |", out)

    def test_user_examples_3_top_words_table_multiline(self):
        md = (
            "| Top Republican Words | Score | Top Democrat Words | Scores | "
            "|----------------------|--------|--------------------|---------| "
            "| spending | -66.26 | republican | 56.63 | "
            "| obamacare | -59.90 | wealthiest | 40.78 | "
            "| government | -47.92 | rhode | 39.43 | "
            "| going | -45.33 | women | 38.16 | "
            "| that | -44.58 | pollution | 33.66 | "
            "| trillion | -43.43 | republicans | 32.86 | "
            "| taxes | -42.39 | you | 40.85 | "
            "| gun | 32.45 | investments | 32.22 | "
            "| administration | -39.07 | families | 31.93 | "
            "| debt | -38.92 | violence | 30.88 |"
        )
        out = canonicalize_generated_markdown(md)
        self.assertIn("| --- | --- | --- | --- |", out)
        self.assertIn("| spending | -66.26 | republican | 56.63 |", out)

    def test_user_examples_4_word_odds_ratio_variant(self):
        md = (
            "| Word | Odds-Ratio | Frequency in Republican Speech | Frequency in Democratic Speech | "
            "|-----------------|------------|-------------------------------|-------------------------------| "
            "| government | -4.902392 | 150 | 200 | "
            "| capandtax | -4.984774 | 50 | 120 | "
            "| partialbirth | -4.69971 | 30 | 80 | "
            "| kansan | -4.4731 | 20 | 60 | "
            "| corinthian | 5.261217 | 100 | 10 | "
            "| antihunger | 5.081180 | 90 | 15 | "
            "| trayvon | 4.871146 | 80 | 20 | "
            "| vermonters | 4.814554 | 70 | 25 |"
        )
        out = canonicalize_generated_markdown(md)
        self.assertIn("| --- | --- | --- | --- |", out)
        self.assertIn("| government | -4.902392 | 150 | 200 |", out)

    def test_user_examples_5_top_words_ordering(self):
        md = (
            "| Top Republican Words | Score | Top Democrat Words | Scores | "
            "|----------------------|--------|--------------------|---------| "
            "| spending | -66.26 | republican | 56.63 | "
            "| obamacare | -59.90 | wealthiest | 40.78 | "
            "| government | -47.92 | rhode | 39.43 | "
            "| going | -45.33 | women | 38.16 | "
            "| that | -44.58 | pollution | 33.66 | "
            "| trillion | -43.43 | republicans | 32.86 | "
            "| taxes | -42.39 | gun | 32.45 | "
            "| you | -40.85 | investments | 32.22 | "
            "| administration | -39.07 | families | 31.93 | "
            "| debt | -38.92 | violence | 30.88 |"
        )
        out = canonicalize_generated_markdown(md)
        self.assertIn("| --- | --- | --- | --- |", out)
        self.assertIn("| taxes | -42.39 | gun | 32.45 |", out)
        self.assertIn("| you | -40.85 | investments | 32.22 |", out)

    def test_does_not_rewrite_code_fences(self):
        md = "\n".join(
            [
                "```",
                "| A | B |",
                "|---|---|",
                "| 1 | 2 |",
                "```",
            ]
        )
        out = canonicalize_generated_markdown(md)
        self.assertEqual(md, out)


class TestMarkdownFinalizerMath(unittest.TestCase):
    def test_bracketed_latex_line_to_single_dollar(self):
        md = "[ \\frac{a}{b} ]"
        out = canonicalize_generated_markdown(md)
        self.assertEqual("$\\frac{a}{b}$", out)

    def test_does_not_convert_markdown_links(self):
        md = "[x](https://example.com)"
        out = canonicalize_generated_markdown(md)
        self.assertEqual(md, out)

    def test_converts_latex_paren_delimiters(self):
        md = "Inline: \\(x^2 + 3x\\)"
        out = canonicalize_generated_markdown(md)
        self.assertEqual("Inline: $x^2 + 3x$", out)

    def test_converts_latex_bracket_delimiters(self):
        md = "Display-ish: \\[ \\frac{a}{b} \\]"
        out = canonicalize_generated_markdown(md)
        self.assertEqual(md, out)

    def test_converts_double_dollar_single_line(self):
        md = "Energy: $$E=mc^2$$."
        out = canonicalize_generated_markdown(md)
        self.assertEqual("Energy: $E=mc^2$.", out)

    def test_converts_double_dollar_multiline(self):
        md = "\n".join(["$$", "\\frac{a}{b}", "$$"])
        out = canonicalize_generated_markdown(md)
        self.assertEqual("$\\frac{a}{b}$", out)

    def test_upgrades_multiline_derivation_to_aligned_display(self):
        md = "\n".join(
            [
                "$PMI(x,y)=\\log(\\frac{P(x,y)}{P(x)P(y)})$",
                "$=\\log P(x,y)-\\log P(x)-\\log P(y)$",
            ]
        )
        out = canonicalize_generated_markdown(md)
        self.assertIn("\\\\[", out)
        self.assertIn("\\\\begin{aligned}", out)
        self.assertIn("\\\\end{aligned}", out)
        self.assertIn("\\\\]", out)
        # Should include an alignment column
        self.assertIn("&=", out)

    def test_repairs_stray_dollar_inside_math(self):
        md = "Bad: $\\frac{a$}{b}$"
        out = canonicalize_generated_markdown(md)
        self.assertEqual("Bad: $\\frac{a}{b}$", out)

    def test_does_not_rewrite_code_fences_math(self):
        md = "\n".join(
            [
                "```",
                "Bad: $\\frac{a$}{b}$",
                "Also: $$E=mc^2$$",
                "```",
            ]
        )
        out = canonicalize_generated_markdown(md)
        self.assertEqual(md, out)

    def test_leaves_multiple_math_segments_alone(self):
        md = "Two vars: $a$ and $b$."
        out = canonicalize_generated_markdown(md)
        self.assertEqual(md, out)

    def test_canonicalize_collapses_newlines_inside_single_dollar_math(self):
        """After canonicalize, no newline should appear inside a $...$ span (avoids vertical stacking)."""
        md = "Definition: Odds ratio\n\n$O\n_{w_i}\n= \\frac{1}{f}\\frac{u}{w}$\n\nwhere w is..."
        out = canonicalize_generated_markdown(md)
        # Find the first $...$ span and assert it has no newline inside
        start = out.find("$")
        self.assertGreaterEqual(start, 0, "expected at least one $ in output")
        end = out.find("$", start + 1)
        self.assertGreater(end, start, "expected matching $")
        inner = out[start + 1 : end]
        self.assertNotIn("\n", inner, "single-$ math must not contain newlines after canonicalize")


if __name__ == "__main__":
    unittest.main()

