"""Read-only official WeRead statistics for private email reports."""
import json
import os
from datetime import datetime, timezone, timedelta
from urllib.request import Request, urlopen

TZ = timezone(timedelta(hours=8))
URL = "https://i.weread.qq.com/api/agent/gateway"


def query(key, api, **params):
    payload = {"api_name": api, "skill_version": "1.0.6", **params}
    req = Request(URL, data=json.dumps(payload).encode(), headers={
        "Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    with urlopen(req, timeout=15) as response:
        result = json.load(response)
    if not isinstance(result, dict):
        raise ValueError("Invalid response")
    body = result.get("data", result)
    if not isinstance(body, dict):
        raise ValueError("Invalid body")
    for item in (result, body):
        if item.get("errcode", item.get("errCode")) not in (None, 0, "0"):
            raise ValueError("API error")
    return body


def duration(seconds):
    n = max(0, int(seconds))
    return f"{n // 3600}小时{n % 3600 // 60}分钟{n % 60}秒"


def report(key, book_id=""):
    if not key:
        return ["官方阅读时长：未查询（未配置 WEREAD_API_KEY）",
                "书名和进度：未查询（未配置 WEREAD_API_KEY）"]
    lines = []
    try:
        data = query(key, "/readdata/detail", mode="weekly", baseTime=0)
        buckets = data.get("readTimes", data.get("dailyReadTimes"))
        if not isinstance(buckets, dict):
            raise ValueError("Missing daily data")
        today = datetime.now(TZ).date()
        seconds = 0
        for stamp, value in buckets.items():
            stamp = int(stamp)
            if stamp > 10**11:
                stamp //= 1000
            if datetime.fromtimestamp(stamp, TZ).date() == today:
                seconds += int(value)
        lines.append("今日账号累计阅读/收听时长（官方）："+duration(seconds))
    except Exception:
        lines.append("今日账号累计阅读时长：查询失败")
    try:
        if not book_id:
            books = query(key, "/shelf/sync").get("books", [])
            recent = [b for b in books if isinstance(b, dict) and b.get("bookId") and b.get("readUpdateTime")]
            if not recent:
                return lines + ["书名及进度：没有最近阅读的电子书记录"]
            recent.sort(key=lambda b: int(b["readUpdateTime"]), reverse=True)
            book_id = str(recent[0]["bookId"])
            label = "最近阅读电子书（账号级）"
        else:
            label = "指定统计书籍"
        info = query(key, "/book/info", bookId=book_id)
        title = info.get("title") or "未知书名"
        lines.append(f"{label}：{title}")
        progress = query(key, "/book/getprogress", bookId=book_id).get("book", {})
        p = progress.get("progress")
        lines.append(f"最后阅读进度（官方）：{p}%" if isinstance(p, int) and 0 <= p <= 100
                     else "最后阅读进度：未知")
        if progress.get("recordReadingTime") is not None:
            lines.append("该书累计阅读时长（官方）："+duration(progress["recordReadingTime"]))
        uid = progress.get("chapterUid")
        if uid is not None:
            chapter = next((c for c in query(key, "/book/chapterinfo", bookId=book_id).get("chapters", [])
                            if str(c.get("chapterUid")) == str(uid)), {})
            if chapter.get("title"):
                lines.append("最后章节："+str(chapter["title"]))
    except Exception:
        lines.append("书籍或章节详情：查询不完整")
    return lines


if __name__ == "__main__":
    lines = report(os.getenv("WEREAD_API_KEY", ""), os.getenv("REPORT_BOOK_ID", "").strip())
    with open(os.environ["REPORT_PATH"], "w", encoding="utf-8") as f:
        json.dump(lines, f, ensure_ascii=False)
