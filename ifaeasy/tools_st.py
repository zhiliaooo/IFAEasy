# -*- coding: utf-8 -*-
"""Composite ST workflow tools: export/apply/create/rename/delete."""
import copy
import os
import re
import shutil
import tempfile

from ifaeasy import st_layout as L, st_method as M
from ifaeasy.compile_check import compile_and_check
from ifaeasy.grpc_client import DEVICE, EXT, LOGIC, PROJECT
from ifaeasy.tool_result import tool_error, tool_ok

SUPPORTED_TYPES = (L.CODE_TYPES | L.DECL_ONLY_TYPES | L.MEMBER_TYPES)
LANG_METHODS = {
    "Logic_PRG": "GetSTProgram",
    "Logic_FB": "GetSTFunctionBlock",
    "Logic_FUN": "GetSTFunction",
    "Logic_POU_Method": "GetSTMethod",
}

EXPORT_ST_SPEC = {
    "name": "ifaeasy_export_st",
    "description": "把当前打开工程里指定 PLC 的全部原生 ST 源码导出到本地文件树（v2 布局：声明 .decl.st 与实现 .st 分开，Method/Action 平铺在父 FB/PRG 目录内，DUT/GVL 只有 .decl.st），并写入 .ifa-st/manifest.json 与基线快照。选择整台 PLC 前请确认 plc_name（仅一台时可省略）。",
    "inputSchema": {
        "type": "object",
        "properties": {
            "plc_name": {"type": "string", "description": "PLC 设备名；工程只有一台 PLC 时可省略"},
            "out_dir": {"type": "string", "description": "输出目录，默认 ifa-st-out；目录必须不存在或为空"},
        },
        "required": [],
    },
}

APPLY_ST_SPEC = {
    "name": "ifaeasy_apply_st",
    "description": "把本地 ST 目录（ifaeasy_export_st 的产物）里的改动按对象类型写回 IFA 工程：PRG/FC/FB/GVL/DUT 走 ImportSTSourceFile，Method 走 UpdateSTMethod，Action（含 FB/PRG 下的 Action）只写 body；传 allow_create=true 时自动识别本地新增的 ST 文件并在 IFA 中新建对应文件夹/POU/DUT/GVL/Method/Action；写回后编译校验，0 ERROR 才保存，失败自动回滚（含删除本次新建对象）不保存。",
    "inputSchema": {
        "type": "object",
        "properties": {
            "out_dir": {"type": "string", "description": "导出目录，默认 ifa-st-out"},
            "allow_create": {"type": "boolean", "description": "是否允许根据本地新增文件自动新建对象（及所需分组文件夹），默认 false"},
        },
        "required": [],
    },
}

CREATE_OBJECT_SPEC = {
    "name": "ifaeasy_create_object",
    "description": "在指定 PLC 的“编程”节点（或指定分组文件夹）下新建程序对象：program / function_block / function / method / action / enum / struct / union / alias / global_vars_table / folder。支持 folder 路径或 parent_id 指定目标目录；method/action 支持在任意子文件夹中按 parent_name（或 parent_id）查找父 FB（action 也支持父 PRG）；method 支持 access 与 return_type；传 out_dir 可把新对象增量同步进已有导出目录与 manifest，免全量重导即可直接编辑并 ifaeasy_apply_st。创建后不自动保存工程。",
    "inputSchema": {
        "type": "object",
        "properties": {
            "object_type": {"type": "string", "description": "program | function_block | function | method | action | enum | struct | union | alias | global_vars_table | folder（也接受 prg/fb/fc/gvl/group 简写）"},
            "name": {"type": "string", "description": "新对象名称（不含空白和路径分隔符）"},
            "plc_name": {"type": "string", "description": "PLC 设备名；工程只有一台时省略"},
            "parent_name": {"type": "string", "description": "父对象名称（method 填父 FB 名，action 填父 FB/PRG 名；若已传 parent_id 可省略）"},
            "parent_id": {"type": "string", "description": "可选，直接指定父节点 GUID（目标文件夹 nodeId 或父 FB/PRG nodeId；与 folder 互斥）"},
            "folder": {"type": "string", "description": "可选，目标分组文件夹路径（相对“编程”，如 'ModuleA/FB'；与 parent_id 互斥）"},
            "create_folder": {"type": "boolean", "description": "当 folder 路径不存在时是否自动逐级创建分组文件夹，默认 false"},
            "access": {"type": "string", "description": "可选，method 访问修饰符：PUBLIC | PRIVATE | PROTECTED | INTERNAL | NONE（默认 PUBLIC）；也可用于 function_block（PUBLIC/INTERNAL/FINAL/NONE）"},
            "return_type": {"type": "string", "description": "function 或 method 的返回类型（function 默认 INT，method 省略表示无返回值，如 BOOL/INT）；alias 时可作目标类型（默认 INT）"},
            "body": {"type": "string", "description": "可选初始 body 文本"},
            "out_dir": {"type": "string", "description": "可选，已有 ifaeasy_export_st 导出目录；提供时把新建对象增量导出并写入该目录 manifest"},
        },
        "required": ["object_type", "name"],
    },
}

RENAME_OBJECT_SPEC = {
    "name": "ifaeasy_rename_object",
    "description": "重命名已有程序对象（program / function_block / function / method / action / enum / struct / union / alias / global_vars_table），引用更新语义与 IFA 一致：Method/Action/FB/Struct/Enum 等由 IFA 原生接口自动更新调用处；创建/重命名后不自动保存工程。",
    "inputSchema": {
        "type": "object",
        "properties": {
            "object_type": {"type": "string", "description": "对象类型（同 ifaeasy_create_object）"},
            "name": {"type": "string", "description": "当前名称"},
            "new_name": {"type": "string", "description": "新名称"},
            "plc_name": {"type": "string", "description": "PLC 设备名；单台可省略"},
            "parent_name": {"type": "string", "description": "父对象名称（method 填父 FB 名，action 填父 FB/PRG 名）"},
        },
        "required": ["object_type", "name", "new_name"],
    },
}

RENAME_VARIABLE_SPEC = {
    "name": "ifaeasy_rename_variable",
    "description": "重命名变量并同步更新所有引用该变量的 ST 文本（跳过注释/字符串；改写后会做词法替换）。支持全局变量表(GVL) 与 POU/Method 的声明变量；对象重命名请用 ifaeasy_rename_object。",
    "inputSchema": {
        "type": "object",
        "properties": {
            "old_name": {"type": "string", "description": "当前变量名"},
            "new_name": {"type": "string", "description": "新变量名"},
            "container_type": {"type": "string", "description": "global_vars_table | program | function_block | function | method（也接受 gvl/prg/fb/fc）"},
            "container_name": {"type": "string", "description": "变量所在对象名称（GVL 名 / POU 名 / Method 名）"},
            "parent_name": {"type": "string", "description": "父 FB 名称（container_type=method 时必填）"},
            "plc_name": {"type": "string", "description": "PLC 设备名；单台可省略"},
        },
        "required": ["old_name", "new_name", "container_type", "container_name"],
    },
}

DELETE_OBJECT_SPEC = {
    "name": "ifaeasy_delete_object",
    "description": "删除已有程序对象（program / function_block / function / method / action / enum / struct / union / alias / global_vars_table）。删除带成员的 FB/PRG 需要 recursive=true（会先删 Method/Action 再删父对象）；删除后不自动保存工程。",
    "inputSchema": {
        "type": "object",
        "properties": {
            "object_type": {"type": "string", "description": "对象类型（同 ifaeasy_create_object）"},
            "name": {"type": "string", "description": "对象名称"},
            "plc_name": {"type": "string", "description": "PLC 设备名；单台可省略"},
            "parent_name": {"type": "string", "description": "父对象名称（method 填父 FB 名，action 填父 FB/PRG 名）"},
            "recursive": {"type": "boolean", "description": "删除带 Method/Action 的 FB 或带 Action 的 PRG 时是否递归删除成员，默认 false"},
        },
        "required": ["object_type", "name"],
    },
}

ST_TOOL_SPECS = [EXPORT_ST_SPEC, APPLY_ST_SPEC, CREATE_OBJECT_SPEC,
                 RENAME_OBJECT_SPEC, RENAME_VARIABLE_SPEC, DELETE_OBJECT_SPEC]

TYPE_ALIASES = {
    "program": "program", "prg": "program",
    "function_block": "function_block", "fb": "function_block", "functionblock": "function_block",
    "function": "function", "fc": "function",
    "method": "method",
    "action": "action",
    "enum": "enum",
    "struct": "struct",
    "union": "union",
    "alias": "alias",
    "global_vars_table": "global_vars_table", "gvl": "global_vars_table", "globals": "global_vars_table",
    "folder": "folder", "group": "folder", "program_group": "folder",
}
DUT_TYPES = {"enum": "Enum", "struct": "Struct", "union": "Union", "alias": "Alias"}
METHOD_ACCESS_ALIASES = {
    "public": "mPublic", "mpublic": "mPublic",
    "private": "mPrivate", "mprivate": "mPrivate",
    "protected": "mProtected", "mprotected": "mProtected",
    "internal": "mInternal", "minternal": "mInternal",
    "none": "mNone", "mnone": "mNone",
}
FB_ACCESS_ALIASES = {
    "public": "public", "internal": "internal", "final": "final", "none": "none",
}
PARENT_POU_TYPES = ("Logic_FB", "Logic_PRG")


def select_plc(client, plc_name=""):
    resp = client.call(DEVICE, "GetAllDeviceInfos", {})
    all_devices = resp.get("data") or []
    has_cat = any(isinstance(d, dict) and "iCategory" in d for d in all_devices)
    logic_devices = [d for d in all_devices if d.get("iCategory") == 1] if has_cat else list(all_devices)
    all_names = [d.get("sName") or d.get("sDeviceId") for d in all_devices]
    names = [d.get("sName") or d.get("sDeviceId") for d in logic_devices]
    if not logic_devices:
        if all_devices:
            raise ValueError("工程中没有 PLC 设备；可选设备：%s" % ", ".join(all_names))
        raise ValueError("工程中没有 PLC 设备")
    if not plc_name:
        if len(logic_devices) > 1:
            raise ValueError("工程中有多台 PLC，请指定 plc_name：%s" % ", ".join(names))
        d = logic_devices[0]
    else:
        match = [d for d in logic_devices if (d.get("sName") == plc_name)]
        if not match:
            raise ValueError("未找到 PLC 设备 %s；可选：%s" % (plc_name, ", ".join(names) or "(无)"))
        d = match[0]
    return {"name": d.get("sName") or plc_name, "id": d.get("sDeviceId")}


