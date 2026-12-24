import copy
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from ifaeasy import st_layout as L
from ifaeasy.tools_st import apply_st, export_st
from tests.fake_client import FakeClient

LOGIC = "OpenApiLogic.v1.ILogicDeviceService"
DEVICE = "DeviceSystem.v1.IDeviceSystemService"
PROJECT = "Project.v1.IProjectService"

META = '\n(*{"Version":"1.0.0.0","Path":"%s","ObjectType":"%s"}*)\n%s'


def native(decl, body, path, obj_type, end_word):
    return decl + "\nBody\n" + body + "\nEndBody\n" + META % (path, obj_type, end_word)


def make_fake():
    main = native("PROGRAM Main\nVAR\n    xTest : BOOL;\nEND_VAR\n", "xTest := TRUE;\n",
                  "Main", "Program", "END_PROGRAM")
    fb1 = native("FUNCTION_BLOCK FB1\nVAR\n    iCount : INT;\nEND_VAR\n", "iCount := 0;\n",
                 "FB1", "FunctionBlock", "END_FUNCTION_BLOCK")
    m1 = "METHOD PUBLIC M1\nVAR\n    iT : INT;\nEND_VAR\n\nBody\nM1 := 1;\n\nEndBody\n" + \
         META % ("FB1.M1", "Method", "END_METHOD")
    a1 = "ACTION A1\nBody\nxDone := TRUE;\n\nEndBody\n" + META % ("FB1.A1", "Action", "END_ACTION")
    g1 = "VAR_GLOBAL\n    gxRun : BOOL;\nEND_VAR\n" + META % ("G1", "Global", "END_VAR_GLOBAL")
    e1 = "TYPE E1 :\n(\n    eA := 0\n) ;\n" + META % ("E1", "Enum", "END_TYPE")

    env = {
        "state": {"main": main, "fb1": fb1, "m1": m1, "a1": a1, "g1": g1, "e1": e1},
        "method_state": {"name": "M1", "identity": "m1", "parentIdentity": "fb1",
                         "language": "sT", "access": "mPublic", "body": "M1 := 1;\n"},
        "fail_import": set(),
        "fail_update": False,
        "compile_resp": {"message": "成功", "data": True},
        "compile_info": [{"type": "INFO", "name": "PLC_1", "info": "构建完成——0 错误，0 警告。", "dateTime": "t"}],
        "save_mode": "ok",
    }
    children = {
        "DEV1": [{"identity": "PROG", "name": "编程", "type": "Logic_ProgramManager"}],
        "PROG": [
            {"identity": "main", "name": "Main", "type": "Logic_PRG"},
            {"identity": "fb1", "name": "FB1", "type": "Logic_FB"},
            {"identity": "g1", "name": "G1", "type": "Logic_GV"},
            {"identity": "e1", "name": "E1", "type": "Logic_Enum"},
            {"identity": "sys", "name": "SYS_VAR", "type": "Logic_GV"},
        ],
        "fb1": [
            {"identity": "m1", "name": "M1", "type": "Logic_POU_Method"},
            {"identity": "a1", "name": "A1", "type": "Logic_POU_Action"},
        ],
    }

    def export(data):
        nid = data["nodeId"]
        if nid == "sys":
            return {"message": "导出ST文本失败！"}
        return {"message": "成功", "data": env["state"][nid]}

    def import_st(data):
        nid = data["nodeId"]
        if nid in env["fail_import"]:
            return {"message": "导入失败", "data": False}
        env["state"][nid] = data["stString"]
        return {"message": "成功", "data": True}

    def get_method(data):
        return {"message": "成功", "data": copy.deepcopy(env["method_state"])}

    def update_method(data):
        if env["fail_update"]:
            return {"message": "更新失败", "data": False}
        m = copy.deepcopy(data["method"])
        env["method_state"] = m
        access = {"mPublic": "PUBLIC", "mPrivate": "PRIVATE", "mProtected": "PROTECTED",
                  "mInternal": "INTERNAL"}.get(m.get("access"), "")
        header = "METHOD %sM1%s" % ((access + " ") if access else "",
                                    (" : " + m["ReturnChoiceType"]) if m.get("ReturnChoiceType") else "")
        body = m.get("body", "")
        env["state"]["m1"] = header + "\n\nBody\n" + body + "\nEndBody\n" + META % ("FB1.M1", "Method", "END_METHOD")
        return {"message": "成功", "data": True}

    def compile_call(data):
        return env["compile_resp"]

    def compile_info(data):
        return {"message": "成功", "data": env["compile_info"]}

    def save(data):
        if env["save_mode"] == "raise":
            raise RuntimeError("save failed")
        if env["save_mode"] == "fail":
            return {"code": 10001, "message": "保存失败"}
        return {"message": "成功", "data": {}}

    def language(data):
        return {"message": "成功", "data": {"language": "sT"}}

    handlers = {
        (DEVICE, "GetAllDeviceInfos"): {"message": "成功", "data": [
            {"sDeviceId": "DEV1", "sName": "PLC_1", "iCategory": 1}]},
        (LOGIC, "GetLogicChildrenNodes"): lambda data: {
            "message": "成功", "data": children.get(data.get("parentNodeId"), [])},
        (LOGIC, "ExportSTSourceFile"): export,
        (LOGIC, "ImportSTSourceFile"): import_st,
        (LOGIC, "GetSTProgram"): language,
        (LOGIC, "GetSTFunctionBlock"): language,
        (LOGIC, "GetSTFunction"): language,
        (LOGIC, "GetSTMethod"): get_method,
        (LOGIC, "UpdateSTMethod"): update_method,
        (DEVICE, "Compile"): compile_call,
        (DEVICE, "GetCompileInfo"): compile_info,
        (PROJECT, "Save"): save,
    }
    return FakeClient(handlers), env


