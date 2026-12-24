# -*- coding: utf-8 -*-
"""Device and hardware configuration tools."""
from ifaeasy.grpc_client import DEVICE, LOGIC
from ifaeasy.tool_result import tool_error, tool_ok

PROJECT_EXT = "Project.Extension.v1.IProjectExtensionService"

DEVICE_TOOL_SPECS = [
    {
        "name": "ifaeasy_device_types",
        "description": "查询工程可添加的 PLC/控制器设备类型及可用版本列表（可选 keyword 过滤类型名）。",
        "inputSchema": {"type": "object", "properties": {
            "keyword": {"type": "string", "description": "按类型名过滤，不区分大小写"}}, "required": []},
    },
    {
        "name": "ifaeasy_create_device",
        "description": "向当前工程添加一个 PLC/控制器设备（CreateDeviceByTypeName）。device_version 省略时默认取该类型最新版本（版本列表第一个）；创建后不自动保存工程。",
        "inputSchema": {"type": "object", "properties": {
            "type_name": {"type": "string", "description": "控制器类型名，如 EVO410-A12P16(N16)"},
            "device_name": {"type": "string", "description": "新设备名称，如 PLC_1"},
            "device_version": {"type": "string", "description": "版本，如 V1.8；省略取最新"},
            "parent_node_id": {"type": "string", "description": "父节点 id，可选"}},
            "required": ["type_name", "device_name"]},
    },
    {
        "name": "ifaeasy_rename_device",
        "description": "重命名工程中的设备（RenameDevice），并通过设备列表回读验证改名成功；不自动保存工程。",
        "inputSchema": {"type": "object", "properties": {
            "device_name": {"type": "string", "description": "当前设备名"},
            "new_name": {"type": "string", "description": "新设备名"}},
            "required": ["device_name", "new_name"]},
    },
    {
        "name": "ifaeasy_delete_device",
        "description": "删除工程中的设备（DeleteDevice），并通过设备列表回读确认删除；不自动保存工程。",
        "inputSchema": {"type": "object", "properties": {
            "device_name": {"type": "string", "description": "设备名"}},
            "required": ["device_name"]},
    },
    {
        "name": "ifaeasy_replace_device_type",
        "description": "替换设备型号/类型（ReplaceDeviceType）：按目标类型名查询类型 MD5 并替换，保留现有程序/对象，通过设备列表回读 MD5 验证；不自动保存工程。",
        "inputSchema": {"type": "object", "properties": {
            "device_name": {"type": "string", "description": "要替换型号的设备名"},
            "type_name": {"type": "string", "description": "目标控制器类型名，如 EVO523-0808TN(TP)；可先用 ifaeasy_device_types 查询"}},
            "required": ["device_name", "type_name"]},
    },
    {
        "name": "ifaeasy_device_info",
        "description": "查询设备的硬件组态信息：设备信息、端口列表、协议列表、IP 配置、硬件节点树。",
        "inputSchema": {"type": "object", "properties": {
            "device_name": {"type": "string", "description": "设备名"}},
            "required": ["device_name"]},
    },
    {
        "name": "ifaeasy_module_info",
        "description": "查询设备硬件节点（模块/端口）的组态详情：属性、总线任务、参数与变量映射（GetModuleInfo）。不传 node_name 时返回全部硬件节点详情。",
        "inputSchema": {"type": "object", "properties": {
            "device_name": {"type": "string", "description": "设备名"},
            "node_name": {"type": "string", "description": "硬件节点名或 nodeId，可选"}},
            "required": ["device_name"]},
    },
    {
        "name": "ifaeasy_add_io_module",
        "description": "给 PLC 添加本地扩展 IO 模块（例如 io_type_name=\"GL20-1600END\"，支持 count 数量）。返回新增模块信息（identity/name/deviceMD5 等）；添加后不自动保存工程，建议随后 ifaeasy_module_info/ifaeasy_compile 检查。",
        "inputSchema": {"type": "object", "properties": {
            "device_name": {"type": "string", "description": "PLC 设备名，如 PLC_1"},
            "io_type_name": {"type": "string", "description": "扩展 IO 模块型号名，如 GL20-1600END"},
            "count": {"type": "integer", "description": "添加数量，默认 1"}},
            "required": ["device_name", "io_type_name"]},
    },
    {
        "name": "ifaeasy_add_subdevice",
        "description": "通用添加子设备/模块：kind=io_module（本地扩展 IO，如 GL20-1600END）、servo_system（伺服/驱动器，需 port_name + type_name 如 SV660N）、network_slave（网络从站，需 port_name + type_name）、coupler_io（耦合器/RTU 下 IO，需 rtu_name + type_name）。添加后不自动保存工程，建议随后 ifaeasy_module_info/ifaeasy_compile 检查。",
        "inputSchema": {"type": "object", "properties": {
            "device_name": {"type": "string", "description": "PLC 设备名，如 PLC_1"},
            "kind": {"type": "string", "description": "io_module | servo_system | network_slave | coupler_io"},
            "type_name": {"type": "string", "description": "目标模块/驱动器/从站型号名"},
            "port_name": {"type": "string", "description": "端口名（servo_system/network_slave 必填，如 EtherCAT）"},
            "rtu_name": {"type": "string", "description": "耦合器/RTU 名（coupler_io 必填）"},
            "count": {"type": "integer", "description": "添加数量，默认 1"}},
            "required": ["device_name", "kind", "type_name"]},
    },
    {
        "name": "ifaeasy_delete_subdevice",
        "description": "删除设备下的子设备/扩展模块（DeleteSubDevice），通过硬件节点树回读确认；删除后不自动保存工程。",
        "inputSchema": {"type": "object", "properties": {
            "device_name": {"type": "string", "description": "PLC 设备名"},
            "subdevice_name": {"type": "string", "description": "子设备/模块名称或 nodeId"}},
            "required": ["device_name", "subdevice_name"]},
    },
]