def export_st(client, plc_name="", out_dir="ifa-st-out"):
    out_abs = os.path.abspath(out_dir)
    if os.path.isdir(out_abs) and os.listdir(out_abs):
        return {"ok": False, "stage": "validate",
                "error": "输出目录非空，请换一个新目录或先清空：%s" % out_dir,
                "skipped": [], "warnings": []}
    if os.path.isfile(out_abs):
        return {"ok": False, "stage": "validate", "error": "输出路径是文件：%s" % out_dir,
                "skipped": [], "warnings": []}
    try:
        plc = select_plc(client, plc_name)
    except ValueError as e:
        return {"ok": False, "stage": "validate", "error": str(e), "skipped": [], "warnings": []}
    except Exception as e:
        return {"ok": False, "stage": "connection", "error": str(e), "skipped": [], "warnings": []}

    plc_id = plc["id"]
    plc_label = plc["name"]
    objects = []
    skipped = []
    warnings = []
    baseline_index = [0]
    parent = os.path.dirname(out_abs) or "."
    os.makedirs(parent, exist_ok=True)
    work_dir = tempfile.mkdtemp(prefix=".ifaeasy-export-", dir=parent)

    def cleanup():
        shutil.rmtree(work_dir, ignore_errors=True)

    def add_object(node, parent_parts, parent_name=None):
        name = node.get("name") or ""
        nid = node.get("identity") or ""
        ntype = node.get("type") or ""
        logical = ("/".join(parent_parts) + "." + name) if parent_name else "/".join(list(parent_parts) + [name])
        lang_method = LANG_METHODS.get(ntype)
        if lang_method:
            lr = client.call(LOGIC, lang_method, {"deviceId": plc_id, "nodeId": nid})
            ldata = lr.get("data") or {}
            lang = ldata.get("language") if isinstance(ldata, dict) else None
            if lang is not None and not M.is_st_language(lang):
                warnings.append("跳过非 ST 实现: %s (%s, language=%s)" % (logical, ntype, lang))
                return
        resp = client.call(LOGIC, "ExportSTSourceFile", {"deviceId": plc_id, "nodeId": nid}, timeout=60.0)
        if resp.get("message") != "成功" or not resp.get("data"):
            skipped.append({"path": logical, "name": name, "type": ntype,
                            "reason": resp.get("message") or "导出结果为空"})
            return
        try:
            split = L.split_native_st(resp["data"])
        except Exception as e:
            skipped.append({"path": logical, "name": name, "type": ntype, "reason": "解析原生文本失败: %s" % e})
            return
        try:
            plan = L.object_file_paths(parent_parts, name, ntype, parent_name=parent_name)
        except Exception as e:
            warnings.append("跳过对象 %s: %s" % (logical, e))
            return
        files = plan["files"]
        written = {}
        hashes = {}
        if files.get("decl") and split.get("decl") is not None:
            content = split["decl"]
            L.write_text(os.path.join(work_dir, files["decl"]), content)
            written["decl"] = files["decl"]
            hashes["decl"] = L.sha256_text(content)
        if files.get("impl") and split.get("body") is not None:
            content = split["body"]
            L.write_text(os.path.join(work_dir, files["impl"]), content)
            written["impl"] = files["impl"]
            hashes["impl"] = L.sha256_text(content)
        baseline_index[0] += 1
        baseline_rel = (L.BASELINE_SUBDIR + "/%04d.txt") % baseline_index[0]
        L.write_text(os.path.join(work_dir, baseline_rel), resp["data"])
        action_header = None
        if ntype == "Logic_POU_Action" and split.get("decl"):
            action_header = split["decl"].rstrip("\n")
        objects.append({
            "path": logical,
            "name": name,
            "type": ntype,
            "node_id": nid,
            "parent_parts": list(parent_parts),
            "parent_name": parent_name,
            "dir_parts": plan["dir_parts"],
            "files": written,
            "meta_tail": split["meta_tail"],
            "action_header": action_header,
            "hashes": hashes,
            "baseline_file": baseline_rel,
        })

    visited = set()

    def walk(parent_id, parent_parts, parent_name=None):
        if not parent_id or parent_id in visited:
            return
        visited.add(parent_id)
        resp = client.call(LOGIC, "GetLogicChildrenNodes", {"deviceId": plc_id, "parentNodeId": parent_id})
        for node in resp.get("data") or []:
            name = node.get("name") or ""
            ntype = node.get("type") or ""
            nid = node.get("identity") or ""
            if ntype == "Logic_Folder":
                walk(nid, list(parent_parts) + [name], None)
                continue
            if ntype in SUPPORTED_TYPES:
                add_object(node, parent_parts, parent_name)
                if ntype in PARENT_POU_TYPES:
                    walk(nid, list(parent_parts) + [name], name)
            else:
                warnings.append("跳过不支持的对象类型: %s (%s)" % (name, ntype))

    try:
        top = client.call(LOGIC, "GetLogicChildrenNodes", {"deviceId": plc_id, "parentNodeId": plc_id})
        top_nodes = top.get("data") or []
        prog = next((n for n in top_nodes if n.get("type") == "Logic_ProgramManager" or n.get("name") == "编程"), None)
        if not prog:
            cleanup()
            detail_parts = []
            if top.get("message") and top.get("message") != "成功":
                detail_parts.append(str(top.get("message")))
            if top.get("code") not in (None, 0):
                detail_parts.append("code=%s" % top.get("code"))
            suffix = ("（IFA 返回：%s）" % "，".join(detail_parts)) if detail_parts else ""
            return {
                "ok": False,
                "stage": "validate",
                "error": "PLC 设备 %s 没有“编程”节点，无 ST 可导出%s" % (plc_label, suffix),
                "plc": plc,
                "skipped": [],
                "warnings": [],
            }
        walk(prog["identity"], [plc_label, "编程"])
        manifest = {
            "version": 1,
            "plc": {"name": plc_label, "id": plc_id},
            "exported_at": __import__("time").strftime("%Y-%m-%dT%H:%M:%S"),
            "objects": objects,
            "skipped": skipped,
        }
        L.save_manifest(work_dir, manifest)
        if os.path.isdir(out_abs):
            os.rmdir(out_abs)
        os.replace(work_dir, out_abs)
    except OSError as e:
        cleanup()
        return {"ok": False, "stage": "export", "error": str(e),
                "skipped": skipped, "warnings": warnings}
    except Exception as e:
        cleanup()
        return {"ok": False, "stage": "connection", "error": str(e),
                "skipped": skipped, "warnings": warnings}

    file_count = sum(len(o["files"]) for o in objects)
    return {
        "ok": True,
        "stage": "exported",
        "plc": plc,
        "out_dir": out_abs,
        "object_count": len(objects),
        "file_count": file_count,
        "objects": [{"path": o["path"], "type": o["type"]} for o in objects],
        "skipped": skipped,
        "warnings": warnings,
    }


def _apply_result(ok, stage, changed=None, saved=False, rolled_back=False,
                  errors=None, warnings=None, error=None, created=None):
    out = {
        "ok": ok,
        "stage": stage,
        "changed": changed or [],
        "created": created or [],
        "saved": saved,
        "rolled_back": rolled_back,
        "errors": errors or [],
        "warnings": warnings or [],
    }
    if error:
        out["error"] = error
    return out


def _rollback_written(client, plc_id, written, snapshots):
    errs = []
    for item in reversed(written):
        obj = item["obj"]
        path = obj["path"]
        try:
            if obj["type"] == "Logic_POU_Method":
                resp = client.call(LOGIC, "UpdateSTMethod", {
                    "deviceId": plc_id, "nodeId": obj["node_id"], "method": snapshots[path]})
            else:
                resp = client.call(LOGIC, "ImportSTSourceFile", {
                    "deviceId": plc_id, "nodeId": obj["node_id"], "stString": snapshots[path]})
            if resp.get("data") is not True:
                errs.append("回滚 %s 失败: %s" % (path, resp.get("message") or "返回失败"))
        except Exception as e:
            errs.append("回滚 %s 异常: %s" % (path, e))
    return errs


def _rollback_created(client, plc_id, created_nodes):
    errs = []
    for node in reversed(created_nodes):
        try:
            resp = client.call(LOGIC, "DeleteLogicNode", {
                "deviceId": plc_id, "nodeId": node["node_id"]})
            err = _check_update_resp(resp)
            if err:
                errs.append("回滚删除新建对象 %s 失败: %s" % (node["path"], err))
        except Exception as e:
            errs.append("回滚删除新建对象 %s 异常: %s" % (node["path"], e))
    return errs


def _next_baseline_index(objects):
    hi = 0
    for obj in objects or []:
        rel = obj.get("baseline_file") or ""
        m = re.search(r"(\d+)\.txt$", rel)
        if m:
            hi = max(hi, int(m.group(1)))
    return max(hi, len(objects or [])) + 1


def _strip_comments_and_attrs(text):
    cleaned = re.sub(r"\(\*.*?\*\)", "", _norm_st(text), flags=re.S)
    code_lines = []
    for raw in cleaned.split("\n"):
        s = raw.strip()
        if not s or s.startswith("//") or s.startswith("{"):
            continue
        code, _ = M._split_inline_comment(raw)
        code = code.strip()
        if code:
            code_lines.append(code)
    return code_lines


def _classify_new_decl(decl_text, expected_name):
    lines = _strip_comments_and_attrs(decl_text)
    if not lines:
        raise ValueError("声明文件为空，无法识别对象类型")
    first = lines[0]
    m = re.match(r"^PROGRAM\s+([A-Za-z_]\w*)\b", first, flags=re.I)
    if m:
        if m.group(1) != expected_name:
            raise ValueError("PROGRAM 声明名 %s 与文件名 %s 不一致" % (m.group(1), expected_name))
        return "Logic_PRG", {}
    m = re.match(r"^FUNCTION_BLOCK\s+(?:(PUBLIC|INTERNAL|FINAL)\s+)?([A-Za-z_]\w*)\b", first, flags=re.I)
    if m:
        if m.group(2) != expected_name:
            raise ValueError("FUNCTION_BLOCK 声明名 %s 与文件名 %s 不一致" % (m.group(2), expected_name))
        meta = {}
        if m.group(1):
            meta["access"] = m.group(1).lower()
        return "Logic_FB", meta
    m = re.match(r"^FUNCTION\s+([A-Za-z_]\w*)\s*:\s*(.+?)\s*$", first, flags=re.I)
    if m:
        if m.group(1) != expected_name:
            raise ValueError("FUNCTION 声明名 %s 与文件名 %s 不一致" % (m.group(1), expected_name))
        return "Logic_FUN", {"return_type": m.group(2).strip()}
    if re.match(r"^VAR_GLOBAL\b", first, flags=re.I):
        return "Logic_GV", {}
    m = re.match(r"^TYPE\s+([A-Za-z_]\w*)\s*:(.*)$", first, flags=re.I)
    if m:
        if m.group(1) != expected_name:
            raise ValueError("TYPE 声明名 %s 与文件名 %s 不一致" % (m.group(1), expected_name))
        rest = m.group(2).strip()
        if not rest and len(lines) > 1:
            rest = lines[1].strip()
        if re.match(r"^STRUCT\b", rest, flags=re.I):
            return "Logic_Struct", {}
        if re.match(r"^UNION\b", rest, flags=re.I):
            return "Logic_Union", {}
        if rest.startswith("("):
            return "Logic_Enum", {}
        am = re.match(r"^([^;]+);", rest)
        if am and am.group(1).strip():
            return "Logic_Alias", {"data_type": am.group(1).strip()}
        raise ValueError("无法识别 TYPE 声明子类型: %r" % rest)
    raise ValueError("无法识别新增对象声明头: %r" % first)