def read(path):
    return L.read_text(path)


def write(path, text):
    L.write_text(path, text)


def calls_named(client, method):
    return [c for c in client.calls if c[1] == method]


class ApplyFlowTests(unittest.TestCase):
    def _export(self, env=None):
        client, env = make_fake()
        tmp = tempfile.TemporaryDirectory()
        out_dir = os.path.join(tmp.name, "out")
        res = export_st(client, "PLC_1", out_dir)
        self.assertTrue(res["ok"], res)
        client.calls.clear()
        return client, env, out_dir, tmp

    def _main_paths(self, out_dir):
        decl = os.path.join(out_dir, "PLC_1/编程/Main/Main.decl.st")
        impl = os.path.join(out_dir, "PLC_1/编程/Main/Main.st")
        return decl, impl

    def test_apply_no_changes_returns_no_changes_and_calls_nothing(self):
        client, env, out_dir, tmp = self._export()
        with tmp:
            res = apply_st(client, out_dir)
        self.assertTrue(res["ok"])
        self.assertEqual(res["stage"], "no_changes")
        self.assertFalse(res["saved"])
        self.assertFalse(res["rolled_back"])
        self.assertEqual(client.calls, [])

    def test_apply_validate_rejects_missing_and_unknown_files(self):
        client, env, out_dir, tmp = self._export()
        with tmp:
            decl, _ = self._main_paths(out_dir)
            original = read(decl)
            os.remove(decl)
            res = apply_st(client, out_dir)
            self.assertFalse(res["ok"])
            self.assertEqual(res["stage"], "validate")
            self.assertIn("缺少", res["error"])
            self.assertEqual(client.calls, [])
            write(decl, original)
            with open(os.path.join(out_dir, "extra.txt"), "w", encoding="utf-8") as f:
                f.write("x")
            res = apply_st(client, out_dir)
            self.assertFalse(res["ok"])
            self.assertEqual(res["stage"], "validate")
            self.assertIn("extra.txt", res["error"])
            self.assertEqual(client.calls, [])

    def test_apply_drift_aborts_before_write(self):
        client, env, out_dir, tmp = self._export()
        with tmp:
            _, impl = self._main_paths(out_dir)
            write(impl, read(impl) + "// local edit\n")
            env["state"]["main"] = env["state"]["main"].replace("xTest := TRUE;", "xTest := FALSE;")
            res = apply_st(client, out_dir)
        self.assertFalse(res["ok"])
        self.assertEqual(res["stage"], "drift")
        for m in ("ImportSTSourceFile", "UpdateSTMethod", "Compile", "Save"):
            self.assertEqual(calls_named(client, m), [], m)

    def test_apply_success_writes_each_type_and_saves(self):
        client, env, out_dir, tmp = self._export()
        with tmp:
            main_decl, main_impl = self._main_paths(out_dir)
            write(main_decl, read(main_decl).replace("END_VAR", "    // decl-edit\nEND_VAR"))
            write(main_impl, read(main_impl) + "// main-body-edit\n")
            m_decl = os.path.join(out_dir, "PLC_1/编程/FB1/FB1.M1.decl.st")
            m_impl = os.path.join(out_dir, "PLC_1/编程/FB1/FB1.M1.st")
            write(m_decl, read(m_decl).replace(
                "METHOD PUBLIC M1\n",
                "METHOD PUBLIC M1 : INT\nVAR_INPUT\n    xA : INT;\nEND_VAR\n"))
            write(m_impl, "// method edit\nM1 := xA + 1;\n")
            a_impl = os.path.join(out_dir, "PLC_1/编程/FB1/FB1.A1.st")
            write(a_impl, "xDone := FALSE;\n")
            g_decl = os.path.join(out_dir, "PLC_1/编程/G1.decl.st")
            write(g_decl, read(g_decl).replace("END_VAR", "    giNew : INT := 3;\nEND_VAR"))

            res = apply_st(client, out_dir)
            self.assertTrue(res["ok"], res)
            self.assertEqual(res["stage"], "saved")
            self.assertTrue(res["saved"])
            self.assertFalse(res["rolled_back"])
            changed_paths = {c["path"] for c in res["changed"]}
            self.assertEqual(changed_paths, {"PLC_1/编程/Main", "PLC_1/编程/FB1.M1",
                                             "PLC_1/编程/FB1.A1", "PLC_1/编程/G1"})
            imports = calls_named(client, "ImportSTSourceFile")
            by_node = {c[2]["nodeId"]: c[2]["stString"] for c in imports}
            self.assertIn("decl-edit", by_node["main"])
            self.assertIn("main-body-edit", by_node["main"])
            self.assertIn("giNew", by_node["g1"])
            self.assertIn("xDone := FALSE;", by_node["a1"])
            self.assertTrue(by_node["a1"].startswith("ACTION A1\nBody\n"))
            self.assertNotIn("m1", by_node)
            updates = calls_named(client, "UpdateSTMethod")
            self.assertEqual(len(updates), 1)
            req = updates[0][2]
            self.assertEqual(req["nodeId"], "m1")
            method = req["method"]
            self.assertEqual(method["identity"], "m1")
            self.assertEqual(method["parentIdentity"], "fb1")
            self.assertEqual(method["ReturnChoiceType"], "INT")
            self.assertEqual([g["type"] for g in method["variablesGroups"]], ["inputVars", "localVars"])
            self.assertEqual(method["body"], "// method edit\nM1 := xA + 2;\n".replace("+ 2", "+ 1"))
            self.assertEqual(len(calls_named(client, "Compile")), 1)
            self.assertEqual(calls_named(client, "Compile")[0][2], {"deviceId": "DEV1"})
            self.assertEqual(len(calls_named(client, "Save")), 1)
            manifest = L.load_manifest(out_dir)
            main_entry = next(o for o in manifest["objects"] if o["name"] == "Main")
            self.assertEqual(read(os.path.join(out_dir, main_entry["baseline_file"])), env["state"]["main"])
            for kind, rel in main_entry["files"].items():
                self.assertEqual(main_entry["hashes"][kind], L.sha256_text(read(os.path.join(out_dir, rel))))

    def test_apply_import_failure_rolls_back_written_objects(self):
        client, env, out_dir, tmp = self._export()
        with tmp:
            _, impl = self._main_paths(out_dir)
            write(impl, read(impl) + "// main edit\n")
            g_decl = os.path.join(out_dir, "PLC_1/编程/G1.decl.st")
            write(g_decl, read(g_decl).replace("END_VAR", "    giNew : INT;\nEND_VAR"))
            env["fail_import"].add("g1")
            baseline_main = read(os.path.join(out_dir, L.load_manifest(out_dir)["objects"][0]["baseline_file"]))
            res = apply_st(client, out_dir)
        self.assertFalse(res["ok"])
        self.assertEqual(res["stage"], "apply_failed_rolled_back")
        self.assertTrue(res["rolled_back"])
        self.assertFalse(res["saved"])
        imports = calls_named(client, "ImportSTSourceFile")
        self.assertEqual(len(imports), 3)
        self.assertEqual(imports[0][2]["nodeId"], "main")
        self.assertEqual(imports[1][2]["nodeId"], "g1")
        self.assertEqual(imports[2][2]["nodeId"], "main")
        self.assertEqual(imports[2][2]["stString"], baseline_main)
        self.assertEqual(calls_named(client, "Compile"), [])
        self.assertEqual(calls_named(client, "Save"), [])

    def test_apply_compile_error_rolls_back_all_and_does_not_save(self):
        client, env, out_dir, tmp = self._export()
        with tmp:
            _, impl = self._main_paths(out_dir)
            write(impl, read(impl) + "// main edit\n")
            m_impl = os.path.join(out_dir, "PLC_1/编程/FB1/FB1.M1.st")
            write(m_impl, "// changed\nM1 := 2;\n")
            env["compile_info"] = [{"type": "ERROR", "name": "Main", "info": "语法错误", "dateTime": "t"}]
            res = apply_st(client, out_dir)
        self.assertFalse(res["ok"])
        self.assertEqual(res["stage"], "compile_failed_rolled_back")
        self.assertTrue(res["rolled_back"])
        self.assertFalse(res["saved"])
        self.assertEqual(res["errors"][0]["object"], "Main")
        self.assertEqual(calls_named(client, "Save"), [])
        imports = calls_named(client, "ImportSTSourceFile")
        self.assertEqual([c[2]["nodeId"] for c in imports], ["main", "main"])
        updates = calls_named(client, "UpdateSTMethod")
        self.assertEqual(len(updates), 2)
        self.assertEqual(updates[1][2]["method"]["body"], "M1 := 1;\n")
        self.assertEqual(updates[1][2]["method"]["identity"], "m1")

    def test_apply_save_failure_rolls_back_all(self):
        client, env, out_dir, tmp = self._export()
        with tmp:
            _, impl = self._main_paths(out_dir)
            write(impl, read(impl) + "// main edit\n")
            env["save_mode"] = "raise"
            res = apply_st(client, out_dir)
        self.assertFalse(res["ok"])
        self.assertEqual(res["stage"], "save_failed_rolled_back")
        self.assertTrue(res["rolled_back"])
        self.assertFalse(res["saved"])
        imports = calls_named(client, "ImportSTSourceFile")
        self.assertEqual([c[2]["nodeId"] for c in imports], ["main", "main"])

    def test_apply_returns_compile_warnings_on_saved(self):
        client, env, out_dir, tmp = self._export()
        with tmp:
            _, impl = self._main_paths(out_dir)
            write(impl, read(impl) + "// main edit\n")
            env["compile_info"] = [
                {"type": "WARN", "name": "Main", "info": "未使用变量", "dateTime": "t"},
                {"type": "INFO", "name": "PLC_1", "info": "构建完成——0 错误，1 警告。", "dateTime": "t"},
            ]
            res = apply_st(client, out_dir)
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["stage"], "saved")
        self.assertTrue(any("未使用变量" in str(w) for w in res["warnings"]), res["warnings"])

    def test_apply_gbk_local_file_returns_validate(self):
        client, env, out_dir, tmp = self._export()
        with tmp:
            _, impl = self._main_paths(out_dir)
            with open(impl, "wb") as f:
                f.write("// 中文注释\nxTest := TRUE;\n".encode("gbk"))
            res = apply_st(client, out_dir)
            self.assertFalse(res["ok"])
            self.assertEqual(res["stage"], "validate")
        self.assertEqual(calls_named(client, "Compile"), [])
        self.assertEqual(calls_named(client, "Save"), [])

    def test_apply_bom_file_is_handled(self):
        client, env, out_dir, tmp = self._export()
        with tmp:
            decl, impl = self._main_paths(out_dir)
            with open(decl, "wb") as f:
                f.write(b"\xef\xbb\xbf" + read(decl).encode("utf-8"))
            write(impl, read(impl) + "// bom edit\n")
            res = apply_st(client, out_dir)
            self.assertTrue(res["ok"], res)
            self.assertEqual(res["stage"], "saved")
            imports = calls_named(client, "ImportSTSourceFile")
            main_import = next(c for c in imports if c[2]["nodeId"] == "main")
            self.assertFalse(main_import[2]["stString"].startswith("\ufeff"))

    def test_apply_rejects_non_st_method(self):
        client, env, out_dir, tmp = self._export()
        with tmp:
            m_impl = os.path.join(out_dir, "PLC_1/编程/FB1/FB1.M1.st")
            write(m_impl, "M1 := 3;\n")
            env["method_state"]["language"] = "lD"
            res = apply_st(client, out_dir)
            self.assertFalse(res["ok"])
            self.assertEqual(calls_named(client, "UpdateSTMethod"), [])
        self.assertEqual(calls_named(client, "Save"), [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