def _ok_data(resp):
    if not isinstance(resp, dict):
        return None, "接口未返回有效结果"
    if resp.get("code") not in (None, 0):
        return None, resp.get("message") or ("接口返回错误码 %s" % resp.get("code"))
    data = resp.get("data")
    if data in (None, False, ""):
        return None, resp.get("message") or "接口返回为空"
    return data, None


def _device_items(client):
    resp = client.call(DEVICE, "GetDeviceItems", {})
    data, err = _ok_data(resp)
    if err:
        raise RuntimeError(err)
    return data if isinstance(data, list) else []


def _find_device(client, name):
    name = (name or "").strip() if isinstance(name, str) else ""
    if not name:
        raise ValueError("device_name 不能为空")
    items = _device_items(client)
    matches = [d for d in items if d.get("name") == name or d.get("identity") == name]
    if not matches:
        raise ValueError("未找到设备 %s；可选：%s" % (name, ", ".join(d.get("name", "") for d in items) or "(无)"))
    if len(matches) > 1:
        raise ValueError("找到多个同名设备 %s" % name)
    return matches[0], items


def device_types(client, keyword=""):
    try:
        resp = client.call(DEVICE, "GetAllControllerDeviceTypeInfos", {})
    except Exception as e:
        return {"ok": False, "stage": "connection", "error": str(e)}
    data, err = _ok_data(resp)
    if err:
        return {"ok": False, "stage": "query", "error": err}
    types = data if isinstance(data, list) else []
    kw = (keyword or "").strip().lower()
    if kw:
        types = [t for t in types if kw in str(t.get("name", "")).lower()]
    return {"ok": True, "stage": "listed", "count": len(types), "types": types}


