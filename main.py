# main.py 主逻辑：包括字段拼接、模拟请求
import json
import os
import sys
import time
import random
import logging
import hashlib
import requests
import urllib.parse
from cookie_state import CookieState
from book_selection import choose_context, verify_chapter
from reading_report import query as query_official
from push import push
from log_utils import setup_logging
from config import (
    data,
    headers,
    cookies,
    READ_NUM,
    PUSH_METHOD,
    book,
    chapter,
    WEREAD_API_KEY,
    DAILY_TARGET_MINUTES,
    PIN_BOOK,
    PIN_DATA,
)
from readdata import (
    ReadDataError,
    format_duration,
    get_today_read_seconds,
    plan_read_rounds,
)


# 加密盐及其它默认值
KEY = "3c5c8717f3daf09iop3423zafeqoi"
READ_URL = "https://weread.qq.com/web/book/read"
RENEW_URL = "https://weread.qq.com/web/login/renewal"
FIX_SYNCKEY_URL = "https://weread.qq.com/web/book/chapterInfos"
COOKIE_DATA_VARIANTS = [{"rq": "%2Fweb%2Fbook%2Fread", "ql": False},{"rq": "%2Fweb%2Fbook%2Fread", "ql": True},{"rq": "%2Fweb%2Fbook%2Fread"},]
REQUEST_TIMEOUT = (10, 30)
SYNCKEY_REPAIR_LIMIT = 3
SYNCKEY_REPAIR_DELAY = 5
AUTH_ERROR_CODES = {-2012, -2013}
# 每轮阅读预计计入 30 秒；每 5 轮校准一次；单次运行最多 240 轮（约 2 小时）
SECONDS_PER_ROUND = 30
CHECK_EVERY = 5
MAX_ROUNDS = 240
READ_FAIL_LIMIT = 3
COOKIE_STATE = CookieState(os.getenv('WXREAD_COOKIE_STATE_FILE'), cookies)


def encode_data(data):
    """数据编码"""
    return '&'.join(f"{k}={urllib.parse.quote(str(data[k]), safe='')}" for k in sorted(data.keys()))


def cal_hash(input_string):
    """计算哈希值"""
    _7032f5 = 0x15051505
    _cc1055 = _7032f5
    length = len(input_string)
    _19094e = length - 1

    while _19094e > 0:
        _7032f5 = 0x7fffffff & (_7032f5 ^ ord(input_string[_19094e]) << (length - _19094e) % 30)
        _cc1055 = 0x7fffffff & (_cc1055 ^ ord(input_string[_19094e - 1]) << _19094e % 30)
        _19094e -= 2

    return hex(_7032f5 + _cc1055)[2:].lower()


def report_session_status(status):
    """Expose only a fixed status enum, never credentials or response content."""
    output = os.getenv("GITHUB_OUTPUT")
    if output:
        with open(output, "a", encoding="utf-8") as f:
            f.write(f"session_status={status}\n")


def renew_session():
    """Accept normal server-issued cookie updates; never bypass login rejection."""
    for cookie_data in COOKIE_DATA_VARIANTS:
        try:
            response = requests.post(
                RENEW_URL,
                headers=headers,
                cookies=cookies,
                data=json.dumps(cookie_data, separators=(',', ':')),
                timeout=REQUEST_TIMEOUT,
                allow_redirects=False,
            )
            if response.status_code in (401, 403):
                logging.warning("续期接口拒绝登录，停止续期尝试。")
                stop_login_expired()
            if COOKIE_STATE.accept_renewal(response):
                report_session_status('renewed')
                return True
        except requests.RequestException as exc:
            logging.warning("续期网络请求失败：%s", type(exc).__name__)
    report_session_status('unconfirmed')
    return False


def stop_login_expired():
    report_session_status('login_rejected')
    COOKIE_STATE.invalidate()
    message = "微信读书登录已被拒绝，请重新登录并更新 WXREAD_CURL_BASH。"
    logging.error(message)
    push(message, PUSH_METHOD, is_success=False)
    raise RuntimeError(message)


