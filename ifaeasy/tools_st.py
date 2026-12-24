# -*- coding: utf-8 -*-
"""Composite ST workflow tools: ifaeasy_export_st and ifaeasy_apply_st."""
import os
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
    "description": "把当前打开工程里指定 PLC 的全部原生 ST 源码导出到本地文件树（v2 布局：声明 .decl.st 与实现 .st 分开，Method/Action 平铺在父 FB 目录内，DUT/GVL 只有 .decl.st），并写入 .ifa-st/manifest.json 与基线快照。选择整台 PLC 前请确认 plc_name（仅一台时可省略）。",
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
    "description": "把本地 ST 目录（ifaeasy_export_st 的产物）里的改动按对象类型写回 IFA 工程：PRG/FC/FB/GVL/DUT 走 ImportSTSourceFile，Method 走 UpdateSTMethod，Action 只写 body；写回后编译校验，0 ERROR 才保存，失败自动回滚不保存。",
    "inputSchema": {
        "type": "object",
        "properties": {
            "out_dir": {"type": "string", "description": "导出目录，默认 ifa-st-out"},
        },
        "required": [],
    },
}

CREATE_OBJECT_SPEC = {
    "name": "ifaeasy_create_object",
    "description": "在指定 PLC 的“编程”节点下新建程序对象：program / function_block / function / method / action / enum / struct / union / alias / global_vars_table。PRG/FB/FC/DUT/GVL 建在编程根下；method/action 需要 parent_name 指定父 FB 名称。创建后不自动保存工程，可调用 ifaeasy_project_save 或后续 ifaeasy_apply_st 成功时保存。",
    "inputSchema": {
        "type": "object",
        "properties": {
            "object_type": {"type": "string", "description": "program | function_block | function | method | action | enum | struct | union | alias | global_vars_table（也接受 prg/fb/fc/gvl 简写）"},
            "name": {"type": "string", "description": "新对象名称（不含空白和路径分隔符）"},
            "plc_name": {"type": "string", "description": "PLC 设备名；工程只有一台时省略"},
            "parent_name": {"type": "string", "description": "父 FB 名称（method/action 必填）"},
            "return_type": {"type": "string", "description": "function 返回类型，默认 INT"},
            "body": {"type": "string", "description": "可选初始 body 文本"},
        },
        "required": ["object_type", "name"],
    },
}