def _plan_new_objects(out_dir, plc_label, existing_objects, unknown_files):
    groups = {}
    for rel in unknown_files:
        norm = rel.replace("\\", "/")
        if "/" not in norm:
            raise ValueError("新增文件必须位于 %s/编程/ 目录树内: %s" % (plc_label, norm))
        dir_rel, fn = norm.rsplit("/", 1)
        if fn.endswith(".decl.st") and len(fn) > len(".decl.st"):
            stem = fn[:-len(".decl.st")]
            kind = "decl"
        elif fn.endswith(".st") and len(fn) > len(".st"):
            stem = fn[:-len(".st")]
            kind = "impl"
        else:
            raise ValueError("发现无法识别的新增文件: %s" % norm)
        dir_parts = dir_rel.split("/")
        if len(dir_parts) < 2 or dir_parts[0] != plc_label or dir_parts[1] != "编程":
            raise ValueError("新增文件必须位于 %s/编程/ 目录树内: %s" % (plc_label, norm))
        groups.setdefault((dir_rel, stem), {})[kind] = norm

    existing_paths = {o["path"] for o in existing_objects}
    existing_parents = {
        (tuple(o.get("dir_parts") or []), o["name"]): o
        for o in existing_objects if o.get("type") in PARENT_POU_TYPES
    }

    top_items = []
    member_groups = []
    new_parents = {}

    for (dir_rel, stem), files in sorted(groups.items()):
        dir_parts = dir_rel.split("/")
        if "." in stem:
            member_groups.append((dir_parts, stem, files))
            continue
        local = {k: L.read_text(os.path.join(out_dir, p)) for k, p in files.items()}
        if "decl" in files and "impl" in files:
            if dir_parts[-1] != stem:
                raise ValueError("新增 POU 文件必须放在同名子目录 %s/ 下: %s" % (stem, files["decl"]))
            ntype, meta = _classify_new_decl(local["decl"], stem)
            if ntype not in L.CODE_TYPES:
                raise ValueError("文件 %s 声明类型 %s 不应包含 .st 实现文件" % (files["decl"], ntype))
            parent_parts = dir_parts[:-1]
            logical = "/".join(parent_parts + [stem])
            if logical in existing_paths:
                raise ValueError("对象已存在，不能重复新建: %s" % logical)
            item = {
                "name": stem, "type": ntype, "path": logical,
                "parent_parts": parent_parts, "dir_parts": dir_parts,
                "folder_segs": parent_parts[2:], "parent_name": None,
                "files": dict(files), "local": local, "meta": meta, "parsed": None,
            }
            top_items.append(item)
            if ntype in PARENT_POU_TYPES:
                new_parents[(tuple(dir_parts), stem)] = item
        elif "decl" in files:
            ntype, meta = _classify_new_decl(local["decl"], stem)
            if ntype not in L.DECL_ONLY_TYPES:
                raise ValueError("新增 %s 缺少 .st 实现文件: %s" % (ntype, files["decl"]))
            logical = "/".join(dir_parts + [stem])
            if logical in existing_paths:
                raise ValueError("对象已存在，不能重复新建: %s" % logical)
            top_items.append({
                "name": stem, "type": ntype, "path": logical,
                "parent_parts": dir_parts, "dir_parts": dir_parts,
                "folder_segs": dir_parts[2:], "parent_name": None,
                "files": dict(files), "local": local, "meta": meta, "parsed": None,
            })
        else:
            raise ValueError("新增文件缺少 .decl.st 声明文件（或命名不符合 <父对象>.<动作>.st）: %s" % files["impl"])

    member_items = []
    for dir_parts, stem, files in member_groups:
        parent_name, member_name = stem.split(".", 1)
        if not parent_name or not member_name or "." in member_name:
            raise ValueError("成员文件名无效: %s" % stem)
        if dir_parts[-1] != parent_name:
            raise ValueError("成员文件必须位于父对象目录 %s/ 内: %s" % (parent_name, next(iter(files.values()))))
        pkey = (tuple(dir_parts), parent_name)
        parent_existing = existing_parents.get(pkey)
        parent_new = new_parents.get(pkey)
        if not parent_existing and not parent_new:
            raise ValueError("未找到新增成员 %s.%s 的父 FB/PRG（目录 %s）" % (parent_name, member_name, "/".join(dir_parts)))
        parent_type = (parent_existing or parent_new)["type"]
        local = {k: L.read_text(os.path.join(out_dir, p)) for k, p in files.items()}
        logical = "/".join(dir_parts) + "." + member_name
        if logical in existing_paths:
            raise ValueError("成员对象已存在，不能重复新建: %s" % logical)
        if "decl" in files and "impl" in files:
            if parent_type != "Logic_FB":
                raise ValueError("只有 FB 支持新建 Method：%s.%s（父对象类型为 %s）" % (parent_name, member_name, parent_type))
            parsed = M.parse_method_text(local["decl"], local["impl"])
            if parsed["name"] != member_name:
                raise ValueError("Method 声明名 %s 与文件名 %s 不一致" % (parsed["name"], member_name))
            member_items.append({
                "name": member_name, "type": "Logic_POU_Method", "path": logical,
                "parent_parts": dir_parts, "dir_parts": dir_parts,
                "folder_segs": [], "parent_name": parent_name,
                "parent_node_id": parent_existing["node_id"] if parent_existing else None,
                "parent_new_item": parent_new,
                "files": dict(files), "local": local, "meta": {}, "parsed": parsed,
            })
        elif "impl" in files:
            if parent_type not in PARENT_POU_TYPES:
                raise ValueError("只有 FB/PRG 支持新建 Action：%s.%s" % (parent_name, member_name))
            member_items.append({
                "name": member_name, "type": "Logic_POU_Action", "path": logical,
                "parent_parts": dir_parts, "dir_parts": dir_parts,
                "folder_segs": [], "parent_name": parent_name,
                "parent_node_id": parent_existing["node_id"] if parent_existing else None,
                "parent_new_item": parent_new,
                "files": dict(files), "local": local, "meta": {}, "parsed": None,
            })
        else:
            raise ValueError("新增 Method 缺少 .st 实现文件: %s" % files["decl"])

    return top_items + member_items


def _ensure_folder_chain(client, plc_id, plc_label, prog_id, folder_segs, folder_cache, created_nodes):
    cur_id = prog_id
    cur_parts = [plc_label, "编程"]
    for seg in folder_segs:
        next_parts = cur_parts + [seg]
        key = tuple(next_parts)
        if key in folder_cache:
            cur_id = folder_cache[key]
            cur_parts = next_parts
            continue
        ch = client.call(LOGIC, "GetLogicChildrenNodes", {"deviceId": plc_id, "parentNodeId": cur_id})
        nodes = ch.get("data") or []
        hit = next((n for n in nodes if n.get("type") == "Logic_Folder" and n.get("name") == seg), None)
        if hit:
            cur_id = hit.get("identity")
        else:
            cr = client.call(LOGIC, "CreateProgramGroup", {
                "deviceId": plc_id, "parentNodeId": cur_id, "groupName": seg,
            })
            data, err = _check_resp(cr)
            if err:
                raise RuntimeError("创建文件夹 %s 失败: %s" % ("/".join(next_parts), err))
            cur_id = _created_node_id(data)
            if not cur_id:
                raise RuntimeError("创建文件夹 %s 未返回 nodeId" % "/".join(next_parts))
            created_nodes.append({"node_id": cur_id, "path": "/".join(next_parts), "type": "Logic_Folder"})
        folder_cache[key] = cur_id
        cur_parts = next_parts
    return cur_id


def _create_and_write_new_item(client, plc_id, plc_label, prog_id, item, folder_cache, created_nodes):
    ntype = item["type"]
    name = item["name"]
    meta = item.get("meta") or {}
    if ntype in L.MEMBER_TYPES:
        parent_id = item.get("parent_node_id") or (item.get("parent_new_item") or {}).get("node_id")
        if not parent_id:
            raise RuntimeError("无法解析父对象 nodeId: %s" % item["path"])
        if ntype == "Logic_POU_Method":
            parsed = item["parsed"]
            mp = {
                "name": name, "identity": "", "parentIdentity": parent_id,
                "language": "sT", "access": parsed.get("access") or "mPublic",
                "body": parsed.get("body", ""),
            }
            if parsed.get("ReturnChoiceType"):
                mp["returnType"] = parsed["ReturnChoiceType"]
                mp["ReturnChoiceType"] = parsed["ReturnChoiceType"]
            resp = client.call(LOGIC, "CreateSTMethod", {
                "deviceId": plc_id, "parentId": parent_id, "method": mp,
            })
        else:
            resp = client.call(LOGIC, "CreateSTAction", {
                "deviceId": plc_id, "parentId": parent_id,
                "action": {"name": name, "identity": "", "parentIdentity": parent_id,
                           "language": "sT", "body": item["local"]["impl"]},
            })
    else:
        target_parent_id = _ensure_folder_chain(
            client, plc_id, plc_label, prog_id, item["folder_segs"], folder_cache, created_nodes)
        if ntype == "Logic_PRG":
            resp = client.call(LOGIC, "CreateSTProgram", {
                "deviceId": plc_id, "parentNodeId": target_parent_id,
                "sTFunction": {
                    "language": "sT", "type": "program", "body": "",
                    "programUnit": {"name": name, "programLanguage": "sT", "programType": "program"},
                },
            })
        elif ntype == "Logic_FB":
            fbp = {
                "language": "sT", "type": "functionBlock", "body": "",
                "programUnit": {"name": name, "programLanguage": "sT", "programType": "functionBlock"},
            }
            if meta.get("access"):
                fbp["access"] = meta["access"]
            resp = client.call(LOGIC, "CreateSTFunctionBlock", {
                "deviceId": plc_id, "parentNodeId": target_parent_id, "sTFunctionBlock": fbp,
            })
        elif ntype == "Logic_FUN":
            resp = client.call(LOGIC, "CreateSTFunction", {
                "deviceId": plc_id, "parentNodeId": target_parent_id,
                "sTFunction": {
                    "language": "sT", "type": "function", "body": "%s := 0;\n" % name,
                    "returnType": meta.get("return_type") or "INT",
                    "programUnit": {"name": name, "programLanguage": "sT", "programType": "function"},
                },
            })
        elif ntype == "Logic_GV":
            resp = client.call(LOGIC, "CreateGlobalVarsTable", {
                "deviceId": plc_id, "parentNodeId": target_parent_id,
                "globalVarsTable": {"name": name, "variablesGroups": [], "varsGroupCount": 0},
            })
        elif ntype == "Logic_Enum":
            resp = client.call(LOGIC, "CreateEnumType", {
                "deviceId": plc_id, "parentNodeId": target_parent_id,
                "enumType": {"name": name, "type": 3, "enums": [], "memberCount": 0},
            })
        elif ntype == "Logic_Struct":
            resp = client.call(LOGIC, "CreateStructType", {
                "deviceId": plc_id, "parentNodeId": target_parent_id,
                "structType": {"name": name, "type": 1, "variables": [], "variablesCount": 0},
            })
        elif ntype == "Logic_Union":
            resp = client.call(LOGIC, "CreateUnionType", {
                "deviceId": plc_id, "parentNodeId": target_parent_id,
                "unionType": {"name": name, "type": 2, "variables": [], "variablesCount": 0},
            })
        elif ntype == "Logic_Alias":
            resp = client.call(LOGIC, "CreateAliasType", {
                "deviceId": plc_id, "parentNodeId": target_parent_id,
                "aliasType": {"name": name, "type": 4, "dataType": meta.get("data_type") or "INT"},
            })
        else:
            raise RuntimeError("不支持自动新建的对象类型: %s" % ntype)

    data, err = _check_resp(resp)
    if err:
        raise RuntimeError("新建 %s 失败: %s" % (item["path"], err))
    nid = _created_node_id(data)
    if not nid:
        raise RuntimeError("新建 %s 成功但未返回 nodeId" % item["path"])
    item["node_id"] = nid
    created_nodes.append({"node_id": nid, "path": item["path"], "type": ntype})

    if ntype == "Logic_POU_Method":
        mresp = client.call(LOGIC, "GetSTMethod", {"deviceId": plc_id, "nodeId": nid})
        mdata = mresp.get("data")
        if not isinstance(mdata, dict):
            mdata = {"name": name, "identity": nid, "parentIdentity": parent_id, "language": "sT"}
        req = M.build_method_update_request(plc_id, nid, mdata, item["parsed"])
        uresp = client.call(LOGIC, "UpdateSTMethod", req)
        if uresp.get("data") is not True:
            raise RuntimeError(uresp.get("message") or "UpdateSTMethod 返回失败")
        return

    eresp = client.call(LOGIC, "ExportSTSourceFile", {"deviceId": plc_id, "nodeId": nid}, timeout=60.0)
    if eresp.get("message") != "成功" or not eresp.get("data"):
        raise RuntimeError("导出新建对象 %s 元数据失败: %s" % (item["path"], eresp.get("message") or "空结果"))
    split = L.split_native_st(eresp["data"])
    if ntype in L.CODE_TYPES:
        native = L.assemble_native(item["local"]["decl"], item["local"]["impl"], split["meta_tail"])
    elif ntype in L.DECL_ONLY_TYPES:
        native = L.assemble_native(item["local"]["decl"], None, split["meta_tail"])
    elif ntype == "Logic_POU_Action":
        ah = split["decl"].rstrip("\n") if split.get("decl") else ("ACTION " + name)
        native = L.assemble_native(None, item["local"]["impl"], split["meta_tail"],
                                   is_action=True, action_header=ah)
    else:
        raise RuntimeError("不支持写入的对象类型: %s" % ntype)
    iresp = client.call(LOGIC, "ImportSTSourceFile", {
        "deviceId": plc_id, "nodeId": nid, "stString": native,
    })
    if iresp.get("data") is not True:
        raise RuntimeError(iresp.get("message") or "ImportSTSourceFile 返回失败")