def fix_no_synckey(book_id=None):
    response = requests.post(
        FIX_SYNCKEY_URL,
        headers=headers,
        cookies=cookies,
        data=json.dumps({"bookIds":[book_id or "3300060341"]}, separators=(',', ':')),
        timeout=REQUEST_TIMEOUT,
    )
    response.raise_for_status()


def refresh_cookie(strict=True):
    logging.info("刷新 cookie")
    if renew_session():
        logging.info("Cookie 续期成功。")
        return True

    ERROR_CODE = "未取得有效续期凭证（可能是网络或登录问题），终止运行。"
    if strict:
        logging.error(ERROR_CODE)
        push(ERROR_CODE, PUSH_METHOD, is_success=False)
        raise Exception(ERROR_CODE)

    logging.warning("启动时未获取到新密钥，保留现有 cookie 继续尝试阅读。")
    return False


def acquire_today_seconds():
    """查询今日阅读时长，失败时终止运行（避免在未知状态下继续阅读）"""
    try:
        seconds = get_today_read_seconds(WEREAD_API_KEY)
    except ReadDataError as exc:
        ERROR_CODE = f"查询今日阅读时长失败，终止运行：{exc}"
        logging.error(ERROR_CODE)
        push(ERROR_CODE, PUSH_METHOD, is_success=False)
        raise RuntimeError(ERROR_CODE) from exc
    logging.info("今日已阅读 %s（%d 秒）。", format_duration(seconds), seconds)
    return seconds


