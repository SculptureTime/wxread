import unittest
from unittest.mock import patch
from book_selection import web_id, choose_context, verify_chapter

def context(book_id, chapter_uid):
    return dict(b=web_id(book_id), c=web_id(chapter_uid), ci=0, co=0,
                sm="", pr=0, ps="example", pc="example")

class BookContextTest(unittest.TestCase):
    def test_known_reader_id(self):
        self.assertEqual(web_id("43208843"), "c9c321c07293508bc9c79df")
        self.assertEqual(web_id("2"), "c81322c012c81e728d9d180")

    def test_no_ids_preserve_legacy(self):
        self.assertEqual(choose_context("", "", {}), (None, None))

    def test_single_matching_capture(self):
        c = context("123", "2")
        self.assertEqual(choose_context("123", "", c), ("123", c))

    def test_multi_book_selects_whole_context(self):
        import json
        a, b = context("123", "2"), context("456", "119")
        with patch("book_selection.random.choice", return_value="456") as choice:
            self.assertEqual(choose_context("123,456，123", json.dumps({"456": b}), a), ("456", b))
            choice.assert_called_once_with(["123", "456"])

    def test_missing_book_fails_closed(self):
        with self.assertRaises(ValueError):
            choose_context("123,456", "", context("123", "2"))

    def test_mismatched_context_rejected(self):
        import json
        with self.assertRaises(ValueError):
            choose_context("123", json.dumps({"123": context("456", "2")}), {})

    def test_chapter_must_match_catalog(self):
        c = context("123", "2")
        verify_chapter("123", c, [{"chapterUid": 2}])
        with self.assertRaises(ValueError):
            verify_chapter("123", c, [{"chapterUid": 119}])

if __name__ == "__main__":
    unittest.main()
