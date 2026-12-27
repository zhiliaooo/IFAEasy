import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from ifaeasy import st_layout as L
from ifaeasy.tools_st import ST_TOOL_SPECS, apply_st, create_object, export_st
from tests.fake_client import FakeClient

LOGIC = "OpenApiLogic.v1.ILogicDeviceService"
EXT = "OpenApiLogic.Extension.v1.ILogicDeviceExtentionService"
DEVICE = "DeviceSystem.v1.IDeviceSystemService"


def make_client(fail_create=False):
    def ext_create(data):
        if fail_create:
            return {"message": "创建失败", "data": None}
        if "pouName" in data:
            return {"data": {"plcName": "PLC_1", "pouType": "Program", "pouName": data["pouName"], "objGuid": "id-" + data["pouName"]}}
        return {"message": "成功", "data": {"plcName": "PLC_1", "dutName": data["dutName"], "objGuid": "id-" + data["dutName"]}}

    def logic_call(method_name, node_id):
        def handler(data):
            if fail_create:
                return {"message": "创建失败", "data": None}
            return {"message": "成功", "data": node_id}
        return handler

    handlers = {
        (DEVICE, "GetAllDeviceInfos"): {"message": "成功", "data": [
            {"sDeviceId": "DEV1", "sName": "PLC_1", "iCategory": 1}]},
        (LOGIC, "GetLogicChildrenNodes"): lambda data: {
            "message": "成功",
            "data": ([{"identity": "PROG", "name": "编程", "type": "Logic_ProgramManager"}]
                     if data.get("parentNodeId") == "DEV1" else
                     [{"identity": "fb1", "name": "FB_Probe2", "type": "Logic_FB"}])},
        (EXT, "CreateSTPOUByName"): ext_create,
        (EXT, "CreateDUTByName"): ext_create,
        (LOGIC, "CreateSTFunction"): logic_call("CreateSTFunction", "id-fc"),
        (LOGIC, "CreateSTMethod"): logic_call("CreateSTMethod", "id-method"),
        (LOGIC, "CreateSTAction"): logic_call("CreateSTAction", "id-action"),
        (LOGIC, "CreateGlobalVarsTable"): logic_call("CreateGlobalVarsTable", "id-gvl"),
    }
    return FakeClient(handlers)


