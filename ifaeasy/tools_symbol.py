# -*- coding: utf-8 -*-
"""PLC public variable discovery and Symbolconfiguration XML verification tools."""
import os
import re
import time
import xml.etree.ElementTree as ET

from ifaeasy import compile_check, grpc_client, tools_st
from ifaeasy.grpc_client import DEVICE, LOGIC
from ifaeasy.tool_result import tool_error, tool_ok

ACCESS_NORM = {
    "readwrite": "readwrite",
    "readonly": "readonly",
    "writeonly": "writeonly",
    "public": "public",
    "1": "readwrite",
    "2": "readonly",
    "3": "writeonly",
    "4": "public",
}
CONTAINER_TYPE_MAP = {
    "Logic_GV": ("global_vars_table", "GetGlobalVarsTable"),
    "Logic_PRG": ("program", "GetSTProgram"),
    "Logic_FB": ("function_block", "GetSTFunctionBlock"),
}
SEG_RE = re.compile(r"^([A-Za-z_]\w*)((?:\[\s*-?\d+(?:\s*,\s*-?\d+)*\s*\])*)$")
BRACKET_RE = re.compile(r"\[\s*(-?\d+(?:\s*,\s*-?\d+)*)\s*\]")

LIST_PUBLIC_VARS_SPEC = {
    "name": "ifaeasy_list_public_vars",
    "description": "查询指定 PLC 中已设置网络公开属性（NetAccess / symbol 非 default）的变量清单，并返回与 InoTouchPad 对齐的完整符号名（Application.<容器>.<变量>）。默认扫描全局变量表（GVL），传 include_pou=true 时一并扫描 PRG/FB 顶层变量。",
    "inputSchema": {
        "type": "object",
        "properties": {
            "plc_name": {"type": "string", "description": "PLC 设备名；工程只有一台 PLC 时可省略"},
            "container": {"type": "string", "description": "可选，按 GVL / POU 名称过滤（大小写不敏感）"},
            "keyword": {"type": "string", "description": "可选，按完整符号名、变量名、容器名或注释子串过滤（大小写不敏感）"},
            "include_pou": {"type": "boolean", "description": "是否同时扫描 PRG/FB 顶层变量，默认 false（仅扫描 GVL）"},
            "offset": {"type": "integer", "description": "分页起始偏移，默认 0"},
            "limit": {"type": "integer", "description": "分页返回上限，默认 200（最大 2000）"},
        },
        "required": [],
    },
}

VERIFY_SYMBOL_XML_SPEC = {
    "name": "ifaeasy_verify_symbol_xml",
    "description": "解析并校验从 IFA「导出公开变量」生成的 <Symbolconfiguration> XML 文件（支持离线运行）：核对设备名、解析 TypeList/NodeList 递归校验目标符号（含嵌套结构体字段与数组下标）、校验 IEC 类型与读写权限；若 IFA 在线且 check_freshness=true，自动核对 XML 修改时间是否晚于最近一次编译完成时间，并输出可直接交给 ITPEasy 的标准 handoff 清单。",
    "inputSchema": {
        "type": "object",
        "properties": {
            "xml_path": {"type": "string", "description": "导出的公开变量 XML 文件路径（如 plc.PLC_1.Application.xml）"},
            "plc_name": {"type": "string", "description": "可选，期望的 PLC 设备名，用于核对 XML Header devicename"},
            "expected_symbols": {
                "type": "array",
                "description": "可选，期望在 XML 中存在的符号列表；每项可为完整符号名字符串（如 'Application.GVL_HMI.xStart'），或对象 {symbol, access?, type?}",
                "items": {
                    "oneOf": [
                        {"type": "string"},
                        {
                            "type": "object",
                            "properties": {
                                "symbol": {"type": "string"},
                                "access": {"type": "string"},
                                "type": {"type": "string"},
                            },
                            "required": ["symbol"],
                        },
                    ]
                },
            },
            "check_freshness": {"type": "boolean", "description": "当 IFA 在线时是否核对 XML 修改时间晚于最近一次编译完成时间，默认 true"},
        },
        "required": ["xml_path"],
    },
}

SYMBOL_TOOL_SPECS = [LIST_PUBLIC_VARS_SPEC, VERIFY_SYMBOL_XML_SPEC]