def create_device(client, type_name, device_name, device_version="", parent_node_id=""):
    type_name = (type_name or "").strip() if isinstance(type_name, str) else ""
    device_name = (device_name or "").strip() if isinstance(device_name, str) else ""
    if not type_name:
        return {"ok": False, "stage": "validate", "error": "type_name 不能为空"}
    if not device_name or any(ch.isspace() for ch in device_name):
        return {"ok": False, "stage": "validate", "error": "device_name 不能为空或包含空白"}
    try:
        existing = _device_items(client)
        if any(d.get("name") == device_name for d in existing):
            return {"ok": False, "stage": "validate", "error": "设备名称已存在: %s" % device_name}
        resp = client.call(DEVICE, "GetAllControllerDeviceTypeInfos", {})
        types, err = _ok_data(resp)
        if err:
            return {"ok": False, "stage": "query", "error": err}
        match = next((t for t in (types or []) if t.get("name") == type_name), None)
        if not match:
            return {"ok": False, "stage": "validate",
                    "error": "未找到设备类型 %s（可先调用 ifaeasy_device_types 查询）" % type_name}
        versions = match.get("versions") or []
        version = (device_version or "").strip() or (versions[0] if versions else "")
        if not version:
            return {"ok": False, "stage": "validate", "error": "设备类型 %s 没有可用版本" % type_name}
        if version not in versions:
            return {"ok": False, "stage": "validate",
                    "error": "设备类型 %s 不支持版本 %s；可选：%s" % (type_name, version, ", ".join(versions))}
        cr = client.call(DEVICE, "CreateDeviceByTypeName", {
            "typeName": type_name, "deviceName": device_name, "deviceVersion": version,
            "parentNodeId": parent_node_id or ""})
    except Exception as e:
        return {"ok": False, "stage": "connection", "error": str(e)}
    data, err = _ok_data(cr)
    if err or not isinstance(data, dict) or not data.get("identity"):
        return {"ok": False, "stage": "create", "error": err or "创建设备未返回设备信息"}
    return {"ok": True, "stage": "created",
            "device": {"identity": data.get("identity"), "name": data.get("name") or device_name,
                       "device_md5": data.get("deviceMD5"), "device_type": data.get("diviceType"),
                       "root_device_id": data.get("rootDeviceId"),
                       "type_name": type_name, "version": version},
            "saved": False}


def rename_device(client, device_name, new_name):
    new_name = (new_name or "").strip() if isinstance(new_name, str) else ""
    if not new_name or any(ch.isspace() for ch in new_name):
        return {"ok": False, "stage": "validate", "error": "new_name 不能为空或包含空白"}
    try:
        item, items = _find_device(client, device_name)
    except ValueError as e:
        return {"ok": False, "stage": "validate", "error": str(e)}
    except Exception as e:
        return {"ok": False, "stage": "connection", "error": str(e)}
    if any(d.get("name") == new_name for d in items):
        return {"ok": False, "stage": "validate", "error": "设备名称已存在: %s" % new_name}
    try:
        resp = client.call(DEVICE, "RenameDevice", {"deviceId": item["identity"], "name": new_name})
        after = _device_items(client)
    except Exception as e:
        return {"ok": False, "stage": "connection", "error": str(e)}
    cur = next((d for d in after if d.get("identity") == item["identity"]), None)
    if not cur or cur.get("name") != new_name:
        return {"ok": False, "stage": "rename",
                "error": resp.get("message") if isinstance(resp, dict) else "重命名失败",
                "response": resp}
    return {"ok": True, "stage": "renamed",
            "device": {"identity": item["identity"], "old_name": item.get("name"), "name": new_name},
            "saved": False,
            "warnings": ["RenameDevice 接口可能返回异常提示；已通过设备列表回读确认改名生效"]}


def delete_device(client, device_name):
    try:
        item, _ = _find_device(client, device_name)
    except ValueError as e:
        return {"ok": False, "stage": "validate", "error": str(e)}
    except Exception as e:
        return {"ok": False, "stage": "connection", "error": str(e)}
    try:
        resp = client.call(DEVICE, "DeleteDevice", {"deviceId": item["identity"]})
        after = _device_items(client)
    except Exception as e:
        return {"ok": False, "stage": "connection", "error": str(e)}
    if any(d.get("identity") == item["identity"] for d in after):
        return {"ok": False, "stage": "delete",
                "error": resp.get("message") if isinstance(resp, dict) else "删除失败",
                "response": resp}
    return {"ok": True, "stage": "deleted",
            "device": {"identity": item["identity"], "name": item.get("name")},
            "saved": False}