def _norm_st(text):
    return (text or "").replace("\r\n", "\n").replace("\r", "\n")


def _validate_manifest(manifest):
    if not isinstance(manifest, dict) or not isinstance(manifest.get("objects"), list) \
            or not isinstance(manifest.get("plc"), dict) or not manifest["plc"].get("id"):
        return "manifest 结构无效"
    for obj in manifest["objects"]:
        if not isinstance(obj, dict):
            return "manifest 对象项无效"
        for key in ("path", "type", "node_id", "files", "meta_tail", "hashes", "baseline_file"):
            if key not in obj:
                return "manifest 对象缺少字段 %s" % key
        if not isinstance(obj.get("files"), dict) or not isinstance(obj.get("hashes"), dict):
            return "manifest 对象 files/hashes 无效: %s" % obj.get("path")
        for rel in obj["files"].values():
            if rel is not None and not isinstance(rel, str):
                return "manifest 文件路径无效: %s" % obj.get("path")
    return None


def apply_st(client, out_dir="ifa-st-out", allow_create=False):
    manifest = L.load_manifest(out_dir)
    err = _validate_manifest(manifest)
    if err:
        return _apply_result(False, "validate", error=err)
    plc_id = manifest["plc"].get("id")
    plc_label = manifest["plc"].get("name") or ""
    objects = manifest.get("objects") or []
    expected_files = set()
    for obj in objects:
        for rel in (obj.get("files") or {}).values():
            if rel:
                expected_files.add(rel.replace("\\", "/"))
    actual_files = set()
    for dirpath, dirnames, filenames in os.walk(out_dir):
        rel_dir = os.path.relpath(dirpath, out_dir).replace("\\", "/")
        if rel_dir == L.MANIFEST_DIR or rel_dir.startswith(L.MANIFEST_DIR + "/"):
            dirnames[:] = []
            continue
        for fn in filenames:
            rel = fn if rel_dir == "." else rel_dir + "/" + fn
            actual_files.add(rel)
    unknown = sorted(actual_files - expected_files)
    new_items = []
    if unknown:
        if not allow_create:
            return _apply_result(False, "validate",
                                 error="发现未知文件: %s（如需自动新建对象，可传 allow_create=true）" % ", ".join(unknown))
        try:
            new_items = _plan_new_objects(out_dir, plc_label, objects, unknown)
        except Exception as e:
            return _apply_result(False, "validate", error="新增文件校验失败: %s" % e)
    missing = sorted(expected_files - actual_files)
    if missing:
        return _apply_result(False, "validate", error="缺少本地文件: %s" % ", ".join(missing))

    prepared = []
    for obj in objects:
        files = obj.get("files") or {}
        local = {}
        changed_files = []
        try:
            for kind, rel in files.items():
                if not rel:
                    continue
                content = L.read_text(os.path.join(out_dir, rel))
                local[kind] = content
                actual_hash = L.sha256_text(content)
                if actual_hash != (obj.get("hashes") or {}).get(kind):
                    changed_files.append(rel)
        except Exception as e:
            return _apply_result(False, "validate",
                                 error="读取本地文件失败 (%s): %s" % (obj.get("path"), e))
        if not changed_files:
            continue
        item = {"obj": obj, "files": changed_files, "native": None, "parsed": None}
        otype = obj.get("type")
        try:
            if otype in ("Logic_PRG", "Logic_FB", "Logic_FUN"):
                if "decl" not in local or "impl" not in local:
                    raise ValueError("缺少 decl/impl 文件")
                item["native"] = L.assemble_native(local["decl"], local["impl"], obj["meta_tail"])
            elif otype in L.DECL_ONLY_TYPES:
                if "decl" not in local:
                    raise ValueError("缺少 decl 文件")
                item["native"] = L.assemble_native(local["decl"], None, obj["meta_tail"])
            elif otype == "Logic_POU_Action":
                if "impl" not in local:
                    raise ValueError("缺少 impl 文件")
                item["native"] = L.assemble_native(None, local["impl"], obj["meta_tail"],
                                                   is_action=True, action_header=obj.get("action_header"))
            elif otype == "Logic_POU_Method":
                if "decl" not in local or "impl" not in local:
                    raise ValueError("缺少 decl/impl 文件")
                item["parsed"] = M.parse_method_text(local["decl"], local["impl"])
            else:
                raise ValueError("不支持的对象类型: %s" % otype)
        except Exception as e:
            return _apply_result(False, "validate", error="本地文件校验失败 (%s): %s" % (obj.get("path"), e))
        prepared.append(item)

    changed_summary = [{"path": it["obj"]["path"], "type": it["obj"]["type"],
                        "node_id": it["obj"]["node_id"], "files": it["files"]} for it in prepared]
    if not prepared and not new_items:
        return _apply_result(True, "no_changes", changed=[], created=[])

    snapshots = {}
    for item in prepared:
        obj = item["obj"]
        path = obj["path"]
        baseline_rel = obj.get("baseline_file")
        if not baseline_rel or not isinstance(baseline_rel, str):
            return _apply_result(False, "validate", changed=changed_summary,
                                 error="manifest 缺少 baseline_file: %s" % path)
        baseline_path = os.path.join(out_dir, baseline_rel)
        if not os.path.isfile(baseline_path):
            return _apply_result(False, "validate", changed=changed_summary,
                                 error="缺少基线快照: %s" % baseline_rel)
        try:
            baseline = L.read_text(baseline_path)
        except Exception as e:
            return _apply_result(False, "validate", changed=changed_summary,
                                 error="读取基线快照失败 (%s): %s" % (path, e))
        try:
            resp = client.call(LOGIC, "ExportSTSourceFile", {
                "deviceId": plc_id, "nodeId": obj["node_id"]}, timeout=60.0)
        except Exception as e:
            return _apply_result(False, "connection", changed=changed_summary, error=str(e))
        current = _norm_st(resp.get("data") or "")
        if resp.get("message") != "成功" or current != baseline:
            return _apply_result(False, "drift", changed=changed_summary,
                                 error="工程对象在导出后被修改，请重新导出: %s" % path)
        if obj["type"] == "Logic_POU_Method":
            try:
                mresp = client.call(LOGIC, "GetSTMethod", {"deviceId": plc_id, "nodeId": obj["node_id"]})
            except Exception as e:
                return _apply_result(False, "connection", changed=changed_summary, error=str(e))
            mdata = mresp.get("data")
            if not isinstance(mdata, dict):
                return _apply_result(False, "drift", changed=changed_summary,
                                     error="无法读取 Method 当前状态: %s" % path)
            if mdata.get("language") and not M.is_st_language(mdata.get("language")):
                return _apply_result(False, "validate", changed=changed_summary,
                                     error="Method 不是 ST 实现，拒绝写回: %s" % path)
            snapshots[path] = mdata
        else:
            snapshots[path] = baseline

    written = []
    created_nodes = []
    created_items_done = []

    def rollback_all():
        errs = _rollback_written(client, plc_id, written, snapshots)
        errs.extend(_rollback_created(client, plc_id, created_nodes))
        return errs

    def created_summary():
        return [{"path": it["path"], "type": it["type"], "node_id": it.get("node_id", ""),
                 "files": sorted(it["files"].values())} for it in created_items_done]

    current_path = ""
    try:
        if new_items:
            prog_id = _find_prog_id(client, plc_id)
            if not prog_id:
                raise RuntimeError("未找到“编程”节点")
            folder_cache = {}
            for nitem in new_items:
                current_path = nitem["path"]
                _create_and_write_new_item(client, plc_id, plc_label, prog_id, nitem, folder_cache, created_nodes)
                created_items_done.append(nitem)
        for item in prepared:
            obj = item["obj"]
            current_path = obj["path"]
            if obj["type"] == "Logic_POU_Method":
                req = M.build_method_update_request(plc_id, obj["node_id"], snapshots[obj["path"]], item["parsed"])
                resp = client.call(LOGIC, "UpdateSTMethod", req)
                if resp.get("data") is not True:
                    raise RuntimeError(resp.get("message") or "UpdateSTMethod 返回失败")
            else:
                resp = client.call(LOGIC, "ImportSTSourceFile", {
                    "deviceId": plc_id, "nodeId": obj["node_id"], "stString": item["native"]})
                if resp.get("data") is not True:
                    raise RuntimeError(resp.get("message") or "ImportSTSourceFile 返回失败")
            written.append(item)
    except Exception as e:
        rb_errs = rollback_all()
        return _apply_result(False, "apply_failed_rolled_back", changed=changed_summary,
                             created=created_summary(), rolled_back=not rb_errs, warnings=list(rb_errs),
                             errors=[{"object": current_path, "level": "ERROR",
                                      "text": str(e), "time": ""}], error=str(e))

    try:
        compile_res = compile_and_check(client, plc_id)
    except Exception as e:
        rb_errs = rollback_all()
        return _apply_result(False, "compile_failed_rolled_back", changed=changed_summary,
                             created=created_summary(), rolled_back=not rb_errs, warnings=list(rb_errs),
                             errors=[{"object": "", "level": "ERROR", "text": str(e), "time": ""}],
                             error="编译调用异常: %s" % e)
    compile_warnings = ["%s: %s" % (w.get("object", ""), w.get("text", ""))
                        for w in compile_res.get("warnings") or []]
    if not compile_res.get("ok"):
        rb_errs = rollback_all()
        return _apply_result(False, "compile_failed_rolled_back", changed=changed_summary,
                             created=created_summary(), rolled_back=not rb_errs,
                             errors=compile_res.get("errors") or [],
                             warnings=compile_warnings + rb_errs, error="编译未通过")

    try:
        save_resp = client.call(PROJECT, "Save", {})
        if save_resp.get("code") not in (None, 0) or save_resp.get("data") is False:
            raise RuntimeError(save_resp.get("message") or "保存失败")
    except Exception as e:
        rb_errs = rollback_all()
        return _apply_result(False, "save_failed_rolled_back", changed=changed_summary,
                             created=created_summary(), rolled_back=not rb_errs, warnings=list(rb_errs),
                             errors=[{"object": "", "level": "ERROR", "text": str(e), "time": ""}],
                             error="保存失败: %s" % e)

    warnings = list(compile_warnings)
    for item in prepared:
        obj = item["obj"]
        try:
            resp = client.call(LOGIC, "ExportSTSourceFile", {
                "deviceId": plc_id, "nodeId": obj["node_id"]}, timeout=60.0)
            if resp.get("message") == "成功" and resp.get("data"):
                new_native = _norm_st(resp["data"])
                L.write_text(os.path.join(out_dir, obj["baseline_file"]), new_native)
                try:
                    split = L.split_native_st(new_native)
                    obj["meta_tail"] = split["meta_tail"]
                    if obj["type"] == "Logic_POU_Action" and split.get("decl"):
                        obj["action_header"] = split["decl"].rstrip("\n")
                except Exception:
                    pass
                for kind, rel in (obj.get("files") or {}).items():
                    if rel:
                        obj.setdefault("hashes", {})[kind] = L.sha256_text(L.read_text(os.path.join(out_dir, rel)))
            else:
                warnings.append("基线刷新失败: %s (%s)" % (obj["path"], resp.get("message") or "空结果"))
        except Exception as e:
            warnings.append("基线刷新异常: %s (%s)" % (obj["path"], e))

    next_idx = _next_baseline_index(objects)
    for nitem in created_items_done:
        try:
            resp = client.call(LOGIC, "ExportSTSourceFile", {
                "deviceId": plc_id, "nodeId": nitem["node_id"]}, timeout=60.0)
            new_native = _norm_st(resp.get("data") or "")
            if resp.get("message") != "成功" or not new_native:
                warnings.append("新建对象基线写入失败: %s" % nitem["path"])
                continue
            baseline_rel = (L.BASELINE_SUBDIR + "/%04d.txt") % next_idx
            next_idx += 1
            L.write_text(os.path.join(out_dir, baseline_rel), new_native)
            split = L.split_native_st(new_native)
            action_header = None
            if nitem["type"] == "Logic_POU_Action" and split.get("decl"):
                action_header = split["decl"].rstrip("\n")
            hashes = {kind: L.sha256_text(L.read_text(os.path.join(out_dir, rel)))
                      for kind, rel in nitem["files"].items() if rel}
            objects.append({
                "path": nitem["path"],
                "name": nitem["name"],
                "type": nitem["type"],
                "node_id": nitem["node_id"],
                "parent_parts": list(nitem["parent_parts"]),
                "parent_name": nitem["parent_name"],
                "dir_parts": list(nitem["dir_parts"]),
                "files": dict(nitem["files"]),
                "meta_tail": split["meta_tail"],
                "action_header": action_header,
                "hashes": hashes,
                "baseline_file": baseline_rel,
            })
        except Exception as e:
            warnings.append("新建对象基线异常: %s (%s)" % (nitem["path"], e))

    L.save_manifest(out_dir, manifest)
    return _apply_result(True, "saved", changed=changed_summary, created=created_summary(),
                         saved=True, rolled_back=False, warnings=warnings)