def _norm_access(value):
    if value is None:
        return ""
    s = str(value).strip().lower()
    if not s or s in ("default", "0", "none"):
        return ""
    return ACCESS_NORM.get(s, s)


def _var_access(var):
    acc = _norm_access(var.get("symbol"))
    if acc:
        return acc
    for attr in var.get("attributes") or []:
        if isinstance(attr, dict) and str(attr.get("name") or "").strip().lower() == "netaccess":
            acc = _norm_access(attr.get("value"))
            if acc:
                return acc
    return ""


def list_public_vars(client, plc_name="", container="", keyword="", include_pou=False, offset=0, limit=200):
    try:
        offset = max(0, int(offset or 0))
    except Exception:
        offset = 0
    try:
        limit = max(1, min(2000, int(limit if limit is not None else 200)))
    except Exception:
        limit = 200
    container_filter = (container or "").strip().lower()
    keyword_filter = (keyword or "").strip().lower()

    try:
        plc = tools_st.select_plc(client, plc_name)
    except ValueError as e:
        return {"ok": False, "stage": "validate", "error": str(e)}
    except Exception as e:
        return {"ok": False, "stage": "connection", "error": str(e)}

    plc_id = plc["id"]
    plc_label = plc["name"]
    allowed_types = ("Logic_GV", "Logic_PRG", "Logic_FB") if include_pou else ("Logic_GV",)

    try:
        nodes = tools_st._walk_tree(client, plc_id, plc_label, include_members=False)
    except ValueError as e:
        return {"ok": False, "stage": "validate", "error": str(e)}
    except Exception as e:
        return {"ok": False, "stage": "connection", "error": str(e)}

    items = []
    containers_summary = {}
    warnings = []
    for node in nodes:
        ntype = node.get("type")
        if ntype not in allowed_types:
            continue
        cname = node.get("name") or ""
        if ntype == "Logic_GV" and cname == "SYS_VAR":
            continue
        if container_filter and cname.lower() != container_filter:
            continue
        ctype_label, rpc_method = CONTAINER_TYPE_MAP[ntype]
        try:
            resp = client.call(LOGIC, rpc_method, {"deviceId": plc_id, "nodeId": node["node_id"]})
        except Exception as e:
            warnings.append("读取 %s 失败: %s" % (node["path"], e))
            continue
        data = resp.get("data")
        if not isinstance(data, dict):
            continue
        if ntype == "Logic_GV":
            groups = data.get("variablesGroups") or []
        else:
            groups = (data.get("programUnit") or {}).get("variablesGroups") or []
        for grp in groups:
            if not isinstance(grp, dict):
                continue
            grp_retain = bool(grp.get("isRetain"))
            grp_const = bool(grp.get("isConstant"))
            for var in grp.get("variables") or []:
                if not isinstance(var, dict):
                    continue
                access = _var_access(var)
                if not access:
                    continue
                vname = var.get("name") or ""
                if not vname:
                    continue
                symbol = "Application.%s.%s" % (cname, vname)
                doc = var.get("documentation") or ""
                if keyword_filter:
                    hay = " ".join((symbol, vname, cname, doc)).lower()
                    if keyword_filter not in hay:
                        continue
                entry = {
                    "symbol": symbol,
                    "container": cname,
                    "container_type": ctype_label,
                    "path": node["path"],
                    "name": vname,
                    "type": var.get("type") or var.get("varType") or "",
                    "access": access,
                    "retain": bool(grp_retain or var.get("isRetain")),
                    "constant": bool(grp_const or var.get("isConstant")),
                    "documentation": doc,
                }
                items.append(entry)
                containers_summary[cname] = containers_summary.get(cname, 0) + 1

    total = len(items)
    page = items[offset:offset + limit]
    return {
        "ok": True,
        "stage": "listed",
        "plc": plc,
        "total": total,
        "offset": offset,
        "limit": limit,
        "returned": len(page),
        "containers": containers_summary,
        "items": page,
        "warnings": warnings,
    }


def _strip_ns(tag):
    if "}" in tag:
        return tag.split("}", 1)[1]
    return tag


def _parse_int(val):
    if val is None or val == "":
        return None
    try:
        return int(val)
    except Exception:
        return None