def replace_device_type(client, device_name, type_name):
    type_name = (type_name or "").strip() if isinstance(type_name, str) else ""
    if not type_name:
        return {"ok": False, "stage": "validate", "error": "type_name 不能为空"}
    try:
        item, _ = _find_device(client, device_name)
    except ValueError as e:
        return {"ok": False, "stage": "validate", "error": str(e)}
    except Exception as e:
        return {"ok": False, "stage": "connection", "error": str(e)}
    try:
        tr = client.call(DEVICE, "GetAllControllerDeviceTypeInfos", {})
        types, terr = _ok_data(tr)
        if terr:
            return {"ok": False, "stage": "query", "error": terr}
        if not any(t.get("name") == type_name for t in (types or [])):
            names = ", ".join(t.get("name", "") for t in (types or [])[:10])
            return {"ok": False, "stage": "validate",
                    "error": "未找到设备类型 %s（可先调用 ifaeasy_device_types 查询；示例：%s...）" % (type_name, names)}
        mr = client.call(DEVICE, "GetMd5CodeByDeviceName", {"deviceModel": type_name, "deviceType": 1})
        md5data, merr = _ok_data(mr)
        if merr:
            return {"ok": False, "stage": "query", "error": merr}
        md5 = str(md5data).strip().strip('"')
        if not md5:
            return {"ok": False, "stage": "query", "error": "未获取到类型 MD5: %s" % type_name}
        old_md5 = item.get("deviceMD5") or ""
        if old_md5 == md5:
            return {"ok": True, "stage": "unchanged", "device": {"identity": item["identity"], "name": item.get("name")},
                    "warnings": ["设备已经是类型 %s（MD5 相同），无需替换" % type_name], "saved": False}
        resp = client.call(DEVICE, "ReplaceDeviceType", {"deviceId": item["identity"], "deviceTypeMd5Code": md5})
        after = _device_items(client)
    except Exception as e:
        return {"ok": False, "stage": "connection", "error": str(e)}
    cur = next((d for d in after if d.get("identity") == item["identity"]), None)
    if not cur or cur.get("deviceMD5") != md5:
        return {"ok": False, "stage": "replace",
                "error": resp.get("message") if isinstance(resp, dict) else "替换设备类型失败",
                "response": resp}
    return {"ok": True, "stage": "replaced",
            "device": {"identity": item["identity"], "name": item.get("name"),
                       "old_md5": old_md5, "new_md5": md5, "type_name": type_name},
            "saved": False,
            "warnings": ["设备型号替换后请重新编译并检查硬件组态/地址映射；工程未自动保存"]}


def _flatten_hw_nodes(nodes, out=None, seen=None):
    out = out if out is not None else []
    seen = seen if seen is not None else set()
    for n in nodes or []:
        nid = n.get("identity")
        if nid and nid in seen:
            continue
        if nid:
            seen.add(nid)
        out.append(n)
        if n.get("children"):
            _flatten_hw_nodes(n.get("children"), out, seen)
    return out


