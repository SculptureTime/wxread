import unittest
from unittest.mock import patch
from reading_report import select_book_id, report


class BookSelectionTest(unittest.TestCase):
    def test_blank(self):
        self.assertEqual(select_book_id(" , ， "), "")

    def test_single(self):
        self.assertEqual(select_book_id(" 00123 "), "00123")

    def test_multiple_unique(self):
        with patch("reading_report.random.choice", return_value="456") as choose:
            self.assertEqual(select_book_id("123, 456，123,,789"), "456")
            choose.assert_called_once_with(["123", "456", "789"])

    def test_same_book_used_for_all_queries(self):
        def mock_query(key, api, **params):
            if api == "/readdata/detail":
                return {"readTimes": {}}
            self.assertEqual(params["bookId"], "456")
            if api == "/book/info":
                return {"title": "Example"}
            if api == "/book/getprogress":
                return {"book": {"progress": 42, "chapterUid": 1}}
            if api == "/book/chapterinfo":
                return {"chapters": [{"chapterUid": 1, "title": "Chapter 1"}]}
            self.fail(api)
        with patch("reading_report.random.choice", return_value="456"), patch("reading_report.query", side_effect=mock_query):
            lines = report("test-key", "123,456")
        self.assertIn("本次统计书籍 ID：456", lines)
        self.assertIn("最后阅读进度（官方）：42%", lines)


if __name__ == "__main__":
    unittest.main()
