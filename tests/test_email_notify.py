import unittest
from datetime import datetime
from email_notify import compose


class EmailNotificationTest(unittest.TestCase):
    def compose(self, status, session, storage, mode="normal"):
        return compose(status, session, storage, mode, "example/wxread", "123", "main",
                       now=datetime(2026, 12, 9, 1, 30))

    def test_success(self):
        subject, body = self.compose("success", "renewed", "success")
        self.assertIn("任务成功", subject)
        self.assertIn("凭证保存步骤：成功", body)
        self.assertIn("https://github.com/example/wxread/actions/runs/123", body)
        self.assertNotIn("重新登录及恢复步骤", body)

    def test_timing_and_statistics(self):
        subject, body = compose("success", "renewed", "success", "normal",
                                "example/wxread", "123", "main",
                                now=datetime(2026, 12, 9, 9, 30),
                                started="2026-12-09 07:00:00",
                                ended="2026-12-09 09:30:00",
                                stats=["指定统计书籍：示例", "最后阅读进度（官方）：42%"])
        self.assertIn("开始时间（北京时间）：2026-12-09 07:00:00", body)
        self.assertIn("结束时间（北京时间）：2026-12-09 09:30:00", body)
        self.assertIn("2小时30分钟0秒（非阅读时长）", body)
        self.assertIn("42%", body)
        self.assertIn("无法确认", body)

    def test_incomplete_report_does_not_fail_successful_task(self):
        subject, body = compose("success", "renewed", "success", "normal",
                                "example/wxread", "123", "main",
                                stats=["最后阅读进度：未知"],
                                report_status="partial", main_status="success",
                                keepalive_status="success")
        self.assertIn("任务成功", subject)
        self.assertIn("主任务状态：成功", body)
        self.assertIn("部分数据缺失，不影响主任务结果", body)
        self.assertNotIn("重新登录及恢复步骤", body)

    def test_failed_report_does_not_hide_failed_task(self):
        subject, body = compose("failure", "renewed", "success", "normal",
                                "example/wxread", "123", "main",
                                report_status="failure", main_status="failure")
        self.assertIn("任务失败", subject)
        self.assertIn("主任务状态：失败", body)
        self.assertIn("查询失败，不影响主任务结果", body)

    def test_actual_book_identifiers_are_distinct_from_report_book(self):
        subject, body = compose("success", "renewed", "success", "normal",
                                "example/wxread", "123", "main",
                                accepted_books=["web-book-a", "web-book-b"],
                                stats=["指定统计书籍：示例", "本次统计书籍 ID：123"])
        self.assertIn("web-book-a, web-book-b", body)
        self.assertIn("以下统计书籍不代表主程序处理的书籍", body)
        self.assertIn("本次统计书籍 ID：123", body)

    def test_login_rejection(self):
        subject, body = self.compose("failure", "login_rejected", "success")
        self.assertIn("重新扫码", subject)
        for part in ("https://weread.qq.com/", "Copy as cURL (bash)", "WXREAD_CURL_BASH",
                     "https://github.com/example/wxread/settings/secrets/actions",
                     "session_only", "下一次计划时间"):
            self.assertIn(part, body)

    def test_storage_failure(self):
        subject, body = self.compose("failure", "renewed", "failure")
        self.assertIn("任务失败", subject)
        self.assertIn("Secrets: Read and write", body)
        self.assertNotIn("重新登录及恢复步骤", body)

    def test_uncertain_renewal(self):
        subject, body = self.compose("failure", "unconfirmed", "skipped", "session")
        self.assertIn("任务失败", subject)
        self.assertIn("不必立即重登", body)


if __name__ == "__main__":
    unittest.main()