def device_info(client, device_name):
    try:
        item, _ = _find_device(client, device_name)
    except ValueError as e:
        return {"ok": False, "stage": "validate", "error": str(e)}
    except Exception as e:
        return {"ok": False, "stage": "connection", "error": str(e)}
    did = item["identity"]
    warnings = []

    def safe(service, method, req, label):
        try:
            r = client.call(service, method, req)
            if isinstance(r, dict) and r.get("code") not in (None, 0):
                warnings.append("%s: %s" % (label, r.get("message") or r.get("code")))
                return []
            d = r.get("data") if isinstance(r, dict) else None
            return d if d is not None else []
        except Exception as e:
            warnings.append("%s: %s" % (label, e))
            return []

    ports = safe(DEVICE, "GetDevicePortItems", {"deviceId": did}, "GetDevicePortItems")
    protocols = safe(DEVICE, "GetDeviceProtocolItems", {"deviceId": did}, "GetDeviceProtocolItems")
    ip = safe(LOGIC, "GetDeviceIPInProject", {"deviceId": did}, "GetDeviceIPInProject")
    hw = safe(LOGIC, "GetHardwareNodes", {"deviceId": did}, "GetHardwareNodes")
    return {"ok": True, "stage": "queried",
            "device": {"identity": item.get("identity"), "name": item.get("name"),
                       "device_md5": item.get("deviceMD5"), "device_type": item.get("diviceType"),
                       "root_device_id": item.get("rootDeviceId")},
            "ports": ports if isinstance(ports, list) else [],
            "protocols": protocols if isinstance(protocols, list) else [],
            "ip": ip if isinstance(ip, list) else [],
            "hardware_nodes": hw if isinstance(hw, list) else [],
            "warnings": warnings}


def module_info(client, device_name, node_name=""):
    try:
        item, _ = _find_device(client, device_name)
    except ValueError as e:
        return {"ok": False, "stage": "validate", "error": str(e)}
    except Exception as e:
        return {"ok": False, "stage": "connection", "error": str(e)}
    did = item["identity"]
    try:
        hr = client.call(LOGIC, "GetHardwareNodes", {"deviceId": did})
        hw, err = _ok_data(hr)
        if err:
            return {"ok": False, "stage": "query", "error": err}
        nodes = _flatten_hw_nodes(hw if isinstance(hw, list) else [])
        if node_name:
            matches = [n for n in nodes if n.get("name") == node_name or n.get("identity") == node_name]
            if not matches:
                return {"ok": False, "stage": "validate",
                        "error": "未找到硬件节点 %s；可选：%s" % (node_name, ", ".join(n.get("name", "") for n in nodes))}
            node = matches[0]
            mr = client.call(LOGIC, "GetModuleInfo", {"deviceId": did, "nodeId": node["identity"]})
            data, merr = _ok_data(mr)
            if merr:
                return {"ok": False, "stage": "query", "error": merr}
            return {"ok": True, "stage": "queried", "device": item.get("name"),
                    "node": {"identity": node.get("identity"), "name": node.get("name"),
                             "type": node.get("type"), "description": node.get("description")},
                    "module": data}
        modules = []
        for n in nodes:
            try:
                mr = client.call(LOGIC, "GetModuleInfo", {"deviceId": did, "nodeId": n["identity"]})
                data, merr = _ok_data(mr)
                if merr:
                    modules.append({"node": n, "error": merr})
                else:
                    modules.append({"node": {"identity": n.get("identity"), "name": n.get("name"),
                                             "type": n.get("type"), "description": n.get("description")},
                                    "module": data})
            except Exception as e:
                modules.append({"node": {"identity": n.get("identity"), "name": n.get("name")}, "error": str(e)})
        return {"ok": True, "stage": "queried", "device": item.get("name"), "modules": modules}
    except Exception as e:
        return {"ok": False, "stage": "connection", "error": str(e)}


