import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from ifaeasy import st_layout as L
from ifaeasy.tools_st import export_st
from tests.fake_client import FakeClient

LOGIC = "OpenApiLogic.v1.ILogicDeviceService"
DEVICE = "DeviceSystem.v1.IDeviceSystemService"

META = '\n(*{"Version":"1.0.0.0","Path":"%s","ObjectType":"%s"}*)\n%s'


def native_code(decl, body, obj_type, end_word):
    return decl + "\nBody\n" + body + "\nEndBody\n" + META % ("X", obj_type, end_word)


def build_fake(languages=None, fail_export_node=None):
    languages = languages or {}
    main = native_code("PROGRAM Main\nVAR\n    xTest : BOOL;\nEND_VAR\n", "xTest := TRUE;\n", "Program", "END_PROGRAM")
    fb1 = native_code("FUNCTION_BLOCK FB1\nVAR\n    iCount : INT;\nEND_VAR\n", "iCount := 0;\n", "FunctionBlock", "END_FUNCTION_BLOCK")
    m1 = native_code("METHOD PUBLIC M1\nVAR\n    iT : INT;\nEND_VAR\n", "M1 := 1;\n", "Method", "END_METHOD")
    a1 = "ACTION A1\nBody\nxDone := TRUE;\n\nEndBody\n" + META % ("FB1.A1", "Action", "END_ACTION")
    g1 = "VAR_GLOBAL\n    gxRun : BOOL;\nEND_VAR\n" + META % ("G1", "Global", "END_VAR_GLOBAL")
    e1 = "TYPE E1 :\n(\n    eA := 0\n) ;\n" + META % ("E1", "Enum", "END_TYPE")
    texts = {"main": main, "fb1": fb1, "m1": m1, "a1": a1, "g1": g1, "e1": e1}

    children = {
        "DEV1": [{"identity": "PROG", "name": "编程", "type": "Logic_ProgramManager"}],
        "PROG": [
            {"identity": "GRP", "name": "Grp", "type": "Logic_Folder"},
            {"identity": "fb1", "name": "FB1", "type": "Logic_FB"},
            {"identity": "g1", "name": "G1", "type": "Logic_GV"},
            {"identity": "e1", "name": "E1", "type": "Logic_Enum"},
            {"identity": "sys", "name": "SYS_VAR", "type": "Logic_GV"},
        ],
        "GRP": [{"identity": "main", "name": "Main", "type": "Logic_PRG"}],
        "fb1": [
            {"identity": "m1", "name": "M1", "type": "Logic_POU_Method"},
            {"identity": "a1", "name": "A1", "type": "Logic_POU_Action"},
            {"identity": "p1", "name": "P1", "type": "Logic_POU_Property"},
        ],
    }

    def export(data):
        nid = data["nodeId"]
        if nid == fail_export_node:
            raise RuntimeError("export connection lost")
        if nid == "sys":
            return {"message": "导出ST文本失败！"}
        return {"message": "成功", "data": texts.get(nid, "")}

    def lang(data):
        return {"message": "成功", "data": {"language": languages.get(data.get("nodeId"), "sT")}}

    handlers = {
        (DEVICE, "GetAllDeviceInfos"): {"message": "成功", "data": [
            {"sDeviceId": "DEV1", "sName": "PLC_1", "iCategory": 1}]},
        (LOGIC, "GetLogicChildrenNodes"): lambda data: {
            "message": "成功", "data": children.get(data.get("parentNodeId"), [])},
        (LOGIC, "ExportSTSourceFile"): export,
        (LOGIC, "GetSTProgram"): lang,
        (LOGIC, "GetSTFunctionBlock"): lang,
        (LOGIC, "GetSTFunction"): lang,
        (LOGIC, "GetSTMethod"): lang,
    }
    return FakeClient(handlers), texts


