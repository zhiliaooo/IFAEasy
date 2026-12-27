# -*- coding: utf-8 -*-
"""Compile trigger and diagnostics polling."""
import time

DEVICE = "DeviceSystem.v1.IDeviceSystemService"


def _compile_ok(resp):
    if "data" in resp and resp.get("data") is False:
        return False
    if resp.get("data") is True:
        return True
    code = resp.get("code")
    if "data" not in resp and (code is None or code == 0) and resp.get("message") == "成功":
        return True
    return False


def _is_fresh(item, start_wall):
    dt = str(item.get("time") or "")
    if not dt:
        return True
    try:
        ts = time.mktime(time.strptime(dt, "%Y-%m-%d %H:%M:%S"))
    except Exception:
        return True
    return ts >= start_wall - 2.0


def _normalize(item):
    return {
        "object": item.get("name", ""),
        "level": item.get("type", ""),
        "text": item.get("info", ""),
        "time": item.get("dateTime", ""),
    }


def summarize_messages(items):
    messages = [_normalize(it) for it in (items or [])]
    errors = [m for m in messages if "ERROR" in str(m["level"]).upper()]
    warnings = [m for m in messages if "WARN" in str(m["level"]).upper()]
    done = next((m for m in reversed(messages) if "构建完成" in str(m["text"])), None)
    return {
        "summary": done["text"] if done else "",
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
        "messages": messages,
    }


def _result(ok, errors, warnings, compile_resp, messages, summary=""):
    return {
        "ok": ok,
        "summary": summary,
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
        "compile_response": compile_resp,
        "messages": messages,
    }


def compile_and_check(client, device_id, *, timeout_s=120.0, poll_interval_s=0.5):
    start = time.monotonic()
    start_wall = time.time()
    deadline = start + timeout_s
    req = {"deviceId": device_id} if device_id else {}
    compile_resp = client.call(DEVICE, "Compile", req, timeout=timeout_s)
    ok_compile = _compile_ok(compile_resp)
    fresh_messages = []
    while True:
        resp = client.call(DEVICE, "GetCompileInfo", {})
        items = resp.get("data") or []
        messages = [_normalize(it) for it in items]
        all_errors = [m for m in messages if "ERROR" in str(m["level"]).upper()]
        all_warnings = [m for m in messages if "WARN" in str(m["level"]).upper()]
        fresh_messages = [m for m in messages if _is_fresh(m, start_wall)]
        fresh_errors = [m for m in fresh_messages if "ERROR" in str(m["level"]).upper()]
        done = next((m for m in reversed(fresh_messages) if "构建完成" in str(m["text"])), None)
        if done is not None:
            if all_errors:
                return _result(False, all_errors, all_warnings, compile_resp, messages, done["text"])
            if ok_compile:
                return _result(True, [], all_warnings, compile_resp, messages, done["text"])
            msg = compile_resp.get("message") or "编译失败"
            return _result(False, [{"object": "", "level": "ERROR", "text": msg, "time": ""}],
                           all_warnings, compile_resp, messages, done["text"])
        if fresh_errors:
            return _result(False, fresh_errors, all_warnings, compile_resp, fresh_messages)
        if not ok_compile and fresh_messages:
            msg = compile_resp.get("message") or "编译失败"
            return _result(False, [{"object": "", "level": "ERROR", "text": msg, "time": ""}],
                           all_warnings, compile_resp, fresh_messages)
        now = time.monotonic()
        if not ok_compile and now >= min(deadline, start + 10.0):
            msg = compile_resp.get("message") or "编译失败"
            return _result(False, [{"object": "", "level": "ERROR", "text": msg, "time": ""}],
                           all_warnings, compile_resp, fresh_messages)
        if now >= deadline:
            return _result(False, [{"object": "", "level": "ERROR", "text": "编译超时", "time": ""}],
                           all_warnings, compile_resp, fresh_messages)
        if poll_interval_s > 0:
            time.sleep(poll_interval_s)
