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
