# -*- coding: utf-8 -*-
"""Basic IFAEasy MCP tools: environment, project, device, compile, raw calls, diagnostics."""
import re

from ifaeasy import __version__, SERVER_NAME, compile_check, diagnostics, discovery, grpc_client
from ifaeasy.tool_result import tool_error, tool_ok

LOGIC = grpc_client.LOGIC
DEVICE = grpc_client.DEVICE
PROJECT = grpc_client.PROJECT
VIEW = "OpenApiView.v1.IViewDeviceProtoService"
GUID_RE = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")


def _schema(props=None, required=None):
    return {"type": "object", "properties": props or {}, "required": required or []}


BASIC_TOOL_SPECS = [
    {"name": "ifaeasy_health", "description": "查看 IFAEasy 运行状态：IDE/宿主进程、API 端口、扩展配置、当前工程是否打开。",
     "inputSchema": _schema()},
    {"name": "ifaeasy_prepare", "description": "首次使用准备：确保 iFA Evolution 扩展服务已开启，必要时重启 IDE，并返回健康状态。若扩展已开启且 IDE/API 已连通，默认不强杀重启（传 force_restart=true 可强制重启）；传 project_path 可在就绪后打开指定 .fasln 工程。",
     "inputSchema": _schema({"force_restart": {"type": "boolean", "description": "即使 IDE 与扩展已就绪也强制重启，默认 false"},
                             "project_path": {"type": "string", "description": "可选，就绪后自动打开的 .fasln 工程路径"}})},
    {"name": "ifaeasy_restart", "description": "重启 iFA Evolution IDE 并重新连接 API。",
     "inputSchema": _schema()},
    {"name": "ifaeasy_project_open", "description": "打开已有的 iFA Evolution 工程（.fasln）。",
     "inputSchema": _schema({"path": {"type": "string", "description": "工程文件路径"}}, ["path"])},
    {"name": "ifaeasy_project_save", "description": "保存当前工程；可传保存路径，不传则保存当前工程。",
     "inputSchema": _schema({"path": {"type": "string", "description": "保存路径（可选）"}})},
    {"name": "ifaeasy_project_close", "description": "关闭当前工程。",
     "inputSchema": _schema()},
    {"name": "ifaeasy_project_create", "description": "新建标准 IFA 工程。",
     "inputSchema": _schema({"path": {"type": "string", "description": "工程目录"},
                             "name": {"type": "string", "description": "工程名"}}, ["path", "name"])},
    {"name": "ifaeasy_device_list", "description": "列出工程中的设备（来自 GetAllDeviceInfos）。",
     "inputSchema": _schema()},
    {"name": "ifaeasy_view_tree", "description": "查看 HMI 视图设备/节点树（保留能力，非 PLC ST 主流程）。",
     "inputSchema": _schema({"device_name": {"type": "string", "description": "HMI 视图设备名"},
                             "parent_node_id": {"type": "string", "description": "父节点 id（可选）"}})},
    {"name": "ifaeasy_logic_tree", "description": "查看 PLC 逻辑设备或某父节点下的逻辑子节点树。不传 device_name 返回逻辑设备列表。",
     "inputSchema": _schema({"device_name": {"type": "string", "description": "PLC 设备名"},
                             "parent_node_id": {"type": "string", "description": "父节点 id；不传则用设备根节点"}})},
    {"name": "ifaeasy_compile", "description": "编译指定 PLC 设备（自动把设备名解析成 GUID）。默认等待至“构建完成”并直接返回错误/警告摘要；传 wait=false 可仅触发异步编译立即返回。",
     "inputSchema": _schema({"device_id": {"type": "string", "description": "PLC 设备名或 GUID；工程只有一台 PLC 时可省略"},
                             "wait": {"type": "boolean", "description": "是否等待构建完成并返回诊断摘要，默认 true"},
                             "timeout_s": {"type": "number", "description": "等待编译超时秒数，默认 120"}})},
    {"name": "ifaeasy_messages", "description": "读取最近一次编译/诊断消息列表及错误/警告摘要（GetCompileInfo）。",
     "inputSchema": _schema({"device_id": {"type": "string", "description": "可选，保留兼容"}})},
    {"name": "ifaeasy_feedback", "description": "生成诊断报告：读取最近操作日志（含工具调用与错误），用于排查问题。用户说「生成诊断」「查看日志」「排查错误」时调用。",
     "inputSchema": _schema({"tail_kb": {"type": "number", "description": "取最近多少 KB，默认 64"}})},
    {"name": "ifaeasy_call", "description": "通用底层接口调用：传 service/method 与请求体（键为字段名或字段号字符串），返回命名解码结果。",
     "inputSchema": _schema({"service": {"type": "string", "description": "gRPC 服务全名"},
                             "method": {"type": "string", "description": "方法名"},
                             "request": {"type": "object", "description": "请求体"},
                             "timeout_ms": {"type": "number", "description": "超时毫秒"}}, ["service", "method"])},
    {"name": "ifaeasy_schema", "description": "查询 gRPC API 元数据：服务方法列表、消息字段、枚举值（来自运行时反射）。",
     "inputSchema": _schema({"service": {"type": "string"}, "method": {"type": "string"},
                             "message": {"type": "string"}, "enum": {"type": "string"}})},
]