def add_io_module(client, device_name, io_type_name, count=1):
    io_type_name = (io_type_name or "").strip() if isinstance(io_type_name, str) else ""
    if not io_type_name:
        return {"ok": False, "stage": "validate", "error": "io_type_name 不能为空（例如 GL20-1600END）"}
    try:
        count = int(count)
        if count < 1:
            raise ValueError
    except Exception:
        return {"ok": False, "stage": "validate", "error": "count 必须是 >=1 的整数"}
    try:
        item, _ = _find_device(client, device_name)
    except ValueError as e:
        return {"ok": False, "stage": "validate", "error": str(e)}
    except Exception as e:
        return {"ok": False, "stage": "connection", "error": str(e)}
    try:
        resp = client.call(PROJECT_EXT, "AddInputOutputModule", {
            "plcName": item.get("name") or device_name, "iOTypeName": io_type_name, "count": count})
    except Exception as e:
        return {"ok": False, "stage": "connection", "error": str(e)}
    data, err = _ok_data(resp)
    if err or not isinstance(data, list) or not data:
        return {"ok": False, "stage": "create",
                "error": err or "添加 IO 模块失败", "response": resp}
    return {"ok": True, "stage": "added",
            "device": {"identity": item.get("identity"), "name": item.get("name")},
            "io_type_name": io_type_name, "count": count,
            "modules": [{"identity": m.get("identity"), "name": m.get("name"),
                         "device_md5": m.get("deviceMD5"), "device_type": m.get("diviceType"),
                         "root_device_id": m.get("rootDeviceId")} for m in data],
            "saved": False,
            "warnings": ["添加模块后请检查硬件组态/地址映射并重新编译；工程未自动保存"]}


def add_subdevice(client, device_name, kind, type_name, port_name="", rtu_name="", count=1):
    kind = (kind or "").strip().lower() if isinstance(kind, str) else ""
    type_name = (type_name or "").strip() if isinstance(type_name, str) else ""
    port_name = (port_name or "").strip() if isinstance(port_name, str) else ""
    rtu_name = (rtu_name or "").strip() if isinstance(rtu_name, str) else ""
    kinds = ("io_module", "servo_system", "network_slave", "coupler_io")
    if kind not in kinds:
        return {"ok": False, "stage": "validate",
                "error": "不支持的 kind: %s；可选：%s" % (kind, " / ".join(kinds))}
    if not type_name:
        return {"ok": False, "stage": "validate", "error": "type_name 不能为空"}
    if kind in ("servo_system", "network_slave") and not port_name:
        return {"ok": False, "stage": "validate", "error": "%s 需要 port_name（端口名，如 EtherCAT）" % kind}
    if kind == "coupler_io" and not rtu_name:
        return {"ok": False, "stage": "validate", "error": "coupler_io 需要 rtu_name（耦合器/RTU 名）"}
    try:
        count = int(count)
        if count < 1:
            raise ValueError
    except Exception:
        return {"ok": False, "stage": "validate", "error": "count 必须是 >=1 的整数"}
    try:
        item, _ = _find_device(client, device_name)
    except ValueError as e:
        return {"ok": False, "stage": "validate", "error": str(e)}
    except Exception as e:
        return {"ok": False, "stage": "connection", "error": str(e)}
    plc_name = item.get("name") or device_name
    try:
        if kind == "io_module":
            method = "AddInputOutputModule"
            req = {"plcName": plc_name, "iOTypeName": type_name, "count": count}
        elif kind == "servo_system":
            method = "AddServoSystem"
            req = {"plcName": plc_name, "portName": port_name, "servoTypeName": type_name, "count": count}
        elif kind == "network_slave":
            method = "AddNetworkSlaveModule"
            req = {"plcName": plc_name, "portName": port_name, "slaveTypeName": type_name, "count": count}
        else:
            method = "AddInputOutputModuleOfCoupler"
            req = {"plcName": plc_name, "rtuName": rtu_name, "iOTypeName": type_name, "count": count}
        resp = client.call(PROJECT_EXT, method, req)
    except Exception as e:
        return {"ok": False, "stage": "connection", "error": str(e)}
    data, err = _ok_data(resp)
    if err or not isinstance(data, list) or not data:
        return {"ok": False, "stage": "create",
                "error": err or ("添加失败（%s）" % method), "kind": kind, "response": resp}
    return {"ok": True, "stage": "added",
            "device": {"identity": item.get("identity"), "name": item.get("name")},
            "kind": kind, "type_name": type_name, "count": count,
            "port_name": port_name or None, "rtu_name": rtu_name or None,
            "modules": [{"identity": m.get("identity"), "name": m.get("name"),
                         "device_md5": m.get("deviceMD5"), "device_type": m.get("diviceType"),
                         "root_device_id": m.get("rootDeviceId")} for m in data],
            "saved": False,
            "warnings": ["添加子设备后请检查硬件组态/地址映射并重新编译；工程未自动保存"]}