def _check_resp(resp):
    code = resp.get("code")
    if code not in (None, 0):
        return None, resp.get("message") or ("接口返回错误码 %s" % code)
    data = resp.get("data")
    if data in (None, False, ""):
        return None, resp.get("message") or "创建失败（接口返回为空）"
    return data, None


def _created_node_id(data):
    if isinstance(data, dict):
        return data.get("objGuid") or data.get("identity") or ""
    if isinstance(data, str):
        return data
    return ""


def _find_prog_id(client, plc_id):
    top = client.call(LOGIC, "GetLogicChildrenNodes", {"deviceId": plc_id, "parentNodeId": plc_id})
    prog = next((n for n in (top.get("data") or [])
                 if n.get("type") == "Logic_ProgramManager" or n.get("name") == "编程"), None)
    return prog.get("identity") if prog else None


def _normalize_folder_segments(folder, plc_label):
    norm = (folder or "").strip().replace("\\", "/").strip("/")
    if not norm:
        return []
    parts = [p.strip() for p in norm.split("/") if p.strip()]
    if len(parts) >= 2 and parts[0] == plc_label and parts[1] == "编程":
        parts = parts[2:]
    elif parts and parts[0] == "编程":
        parts = parts[1:]
    for seg in parts:
        if seg in (".", ".."):
            raise ValueError("文件夹路径无效: %s" % folder)
    return parts


def _resolve_folder(client, plc_id, plc_label, prog_id, folder, create_folder=False):
    parts = _normalize_folder_segments(folder, plc_label)
    cur_id = prog_id
    cur_parts = [plc_label, "编程"]
    for seg in parts:
        ch = client.call(LOGIC, "GetLogicChildrenNodes", {"deviceId": plc_id, "parentNodeId": cur_id})
        nodes = ch.get("data") or []
        hit = next((n for n in nodes if n.get("type") == "Logic_Folder" and n.get("name") == seg), None)
        if hit:
            cur_id = hit.get("identity")
            cur_parts.append(seg)
            continue
        if create_folder:
            cr = client.call(LOGIC, "CreateProgramGroup", {
                "deviceId": plc_id, "parentNodeId": cur_id, "groupName": seg,
            })
            data, err = _check_resp(cr)
            if err:
                raise RuntimeError("创建文件夹 %s 失败: %s" % (seg, err))
            new_id = _created_node_id(data)
            if not new_id:
                raise RuntimeError("创建文件夹 %s 成功但未返回 nodeId" % seg)
            cur_id = new_id
            cur_parts.append(seg)
            continue
        avail = [n.get("name") for n in nodes if n.get("type") == "Logic_Folder"]
        raise ValueError("未找到文件夹 %s（位于 %s）；可选子文件夹：%s（或传 create_folder=true 自动创建）"
                         % (seg, "/".join(cur_parts), ", ".join(avail) or "(无)"))
    return cur_id, cur_parts, bool(parts)


def _sync_created_to_out_dir(client, out_dir, manifest, plc_id, otype, name, node_id,
                             parent_parts, parent_name, logical):
    ntype = OBJECT_NODE_TYPES[otype]
    resp = client.call(LOGIC, "ExportSTSourceFile", {"deviceId": plc_id, "nodeId": node_id}, timeout=60.0)
    if resp.get("message") != "成功" or not resp.get("data"):
        raise RuntimeError("增量同步导出失败: %s" % (resp.get("message") or "空结果"))
    native_text = _norm_st(resp["data"])
    split = L.split_native_st(native_text)
    plan = L.object_file_paths(parent_parts, name, ntype, parent_name=parent_name or None)
    files = plan["files"]
    written = {}
    hashes = {}
    if files.get("decl") and split.get("decl") is not None:
        L.write_text(os.path.join(out_dir, files["decl"]), split["decl"])
        written["decl"] = files["decl"]
        hashes["decl"] = L.sha256_text(split["decl"])
    if files.get("impl") and split.get("body") is not None:
        L.write_text(os.path.join(out_dir, files["impl"]), split["body"])
        written["impl"] = files["impl"]
        hashes["impl"] = L.sha256_text(split["body"])
    objects = manifest.setdefault("objects", [])
    baseline_rel = (L.BASELINE_SUBDIR + "/%04d.txt") % _next_baseline_index(objects)
    L.write_text(os.path.join(out_dir, baseline_rel), native_text)
    action_header = split["decl"].rstrip("\n") if (ntype == "Logic_POU_Action" and split.get("decl")) else None
    objects.append({
        "path": logical,
        "name": name,
        "type": ntype,
        "node_id": node_id,
        "parent_parts": list(parent_parts),
        "parent_name": parent_name or None,
        "dir_parts": list(plan["dir_parts"]),
        "files": written,
        "meta_tail": split["meta_tail"],
        "action_header": action_header,
        "hashes": hashes,
        "baseline_file": baseline_rel,
    })
    L.save_manifest(out_dir, manifest)
    return written