def resolve_device_id(client, device_id_or_name):
    name = (device_id_or_name or "").strip()
    if not name:
        raise ValueError("需要提供设备名或 GUID")
    if GUID_RE.match(name):
        return name
    resp = client.call(LOGIC, "GetLogicDeviceIdByName", {"name": name})
    did = resp.get("data")
    if not did:
        raise ValueError("未找到设备: %s" % name)
    return did


def _resolve_optional_device(client, value):
    if value:
        return resolve_device_id(client, value)
    devices = client.call(LOGIC, "GetAllLogicDevices", {}).get("data") or []
    if len(devices) == 1:
        return devices[0].get("identity")
    if len(devices) > 1:
        names = [d.get("name") or d.get("sName") or d.get("identity") for d in devices]
        raise ValueError("工程中有多台 PLC，请指定 device_id：%s" % ", ".join(str(n) for n in names))
    raise ValueError("工程中没有 PLC 设备")


def health_of(client=None):
    info = {
        "server": SERVER_NAME,
        "version": __version__,
        "ide_running": discovery.proc_exists(discovery.IFA_EXE),
        "host_running": discovery.proc_exists(discovery.IFA_HOST_EXE),
        "api_port": grpc_client.current_port(),
        "project_active": None,
        "extension_state": discovery.read_openapi_config_state(discovery.IFA_EXE),
        "ifa_exe": discovery.IFA_EXE,
        "ifa_path_source": discovery.IFA_PATH_SOURCE,
        "last_error": "",
    }
    try:
        if client is None:
            client = grpc_client.get_client(auto_start=False)
        resp = client.call(PROJECT, "HasActiveProject", {})
        info["project_active"] = bool(resp.get("data", False))
        info["api_port"] = info["api_port"] or grpc_client.current_port()
        info["last_error"] = ""
    except Exception as e:
        info["project_active"] = None
        info["last_error"] = str(e)
    if info["project_active"] is False:
        info["hint"] = "IDE 与接口已就绪，但当前未打开工程；请调用 ifaeasy_project_open 打开目标 .fasln 工程。"
    elif info["project_active"] is None:
        info["hint"] = "未连接到 IFA API；可调用 ifaeasy_prepare 启动或重启 IDE。"
    else:
        info["hint"] = ""
    return info


def _handle_health(args, client):
    return tool_ok(health_of(client))


def _handle_prepare(args, client):
    force_restart = bool(args.get("force_restart", False))
    project_path = (args.get("project_path") or "").strip() if isinstance(args.get("project_path"), str) else ""
    setup = discovery.ensure_openapi_enabled(discovery.IFA_EXE)
    restarted = False
    active_client = client
    need_restart = force_restart or setup.get("status") == "patched"
    if not need_restart:
        cur = health_of(active_client)
        if cur.get("ide_running") and cur.get("project_active") is not None:
            health = cur
        else:
            need_restart = True
    if need_restart:
        grpc_client.reset_client()
        discovery.restart_ide(discovery.IFA_EXE, discovery.IFA_HOST_EXE)
        restarted = True
        try:
            active_client = grpc_client.get_client()
            health = health_of(active_client)
        except Exception as e:
            active_client = None
            health = dict(health_of(None))
            health["last_error"] = str(e)
    opened = None
    if project_path and health.get("project_active") is not None:
        try:
            if active_client is None:
                active_client = grpc_client.get_client(auto_start=False)
            opened = active_client.call(PROJECT, "Open", {"solutionPath": project_path})
            health = health_of(active_client)
        except Exception as e:
            opened = {"ok": False, "error": str(e)}
    out = {"setup": setup, "restarted": restarted, "health": health, "hint": health.get("hint", "")}
    if opened is not None:
        out["project_open"] = opened
    return tool_ok(out)


def _handle_restart(args, client):
    grpc_client.reset_client()
    discovery.restart_ide(discovery.IFA_EXE, discovery.IFA_HOST_EXE)
    try:
        new_client = grpc_client.get_client()
        health = health_of(new_client)
    except Exception as e:
        health = dict(health_of(None))
        health["last_error"] = str(e)
    return tool_ok(health)