class CreateObjectTests(unittest.TestCase):
    def test_spec_registered(self):
        names = {s["name"] for s in ST_TOOL_SPECS}
        self.assertIn("ifaeasy_create_object", names)

    def test_create_program_fb_duts_and_gvl(self):
        client = make_client()
        res = create_object(client, "program", "NewPrg")
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["object"]["node_id"], "id-NewPrg")
        self.assertEqual(res["object"]["type"], "program")
        pou_calls = [c for c in client.calls if c[1] == "CreateSTPOUByName"]
        self.assertEqual(len(pou_calls), 1)
        self.assertEqual(pou_calls[0][2], {"plcName": "PLC_1", "pouType": "program", "pouName": "NewPrg"})

        res = create_object(client, "fb", "NewFb")
        self.assertTrue(res["ok"], res)
        self.assertEqual(client.calls[-1][2]["pouType"], "FB")

        for otype, dut_type in (("enum", "Enum"), ("struct", "Struct"), ("union", "Union"), ("alias", "Alias")):
            client = make_client()
            res = create_object(client, otype, "DUT_" + otype)
            self.assertTrue(res["ok"], res)
            self.assertEqual(res["object"]["node_id"], "id-DUT_" + otype)
            dut_calls = [c for c in client.calls if c[1] == "CreateDUTByName"]
            self.assertEqual(len(dut_calls), 1)
            self.assertEqual(dut_calls[0][2]["dutType"], dut_type)
            self.assertFalse(dut_calls[0][2]["isAddMCPower"])

        client = make_client()
        res = create_object(client, "gvl", "NewGvl")
        self.assertTrue(res["ok"], res)
        gvl_calls = [c for c in client.calls if c[1] == "CreateGlobalVarsTable"]
        self.assertEqual(len(gvl_calls), 1)
        self.assertEqual(gvl_calls[0][2]["parentNodeId"], "PROG")
        self.assertEqual(gvl_calls[0][2]["globalVarsTable"]["name"], "NewGvl")
        self.assertEqual(res["object"]["path"], "PLC_1/编程/NewGvl")

    def test_create_function_defaults_and_overrides(self):
        client = make_client()
        res = create_object(client, "function", "NewFc")
        self.assertTrue(res["ok"], res)
        fc_calls = [c for c in client.calls if c[1] == "CreateSTFunction"]
        payload = fc_calls[0][2]["sTFunction"]
        self.assertEqual(payload["returnType"], "INT")
        self.assertEqual(payload["body"], "NewFc := 0;\n")
        self.assertEqual(payload["programUnit"]["name"], "NewFc")
        self.assertEqual(payload["language"], "sT")
        self.assertEqual(payload["type"], "function")
        self.assertEqual(res["object"]["node_id"], "id-fc")

        client = make_client()
        res = create_object(client, "fc", "Fc2", return_type="REAL", body="Fc2 := 1.0;\n")
        self.assertTrue(res["ok"], res)
        payload = [c for c in client.calls if c[1] == "CreateSTFunction"][0][2]["sTFunction"]
        self.assertEqual(payload["returnType"], "REAL")
        self.assertEqual(payload["body"], "Fc2 := 1.0;\n")

    def test_create_method_and_action_requires_parent_fb(self):
        client = make_client()
        res = create_object(client, "method", "M1", parent_name="FB_Probe2")
        self.assertTrue(res["ok"], res)
        method_call = next(c for c in client.calls if c[1] == "CreateSTMethod")
        self.assertEqual(method_call[2]["parentId"], "fb1")
        self.assertEqual(method_call[2]["method"]["name"], "M1")
        self.assertEqual(method_call[2]["method"]["parentIdentity"], "fb1")
        self.assertEqual(method_call[2]["method"]["language"], "sT")
        self.assertEqual(method_call[2]["method"]["access"], "mPublic")
        self.assertEqual(res["object"]["path"], "PLC_1/编程/FB_Probe2.M1")

        client = make_client()
        res = create_object(client, "action", "A1", parent_name="FB_Probe2", body="x := 1;\n")
        self.assertTrue(res["ok"], res)
        action_call = next(c for c in client.calls if c[1] == "CreateSTAction")
        self.assertEqual(action_call[2]["parentId"], "fb1")
        self.assertEqual(action_call[2]["action"]["name"], "A1")
        self.assertEqual(action_call[2]["action"]["body"], "x := 1;\n")
        self.assertEqual(res["object"]["path"], "PLC_1/编程/FB_Probe2.A1")

        client = make_client()
        res = create_object(client, "method", "M2")
        self.assertFalse(res["ok"])
        self.assertEqual(res["stage"], "validate")
        self.assertEqual([c for c in client.calls if c[1] == "CreateSTMethod"], [])

        res = create_object(client, "method", "M3", parent_name="NoSuchFB")
        self.assertFalse(res["ok"])
        self.assertEqual(res["stage"], "validate")
        self.assertIn("FB_Probe2", res["error"])

    def test_create_validation_unknown_type_and_bad_name(self):
        client = make_client()
        res = create_object(client, "bogus", "X")
        self.assertFalse(res["ok"])
        self.assertEqual(res["stage"], "validate")
        res = create_object(client, "program", "bad/name")
        self.assertFalse(res["ok"])
        self.assertEqual(res["stage"], "validate")
        self.assertEqual(client.calls, [])

    def test_create_failure_returns_create_stage(self):
        client = make_client(fail_create=True)
        res = create_object(client, "program", "X")
        self.assertFalse(res["ok"])
        self.assertEqual(res["stage"], "create")

    def test_create_in_nested_folder_and_auto_create_folder(self):
        children = {
            "DEV1": [{"identity": "PROG", "name": "编程", "type": "Logic_ProgramManager"}],
            "PROG": [{"identity": "f_mod", "name": "ModuleA", "type": "Logic_Folder"}],
            "f_mod": [{"identity": "f_fb", "name": "FB", "type": "Logic_Folder"}],
            "f_fb": [],
        }
        created_groups = []

        def create_group(data):
            gid = "g-%d" % (len(created_groups) + 1)
            created_groups.append(data)
            children.setdefault(data["parentNodeId"], []).append(
                {"identity": gid, "name": data["groupName"], "type": "Logic_Folder"})
            children[gid] = []
            return {"message": "成功", "data": gid}

        client = FakeClient({
            (DEVICE, "GetAllDeviceInfos"): {"message": "成功", "data": [
                {"sDeviceId": "DEV1", "sName": "PLC_1", "iCategory": 1}]},
            (LOGIC, "GetLogicChildrenNodes"): lambda data: {
                "message": "成功", "data": list(children.get(data.get("parentNodeId"), []))},
            (LOGIC, "CreateSTFunctionBlock"): lambda data: {"message": "成功", "data": "id-sample-fb"},
            (LOGIC, "CreateSTProgram"): lambda data: {"message": "成功", "data": "id-sub-prg"},
            (LOGIC, "CreateStructType"): lambda data: {"message": "成功", "data": "id-sub-st"},
            (LOGIC, "CreateProgramGroup"): create_group,
        })

        res = create_object(client, "function_block", "FB_Sample",
                            folder=r"ModuleA\FB")
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["object"]["node_id"], "id-sample-fb")
        self.assertEqual(res["object"]["parent_id"], "f_fb")
        self.assertEqual(res["object"]["path"], "PLC_1/编程/ModuleA/FB/FB_Sample")
        fb_call = next(c for c in client.calls if c[1] == "CreateSTFunctionBlock")
        self.assertEqual(fb_call[2]["parentNodeId"], "f_fb")
        self.assertEqual(fb_call[2]["sTFunctionBlock"]["programUnit"]["name"], "FB_Sample")

        # Missing folder rejected unless create_folder=True
        res = create_object(client, "program", "PRG_Sub", folder="ModuleA/PRG")
        self.assertFalse(res["ok"])
        self.assertEqual(res["stage"], "validate")
        self.assertIn("FB", res["error"])

        # Auto-create folder path when create_folder=True
        res = create_object(client, "program", "PRG_Sub", folder="ModuleA/PRG/Sub",
                            create_folder=True, body="// init\n")
        self.assertTrue(res["ok"], res)
        self.assertEqual(len(created_groups), 2)
        self.assertEqual([g["groupName"] for g in created_groups], ["PRG", "Sub"])
        prg_call = next(c for c in client.calls if c[1] == "CreateSTProgram")
        self.assertEqual(prg_call[2]["parentNodeId"], "g-2")
        self.assertEqual(prg_call[2]["sTFunction"]["body"], "// init\n")
        self.assertEqual(res["object"]["path"], "PLC_1/编程/ModuleA/PRG/Sub/PRG_Sub")

        # DUT in nested folder uses LOGIC CreateStructType with parentNodeId
        res = create_object(client, "struct", "ST_Sample", folder="PLC_1/编程/ModuleA/FB")
        self.assertTrue(res["ok"], res)
        st_call = next(c for c in client.calls if c[1] == "CreateStructType")
        self.assertEqual(st_call[2]["parentNodeId"], "f_fb")
        self.assertEqual(st_call[2]["structType"]["name"], "ST_Sample")

        # Standalone folder creation
        res = create_object(client, "folder", "DUT", folder="ModuleA")
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["object"]["path"], "PLC_1/编程/ModuleA/DUT")

    def test_create_method_and_action_in_nested_fb_and_prg(self):
        children = {
            "DEV1": [{"identity": "PROG", "name": "编程", "type": "Logic_ProgramManager"}],
            "PROG": [{"identity": "f_mod", "name": "ModuleA", "type": "Logic_Folder"}],
            "f_mod": [
                {"identity": "f_fb", "name": "FB", "type": "Logic_Folder"},
                {"identity": "prg_sample", "name": "PRG_Sample", "type": "Logic_PRG"},
            ],
            "f_fb": [{"identity": "fb_sample", "name": "FB_Sample", "type": "Logic_FB"}],
        }
        client = FakeClient({
            (DEVICE, "GetAllDeviceInfos"): {"message": "成功", "data": [
                {"sDeviceId": "DEV1", "sName": "PLC_1", "iCategory": 1}]},
            (LOGIC, "GetLogicChildrenNodes"): lambda data: {
                "message": "成功", "data": children.get(data.get("parentNodeId"), [])},
            (LOGIC, "CreateSTMethod"): lambda data: {"message": "成功", "data": "id-m-priv"},
            (LOGIC, "CreateSTAction"): lambda data: {"message": "成功", "data": "id-act"},
            (LOGIC, "CreateSTFunctionBlock"): lambda data: {"message": "成功", "data": "id-fb-by-pid"},
        })

        # Private BOOL method on nested FB
        res = create_object(client, "method", "M_Calc", parent_name="FB_Sample",
                            access="PRIVATE", return_type="BOOL", body="M_Calc := TRUE;\n")
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["object"]["path"], "PLC_1/编程/ModuleA/FB/FB_Sample.M_Calc")
        self.assertEqual(res["object"]["access"], "mPrivate")
        self.assertEqual(res["object"]["return_type"], "BOOL")
        m_call = next(c for c in client.calls if c[1] == "CreateSTMethod")
        self.assertEqual(m_call[2]["parentId"], "fb_sample")
        self.assertEqual(m_call[2]["method"]["access"], "mPrivate")
        self.assertEqual(m_call[2]["method"]["returnType"], "BOOL")
        self.assertEqual(m_call[2]["method"]["ReturnChoiceType"], "BOOL")

        # Action on nested PRG
        res = create_object(client, "action", "Act_Cyclic", parent_name="PRG_Sample")
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["object"]["path"], "PLC_1/编程/ModuleA/PRG_Sample.Act_Cyclic")
        a_call = next(c for c in client.calls if c[1] == "CreateSTAction")
        self.assertEqual(a_call[2]["parentId"], "prg_sample")

        # Method on PRG rejected
        res = create_object(client, "method", "M_Bad", parent_name="PRG_Sample")
        self.assertFalse(res["ok"])
        self.assertEqual(res["stage"], "validate")

        # Invalid access rejected
        res = create_object(client, "method", "M_Bad2", parent_name="FB_Sample", access="SUPER")
        self.assertFalse(res["ok"])
        self.assertEqual(res["stage"], "validate")

        # Direct parent_id works without folder lookup
        res = create_object(client, "fb", "FB_Direct", parent_id="f_fb")
        self.assertTrue(res["ok"], res)
        fb_call = next(c for c in client.calls if c[1] == "CreateSTFunctionBlock")
        self.assertEqual(fb_call[2]["parentNodeId"], "f_fb")

        # Mutual exclusion between folder and parent_id
        res = create_object(client, "fb", "FB_Both", folder="ModuleA/FB", parent_id="f_fb")
        self.assertFalse(res["ok"])
        self.assertEqual(res["stage"], "validate")

    def test_create_object_out_dir_incremental_sync_and_apply(self):
        meta = '\n(*{"Version":"1.0.0.0","Path":"%s","ObjectType":"%s"}*)\n%s'
        state = {
            "main": "PROGRAM Main\nVAR\nEND_VAR\n\nBody\n\nEndBody\n" + meta % ("Main", "Program", "END_PROGRAM"),
        }
        children = {
            "DEV1": [{"identity": "PROG", "name": "编程", "type": "Logic_ProgramManager"}],
            "PROG": [
                {"identity": "main", "name": "Main", "type": "Logic_PRG"},
                {"identity": "f_mod", "name": "ModuleA", "type": "Logic_Folder"},
            ],
            "f_mod": [],
        }

        def create_fb(data):
            nid = "fb_new"
            children["f_mod"].append({"identity": nid, "name": "FB_Demo", "type": "Logic_FB"})
            children[nid] = []
            state[nid] = ("FUNCTION_BLOCK FB_Demo\nVAR\nEND_VAR\n\nBody\n\nEndBody\n"
                          + meta % ("FB_Demo", "FunctionBlock", "END_FUNCTION_BLOCK"))
            return {"message": "成功", "data": nid}

        client = FakeClient({
            (DEVICE, "GetAllDeviceInfos"): {"message": "成功", "data": [
                {"sDeviceId": "DEV1", "sName": "PLC_1", "iCategory": 1}]},
            (LOGIC, "GetLogicChildrenNodes"): lambda data: {
                "message": "成功", "data": list(children.get(data.get("parentNodeId"), []))},
            (LOGIC, "GetSTProgram"): lambda data: {"message": "成功", "data": {"language": "sT"}},
            (LOGIC, "ExportSTSourceFile"): lambda data: {"message": "成功", "data": state[data["nodeId"]]},
            (LOGIC, "ImportSTSourceFile"): lambda data: (
                state.__setitem__(data["nodeId"], data["stString"]) or {"message": "成功", "data": True}),
            (LOGIC, "CreateSTFunctionBlock"): create_fb,
            (DEVICE, "Compile"): lambda data: {"message": "成功", "data": True},
            (DEVICE, "GetCompileInfo"): lambda data: {"message": "成功", "data": [
                {"type": "INFO", "name": "PLC_1", "info": "构建完成——0 错误，0 警告。", "dateTime": "t"}]},
            ("Project.v1.IProjectService", "Save"): lambda data: {"message": "成功", "data": {}},
        })

        with tempfile.TemporaryDirectory() as tmp:
            out_dir = os.path.join(tmp, "exp")
            exp = export_st(client, "PLC_1", out_dir)
            self.assertTrue(exp["ok"], exp)

            cr = create_object(client, "fb", "FB_Demo", folder="ModuleA", out_dir=out_dir)
            self.assertTrue(cr["ok"], cr)
            self.assertIn("synced_files", cr)
            impl_rel = "PLC_1/编程/ModuleA/FB_Demo/FB_Demo.st"
            self.assertEqual(cr["synced_files"]["impl"], impl_rel)
            L.write_text(os.path.join(out_dir, impl_rel), "// edited new fb\n")

            ap = apply_st(client, out_dir)
            self.assertTrue(ap["ok"], ap)
            self.assertEqual(ap["stage"], "saved")
            self.assertIn("// edited new fb", state["fb_new"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