def main():
    refresh_print = setup_logging()

    COOKIE_STATE.load()

    # renewal 失败不等于当前阅读会话已失效；启动时刷新失败也继续尝试阅读。
    refresh_cookie(strict=False)

    target_seconds = DAILY_TARGET_MINUTES * 60
    today_seconds = None
    planned_rounds = READ_NUM

    if target_seconds > 0:
        if not WEREAD_API_KEY:
            logging.warning(
                "已配置 DAILY_TARGET_MINUTES 但未配置 WEREAD_API_KEY，"
                "无法查询今日阅读时长，回退为 READ_NUM 固定次数。"
            )
        else:
            logging.info("查询今日阅读时长（目标 %s）...", format_duration(target_seconds))
            today_seconds = acquire_today_seconds()
            planned_rounds, remaining = plan_read_rounds(
                today_seconds, target_seconds, SECONDS_PER_ROUND, MAX_ROUNDS
            )
            if planned_rounds == 0:
                message = (
                    f"今日阅读时长 {format_duration(today_seconds)} 已达到目标 "
                    f"{format_duration(target_seconds)}，跳过本次自动阅读。"
                )
                logging.info(message)
                if PUSH_METHOD not in (None, ''):
                    push(message, PUSH_METHOD, is_success=True)
                return
            logging.info(
                "距目标还差 %s，本次计划阅读 %d 次（每次约 %d 秒）。",
                format_duration(remaining),
                planned_rounds,
                SECONDS_PER_ROUND,
            )

    # Explicit allowlist takes precedence over legacy selection.
    payload = dict(data)
    selected_id, selected_context = choose_context(
        os.getenv('REPORT_BOOK_ID', ''), os.getenv('REPORT_BOOK_CONTEXTS', ''), PIN_DATA)
    if selected_id:
        if not WEREAD_API_KEY:
            raise RuntimeError('指定书籍需要 WEREAD_API_KEY 校验章节归属。')
        catalog = query_official(WEREAD_API_KEY, '/book/chapterinfo', bookId=selected_id)
        verify_chapter(selected_id, selected_context, catalog.get('chapters'))
        payload.update(selected_context)
        output = os.getenv('GITHUB_OUTPUT')
        if output:
            with open(output, 'a', encoding='utf-8') as f:
                f.write('selected_book_id=' + selected_id + '\n')
        logging.info('已从指定书单选择并验证一本书。')
    elif PIN_BOOK:
        if not PIN_DATA.get('b') or not PIN_DATA.get('c'):
            ERROR_CODE = (
                "已配置 PIN_BOOK=1，但未能从 WXREAD_CURL_BASH 解析到书籍 b/c，"
                "无法只读指定书籍，终止运行。请重新在目标书籍页面抓包。"
            )
            logging.error(ERROR_CODE)
            push(ERROR_CODE, PUSH_METHOD, is_success=False)
            raise RuntimeError(ERROR_CODE)
        payload.update(PIN_DATA)
        logging.info("已固定书籍：b=%s***，本次不会切换书籍。", str(PIN_DATA['b'])[:6])
    else:
        logging.info("未配置 PIN_BOOK，沿用随机书籍/章节。")

    accepted_books = set()
    index = 1
    last_time = int(time.time()) - 30
    synckey_repair_attempts = 0
    read_fail_attempts = 0
    logging.info("一共需要阅读 %d 次。", planned_rounds)

    while index <= planned_rounds:
        payload.pop('s', None)
        if not PIN_BOOK and not selected_id:
            payload['b'] = random.choice(book)
            payload['c'] = random.choice(chapter)
        this_time = int(time.time())
        payload['ct'] = this_time
        payload['rt'] = this_time - last_time
        payload['ts'] = int(this_time * 1000) + random.randint(0, 1000)
        payload['rn'] = random.randint(0, 1000)
        payload['sg'] = hashlib.sha256(f"{payload['ts']}{payload['rn']}{KEY}".encode()).hexdigest()
        payload['s'] = cal_hash(encode_data(payload))

        refresh_print(f"阅读进度: 第 {index}/{planned_rounds} 次，已完成 {(index - 1) * 0.5:.1f} 分钟")
        logging.debug("Reading request prepared")
        try:
            response = requests.post(
                READ_URL,
                headers=headers,
                cookies=cookies,
                data=json.dumps(payload, separators=(',', ':')),
                timeout=REQUEST_TIMEOUT,
            )
        except requests.RequestException as exc:
            ERROR_CODE = f"阅读请求失败：{exc}"
            logging.error(ERROR_CODE)
            push(ERROR_CODE, PUSH_METHOD, is_success=False)
            raise RuntimeError(ERROR_CODE) from exc

        if response.status_code in (401, 403):
            stop_login_expired()

        try:
            resData = response.json()
        except ValueError as exc:
            ERROR_CODE = f"read 接口返回非 JSON 响应，HTTP {response.status_code}。"
            logging.error(ERROR_CODE)
            push(ERROR_CODE, PUSH_METHOD, is_success=False)
            raise RuntimeError(ERROR_CODE) from exc

        if not isinstance(resData, dict):
            message = "read 接口返回非对象 JSON，终止运行。"
            logging.error(message)
            push(message, PUSH_METHOD, is_success=False)
            raise RuntimeError(message)
        logging.debug("response status: %s", response.status_code)

        if response.ok and resData.get('succ') == 1:
            if 'synckey' in resData:
                synckey_repair_attempts = 0
                read_fail_attempts = 0
                last_time = this_time
                index += 1
                # Record accepted request IDs for accurate reporting; do not change the payload.
                accepted_books.add(str(payload['b']))
                output = os.getenv('GITHUB_OUTPUT')
                if output:
                    with open(output, 'a', encoding='utf-8') as f:
                        f.write('accepted_book_ids=' + json.dumps(sorted(accepted_books), ensure_ascii=True) + '\n')
                time.sleep(30)
                refresh_print(f"阅读进度: 第 {min(index, planned_rounds + 1) - 1}/{planned_rounds} 次，已完成 {(index - 1) * 0.5:.1f} 分钟")

                # 每阅读 CHECK_EVERY 次校准一次真实时长，达标则提前结束
                if (
                    target_seconds > 0
                    and WEREAD_API_KEY
                    and (index - 1) % CHECK_EVERY == 0
                    and index <= planned_rounds
                ):
                    try:
                        checked_seconds = get_today_read_seconds(WEREAD_API_KEY)
                    except ReadDataError as exc:
                        logging.warning("中途查询今日阅读时长失败：%s", exc)
                    else:
                        logging.info(
                            "中途校准：今日已读 %s。", format_duration(checked_seconds)
                        )
                        if checked_seconds >= target_seconds:
                            logging.info("今日阅读时长已达标，提前结束阅读。")
                            break
            else:
                synckey_repair_attempts += 1
                if synckey_repair_attempts > SYNCKEY_REPAIR_LIMIT:
                    ERROR_CODE = f"连续 {SYNCKEY_REPAIR_LIMIT} 次未恢复 synckey，终止运行。"
                    logging.error(ERROR_CODE)
                    push(ERROR_CODE, PUSH_METHOD, is_success=False)
                    raise RuntimeError(ERROR_CODE)

                logging.warning(
                    "无 synckey，尝试修复（%d/%d）...",
                    synckey_repair_attempts,
                    SYNCKEY_REPAIR_LIMIT,
                )
                try:
                    fix_no_synckey(selected_id)
                except requests.RequestException as exc:
                    ERROR_CODE = f"synckey 修复请求失败：{exc}"
                    logging.error(ERROR_CODE)
                    push(ERROR_CODE, PUSH_METHOD, is_success=False)
                    raise RuntimeError(ERROR_CODE) from exc
                time.sleep(SYNCKEY_REPAIR_DELAY)
        else:
            err_code = resData.get('errCode') or resData.get('errcode')
            err_msg = resData.get('errMsg')
            logging.warning(
                "read 接口返回异常：HTTP %s，errCode=%s，errMsg=%s",
                response.status_code,
                err_code,
                err_msg,
            )

            if str(err_code) in {str(code) for code in AUTH_ERROR_CODES}:
                stop_login_expired()

            # Unknown failures are not evidence of expired credentials.
            read_fail_attempts += 1
            if read_fail_attempts >= READ_FAIL_LIMIT:
                message = f"连续 {READ_FAIL_LIMIT} 次阅读失败，终止运行（errCode={err_code}）。"
                logging.error(message)
                push(message, PUSH_METHOD, is_success=False)
                raise RuntimeError(message)
            time.sleep(SYNCKEY_REPAIR_DELAY)

    done_rounds = index - 1
    final_today = None
    if target_seconds > 0 and WEREAD_API_KEY:
        try:
            final_today = get_today_read_seconds(WEREAD_API_KEY)
        except ReadDataError as exc:
            logging.warning("查询最终今日阅读时长失败：%s", exc)

    logging.info("阅读脚本已完成。")

    if target_seconds > 0 and WEREAD_API_KEY and final_today is not None:
        added_seconds = max(0, final_today - (today_seconds or 0))
        message = (
            f"微信读书自动阅读完成。\n"
            f"本次阅读 {done_rounds} 次，补充约 {format_duration(added_seconds)}。\n"
            f"今日累计 {format_duration(final_today)} / 目标 {format_duration(target_seconds)}。"
        )
        if final_today < target_seconds:
            message += "\n今日仍未达标，可再次运行继续补足。"
    else:
        message = f"微信读书自动阅读完成。\n阅读时长：{done_rounds * 0.5:.1f} 分钟。"

    if PUSH_METHOD not in (None, ''):
        logging.info("开始推送...")
        push(message, PUSH_METHOD, is_success=True)
    else:
        logging.info("未配置推送渠道，跳过推送。")

def check_session():
    """Test session renewal and persistence without reporting reading activity."""
    setup_logging()
    if not COOKIE_STATE.path:
        raise SystemExit("未配置持久化路径，无法测试会话保存。")
    if not cookies.get("wr_skey") or not cookies.get("wr_vid"):
        raise SystemExit("缺少初始登录凭证。")
    initial = dict(cookies)
    if COOKIE_STATE.load():
        logging.info("跨次读取验证通过：已加载先前保存的登录状态。")
    else:
        logging.info("本次使用初始登录配置，尚未验证跨次读取。")
    if not renew_session():
        raise SystemExit("服务端未返回可接受的续期 Cookie；本次未验证成功。")
    if not COOKIE_STATE.saved:
        raise SystemExit("续期成功，但本地状态写入失败。")
    reloaded = dict(initial)
    if not CookieState(COOKIE_STATE.path, reloaded).load() or reloaded != cookies:
        raise SystemExit("本地状态回读校验失败。")
    logging.info("服务端续期及本地状态回读校验通过（不输出凭证）。")


if __name__ == "__main__":
    if sys.argv[1:] == ["--check-session"]:
        check_session()
    elif sys.argv[1:]:
        raise SystemExit("不支持的命令行参数。")
    else:
        main()