class ExportFlowTests(unittest.TestCase):
    def test_export_creates_v2_layout_manifest_and_baselines(self):
        client, texts = build_fake()
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = os.path.join(tmp, "out")
            res = export_st(client, "PLC_1", out_dir)
            self.assertTrue(res["ok"], res)
            self.assertEqual(res["stage"], "exported")
            expected_files = [
                "PLC_1/编程/Grp/Main/Main.decl.st", "PLC_1/编程/Grp/Main/Main.st",
                "PLC_1/编程/FB1/FB1.decl.st", "PLC_1/编程/FB1/FB1.st",
                "PLC_1/编程/FB1/FB1.M1.decl.st", "PLC_1/编程/FB1/FB1.M1.st",
                "PLC_1/编程/FB1/FB1.A1.st",
                "PLC_1/编程/G1.decl.st", "PLC_1/编程/E1.decl.st",
            ]
            for rel in expected_files:
                self.assertTrue(os.path.isfile(os.path.join(out_dir, rel)), rel)
            self.assertFalse(os.path.exists(os.path.join(out_dir, "PLC_1/编程/FB1/FB1.A1.decl.st")))
            manifest = L.load_manifest(out_dir)
            self.assertEqual(len(manifest["objects"]), 6)
            self.assertEqual(manifest["skipped"][0]["name"], "SYS_VAR")
            paths = {o["path"] for o in manifest["objects"]}
            self.assertIn("PLC_1/编程/FB1.M1", paths)
            self.assertIn("PLC_1/编程/FB1.A1", paths)
            self.assertGreaterEqual(len(res["warnings"]), 1)  # property skipped
            for obj in manifest["objects"]:
                baseline = os.path.join(out_dir, obj["baseline_file"])
                self.assertTrue(os.path.isfile(baseline))
                for kind, rel in obj["files"].items():
                    if not rel:
                        continue
                    local = os.path.join(out_dir, rel)
                    with open(local, encoding="utf-8", newline="") as f:
                        local_text = f.read()
                    self.assertEqual(obj["hashes"][kind], L.sha256_text(local_text), (obj["path"], kind))
            main_entry = next(o for o in manifest["objects"] if o["name"] == "Main")
            self.assertEqual(L.read_text(os.path.join(out_dir, main_entry["files"]["decl"])),
                             "PROGRAM Main\nVAR\n    xTest : BOOL;\nEND_VAR\n")
            self.assertEqual(L.read_text(os.path.join(out_dir, main_entry["files"]["impl"])),
                             "xTest := TRUE;\n")
            self.assertEqual(res["object_count"], 6)
            self.assertEqual(res["file_count"], 9)

    def test_export_refuses_non_empty_out_dir(self):
        client, _ = build_fake()
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "existing.txt"), "w", encoding="utf-8") as f:
                f.write("x")
            res = export_st(client, "PLC_1", tmp)
            self.assertFalse(res["ok"])
            self.assertEqual(res["stage"], "validate")
            self.assertEqual(client.calls, [])

    def test_export_rejects_ambiguous_or_missing_plc(self):
        for devices, plc_name in [
            ([{"sDeviceId": "D1", "sName": "PLC_1", "iCategory": 1},
              {"sDeviceId": "D2", "sName": "PLC_2", "iCategory": 1}], ""),
            ([], ""),
            ([{"sDeviceId": "D1", "sName": "PLC_1", "iCategory": 1}], "PLC_9"),
        ]:
            client = FakeClient({(DEVICE, "GetAllDeviceInfos"): {"message": "成功", "data": devices}})
            with tempfile.TemporaryDirectory() as tmp:
                res = export_st(client, plc_name, os.path.join(tmp, "out"))
            self.assertFalse(res["ok"])
            self.assertEqual(len(client.calls), 1)
            if len(devices) == 2:
                self.assertIn("PLC_1", res["error"])
                self.assertIn("PLC_2", res["error"])
            if devices and plc_name == "PLC_9":
                self.assertIn("PLC_1", res["error"])

    def test_export_writes_manifest_json(self):
        client, _ = build_fake()
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = os.path.join(tmp, "out")
            export_st(client, "", out_dir)
            with open(L.manifest_path(out_dir), encoding="utf-8") as f:
                data = json.load(f)
            self.assertEqual(data["plc"]["name"], "PLC_1")
            self.assertEqual(data["version"], 1)

    def test_export_rejects_non_logic_devices_only(self):
        client = FakeClient({
            (DEVICE, "GetAllDeviceInfos"): {"message": "成功", "data": [
                {"sDeviceId": "H1", "sName": "HMI_1", "iCategory": 2}]},
        })
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = os.path.join(tmp, "out")
            res = export_st(client, "", out_dir)
            self.assertFalse(res["ok"])
            self.assertEqual(res["stage"], "validate")
            self.assertIn("HMI_1", res["error"])
            self.assertFalse(os.path.exists(out_dir))
        self.assertEqual(len(client.calls), 1)

    def test_export_connection_error_cleans_partial_output(self):
        client, _ = build_fake(fail_export_node="main")
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = os.path.join(tmp, "out")
            res = export_st(client, "PLC_1", out_dir)
            self.assertFalse(res["ok"])
            self.assertEqual(res["stage"], "connection")
            self.assertFalse(os.path.exists(out_dir))
            self.assertEqual([x for x in os.listdir(tmp)], [])

    def test_export_skips_non_st_language(self):
        client, _ = build_fake(languages={"main": "lD"})
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = os.path.join(tmp, "out")
            res = export_st(client, "PLC_1", out_dir)
            self.assertTrue(res["ok"], res)
            paths = {o["path"] for o in res["objects"]}
            self.assertNotIn("PLC_1/编程/Grp/Main", paths)
            self.assertTrue(any("非 ST" in w or "Main" in w for w in res["warnings"]))
            self.assertFalse(os.path.exists(os.path.join(out_dir, "PLC_1/编程/Grp/Main")))

    def test_export_includes_prg_actions(self):
        prg = native_code("PROGRAM PRG_Sample\nVAR\n    xRun : BOOL;\nEND_VAR\n", "Act_Cyclic();\n",
                          "Program", "END_PROGRAM")
        act = "ACTION Act_Cyclic\nBody\nxRun := TRUE;\n\nEndBody\n" + META % ("PRG_Sample.Act_Cyclic", "Action", "END_ACTION")
        children = {
            "DEV1": [{"identity": "PROG", "name": "编程", "type": "Logic_ProgramManager"}],
            "PROG": [{"identity": "MOD_A", "name": "ModuleA", "type": "Logic_Folder"}],
            "MOD_A": [{"identity": "prg1", "name": "PRG_Sample", "type": "Logic_PRG"}],
            "prg1": [{"identity": "pa1", "name": "Act_Cyclic", "type": "Logic_POU_Action"}],
        }
        texts = {"prg1": prg, "pa1": act}
        client = FakeClient({
            (DEVICE, "GetAllDeviceInfos"): {"message": "成功", "data": [
                {"sDeviceId": "DEV1", "sName": "PLC_1", "iCategory": 1}]},
            (LOGIC, "GetLogicChildrenNodes"): lambda data: {
                "message": "成功", "data": children.get(data.get("parentNodeId"), [])},
            (LOGIC, "ExportSTSourceFile"): lambda data: {
                "message": "成功", "data": texts.get(data["nodeId"], "")},
            (LOGIC, "GetSTProgram"): lambda data: {"message": "成功", "data": {"language": "sT"}},
        })
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = os.path.join(tmp, "out")
            res = export_st(client, "PLC_1", out_dir)
            self.assertTrue(res["ok"], res)
            self.assertEqual(res["object_count"], 2)
            self.assertEqual(res["file_count"], 3)
            act_rel = "PLC_1/编程/ModuleA/PRG_Sample/PRG_Sample.Act_Cyclic.st"
            self.assertTrue(os.path.isfile(os.path.join(out_dir, act_rel)))
            self.assertFalse(os.path.exists(os.path.join(out_dir, "PLC_1/编程/ModuleA/PRG_Sample/PRG_Sample.Act_Cyclic.decl.st")))
            manifest = L.load_manifest(out_dir)
            act_entry = next(o for o in manifest["objects"] if o["name"] == "Act_Cyclic")
            self.assertEqual(act_entry["path"], "PLC_1/编程/ModuleA/PRG_Sample.Act_Cyclic")
            self.assertEqual(act_entry["action_header"], "ACTION Act_Cyclic")
            self.assertEqual(L.read_text(os.path.join(out_dir, act_rel)), "xRun := TRUE;\n")

    def test_export_without_program_manager_returns_validate_with_ifa_detail(self):
        client = FakeClient({
            (DEVICE, "GetAllDeviceInfos"): {"message": "成功", "data": [
                {"sDeviceId": "DEV2", "sName": "PLC_2", "iCategory": 1}]},
            (LOGIC, "GetLogicChildrenNodes"): {"code": 20005, "message": "查找节点失败!"},
        })
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = os.path.join(tmp, "out")
            res = export_st(client, "PLC_2", out_dir)
            self.assertFalse(res["ok"])
            self.assertEqual(res["stage"], "validate")
            self.assertIn("PLC_2", res["error"])
            self.assertIn("无 ST 可导出", res["error"])
            self.assertIn("20005", res["error"])
            self.assertFalse(os.path.exists(out_dir))


if __name__ == "__main__":
    unittest.main(verbosity=2)