def handle_basic_tool(name, args, client):
    args = args or {}
    if name == "ifaeasy_health":
        return _handle_health(args, client)
    if name == "ifaeasy_prepare":
        return _handle_prepare(args, client)
    if name == "ifaeasy_restart":
        return _handle_restart(args, client)
    if name == "ifaeasy_project_open":
        return tool_ok({"response": client.call(PROJECT, "Open", {"solutionPath": args["path"]})})
    if name == "ifaeasy_project_save":
        path = args.get("path") or ""
        data = {"savePath": path} if path else {}
        return tool_ok({"response": client.call(PROJECT, "Save", data)})
    if name == "ifaeasy_project_close":
        return tool_ok({"response": client.call(PROJECT, "CloseProject", {})})
    if name == "ifaeasy_project_create":
        return tool_ok({"response": client.call(PROJECT, "CreateStandardProject", {
            "slnFolder": args["path"], "slnName": args["name"]})})
    if name == "ifaeasy_device_list":
        resp = client.call(DEVICE, "GetAllDeviceInfos", {})
        return tool_ok({"devices": resp.get("data") or [], "message": resp.get("message", "")})
    if name == "ifaeasy_view_tree":
        device_name = args.get("device_name")
        if device_name:
            dresp = client.call(VIEW, "GetViewDeviceIdByName", {"1": device_name})
            device_id = dresp.get("data") or dresp.get("3") or ""
            cresp = client.call(VIEW, "GetViewChildrenNodes", {
                "1": device_id, "2": args.get("parent_node_id") or ""})
            return tool_ok({"device": dresp, "children": cresp.get("data") or []})
        cresp = client.call(VIEW, "GetViewChildrenNodes", {})
        return tool_ok({"children": cresp.get("data") or []})
    if name == "ifaeasy_logic_tree":
        device_name = args.get("device_name")
        if not device_name:
            resp = client.call(LOGIC, "GetAllLogicDevices", {})
            return tool_ok({"devices": resp.get("data") or [], "message": resp.get("message", "")})
        did = resolve_device_id(client, device_name)
        parent = args.get("parent_node_id") or did
        resp = client.call(LOGIC, "GetLogicChildrenNodes", {"deviceId": did, "parentNodeId": parent})
        out = {"device_id": did, "children": resp.get("data") or [], "message": resp.get("message", "")}
        if resp.get("code") not in (None, 0):
            out["code"] = resp.get("code")
        return tool_ok(out)
    if name == "ifaeasy_compile":
        did = _resolve_optional_device(client, args.get("device_id"))
        wait = True if args.get("wait") is None else bool(args.get("wait"))
        if not wait:
            data = {"deviceId": did} if did else {}
            return tool_ok({"ok": True, "waited": False, "device_id": did,
                            "response": client.call(DEVICE, "Compile", data)})
        try:
            timeout_s = float(args.get("timeout_s") or 120.0)
        except Exception:
            timeout_s = 120.0
        res = compile_check.compile_and_check(client, did, timeout_s=timeout_s)
        return tool_ok({
            "ok": res["ok"],
            "waited": True,
            "device_id": did,
            "summary": res.get("summary", ""),
            "error_count": res.get("error_count", 0),
            "warning_count": res.get("warning_count", 0),
            "errors": res.get("errors") or [],
            "warnings": res.get("warnings") or [],
            "response": res.get("compile_response"),
            "messages": res.get("messages") or [],
        })
    if name == "ifaeasy_messages":
        resp = client.call(DEVICE, "GetCompileInfo", {})
        raw = resp.get("data") or []
        summary = compile_check.summarize_messages(raw)
        return tool_ok({
            "messages": raw,
            "message": resp.get("message", ""),
            "summary": summary["summary"],
            "error_count": summary["error_count"],
            "warning_count": summary["warning_count"],
            "errors": summary["errors"],
            "warnings": summary["warnings"],
        })
    if name == "ifaeasy_feedback":
        try:
            kb = int(args.get("tail_kb") or 64)
        except Exception:
            kb = 64
        return tool_ok({"log_file": diagnostics.LOG_FILE,
                        "report_file": diagnostics.REPORT_FILE,
                        "log": diagnostics.read_recent_log(kb)})
    if name == "ifaeasy_call":
        timeout_ms = args.get("timeout_ms")
        timeout = (float(timeout_ms) / 1000.0) if timeout_ms else 60.0
        resp = client.call(args["service"], args["method"], args.get("request") or {}, timeout=timeout)
        return tool_ok({"service": args["service"], "method": args["method"], "response": resp})
    if name == "ifaeasy_schema":
        return tool_ok(client.describe(service=args.get("service"), method=args.get("method"),
                                       message=args.get("message"), enum=args.get("enum")))
    return None