ST_TOOL_SPECS = [EXPORT_ST_SPEC, APPLY_ST_SPEC, CREATE_OBJECT_SPEC]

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
}
DUT_TYPES = {"enum": "Enum", "struct": "Struct", "union": "Union", "alias": "Alias"}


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

    def walk(parent_id, parent_parts, parent_name=None):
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
                if ntype == "Logic_FB":
                    walk(nid, list(parent_parts) + [name], name)
            else:
                warnings.append("跳过不支持的对象类型: %s (%s)" % (name, ntype))

    try:
        top = client.call(LOGIC, "GetLogicChildrenNodes", {"deviceId": plc_id, "parentNodeId": plc_id})
        top_nodes = top.get("data") or []
        prog = next((n for n in top_nodes if n.get("type") == "Logic_ProgramManager" or n.get("name") == "编程"), None)
        if not prog:
            cleanup()
            return {"ok": False, "stage": "export", "error": "未找到“编程”节点", "skipped": [], "warnings": []}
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
                  errors=None, warnings=None, error=None):
    out = {
        "ok": ok,
        "stage": stage,
        "changed": changed or [],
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


def apply_st(client, out_dir="ifa-st-out"):
    manifest = L.load_manifest(out_dir)
    err = _validate_manifest(manifest)
    if err:
        return _apply_result(False, "validate", error=err)
    plc_id = manifest["plc"].get("id")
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
    if unknown:
        return _apply_result(False, "validate", error="发现未知文件: %s" % ", ".join(unknown))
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
    if not prepared:
        return _apply_result(True, "no_changes", changed=[])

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
    try:
        for item in prepared:
            obj = item["obj"]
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
        current_item = item
        rb_errs = _rollback_written(client, plc_id, written, snapshots)
        return _apply_result(False, "apply_failed_rolled_back", changed=changed_summary,
                             rolled_back=not rb_errs, warnings=list(rb_errs),
                             errors=[{"object": current_item["obj"]["path"], "level": "ERROR",
                                      "text": str(e), "time": ""}], error=str(e))

    try:
        compile_res = compile_and_check(client, plc_id)
    except Exception as e:
        rb_errs = _rollback_written(client, plc_id, written, snapshots)
        return _apply_result(False, "compile_failed_rolled_back", changed=changed_summary,
                             rolled_back=not rb_errs, warnings=list(rb_errs),
                             errors=[{"object": "", "level": "ERROR", "text": str(e), "time": ""}],
                             error="编译调用异常: %s" % e)
    compile_warnings = ["%s: %s" % (w.get("object", ""), w.get("text", ""))
                        for w in compile_res.get("warnings") or []]
    if not compile_res.get("ok"):
        rb_errs = _rollback_written(client, plc_id, written, snapshots)
        return _apply_result(False, "compile_failed_rolled_back", changed=changed_summary,
                             rolled_back=not rb_errs, errors=compile_res.get("errors") or [],
                             warnings=compile_warnings + rb_errs, error="编译未通过")

    try:
        save_resp = client.call(PROJECT, "Save", {})
        if save_resp.get("code") not in (None, 0) or save_resp.get("data") is False:
            raise RuntimeError(save_resp.get("message") or "保存失败")
    except Exception as e:
        rb_errs = _rollback_written(client, plc_id, written, snapshots)
        return _apply_result(False, "save_failed_rolled_back", changed=changed_summary,
                             rolled_back=not rb_errs, warnings=list(rb_errs),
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
    L.save_manifest(out_dir, manifest)
    return _apply_result(True, "saved", changed=changed_summary, saved=True,
                         rolled_back=False, warnings=warnings)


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


def create_object(client, object_type, name, plc_name="", parent_name="", return_type="", body=None):
    raw_type = (object_type or "").strip().lower()
    otype = TYPE_ALIASES.get(raw_type)
    if not otype:
        return {"ok": False, "stage": "validate",
                "error": "不支持的对象类型: %s；可选：program/function_block/function/method/action/enum/struct/union/alias/global_vars_table" % object_type}
    name = (name or "").strip() if isinstance(name, str) else ""
    if not name or any(ch.isspace() or ch in "/\\" for ch in name):
        return {"ok": False, "stage": "validate", "error": "对象名称无效（不能为空，也不能包含空白或路径分隔符）"}
    try:
        plc = select_plc(client, plc_name)
    except ValueError as e:
        return {"ok": False, "stage": "validate", "error": str(e)}
    except Exception as e:
        return {"ok": False, "stage": "connection", "error": str(e)}
    plc_id = plc["id"]
    plc_label = plc["name"]
    try:
        prog_id = _find_prog_id(client, plc_id)
        if not prog_id:
            return {"ok": False, "stage": "create", "error": "未找到“编程”节点"}
        parent_id = None
        if otype in ("method", "action"):
            parent_name = (parent_name or "").strip()
            if not parent_name:
                return {"ok": False, "stage": "validate", "error": "%s 需要 parent_name 指定父 FB 名称" % otype}
            ch = client.call(LOGIC, "GetLogicChildrenNodes", {"deviceId": plc_id, "parentNodeId": prog_id})
            nodes = ch.get("data") or []
            fb = next((n for n in nodes if n.get("name") == parent_name and n.get("type") == "Logic_FB"), None)
            if not fb:
                fbs = [n.get("name") for n in nodes if n.get("type") == "Logic_FB"]
                return {"ok": False, "stage": "validate",
                        "error": "未找到父 FB %s；可选 FB：%s" % (parent_name, ", ".join(fbs) or "(无)")}
            parent_id = fb.get("identity")
        if otype in ("program", "function_block"):
            pou_type = "program" if otype == "program" else "FB"
            resp = client.call(EXT, "CreateSTPOUByName", {"plcName": plc_label, "pouType": pou_type, "pouName": name})
        elif otype == "function":
            rtype = (return_type or "").strip() or "INT"
            init_body = body if body else ("%s := 0;\n" % name)
            resp = client.call(LOGIC, "CreateSTFunction", {
                "deviceId": plc_id, "parentNodeId": prog_id,
                "sTFunction": {"language": "sT", "type": "function", "body": init_body,
                               "returnType": rtype,
                               "programUnit": {"name": name, "programLanguage": "sT", "programType": "function"}},
            })
        elif otype == "method":
            resp = client.call(LOGIC, "CreateSTMethod", {
                "deviceId": plc_id, "parentId": parent_id,
                "method": {"name": name, "identity": "", "parentIdentity": parent_id,
                           "language": "sT", "access": "mPublic", "body": body or ""},
            })
        elif otype == "action":
            resp = client.call(LOGIC, "CreateSTAction", {
                "deviceId": plc_id, "parentId": parent_id,
                "action": {"name": name, "identity": "", "parentIdentity": parent_id,
                           "language": "sT", "body": body or ""},
            })
        elif otype in DUT_TYPES:
            resp = client.call(EXT, "CreateDUTByName", {
                "plcName": plc_label, "dutName": name, "dutType": DUT_TYPES[otype], "isAddMCPower": False})
        elif otype == "global_vars_table":
            resp = client.call(LOGIC, "CreateGlobalVarsTable", {
                "deviceId": plc_id, "parentNodeId": prog_id,
                "globalVarsTable": {"name": name, "variablesGroups": [], "varsGroupCount": 0},
            })
        else:
            return {"ok": False, "stage": "validate", "error": "不支持的对象类型: %s" % otype}
    except Exception as e:
        return {"ok": False, "stage": "connection", "error": str(e)}
    data, err = _check_resp(resp)
    if err:
        return {"ok": False, "stage": "create", "error": err}
    node_id = _created_node_id(data)
    if not node_id:
        return {"ok": False, "stage": "create", "error": "创建成功但未返回对象 nodeId", "response": resp}
    if otype in ("method", "action"):
        path = "%s/编程/%s.%s" % (plc_label, parent_name, name)
    else:
        path = "%s/编程/%s" % (plc_label, name)
    return {"ok": True, "stage": "created",
            "object": {"name": name, "type": otype, "node_id": node_id, "path": path,
                       "parent": parent_name or None},
            "plc": plc, "saved": False}


def handle_st_tool(name, args, client):
    args = args or {}
    if name == "ifaeasy_export_st":
        res = export_st(client, args.get("plc_name", ""), args.get("out_dir", "ifa-st-out"))
        return tool_ok(res) if res.get("ok") else tool_error(res)
    if name == "ifaeasy_apply_st":
        res = apply_st(client, args.get("out_dir", "ifa-st-out"))
        return tool_ok(res) if res.get("ok") else tool_error(res)
    if name == "ifaeasy_create_object":
        res = create_object(client, args.get("object_type", ""), args.get("name", ""),
                            args.get("plc_name", ""), args.get("parent_name", ""),
                            args.get("return_type", ""), args.get("body"))
        return tool_ok(res) if res.get("ok") else tool_error(res)
    return None
