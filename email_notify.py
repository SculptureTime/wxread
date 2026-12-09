"""Send one end-of-run email using SMTP; no session data is included."""
import os
import smtplib
import ssl
from datetime import datetime
from email.message import EmailMessage
from zoneinfo import ZoneInfo


def compose(status, session, storage, mode, repo, run_id, ref, now=None):
    now = now or datetime.now(ZoneInfo("Asia/Shanghai"))
    base = f"https://github.com/{repo}"
    run_url = f"{base}/actions/runs/{run_id}"
    login_rejected = session == "login_rejected"
    if login_rejected:
        title = "登录被拒绝，请重新扫码"
    elif status == "success":
        title = "任务成功"
    elif status == "cancelled":
        title = "任务已取消"
    else:
        title = "任务失败"
    subject = f"[微信读书] {title} - {now:%Y-%m-%d}"
    modes = {"verify": "配置验证", "session": "登录会话验证", "normal": "日常任务"}
    sessions = {"login_rejected": "服务端拒绝登录", "renewed": "服务端返回了续期凭证",
                "unconfirmed": "续期未确认（可能是网络或登录问题）"}
    statuses = {"success": "成功", "failure": "失败", "cancelled": "取消", "skipped": "未执行"}
    body = [
        f"结果：{title}",
        f"时间（北京时间）：{now:%Y-%m-%d %H:%M:%S}",
        f"类型：{modes.get(mode, '未知')}",
        f"工作流状态：{statuses.get(status, '未知')}",
        f"Cookie：{sessions.get(session, '未验证')}",
        f"凭证保存步骤：{statuses.get(storage, '未执行')}",
        f"运行分支：{ref}",
        f"运行日志：{run_url}",
    ]
    if status == "success" and mode == "normal":
        body.append("任务执行成功不等于阅读时长已由平台确认，请以官方统计为准。")
    if login_rejected or (status != "success" and session == "unconfirmed"):
        body += [
            "",
            "重新登录及恢复步骤（若只是网络异常，请先查看日志，不必立即重登）：",
            "1. 电脑使用 Chrome 或 Edge 打开 https://weread.qq.com/ ，扫码登录。",
            "2. 打开一本书，按 F12，进入 Network（网络）→ Fetch/XHR，过滤 read，正常翻页。",
            "3. 找到 https://weread.qq.com/web/book/read ，右键 Copy → Copy as cURL (bash)。",
            f"4. 打开 {base}/settings/secrets/actions ，编辑 WXREAD_CURL_BASH，粘贴完整 cURL 并保存。",
            "   不要发送 cURL、Cookie 或令牌给任何人。不要修改 WXREAD_SECRET_TOKEN；WXREAD_SESSION_STATE 由程序维护。",
            f"5. 打开 {base}/actions ，选择 wxread → Run workflow，选择 {ref}，不勾选 verify_only，勾选 session_only，再运行一次会话检查。",
            "6. 确认续期和保存成功后，默认分支已启用的定时任务会在下一次计划时间继续执行；无需手动删除旧状态。若仍在测试分支，则尚未启用正式定时任务。",
        ]
    elif status != "success":
        body += ["", "请先打开运行日志确认失败步骤。网络异常或 Secrets 写入失败不代表微信登录失效。",
                 "若 Secrets 写入报 401/403，请检查 GitHub Token 有效期及 Secrets: Read and write 权限。"]
    return subject, "\n".join(body)


def send():
    user = os.getenv("SMTP_USER", "").strip()
    password = os.getenv("SMTP_PASSWORD", "")
    recipient = os.getenv("SMTP_TO", "").strip() or user
    if not user and not password and not os.getenv("SMTP_TO"):
        print("Email notification is not configured; skipped.")
        return
    if not user or not password or not recipient:
        raise SystemExit("SMTP configuration incomplete.")
    host = os.getenv("SMTP_HOST") or "smtp.gmail.com"
    port = int(os.getenv("SMTP_PORT") or "465")
    subject, body = compose(
        os.getenv("RUN_STATUS", ""), os.getenv("SESSION_STATUS", ""),
        os.getenv("STORAGE_STATUS", ""), os.getenv("RUN_MODE", ""),
        os.environ["GITHUB_REPOSITORY"], os.environ["GITHUB_RUN_ID"],
        os.environ["GITHUB_REF_NAME"],
    )
    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = user
    message["To"] = recipient
    message.set_content(body)
    try:
        context = ssl.create_default_context()
        if port == 465:
            with smtplib.SMTP_SSL(host, port, timeout=30, context=context) as smtp:
                smtp.login(user, password)
                smtp.send_message(message)
        else:
            with smtplib.SMTP(host, port, timeout=30) as smtp:
                smtp.ehlo()
                smtp.starttls(context=context)
                smtp.ehlo()
                smtp.login(user, password)
                smtp.send_message(message)
    except (OSError, smtplib.SMTPException) as exc:
        raise SystemExit(f"Email delivery failed: {type(exc).__name__}") from None
    print("Email accepted by SMTP server.")


if __name__ == "__main__":
    send()