def create_object(client, object_type, name, plc_name="", parent_name="", return_type="", body=None,
                  folder="", parent_id="", access="", create_folder=False, out_dir=""):
    raw_type = (object_type or "").strip().lower()
    otype = TYPE_ALIASES.get(raw_type)
    if not otype:
        return {"ok": False, "stage": "validate",
                "error": "不支持的对象类型: %s；可选：program/function_block/function/method/action/enum/struct/union/alias/global_vars_table/folder" % object_type}
    name = (name or "").strip() if isinstance(name, str) else ""
    if not name or any(ch.isspace() or ch in "/\\" for ch in name):
        return {"ok": False, "stage": "validate", "error": "对象名称无效（不能为空，也不能包含空白或路径分隔符）"}
    folder = (folder or "").strip() if isinstance(folder, str) else ""
    parent_id = (parent_id or "").strip() if isinstance(parent_id, str) else ""
    access_raw = (access or "").strip() if isinstance(access, str) else ""
    rtype = (return_type or "").strip() if isinstance(return_type, str) else ""
    out_dir = (out_dir or "").strip() if isinstance(out_dir, str) else ""
    if folder and parent_id:
        return {"ok": False, "stage": "validate", "error": "folder 与 parent_id 不能同时指定"}
    method_access = "mPublic"
    fb_access = ""
    if access_raw:
        key = access_raw.lower()
        if otype == "method":
            if key not in METHOD_ACCESS_ALIASES:
                return {"ok": False, "stage": "validate",
                        "error": "无效的 method 访问修饰符: %s；可选：PUBLIC/PRIVATE/PROTECTED/INTERNAL/NONE" % access_raw}
            method_access = METHOD_ACCESS_ALIASES[key]
        elif otype == "function_block":
            if key not in FB_ACCESS_ALIASES:
                return {"ok": False, "stage": "validate",
                        "error": "无效的 function_block 访问修饰符: %s；可选：PUBLIC/INTERNAL/FINAL/NONE" % access_raw}
            fb_access = FB_ACCESS_ALIASES[key]
    sync_manifest = None
    if out_dir and otype != "folder":
        sync_manifest = L.load_manifest(out_dir)
        merr = _validate_manifest(sync_manifest)
        if merr:
            return {"ok": False, "stage": "validate", "error": "out_dir 无效（%s）: %s" % (out_dir, merr)}
    try:
        plc = select_plc(client, plc_name)
    except ValueError as e:
        return {"ok": False, "stage": "validate", "error": str(e)}
    except Exception as e:
        return {"ok": False, "stage": "connection", "error": str(e)}
    plc_id = plc["id"]
    plc_label = plc["name"]
    if sync_manifest is not None and sync_manifest["plc"].get("id") != plc_id:
        return {"ok": False, "stage": "validate",
                "error": "out_dir 所属 PLC (%s) 与当前目标 PLC (%s) 不一致" % (sync_manifest["plc"].get("name"), plc_label)}
    try:
        target_parent_id = None
        path_prefix = None
        sync_parent_parts = None
        in_custom_parent = False
        parent_name = (parent_name or "").strip() if isinstance(parent_name, str) else ""
        if otype in ("method", "action"):
            if parent_id:
                target_parent_id = parent_id
                if sync_manifest is not None:
                    matched_parent = next((o for o in sync_manifest.get("objects") or []
                                           if o.get("node_id") == parent_id), None)
                    if not matched_parent:
                        return {"ok": False, "stage": "validate",
                                "error": "使用 out_dir 同步时，在 manifest 中未找到 parent_id=%s，请改传 parent_name" % parent_id}
                    parent_name = parent_name or matched_parent["name"]
                    sync_parent_parts = list(matched_parent["dir_parts"])
                    path_prefix = matched_parent["path"]
                else:
                    path_prefix = ("%s/编程/%s" % (plc_label, parent_name)) if parent_name else ("%s/<%s>" % (plc_label, parent_id))
            else:
                if not parent_name:
                    need = "FB" if otype == "method" else "FB/PRG"
                    return {"ok": False, "stage": "validate",
                            "error": "%s 需要 parent_name 指定父 %s 名称（或传 parent_id）" % (otype, need)}
                allowed = ("Logic_FB",) if otype == "method" else PARENT_POU_TYPES
                nodes = _walk_tree(client, plc_id, plc_label, include_members=False)
                candidates = [n for n in nodes if n["type"] in allowed and n["name"] == parent_name]
                if folder:
                    fsegs = _normalize_folder_segments(folder, plc_label)
                    expected_parts = [plc_label, "编程"] + fsegs
                    candidates = [n for n in candidates if n["folder_parts"] == expected_parts]
                if not candidates:
                    avail = sorted({n["name"] for n in nodes if n["type"] in allowed})
                    need = "FB" if otype == "method" else "FB/PRG"
                    return {"ok": False, "stage": "validate",
                            "error": "未找到父 %s %s；可选 %s：%s" % (need, parent_name, need, ", ".join(avail) or "(无)")}
                if len(candidates) > 1:
                    return {"ok": False, "stage": "validate",
                            "error": "找到多个同名父对象 %s：%s；请传 folder 或 parent_id 指定"
                                     % (parent_name, ", ".join(c["path"] for c in candidates))}
                parent_node = candidates[0]
                target_parent_id = parent_node["node_id"]
                path_prefix = parent_node["path"]
                sync_parent_parts = list(parent_node["folder_parts"]) + [parent_node["name"]]
        else:
            if parent_id:
                if sync_manifest is not None:
                    return {"ok": False, "stage": "validate",
                            "error": "使用 out_dir 同步新建顶层对象时请传 folder 路径，不要传裸 parent_id"}
                target_parent_id = parent_id
                in_custom_parent = True
                path_prefix = "%s/<%s>" % (plc_label, parent_id)
            else:
                prog_id = _find_prog_id(client, plc_id)
                if not prog_id:
                    return {"ok": False, "stage": "create", "error": "未找到“编程”节点"}
                if folder:
                    target_parent_id, folder_parts, in_custom_parent = _resolve_folder(
                        client, plc_id, plc_label, prog_id, folder, create_folder=bool(create_folder))
                    path_prefix = "/".join(folder_parts)
                    sync_parent_parts = list(folder_parts)
                else:
                    target_parent_id = prog_id
                    path_prefix = "%s/编程" % plc_label
                    sync_parent_parts = [plc_label, "编程"]

        if otype == "program":
            if in_custom_parent or body is not None:
                resp = client.call(LOGIC, "CreateSTProgram", {
                    "deviceId": plc_id, "parentNodeId": target_parent_id,
                    "sTFunction": {
                        "language": "sT", "type": "program", "body": body or "",
                        "programUnit": {"name": name, "programLanguage": "sT", "programType": "program"},
                    },
                })
            else:
                resp = client.call(EXT, "CreateSTPOUByName", {"plcName": plc_label, "pouType": "program", "pouName": name})
        elif otype == "function_block":
            if in_custom_parent or body is not None or fb_access:
                fb_payload = {
                    "language": "sT", "type": "functionBlock", "body": body or "",
                    "programUnit": {"name": name, "programLanguage": "sT", "programType": "functionBlock"},
                }
                if fb_access:
                    fb_payload["access"] = fb_access
                resp = client.call(LOGIC, "CreateSTFunctionBlock", {
                    "deviceId": plc_id, "parentNodeId": target_parent_id,
                    "sTFunctionBlock": fb_payload,
                })
            else:
                resp = client.call(EXT, "CreateSTPOUByName", {"plcName": plc_label, "pouType": "FB", "pouName": name})
        elif otype == "function":
            fc_rtype = rtype or "INT"
            init_body = body if body else ("%s := 0;\n" % name)
            resp = client.call(LOGIC, "CreateSTFunction", {
                "deviceId": plc_id, "parentNodeId": target_parent_id,
                "sTFunction": {"language": "sT", "type": "function", "body": init_body,
                               "returnType": fc_rtype,
                               "programUnit": {"name": name, "programLanguage": "sT", "programType": "function"}},
            })
        elif otype == "method":
            method_payload = {
                "name": name, "identity": "", "parentIdentity": target_parent_id,
                "language": "sT", "access": method_access, "body": body or "",
            }
            if rtype:
                method_payload["returnType"] = rtype
                method_payload["ReturnChoiceType"] = rtype
            resp = client.call(LOGIC, "CreateSTMethod", {
                "deviceId": plc_id, "parentId": target_parent_id,
                "method": method_payload,
            })
        elif otype == "action":
            resp = client.call(LOGIC, "CreateSTAction", {
                "deviceId": plc_id, "parentId": target_parent_id,
                "action": {"name": name, "identity": "", "parentIdentity": target_parent_id,
                           "language": "sT", "body": body or ""},
            })
        elif otype in DUT_TYPES:
            if in_custom_parent:
                if otype == "enum":
                    resp = client.call(LOGIC, "CreateEnumType", {
                        "deviceId": plc_id, "parentNodeId": target_parent_id,
                        "enumType": {"name": name, "type": 3, "enums": [], "memberCount": 0},
                    })
                elif otype == "struct":
                    resp = client.call(LOGIC, "CreateStructType", {
                        "deviceId": plc_id, "parentNodeId": target_parent_id,
                        "structType": {"name": name, "type": 1, "variables": [], "variablesCount": 0},
                    })
                elif otype == "union":
                    resp = client.call(LOGIC, "CreateUnionType", {
                        "deviceId": plc_id, "parentNodeId": target_parent_id,
                        "unionType": {"name": name, "type": 2, "variables": [], "variablesCount": 0},
                    })
                else:  # alias
                    resp = client.call(LOGIC, "CreateAliasType", {
                        "deviceId": plc_id, "parentNodeId": target_parent_id,
                        "aliasType": {"name": name, "type": 4, "dataType": rtype or "INT"},
                    })
            else:
                resp = client.call(EXT, "CreateDUTByName", {
                    "plcName": plc_label, "dutName": name, "dutType": DUT_TYPES[otype], "isAddMCPower": False})
        elif otype == "global_vars_table":
            resp = client.call(LOGIC, "CreateGlobalVarsTable", {
                "deviceId": plc_id, "parentNodeId": target_parent_id,
                "globalVarsTable": {"name": name, "variablesGroups": [], "varsGroupCount": 0},
            })
        elif otype == "folder":
            resp = client.call(LOGIC, "CreateProgramGroup", {
                "deviceId": plc_id, "parentNodeId": target_parent_id, "groupName": name,
            })
        else:
            return {"ok": False, "stage": "validate", "error": "不支持的对象类型: %s" % otype}
    except ValueError as e:
        return {"ok": False, "stage": "validate", "error": str(e)}
    except RuntimeError as e:
        return {"ok": False, "stage": "create", "error": str(e)}
    except Exception as e:
        return {"ok": False, "stage": "connection", "error": str(e)}
    data, err = _check_resp(resp)
    if err:
        return {"ok": False, "stage": "create", "error": err}
    node_id = _created_node_id(data)
    if not node_id:
        return {"ok": False, "stage": "create", "error": "创建成功但未返回对象 nodeId", "response": resp}
    if otype in ("method", "action"):
        path = "%s.%s" % (path_prefix, name)
    else:
        path = "%s/%s" % (path_prefix, name)
    obj_info = {
        "name": name, "type": otype, "node_id": node_id, "path": path,
        "parent": parent_name or None, "parent_id": target_parent_id,
    }
    if otype == "method":
        obj_info["access"] = method_access
        if rtype:
            obj_info["return_type"] = rtype
    res = {"ok": True, "stage": "created", "object": obj_info, "plc": plc, "saved": False}
    if sync_manifest is not None and sync_parent_parts is not None:
        try:
            synced = _sync_created_to_out_dir(
                client, out_dir, sync_manifest, plc_id, otype, name, node_id,
                sync_parent_parts, parent_name, path)
            res["synced_files"] = synced
        except Exception as e:
            res["warnings"] = ["对象已创建，但增量同步到 %s 失败: %s" % (out_dir, e)]
    return res


OBJECT_NODE_TYPES = {
    "program": "Logic_PRG", "function_block": "Logic_FB", "function": "Logic_FUN",
    "method": "Logic_POU_Method", "action": "Logic_POU_Action",
    "enum": "Logic_Enum", "struct": "Logic_Struct", "union": "Logic_Union",
    "alias": "Logic_Alias", "global_vars_table": "Logic_GV",
}


def _walk_tree(client, plc_id, plc_label, include_members=True):
    prog_id = _find_prog_id(client, plc_id)
    if not prog_id:
        raise ValueError("未找到“编程”节点")
    out = []
    visited = set()

    def walk(parent_id, folder_parts, parent_fb=None, parent_type=None):
        if not parent_id or parent_id in visited:
            return
        visited.add(parent_id)
        nodes = client.call(LOGIC, "GetLogicChildrenNodes",
                            {"deviceId": plc_id, "parentNodeId": parent_id}).get("data") or []
        for n in nodes:
            ntype = n.get("type") or ""
            name = n.get("name") or ""
            nid = n.get("identity") or ""
            if ntype == "Logic_Folder":
                walk(nid, folder_parts + [name], None, None)
                continue
            if ntype in OBJECT_NODE_TYPES.values():
                entry = {"name": name, "type": ntype, "node_id": nid,
                         "parent_fb": parent_fb, "parent_type": parent_type,
                         "folder_parts": list(folder_parts)}
                if ntype == "Logic_POU_Method" or ntype == "Logic_POU_Action":
                    entry["path"] = "/".join(folder_parts) + "." + name
                else:
                    entry["path"] = "/".join(folder_parts + [name])
                out.append(entry)
                if include_members and ntype in PARENT_POU_TYPES:
                    walk(nid, folder_parts + [name], name, ntype)

    walk(prog_id, [plc_label, "编程"])
    return out