def parse_symbol_xml(xml_path):
    if not xml_path or not isinstance(xml_path, str):
        raise ValueError("xml_path 不能为空")
    abs_path = os.path.abspath(xml_path)
    if not os.path.isfile(abs_path):
        raise ValueError("未找到符号 XML 文件: %s" % xml_path)
    try:
        tree = ET.parse(abs_path)
    except Exception as e:
        raise ValueError("解析 XML 失败: %s" % e)
    root = tree.getroot()
    if _strip_ns(root.tag) != "Symbolconfiguration":
        raise ValueError("不是有效的 IFA 公开变量 XML（根节点为 %s，期望 Symbolconfiguration）" % _strip_ns(root.tag))

    header = {}
    for el in root.iter():
        if _strip_ns(el.tag) == "ProjectInfo":
            header = {
                "name": el.attrib.get("name", ""),
                "devicename": el.attrib.get("devicename", ""),
                "appname": el.attrib.get("appname", "") or "Application",
                "code_id": el.attrib.get("codeId", ""),
                "data_id": el.attrib.get("dataId", ""),
                "identity": el.attrib.get("identity", ""),
                "build_mode": el.attrib.get("buildMode", ""),
                "version": el.attrib.get("version", ""),
            }
            break
    if not header:
        raise ValueError("XML 缺少 Header/ProjectInfo 节点")

    types = {}
    type_list = next((c for c in root if _strip_ns(c.tag) == "TypeList"), None)
    if type_list is not None:
        for tel in type_list:
            ttag = _strip_ns(tel.tag)
            tname = tel.attrib.get("name") or ""
            if not tname:
                continue
            tinfo = {
                "kind": ttag,
                "name": tname,
                "size": _parse_int(tel.attrib.get("size")),
                "iecname": tel.attrib.get("iecname", ""),
                "typeclass": tel.attrib.get("typeclass", ""),
                "pouclass": tel.attrib.get("pouclass", ""),
                "basetype": tel.attrib.get("basetype", ""),
                "dims": [],
                "fields": {},
            }
            if ttag == "TypeArray":
                for dim in tel:
                    if _strip_ns(dim.tag) == "ArrayDim":
                        lo = _parse_int(dim.attrib.get("minrange"))
                        hi = _parse_int(dim.attrib.get("maxrange"))
                        if lo is not None and hi is not None:
                            tinfo["dims"].append((lo, hi))
            elif ttag == "TypeUserDef":
                for fel in tel:
                    if _strip_ns(fel.tag) == "UserDefElement":
                        fname = fel.attrib.get("name") or fel.attrib.get("iecname") or ""
                        if not fname:
                            continue
                        finfo = {
                            "name": fname,
                            "iecname": fel.attrib.get("iecname") or fname,
                            "type": fel.attrib.get("type", ""),
                            "access": _norm_access(fel.attrib.get("access")),
                            "byteoffset": _parse_int(fel.attrib.get("byteoffset")),
                            "value": fel.attrib.get("value"),
                        }
                        tinfo["fields"][fname.lower()] = finfo
            types[tname] = tinfo

    def parse_node(nel):
        ninfo = {
            "name": nel.attrib.get("name", ""),
            "type": nel.attrib.get("type", ""),
            "access": _norm_access(nel.attrib.get("access")),
            "offset": _parse_int(nel.attrib.get("offset")),
            "children": {},
        }
        for ch in nel:
            if _strip_ns(ch.tag) == "Node":
                cinfo = parse_node(ch)
                if cinfo["name"]:
                    ninfo["children"][cinfo["name"].lower()] = cinfo
        return ninfo

    node_list = next((c for c in root if _strip_ns(c.tag) == "NodeList"), None)
    if node_list is None:
        raise ValueError("XML 缺少 NodeList 节点")
    top_nodes = {}
    for nel in node_list:
        if _strip_ns(nel.tag) == "Node":
            ninfo = parse_node(nel)
            if ninfo["name"]:
                top_nodes[ninfo["name"].lower()] = ninfo

    app_key = (header.get("appname") or "Application").lower()
    app_node = top_nodes.get(app_key) or (next(iter(top_nodes.values())) if len(top_nodes) == 1 else None)
    containers = {}
    top_var_count = 0
    if app_node:
        for cname, cnode in app_node["children"].items():
            cnt = len(cnode["children"]) if cnode["children"] else 1
            containers[cnode["name"]] = cnt
            top_var_count += cnt

    st = os.stat(abs_path)
    return {
        "xml_path": abs_path,
        "mtime": st.st_mtime,
        "mtime_str": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(st.st_mtime)),
        "size_bytes": st.st_size,
        "header": header,
        "types": types,
        "top_nodes": top_nodes,
        "stats": {
            "type_count": len(types),
            "container_count": len(containers),
            "top_node_count": top_var_count,
            "containers": containers,
        },
    }


