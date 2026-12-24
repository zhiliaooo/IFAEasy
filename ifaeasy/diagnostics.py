# -*- coding: utf-8 -*-
"""Runtime log and neutral diagnostic report helpers."""
import io
import json
import os
import platform
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOG_DIR = os.path.join(HERE, "logs")
LOG_FILE = os.path.join(LOG_DIR, "ifaeasy.log")
LOG_BAK = os.path.join(LOG_DIR, "ifaeasy.1.log")
REPORT_FILE = os.path.join(LOG_DIR, "诊断报告.txt")
LOG_MAX_SIZE = 2 * 1024 * 1024


def _log_raw(text):
    try:
        if not os.path.isdir(LOG_DIR):
            os.makedirs(LOG_DIR, exist_ok=True)
        if os.path.isfile(LOG_FILE) and os.path.getsize(LOG_FILE) > LOG_MAX_SIZE:
            try:
                os.replace(LOG_FILE, LOG_BAK)
            except Exception:
                pass
        with io.open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(text)
            f.flush()
    except Exception:
        pass


def log_event(message):
    _log_raw("[%s] %s\n" % (time.strftime("%H:%M:%S"), message))


def log_tool_call(tname, targs):
    try:
        arg_text = json.dumps(targs or {}, ensure_ascii=False)
        if len(arg_text) > 800:
            arg_text = arg_text[:800] + "...(截断)"
    except Exception:
        arg_text = repr(targs)[:800]
    _log_raw("[%s] 调用 %s %s\n" % (time.strftime("%H:%M:%S"), tname, arg_text))


def log_tool_result(tname, ok, ms, summary="", exc=None):
    mark = "OK" if ok else "ERR"
    _log_raw("[%s] %s %s (%.1fs)\n" % (time.strftime("%H:%M:%S"), mark, tname, ms))
    if not ok and exc:
        _log_raw("    异常: " + exc[:2000] + "\n")
    if summary:
        if len(summary) > 1500:
            summary = summary[:1500] + "...(截断)"
        _log_raw("    " + summary.replace("\n", "\n    ") + "\n")


def read_recent_log(tail_kb=64):
    if not os.path.isfile(LOG_FILE):
        return "(尚无日志)"
    try:
        size = os.path.getsize(LOG_FILE)
        read_len = min(size, int(tail_kb) * 1024)
        with io.open(LOG_FILE, "rb") as f:
            f.seek(size - read_len)
            text = f.read().decode("utf-8", errors="replace")
        if size - read_len > 0:
            text = "...(前面省略%d字节)...\n" % (size - read_len) + text
        return text
    except Exception as e:
        return "(读取日志失败: %r)" % e


def write_error_report(tname, targs, err_text, report_file=None):
    from ifaeasy import __version__

    try:
        arg_text = json.dumps(targs or {}, ensure_ascii=False)
        if len(arg_text) > 1200:
            arg_text = arg_text[:1200] + "...(截断)"
    except Exception:
        arg_text = repr(targs)[:1200]
    parts = [
        "=" * 60,
        "IFAEasy 诊断报告（自动生成）",
        "生成时间: " + time.strftime("%Y-%m-%d %H:%M:%S"),
        "服务版本: " + __version__,
        "出错工具: " + str(tname),
        "调用参数: " + arg_text,
        "错误信息:",
        str(err_text)[:6000],
        "环境信息: Python=" + platform.python_version() + " | 系统=" + platform.platform(),
        "最近日志:",
        read_recent_log(16),
        "=" * 60,
    ]
    text = "\n".join(parts) + "\n"
    path = report_file or REPORT_FILE
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with io.open(path, "w", encoding="utf-8") as f:
            f.write(text)
    except Exception:
        pass
    log_event("诊断报告已生成: %s" % path)
    return text