def _find_node(client, plc_id, plc_label, otype, name, parent_name=None):
    if otype not in OBJECT_NODE_TYPES:
        raise ValueError("不支持的对象类型: %s" % otype)
    ntype = OBJECT_NODE_TYPES[otype]
    nodes = _walk_tree(client, plc_id, plc_label, include_members=(otype in ("method", "action")))
    matches = [n for n in nodes if n["type"] == ntype and n["name"] == name]
    if otype in ("method", "action"):
        if not parent_name:
            need = "FB" if otype == "method" else "FB/PRG"
            raise ValueError("%s 需要 parent_name 指定父 %s 名称" % (otype, need))
        allowed_parents = ("Logic_FB",) if otype == "method" else PARENT_POU_TYPES
        matches = [n for n in matches if n["parent_fb"] == parent_name and n.get("parent_type") in allowed_parents]
        if not matches:
            parents = sorted({n["parent_fb"] for n in nodes if n["type"] == ntype and n["parent_fb"]})
            raise ValueError("未找到 %s.%s；可选：%s" % (parent_name, name, ", ".join(parents) or "(无)"))
    if not matches:
        raise ValueError("未找到对象 %s (%s)" % (name, otype))
    if len(matches) > 1:
        raise ValueError("找到多个同名对象 %s (%s)：%s" % (name, otype, ", ".join(m["path"] for m in matches)))
    return matches[0]


def _validate_new_name(name):
    if not isinstance(name, str) or not name.strip():
        return None, "名称不能为空"
    name = name.strip()
    if any(ch.isspace() or ch in "/\\" for ch in name):
        return None, "名称不能包含空白或路径分隔符"
    return name, None


def rename_object(client, object_type, name, new_name, plc_name="", parent_name=""):
    otype = TYPE_ALIASES.get((object_type or "").strip().lower())
    if not otype:
        return {"ok": False, "stage": "validate", "error": "不支持的对象类型: %s" % object_type}
    new_name, err = _validate_new_name(new_name)
    if err:
        return {"ok": False, "stage": "validate", "error": err}
    try:
        plc = select_plc(client, plc_name)
    except ValueError as e:
        return {"ok": False, "stage": "validate", "error": str(e)}
    except Exception as e:
        return {"ok": False, "stage": "connection", "error": str(e)}
    try:
        node = _find_node(client, plc["id"], plc["name"], otype, name, parent_name)
    except ValueError as e:
        return {"ok": False, "stage": "validate", "error": str(e)}
    except Exception as e:
        return {"ok": False, "stage": "connection", "error": str(e)}
    nid = node["node_id"]
    try:
        if otype == "program":
            resp = client.call(LOGIC, "GetSTProgram", {"deviceId": plc["id"], "nodeId": nid})
            data = copy.deepcopy(resp.get("data"))
            if not isinstance(data, dict):
                return {"ok": False, "stage": "validate", "error": "无法读取 Program: %s" % name}
            data.setdefault("programUnit", {})["name"] = new_name
            ur = client.call(LOGIC, "UpdateSTProgram", {"deviceId": plc["id"], "nodeId": nid, "sTProgramUnit": data})
        elif otype == "function_block":
            resp = client.call(LOGIC, "GetSTFunctionBlock", {"deviceId": plc["id"], "nodeId": nid})
            data = copy.deepcopy(resp.get("data"))
            if not isinstance(data, dict):
                return {"ok": False, "stage": "validate", "error": "无法读取 FunctionBlock: %s" % name}
            data.setdefault("programUnit", {})["name"] = new_name
            ur = client.call(LOGIC, "UpdateSTFunctionBlock", {"deviceId": plc["id"], "nodeId": nid, "sTFunctionBlock": data})
        elif otype == "function":
            resp = client.call(LOGIC, "GetSTFunction", {"deviceId": plc["id"], "nodeId": nid})
            data = copy.deepcopy(resp.get("data"))
            if not isinstance(data, dict):
                return {"ok": False, "stage": "validate", "error": "无法读取 Function: %s" % name}
            data.setdefault("programUnit", {})["name"] = new_name
            ur = client.call(LOGIC, "UpdateSTFunction", {"deviceId": plc["id"], "nodeId": nid, "sTFunction": data})
        elif otype == "method":
            resp = client.call(LOGIC, "GetSTMethod", {"deviceId": plc["id"], "nodeId": nid})
            data = copy.deepcopy(resp.get("data"))
            if not isinstance(data, dict):
                return {"ok": False, "stage": "validate", "error": "无法读取 Method: %s" % name}
            data["name"] = new_name
            ur = client.call(LOGIC, "UpdateSTMethod", {"deviceId": plc["id"], "nodeId": nid, "method": data})
        elif otype == "action":
            resp = client.call(LOGIC, "GetSTAction", {"deviceId": plc["id"], "nodeId": nid})
            data = copy.deepcopy(resp.get("data"))
            if not isinstance(data, dict):
                return {"ok": False, "stage": "validate", "error": "无法读取 Action: %s" % name}
            data["name"] = new_name
            ur = client.call(LOGIC, "UpdateSTAction", {"deviceId": plc["id"], "nodeId": nid, "action": data})
        elif otype in DUT_TYPES:
            get_m = {"enum": "GetEnumType", "struct": "GetStructType", "union": "GetUnionType", "alias": "GetAliasType"}[otype]
            upd_m = {"enum": "UpdateEnumType", "struct": "UpdateStructType", "union": "UpdateUnionType", "alias": "UpdateAliasType"}[otype]
            field = {"enum": "enumType", "struct": "structType", "union": "unionType", "alias": "aliasType"}[otype]
            resp = client.call(LOGIC, get_m, {"deviceId": plc["id"], "nodeId": nid})
            data = copy.deepcopy(resp.get("data"))
            if not isinstance(data, dict):
                return {"ok": False, "stage": "validate", "error": "无法读取 DUT: %s" % name}
            data["name"] = new_name
            ur = client.call(LOGIC, upd_m, {"deviceId": plc["id"], "nodeId": nid, field: data})
        else:  # global_vars_table
            resp = client.call(LOGIC, "GetGlobalVarsTable", {"deviceId": plc["id"], "nodeId": nid})
            data = copy.deepcopy(resp.get("data"))
            if not isinstance(data, dict):
                return {"ok": False, "stage": "validate", "error": "无法读取 GVL: %s" % name}
            data["name"] = new_name
            ur = client.call(LOGIC, "UpdateGlobalVarsTable", {"deviceId": plc["id"], "nodeId": nid, "globalVarsTable": data})
    except Exception as e:
        return {"ok": False, "stage": "connection", "error": str(e)}
    uerr = _check_update_resp(ur)
    if uerr:
        return {"ok": False, "stage": "rename", "error": uerr}
    if otype in ("method", "action"):
        new_path = "/".join(node["folder_parts"]) + "." + new_name
    else:
        new_path = "/".join(node["folder_parts"] + [new_name])
    return {"ok": True, "stage": "renamed",
            "object": {"old_name": name, "name": new_name, "type": otype, "node_id": nid,
                       "old_path": node["path"], "path": new_path},
            "plc": plc, "saved": False,
            "warnings": ["对象重命名后的引用更新由 IFA 原生接口处理（Method/Action/FB/FC/Struct/Enum 等已验证会自动更新调用处）"]}


def _check_update_resp(resp):
    if not isinstance(resp, dict):
        return "接口未返回有效结果"
    code = resp.get("code")
    if code not in (None, 0):
        return resp.get("message") or ("接口返回错误码 %s" % code)
    if resp.get("data") is False:
        return resp.get("message") or "接口返回失败"
    msg = str(resp.get("message") or "")
    if "失败" in msg or "无效" in msg:
        return msg
    return None


def _is_ident_char(ch):
    return ch.isalnum() or ch == "_"


def _replace_ident(text, old, new):
    """Lexically replace identifier tokens, skipping comments and strings and .member accesses."""
    out = []
    i = 0
    n = len(text)
    prev_nonspace = ""
    while i < n:
        c = text[i]
        if c == "/" and i + 1 < n and text[i + 1] == "/":
            j = text.find("\n", i)
            if j < 0:
                j = n
            chunk = text[i:j]
            out.append(chunk)
            prev_nonspace = chunk.rstrip()[-1] if chunk.rstrip() else prev_nonspace
            i = j
            continue
        if c == "(" and i + 1 < n and text[i + 1] == "*":
            j = text.find("*)", i + 2)
            j = n if j < 0 else j + 2
            chunk = text[i:j]
            out.append(chunk)
            prev_nonspace = chunk.rstrip()[-1] if chunk.rstrip() else prev_nonspace
            i = j
            continue
        if c in ("'", '"'):
            q = c
            j = i + 1
            while j < n:
                if text[j] == q:
                    if q == "'" and j + 1 < n and text[j + 1] == "'":
                        j += 2
                        continue
                    j += 1
                    break
                j += 1
            chunk = text[i:j]
            out.append(chunk)
            prev_nonspace = chunk[-1] if chunk else prev_nonspace
            i = j
            continue
        if _is_ident_char(c) and not c.isdigit():
            j = i + 1
            while j < n and _is_ident_char(text[j]):
                j += 1
            tok = text[i:j]
            if tok == old and prev_nonspace != ".":
                out.append(new)
            else:
                out.append(tok)
            prev_nonspace = tok[-1]
            i = j
            continue
        out.append(c)
        if not c.isspace():
            prev_nonspace = c
        i += 1
    return "".join(out)


def _get_pou_data(client, plc_id, otype, node_id):
    m = {"program": "GetSTProgram", "function_block": "GetSTFunctionBlock", "function": "GetSTFunction"}[otype]
    resp = client.call(LOGIC, m, {"deviceId": plc_id, "nodeId": node_id})
    return resp.get("data") if isinstance(resp.get("data"), dict) else None


def _has_var_in_groups(groups, name):
    for g in groups or []:
        for v in g.get("variables") or []:
            if v.get("name") == name:
                return True
    return False


def _rename_in_native(client, plc_id, node_id, old, new):
    resp = client.call(LOGIC, "ExportSTSourceFile", {"deviceId": plc_id, "nodeId": node_id}, timeout=60.0)
    text = resp.get("data")
    if not isinstance(text, str):
        raise RuntimeError("无法导出对象文本")
    new_text = _replace_ident(text, old, new)
    if new_text == text:
        return False
    ir = client.call(LOGIC, "ImportSTSourceFile", {"deviceId": plc_id, "nodeId": node_id, "stString": new_text})
    err = _check_update_resp(ir)
    if err:
        raise RuntimeError("ImportSTSourceFile 失败: %s" % err)
    return True


