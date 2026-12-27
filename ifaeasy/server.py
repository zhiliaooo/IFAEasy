# -*- coding: utf-8 -*-
"""IFAEasy MCP stdio server (newline-delimited JSON-RPC 2.0)."""
import json
import sys
import time
import traceback

from ifaeasy import __version__, SERVER_NAME, diagnostics, grpc_client, tools_basic
from ifaeasy.tool_result import tool_error

try:
    from ifaeasy import tools_st
except Exception:
    tools_st = None
try:
    from ifaeasy import tools_device
except Exception:
    tools_device = None
try:
    from ifaeasy import tools_symbol
except Exception:
    tools_symbol = None


def tool_specs():
    specs = list(tools_basic.BASIC_TOOL_SPECS)
    if tools_st is not None:
        specs.extend(getattr(tools_st, "ST_TOOL_SPECS", []))
    if tools_device is not None:
        specs.extend(getattr(tools_device, "DEVICE_TOOL_SPECS", []))
    if tools_symbol is not None:
        specs.extend(getattr(tools_symbol, "SYMBOL_TOOL_SPECS", []))
    return specs


def _resp_ok(req_id, result):
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def _resp_err(req_id, code, message):
    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}


def _is_validate_error(text):
    try:
        data = json.loads(text)
    except Exception:
        return False
    return isinstance(data, dict) and data.get("stage") == "validate"


def _attach_diagnostic(res, tname, targs, err_text):
    diagnostics.write_error_report(tname, targs, err_text)
    if res.get("content"):
        res["content"][0]["text"] = (
            res["content"][0].get("text", "")
            + "\n\n【诊断报告已生成】文件: " + diagnostics.REPORT_FILE
        )
    return res


NO_CLIENT_TOOLS = {
    "ifaeasy_health", "ifaeasy_prepare", "ifaeasy_restart",
    "ifaeasy_feedback", "ifaeasy_verify_symbol_xml",
}
DEVICE_TOOL_NAMES = {
    "ifaeasy_device_types", "ifaeasy_create_device", "ifaeasy_rename_device",
    "ifaeasy_delete_device", "ifaeasy_replace_device_type",
    "ifaeasy_device_info", "ifaeasy_module_info",
    "ifaeasy_add_io_module", "ifaeasy_add_subdevice", "ifaeasy_delete_subdevice",
}
COMPOSITE_TOOLS = {"ifaeasy_export_st", "ifaeasy_apply_st", "ifaeasy_list_public_vars"} | DEVICE_TOOL_NAMES


def _call_tool(tname, targs, client):
    t0 = time.time()
    diagnostics.log_tool_call(tname, targs)
    try:
        if client is None and tname not in NO_CLIENT_TOOLS:
            try:
                client = grpc_client.get_client()
            except Exception as e:
                if tname in COMPOSITE_TOOLS:
                    res = tool_error({"ok": False, "stage": "connection", "error": str(e),
                                      "changed": [], "skipped": [], "warnings": [],
                                      "saved": False, "rolled_back": False})
                    diagnostics.log_tool_result(tname, False, time.time() - t0, str(e))
                    return _attach_diagnostic(res, tname, targs, str(e)), None
                raise
        res = tools_basic.handle_basic_tool(tname, targs, client)
        if res is None and tools_st is not None:
            res = tools_st.handle_st_tool(tname, targs, client)
        if res is None and tools_device is not None:
            res = tools_device.handle_device_tool(tname, targs, client)
        if res is None and tools_symbol is not None:
            res = tools_symbol.handle_symbol_tool(tname, targs, client)
        if res is None:
            return None, ("unknown tool: %s" % tname)
        is_err = bool(res.get("isError"))
        text = ""
        if res.get("content"):
            text = str(res["content"][0].get("text", ""))
        diagnostics.log_tool_result(tname, not is_err, time.time() - t0,
                                    text if is_err else text[:400])
        if is_err and not _is_validate_error(text):
            res = _attach_diagnostic(res, tname, targs, text)
        return res, None
    except Exception as e:
        exc = traceback.format_exc()
        diagnostics.log_tool_result(tname, False, time.time() - t0, "", exc=exc)
        res = tool_error({"ok": False, "error": str(e)})
        res = _attach_diagnostic(res, tname, targs, str(e))
        return res, None


def handle_request(req, client=None):
    method = req.get("method")
    rid = req.get("id")
    params = req.get("params") or {}
    if method == "initialize":
        return _resp_ok(rid, {
            "protocolVersion": "2024-11-05",
            "capabilities": {"tools": {}},
            "serverInfo": {"name": SERVER_NAME, "version": __version__},
        })
    if method == "notifications/initialized":
        return None
    if method == "ping":
        return _resp_ok(rid, {})
    if method == "tools/list":
        return _resp_ok(rid, {"tools": tool_specs()})
    if method == "tools/call":
        tname = params.get("name", "")
        targs = params.get("arguments") or {}
        res, err = _call_tool(tname, targs, client)
        if err:
            return _resp_err(rid, -32602, err)
        return _resp_ok(rid, res)
    if method == "shutdown":
        return _resp_ok(rid, None)
    return _resp_err(rid, -32601, "unknown method: %s" % method)


def main():
    stdin = getattr(sys.stdin, "buffer", sys.stdin)
    stdout = getattr(sys.stdout, "buffer", sys.stdout)
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line.decode("utf-8") if isinstance(line, bytes) else line)
        except Exception:
            continue
        try:
            resp = handle_request(req)
        except Exception as e:
            resp = _resp_err(req.get("id"), -32603, "internal error: %r" % e)
        if resp is None:
            continue
        data = json.dumps(resp, ensure_ascii=False).encode("utf-8")
        stdout.write(data + b"\n")
        stdout.flush()


if __name__ == "__main__":
    main()
