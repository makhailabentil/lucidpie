"""Unit tests for web_app prompt constants (table data preservation, notes quality)."""
import unittest

from lucidpie.web_app import TABLE_DATA_RULE, NOTES_APPEND_QUALITY_RULES


class TestTableDataRule(unittest.TestCase):
    """TABLE_DATA_RULE instructs the model to copy table numbers exactly and not swap columns."""

    def test_table_data_rule_contains_copy_exact(self):
        self.assertIn("copy", TABLE_DATA_RULE.lower())
        self.assertIn("exactly", TABLE_DATA_RULE.lower())

    def test_table_data_rule_contains_no_swap_columns(self):
        self.assertIn("swap", TABLE_DATA_RULE.lower())
        self.assertIn("column", TABLE_DATA_RULE.lower())

    def test_table_data_rule_contains_preserve_numerical(self):
        self.assertIn("preserve", TABLE_DATA_RULE.lower())
        self.assertIn("numerical", TABLE_DATA_RULE.lower())


class TestNotesAppendQualityRules(unittest.TestCase):
    """NOTES_APPEND_QUALITY_RULES includes table reproduction guidance."""

    def test_notes_append_contains_table_reproduction_guidance(self):
        self.assertIn("table", NOTES_APPEND_QUALITY_RULES.lower())
        self.assertIn("copy", NOTES_APPEND_QUALITY_RULES.lower())
        self.assertIn("column", NOTES_APPEND_QUALITY_RULES.lower())