def _rename_pou_members(client, plc_id, parent_path, parent_id, old, new, warnings, updated):
    nodes = client.call(LOGIC, "GetLogicChildrenNodes", {"deviceId": plc_id, "parentNodeId": parent_id}).get("data") or []
    for n in nodes:
        ntype = n.get("type")
        nid = n.get("identity")
        nm = n.get("name") or ""
        path = "%s.%s" % (parent_path, nm)
        if ntype == "Logic_POU_Method":
            mresp = client.call(LOGIC, "GetSTMethod", {"deviceId": plc_id, "nodeId": nid})
            mdata = copy.deepcopy(mresp.get("data"))
            if not isinstance(mdata, dict):
                continue
            if _has_var_in_groups(mdata.get("variablesGroups"), old):
                warnings.append("跳过 Method %s（存在同名局部变量，已跳过词法替换）" % path)
                continue
            body = mdata.get("body") or ""
            nb = _replace_ident(body, old, new)
            if nb != body:
                mdata["body"] = nb
                ur = client.call(LOGIC, "UpdateSTMethod", {"deviceId": plc_id, "nodeId": nid, "method": mdata})
                err = _check_update_resp(ur)
                if err:
                    warnings.append("更新 Method %s 失败: %s" % (path, err))
                else:
                    updated.append(path)
        elif ntype == "Logic_POU_Action":
            try:
                if _rename_in_native(client, plc_id, nid, old, new):
                    updated.append(path)
            except Exception as e:
                warnings.append("更新 Action %s 失败: %s" % (path, e))
        else:
            continue


def rename_variable(client, old_name, new_name, container_type, container_name, plc_name="", parent_name=""):
    old_name, err = _validate_new_name(old_name)
    if err:
        return {"ok": False, "stage": "validate", "error": "原变量名: " + err}
    new_name, err = _validate_new_name(new_name)
    if err:
        return {"ok": False, "stage": "validate", "error": "新变量名: " + err}
    if old_name == new_name:
        return {"ok": False, "stage": "validate", "error": "新旧变量名相同"}
    ctype = TYPE_ALIASES.get((container_type or "").strip().lower())
    if ctype not in ("global_vars_table", "program", "function_block", "function", "method"):
        return {"ok": False, "stage": "validate",
                "error": "不支持的容器类型: %s；可选 global_vars_table/program/function_block/function/method" % container_type}
    try:
        plc = select_plc(client, plc_name)
    except ValueError as e:
        return {"ok": False, "stage": "validate", "error": str(e)}
    except Exception as e:
        return {"ok": False, "stage": "connection", "error": str(e)}
    try:
        node = _find_node(client, plc["id"], plc["name"], ctype, container_name, parent_name)
    except ValueError as e:
        return {"ok": False, "stage": "validate", "error": str(e)}
    except Exception as e:
        return {"ok": False, "stage": "connection", "error": str(e)}
    plc_id, plc_label = plc["id"], plc["name"]
    nid = node["node_id"]
    updated = []
    warnings = []
    try:
        if ctype == "global_vars_table":
            gg = client.call(LOGIC, "GetGlobalVarsTable", {"deviceId": plc_id, "nodeId": nid})
            gdata = gg.get("data")
            if not isinstance(gdata, dict) or not _has_var_in_groups(gdata.get("variablesGroups"), old_name):
                return {"ok": False, "stage": "validate",
                        "error": "GVL %s 中未找到变量 %s" % (container_name, old_name)}
            if _rename_in_native(client, plc_id, nid, old_name, new_name):
                updated.append(node["path"])
            for entry in _walk_tree(client, plc_id, plc_label):
                if entry["node_id"] == nid:
                    continue
                et = entry["type"]
                if et not in ("Logic_PRG", "Logic_FB", "Logic_FUN", "Logic_POU_Method", "Logic_POU_Action"):
                    continue
                eid = entry["node_id"]
                if et == "Logic_POU_Method":
                    mresp = client.call(LOGIC, "GetSTMethod", {"deviceId": plc_id, "nodeId": eid})
                    mdata = copy.deepcopy(mresp.get("data"))
                    if not isinstance(mdata, dict):
                        continue
                    if _has_var_in_groups(mdata.get("variablesGroups"), old_name):
                        warnings.append("跳过 Method %s（存在同名局部变量）" % entry["path"])
                        continue
                    body = mdata.get("body") or ""
                    nb = _replace_ident(body, old_name, new_name)
                    if nb != body:
                        mdata["body"] = nb
                        ur = client.call(LOGIC, "UpdateSTMethod", {"deviceId": plc_id, "nodeId": eid, "method": mdata})
                        uerr = _check_update_resp(ur)
                        if uerr:
                            warnings.append("更新 %s 失败: %s" % (entry["path"], uerr))
                        else:
                            updated.append(entry["path"])
                elif et in ("Logic_PRG", "Logic_FB", "Logic_FUN"):
                    pdata = _get_pou_data(client, plc_id,
                                          {"Logic_PRG": "program", "Logic_FB": "function_block", "Logic_FUN": "function"}[et], eid)
                    if pdata and _has_var_in_groups((pdata.get("programUnit") or {}).get("variablesGroups"), old_name):
                        warnings.append("跳过 %s（存在同名局部变量）" % entry["path"])
                        continue
                    if _rename_in_native(client, plc_id, eid, old_name, new_name):
                        updated.append(entry["path"])
                else:
                    if _rename_in_native(client, plc_id, eid, old_name, new_name):
                        updated.append(entry["path"])
        elif ctype == "method":
            mresp = client.call(LOGIC, "GetSTMethod", {"deviceId": plc_id, "nodeId": nid})
            mdata = copy.deepcopy(mresp.get("data"))
            if not isinstance(mdata, dict) or not _has_var_in_groups(mdata.get("variablesGroups"), old_name):
                return {"ok": False, "stage": "validate",
                        "error": "Method %s 中未找到变量 %s" % (container_name, old_name)}
            for g in mdata.get("variablesGroups") or []:
                for v in g.get("variables") or []:
                    if v.get("name") == old_name:
                        v["name"] = new_name
            body = mdata.get("body") or ""
            mdata["body"] = _replace_ident(body, old_name, new_name)
            ur = client.call(LOGIC, "UpdateSTMethod", {"deviceId": plc_id, "nodeId": nid, "method": mdata})
            uerr = _check_update_resp(ur)
            if uerr:
                return {"ok": False, "stage": "rename", "error": uerr}
            updated.append(node["path"])
        else:  # program / function_block / function
            pdata = _get_pou_data(client, plc_id, ctype, nid)
            if not pdata or not _has_var_in_groups((pdata.get("programUnit") or {}).get("variablesGroups"), old_name):
                return {"ok": False, "stage": "validate",
                        "error": "%s %s 中未找到变量 %s" % (ctype, container_name, old_name)}
            if _rename_in_native(client, plc_id, nid, old_name, new_name):
                updated.append(node["path"])
            if ctype in ("function_block", "program"):
                _rename_pou_members(client, plc_id, node["path"], nid,
                                    old_name, new_name, warnings, updated)
    except Exception as e:
        return {"ok": False, "stage": "connection", "error": str(e)}
    return {"ok": True, "stage": "renamed",
            "variable": {"old_name": old_name, "new_name": new_name,
                         "container_type": ctype, "container_name": container_name},
            "updated": updated, "warnings": warnings, "plc": plc, "saved": False}


def delete_object(client, object_type, name, plc_name="", parent_name="", recursive=False):
    otype = TYPE_ALIASES.get((object_type or "").strip().lower())
    if not otype:
        return {"ok": False, "stage": "validate", "error": "不支持的对象类型: %s" % object_type}
    try:
        plc = select_plc(client, plc_name)
    except ValueError as e:
        return {"ok": False, "stage": "validate", "error": str(e)}
    except Exception as e:
        return {"ok": False, "stage": "connection", "error": str(e)}
    try:
        node = _find_node(client, plc["id"], plc["name"], otype, name, parent_name)
    except ValueError as e:
        return {"ok": False, "stage": "validate", "error": str(e)}
    except Exception as e:
        return {"ok": False, "stage": "connection", "error": str(e)}
    plc_id = plc["id"]
    deleted = []
    try:
        if node["type"] in PARENT_POU_TYPES:
            children = client.call(LOGIC, "GetLogicChildrenNodes",
                                   {"deviceId": plc_id, "parentNodeId": node["node_id"]}).get("data") or []
            if children and not recursive:
                names = [c.get("name") for c in children]
                label = "FB" if node["type"] == "Logic_FB" else "PRG"
                return {"ok": False, "stage": "validate",
                        "error": "%s %s 下还有成员 %s；请先删除成员或传 recursive=true" % (label, name, ", ".join(names))}
            for ch in children if recursive else []:
                cid = ch.get("identity")
                cresp = client.call(LOGIC, "DeleteLogicNode", {"deviceId": plc_id, "nodeId": cid})
                cerr = _check_update_resp(cresp)
                if cerr:
                    return {"ok": False, "stage": "delete",
                            "error": "删除成员 %s 失败: %s" % (ch.get("name"), cerr),
                            "deleted": deleted}
                deleted.append({"name": ch.get("name"), "type": ch.get("type"), "node_id": cid})
        resp = client.call(LOGIC, "DeleteLogicNode", {"deviceId": plc_id, "nodeId": node["node_id"]})
        err = _check_update_resp(resp)
        if err:
            return {"ok": False, "stage": "delete", "error": err, "deleted": deleted}
        deleted.append({"name": name, "type": node["type"], "node_id": node["node_id"]})
    except Exception as e:
        return {"ok": False, "stage": "connection", "error": str(e), "deleted": deleted}
    return {"ok": True, "stage": "deleted", "deleted": deleted, "plc": plc, "saved": False}


def handle_st_tool(name, args, client):
    args = args or {}
    if name == "ifaeasy_export_st":
        res = export_st(client, args.get("plc_name", ""), args.get("out_dir", "ifa-st-out"))
        return tool_ok(res) if res.get("ok") else tool_error(res)
    if name == "ifaeasy_apply_st":
        res = apply_st(client, args.get("out_dir", "ifa-st-out"),
                       allow_create=bool(args.get("allow_create", False)))
        return tool_ok(res) if res.get("ok") else tool_error(res)
    if name == "ifaeasy_create_object":
        res = create_object(client, args.get("object_type", ""), args.get("name", ""),
                            args.get("plc_name", ""), args.get("parent_name", ""),
                            args.get("return_type", ""), args.get("body"),
                            folder=args.get("folder", ""),
                            parent_id=args.get("parent_id", ""),
                            access=args.get("access", ""),
                            create_folder=args.get("create_folder", False),
                            out_dir=args.get("out_dir", ""))
        return tool_ok(res) if res.get("ok") else tool_error(res)
    if name == "ifaeasy_rename_object":
        res = rename_object(client, args.get("object_type", ""), args.get("name", ""),
                            args.get("new_name", ""), args.get("plc_name", ""),
                            args.get("parent_name", ""))
        return tool_ok(res) if res.get("ok") else tool_error(res)
    if name == "ifaeasy_rename_variable":
        res = rename_variable(client, args.get("old_name", ""), args.get("new_name", ""),
                              args.get("container_type", ""), args.get("container_name", ""),
                              args.get("plc_name", ""), args.get("parent_name", ""))
        return tool_ok(res) if res.get("ok") else tool_error(res)
    if name == "ifaeasy_delete_object":
        res = delete_object(client, args.get("object_type", ""), args.get("name", ""),
                            args.get("plc_name", ""), args.get("parent_name", ""),
                            args.get("recursive", False))
        return tool_ok(res) if res.get("ok") else tool_error(res)
    return None
