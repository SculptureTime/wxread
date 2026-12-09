"""Select a configured book and require matching captured reader context."""
import hashlib
import json
import random
import re


FIELDS = ("b", "c", "ci", "co", "sm", "pr", "ps", "pc")


def parse_book_ids(value):
    return list(dict.fromkeys(p.strip() for p in value.replace("，", ",").split(",") if p.strip()))


def web_id(value):
    """Encode public reader identifiers for identity comparison, not authentication."""
    value = str(value)
    if not value:
        raise ValueError("Empty book or chapter ID")
    digest = hashlib.md5(value.encode()).hexdigest()
    if re.fullmatch(r"[0-9]+", value):
        pieces = [format(int(value[i:i+9]), "x") for i in range(0, len(value), 9)]
        kind = "3"
    else:
        pieces = ["".join(format(ord(c), "x") for c in value)]
        kind = "4"
    encoded = digest[:3] + kind + "2" + digest[-2:] + "g".join(
        f"{len(p):02x}{p}" for p in pieces)
    encoded += digest[:max(0, 20-len(encoded))]
    return encoded + hashlib.md5(encoded.encode()).hexdigest()[:3]


def choose_context(ids, contexts_json, captured):
    """Select once; never fall back to an unrelated book when an allowlist is set."""
    candidates = parse_book_ids(ids)
    if not candidates:
        return None, None
    try:
        contexts = json.loads(contexts_json) if contexts_json.strip() else {}
    except (ValueError, TypeError):
        raise ValueError("REPORT_BOOK_CONTEXTS 必须是 JSON 对象") from None
    if not isinstance(contexts, dict):
        raise ValueError("REPORT_BOOK_CONTEXTS 必须是 JSON 对象")
    available = {}
    for book_id in candidates:
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", book_id):
            raise ValueError("REPORT_BOOK_ID 含无效书籍 ID")
        expected = web_id(book_id)
        context = contexts.get(book_id)
        if context is None and captured.get("b") == expected:
            context = captured
        if not isinstance(context, dict):
            raise ValueError(f"书籍 {book_id} 缺少匹配的网页阅读上下文，请配置 REPORT_BOOK_CONTEXTS")
        if context.get("b") != expected:
            raise ValueError(f"书籍 {book_id} 的网页 ID 不匹配")
        if any(k not in context or context[k] is None for k in FIELDS):
            raise ValueError(f"书籍 {book_id} 的上下文缺少必要字段")
        if not isinstance(context["c"], str) or not context["c"]:
            raise ValueError(f"书籍 {book_id} 的章节标识无效")
        available[book_id] = {k: context[k] for k in FIELDS}
    selected = random.choice(candidates)
    return selected, available[selected]


def verify_chapter(book_id, context, chapters):
    """Require the captured chapter to belong to the official catalog."""
    if not isinstance(chapters, list) or not any(
        isinstance(c, dict) and c.get("chapterUid") is not None
        and web_id(c["chapterUid"]) == context["c"] for c in chapters
    ):
        raise ValueError(f"书籍 {book_id} 的章节无法在官方目录中确认")
