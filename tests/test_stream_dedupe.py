import unittest


def _select_new_files(file_names, processed_set):
    processed_set = set(processed_set or [])
    return [n for n in (file_names or []) if n and n not in processed_set]


class TestStreamDedupeLogic(unittest.TestCase):
    def test_selects_only_unprocessed(self):
        files = ["a.pdf", "b.pdf", "c.pdf"]
        processed = {"a.pdf", "c.pdf"}
        self.assertEqual(_select_new_files(files, processed), ["b.pdf"])

    def test_handles_empty_processed(self):
        files = ["a.pdf", "b.pdf"]
        self.assertEqual(_select_new_files(files, set()), ["a.pdf", "b.pdf"])

    def test_handles_duplicates_in_files_list(self):
        files = ["a.pdf", "a.pdf", "b.pdf"]
        processed = {"a.pdf"}
        self.assertEqual(_select_new_files(files, processed), ["b.pdf"])


if __name__ == "__main__":
    unittest.main()