def _parse_symbol_path(symbol_str):
    raw = (symbol_str or "").strip()
    if not raw:
        raise ValueError("符号路径不能为空")
    parts = [p.strip() for p in raw.split(".")]
    if any(not p for p in parts):
        raise ValueError("符号路径格式无效: %s" % raw)
    parsed = []
    for p in parts:
        m = SEG_RE.match(p)
        if not m:
            raise ValueError("符号段格式无效: %r（完整路径: %s）" % (p, raw))
        ident = m.group(1)
        bracket_part = m.group(2) or ""
        index_groups = []
        for bm in BRACKET_RE.finditer(bracket_part):
            idxs = [int(x.strip()) for x in bm.group(1).split(",")]
            index_groups.append(idxs)
        parsed.append((ident, index_groups))
    return parsed


def _combine_access(parent_access, field_access):
    if not field_access:
        return parent_access
    if parent_access in ("readonly", "writeonly") and field_access in ("readwrite", "public"):
        return parent_access
    return field_access


def _apply_array_indices(types, cur_type_name, cur_offset, index_groups, symbol_label):
    for idxs in index_groups:
        tinfo = types.get(cur_type_name)
        if not tinfo or tinfo.get("kind") != "TypeArray":
            raise ValueError("符号 %s 的类型 %s 不是数组，不能使用下标 %r"
                             % (symbol_label, (tinfo or {}).get("iecname") or cur_type_name, idxs))
        dims = tinfo.get("dims") or []
        if len(idxs) != len(dims):
            raise ValueError("符号 %s 数组维度不匹配：期望 %d 维，实际 %d 维"
                             % (symbol_label, len(dims), len(idxs)))
        linear = 0
        for dim_i, (idx, (lo, hi)) in enumerate(zip(idxs, dims)):
            if idx < lo or idx > hi:
                raise ValueError("符号 %s 第 %d 维下标 %d 越界（允许 %d..%d）"
                                 % (symbol_label, dim_i + 1, idx, lo, hi))
            linear = linear * (hi - lo + 1) + (idx - lo)
        base_type_name = tinfo.get("basetype") or ""
        base_info = types.get(base_type_name)
        base_size = base_info.get("size") if base_info else None
        if cur_offset is not None and base_size is not None:
            cur_offset = cur_offset + linear * base_size
        else:
            cur_offset = None
        cur_type_name = base_type_name
    return cur_type_name, cur_offset