def delete_subdevice(client, device_name, subdevice_name):
    subdevice_name = (subdevice_name or "").strip() if isinstance(subdevice_name, str) else ""
    if not subdevice_name:
        return {"ok": False, "stage": "validate", "error": "subdevice_name 不能为空"}
    try:
        item, _ = _find_device(client, device_name)
    except ValueError as e:
        return {"ok": False, "stage": "validate", "error": str(e)}
    except Exception as e:
        return {"ok": False, "stage": "connection", "error": str(e)}
    did = item["identity"]
    try:
        hr = client.call(LOGIC, "GetHardwareNodes", {"deviceId": did})
        hw, err = _ok_data(hr)
        if err:
            return {"ok": False, "stage": "query", "error": err}
        nodes = _flatten_hw_nodes(hw if isinstance(hw, list) else [])
        matches = [n for n in nodes if n.get("name") == subdevice_name or n.get("identity") == subdevice_name]
        if not matches:
            return {"ok": False, "stage": "validate",
                    "error": "未找到子设备/模块 %s；可选：%s" % (subdevice_name, ", ".join(n.get("name", "") for n in nodes))}
        if len(matches) > 1:
            return {"ok": False, "stage": "validate",
                    "error": "找到多个同名子设备 %s，请改传 nodeId" % subdevice_name}
        node = matches[0]
        resp = client.call(DEVICE, "DeleteSubDevice", {"subDeviceEntityId": node["identity"]})
        after = client.call(LOGIC, "GetHardwareNodes", {"deviceId": did})
        after_nodes = _flatten_hw_nodes(after.get("data") if isinstance(after.get("data"), list) else [])
    except Exception as e:
        return {"ok": False, "stage": "connection", "error": str(e)}
    if any(n.get("identity") == node["identity"] for n in after_nodes):
        return {"ok": False, "stage": "delete",
                "error": resp.get("message") if isinstance(resp, dict) else "删除子设备失败",
                "response": resp}
    return {"ok": True, "stage": "deleted",
            "device": {"identity": did, "name": item.get("name")},
            "subdevice": {"identity": node.get("identity"), "name": node.get("name"),
                          "type": node.get("type"), "description": node.get("description")},
            "saved": False}


def handle_device_tool(name, args, client):
    args = args or {}
    if name == "ifaeasy_device_types":
        res = device_types(client, args.get("keyword", ""))
    elif name == "ifaeasy_create_device":
        res = create_device(client, args.get("type_name", ""), args.get("device_name", ""),
                            args.get("device_version", ""), args.get("parent_node_id", ""))
    elif name == "ifaeasy_rename_device":
        res = rename_device(client, args.get("device_name", ""), args.get("new_name", ""))
    elif name == "ifaeasy_delete_device":
        res = delete_device(client, args.get("device_name", ""))
    elif name == "ifaeasy_replace_device_type":
        res = replace_device_type(client, args.get("device_name", ""), args.get("type_name", ""))
    elif name == "ifaeasy_device_info":
        res = device_info(client, args.get("device_name", ""))
    elif name == "ifaeasy_module_info":
        res = module_info(client, args.get("device_name", ""), args.get("node_name", ""))
    elif name == "ifaeasy_add_io_module":
        res = add_io_module(client, args.get("device_name", ""), args.get("io_type_name", ""), args.get("count", 1))
    elif name == "ifaeasy_add_subdevice":
        res = add_subdevice(client, args.get("device_name", ""), args.get("kind", ""), args.get("type_name", ""),
                            args.get("port_name", ""), args.get("rtu_name", ""), args.get("count", 1))
    elif name == "ifaeasy_delete_subdevice":
        res = delete_subdevice(client, args.get("device_name", ""), args.get("subdevice_name", ""))
    else:
        return None
    return tool_ok(res) if res.get("ok") else tool_error(res)
