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


def _completion_fresh(item, start_wall):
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


def compile_and_check(client, device_id, *, timeout_s=120.0, poll_interval_s=0.5):
    start = time.monotonic()
    start_wall = time.time()
    deadline = start + timeout_s
    compile_resp = client.call(DEVICE, "Compile", {"deviceId": device_id}, timeout=timeout_s)
    ok_compile = _compile_ok(compile_resp)
    messages = []
    while True:
        resp = client.call(DEVICE, "GetCompileInfo", {})
        items = resp.get("data") or []
        messages = [_normalize(it) for it in items]
        errors = [m for m in messages if "ERROR" in str(m["level"]).upper()]
        warnings = [m for m in messages if "WARN" in str(m["level"]).upper()]
        if errors:
            return {"ok": False, "errors": errors, "warnings": warnings,
                    "compile_response": compile_resp, "messages": messages}
        if ok_compile and any("构建完成" in str(m["text"]) and _completion_fresh(m, start_wall)
                              for m in messages):
            return {"ok": True, "errors": [], "warnings": warnings,
                    "compile_response": compile_resp, "messages": messages}
        if not ok_compile and messages:
            msg = compile_resp.get("message") or "编译失败"
            return {"ok": False,
                    "errors": [{"object": "", "level": "ERROR", "text": msg, "time": ""}],
                    "warnings": warnings, "compile_response": compile_resp, "messages": messages}
        now = time.monotonic()
        if not ok_compile and now >= min(deadline, start + 10.0):
            msg = compile_resp.get("message") or "编译失败"
            return {"ok": False,
                    "errors": [{"object": "", "level": "ERROR", "text": msg, "time": ""}],
                    "warnings": warnings, "compile_response": compile_resp, "messages": messages}
        if now >= deadline:
            return {"ok": False,
                    "errors": [{"object": "", "level": "ERROR", "text": "编译超时", "time": ""}],
                    "warnings": warnings, "compile_response": compile_resp, "messages": messages}
        if poll_interval_s > 0:
            time.sleep(poll_interval_s)