def resolve_symbol(parsed_xml, symbol_str):
    segments = _parse_symbol_path(symbol_str)
    top_nodes = parsed_xml["top_nodes"]
    types = parsed_xml["types"]
    appname = parsed_xml["header"].get("appname") or "Application"

    first_ident, first_idxs = segments[0]
    if first_ident.lower() in top_nodes and not first_idxs:
        cur_node = top_nodes[first_ident.lower()]
        canonical_parts = [cur_node["name"]]
        seg_idx = 1
    elif appname.lower() in top_nodes:
        cur_node = top_nodes[appname.lower()]
        canonical_parts = [cur_node["name"]]
        seg_idx = 0
    else:
        raise ValueError("未找到根节点 %s" % first_ident)

    # Walk XML <Node> tree as far as matching children exist
    while seg_idx < len(segments):
        ident, idx_groups = segments[seg_idx]
        child = cur_node["children"].get(ident.lower())
        if child is None:
            break
        cur_node = child
        seg_idx += 1
        if idx_groups:
            if not cur_node.get("type"):
                raise ValueError("节点 %s 无类型信息，无法下标寻址" % cur_node["name"])
            cur_type, cur_offset = _apply_array_indices(
                types, cur_node["type"], cur_node.get("offset"), idx_groups, symbol_str)
            cur_access = cur_node.get("access") or ""
            bracket_str = "".join("[" + ",".join(str(x) for x in grp) + "]" for grp in idx_groups)
            canonical_parts.append(cur_node["name"] + bracket_str)
            break
        canonical_parts.append(cur_node["name"])
    else:
        cur_type = cur_node.get("type") or ""
        cur_offset = cur_node.get("offset")
        cur_access = cur_node.get("access") or ""
        if not cur_type:
            raise ValueError("路径 %s 指向的是容器节点而非具体变量" % symbol_str)
        tinfo = types.get(cur_type) or {}
        return {
            "symbol": ".".join(canonical_parts),
            "iec_type": tinfo.get("iecname") or cur_type,
            "type_ref": cur_type,
            "typeclass": tinfo.get("typeclass") or "",
            "access": cur_access,
            "offset": cur_offset,
            "size": tinfo.get("size"),
        }

    # If we stopped because cur_node had no child matching next segment (and wasn't indexed yet)
    if "cur_type" not in locals():
        cur_type = cur_node.get("type") or ""
        cur_offset = cur_node.get("offset")
        cur_access = cur_node.get("access") or ""
        if not cur_type:
            raise ValueError("未找到符号节点: %s" % symbol_str)

    # Continue walking remaining segments via TypeList (UserDef fields & Array indices)
    while seg_idx < len(segments):
        ident, idx_groups = segments[seg_idx]
        tinfo = types.get(cur_type)
        if not tinfo or tinfo.get("kind") != "TypeUserDef" or not tinfo.get("fields"):
            raise ValueError("符号 %s 的类型 %s 不包含成员字段 %s"
                             % (symbol_str, (tinfo or {}).get("iecname") or cur_type, ident))
        field = tinfo["fields"].get(ident.lower())
        if field is None:
            raise ValueError("类型 %s 中未找到成员字段 %s（符号 %s）"
                             % (tinfo.get("iecname") or cur_type, ident, symbol_str))
        if cur_offset is not None and field.get("byteoffset") is not None:
            cur_offset = cur_offset + field["byteoffset"]
        else:
            cur_offset = None
        cur_type = field.get("type") or ""
        cur_access = _combine_access(cur_access, field.get("access") or "")
        part_name = field["name"]
        if idx_groups:
            cur_type, cur_offset = _apply_array_indices(
                types, cur_type, cur_offset, idx_groups, symbol_str)
            part_name += "".join("[" + ",".join(str(x) for x in grp) + "]" for grp in idx_groups)
        canonical_parts.append(part_name)
        seg_idx += 1

    final_tinfo = types.get(cur_type) or {}
    return {
        "symbol": ".".join(canonical_parts),
        "iec_type": final_tinfo.get("iecname") or cur_type,
        "type_ref": cur_type,
        "typeclass": final_tinfo.get("typeclass") or "",
        "access": cur_access,
        "offset": cur_offset,
        "size": final_tinfo.get("size"),
    }


def _check_compile_freshness(xml_mtime, client=None):
    active_client = client
    if active_client is None:
        try:
            active_client = grpc_client.get_client(auto_start=False)
        except Exception:
            return {"checked": False, "is_fresh": None, "reason": "IFA 未连接，已按离线模式校验"}
    try:
        resp = active_client.call(DEVICE, "GetCompileInfo", {})
    except Exception as e:
        return {"checked": False, "is_fresh": None, "reason": "读取 IFA 编译信息失败，已跳过新鲜度检查: %s" % e}
    summary = compile_check.summarize_messages(resp.get("data") or [])
    done = next((m for m in reversed(summary["messages"]) if "构建完成" in str(m.get("text") or "")), None)
    if not done or not done.get("time"):
        return {"checked": False, "is_fresh": None, "reason": "未找到最近一次编译完成时间，已跳过新鲜度检查"}
    try:
        compile_ts = time.mktime(time.strptime(str(done["time"]), "%Y-%m-%d %H:%M:%S"))
    except Exception:
        return {"checked": False, "is_fresh": None, "reason": "编译时间格式无法解析: %s" % done.get("time")}
    is_fresh = xml_mtime >= (compile_ts - 2.0)
    return {
        "checked": True,
        "is_fresh": is_fresh,
        "xml_mtime": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(xml_mtime)),
        "last_compile_time": str(done["time"]),
        "last_compile_summary": str(done.get("text") or ""),
    }


def verify_symbol_xml(xml_path, plc_name="", expected_symbols=None, check_freshness=True, client=None):
    try:
        parsed = parse_symbol_xml(xml_path)
    except ValueError as e:
        return {"ok": False, "stage": "validate", "error": str(e)}

    header = parsed["header"]
    issues = []
    warnings = []
    if plc_name and header.get("devicename") and header["devicename"].lower() != plc_name.strip().lower():
        issues.append("XML 设备名为 %s，与期望 PLC %s 不一致" % (header["devicename"], plc_name.strip()))

    if check_freshness:
        freshness = _check_compile_freshness(parsed["mtime"], client=client)
        if freshness.get("checked") and freshness.get("is_fresh") is False:
            issues.append(
                "XML 文件修改时间（%s）早于最近一次编译完成时间（%s），请先在 IFA 右键“编程 → 导出公开变量”重新导出"
                % (freshness.get("xml_mtime"), freshness.get("last_compile_time")))
    else:
        freshness = {"checked": False, "is_fresh": None, "reason": "已关闭新鲜度检查"}

    matched = []
    missing = []
    mismatches = []
    for raw_spec in expected_symbols or []:
        if isinstance(raw_spec, str):
            sym_query = raw_spec.strip()
            req_access = ""
            req_type = ""
        elif isinstance(raw_spec, dict):
            sym_query = str(raw_spec.get("symbol") or "").strip()
            req_access = _norm_access(raw_spec.get("access"))
            req_type = str(raw_spec.get("type") or "").strip()
        else:
            issues.append("expected_symbols 中包含无效项: %r" % (raw_spec,))
            continue
        if not sym_query:
            issues.append("expected_symbols 中包含空符号名")
            continue
        try:
            resolved = resolve_symbol(parsed, sym_query)
        except ValueError as e:
            missing.append({"symbol": sym_query, "reason": str(e)})
            continue
        item_errs = []
        if req_access and resolved["access"] != req_access:
            item_errs.append("访问权限不匹配：期望 %s，实际 %s" % (req_access, resolved["access"] or "(空)"))
        if req_type and resolved["iec_type"].lower() != req_type.lower():
            item_errs.append("数据类型不匹配：期望 %s，实际 %s" % (req_type, resolved["iec_type"]))
        if item_errs:
            mismatches.append({"symbol": resolved["symbol"], "resolved": resolved, "reasons": item_errs})
        else:
            matched.append(resolved)

    if missing:
        issues.append("有 %d 个期望符号未在 XML 中找到" % len(missing))
    if mismatches:
        issues.append("有 %d 个期望符号的权限或类型不匹配" % len(mismatches))

    ok = not issues
    handoff = {
        "xml_path": parsed["xml_path"],
        "plc_name": header.get("devicename") or plc_name or "",
        "app_name": header.get("appname") or "Application",
        "code_id": header.get("code_id", ""),
        "data_id": header.get("data_id", ""),
        "identity": header.get("identity", ""),
        "symbols": [
            {
                "symbol": m["symbol"],
                "iec_type": m["iec_type"],
                "access": m["access"],
                "offset": m["offset"],
            }
            for m in matched
        ],
    }
    res = {
        "ok": ok,
        "stage": "verified" if ok else "validate",
        "xml_path": parsed["xml_path"],
        "mtime": parsed["mtime_str"],
        "header": header,
        "stats": parsed["stats"],
        "freshness": freshness,
        "matched": matched,
        "missing": missing,
        "mismatches": mismatches,
        "handoff": handoff,
        "warnings": warnings,
    }
    if not ok:
        res["error"] = "；".join(issues)
    return res


def handle_symbol_tool(name, args, client):
    args = args or {}
    if name == "ifaeasy_list_public_vars":
        res = list_public_vars(
            client,
            plc_name=args.get("plc_name", ""),
            container=args.get("container", ""),
            keyword=args.get("keyword", ""),
            include_pou=bool(args.get("include_pou", False)),
            offset=args.get("offset", 0),
            limit=args.get("limit", 200),
        )
        return tool_ok(res) if res.get("ok") else tool_error(res)
    if name == "ifaeasy_verify_symbol_xml":
        res = verify_symbol_xml(
            args.get("xml_path", ""),
            plc_name=args.get("plc_name", ""),
            expected_symbols=args.get("expected_symbols"),
            check_freshness=True if args.get("check_freshness") is None else bool(args.get("check_freshness")),
            client=client,
        )
        return tool_ok(res) if res.get("ok") else tool_error(res)
    return None
