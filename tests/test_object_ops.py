import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from ifaeasy.tools_st import delete_object, rename_object, rename_variable
from tests.fake_client import FakeClient

LOGIC = "OpenApiLogic.v1.ILogicDeviceService"
DEVICE = "DeviceSystem.v1.IDeviceSystemService"

GVL = "VAR_GLOBAL\n    gCount : INT;\nEND_VAR\n(*{\"Version\":\"1.0.0.0\",\"Path\":\"G1\"}*)\nEND_VAR_GLOBAL"
MAIN = ("PROGRAM Main\nVAR\nEND_VAR\n\nBody\n"
        "gCount := gCount + 1;\n// gCount 注释\ns := 'gCount';\nobj.gCount := 1;\n"
        "\nEndBody\n(*{\"Version\":\"1.0.0.0\",\"Path\":\"Main\"}*)\nEND_PROGRAM")
FB1 = ("FUNCTION_BLOCK FB1\nVAR\n    iVal : INT;\nEND_VAR\n\nBody\n"
       "iVal := iVal + 1;\ngCount := 2;\n\nEndBody\n(*{\"Version\":\"1.0.0.0\",\"Path\":\"FB1\"}*)\nEND_FUNCTION_BLOCK")
M1 = ("METHOD PUBLIC M1\n\nBody\niVal := 1;\n\nEndBody\n(*{\"Version\":\"1.0.0.0\",\"Path\":\"FB1.M1\"}*)\nEND_METHOD")


def make_client():
    state = {"g1": GVL, "main": MAIN, "fb1": FB1, "m1": M1}
    fb_data = {"language": "sT", "type": "functionBlock",
               "body": "iVal := iVal + 1;\ngCount := 2;\n",
               "programUnit": {"identity": "fb1", "name": "FB1",
                               "variablesGroups": [{"type": "localVars", "variables": [
                                   {"name": "iVal", "type": "INT"}], "variablesCount": 1}]}}
    method_data = {"name": "M1", "identity": "m1", "parentIdentity": "fb1",
                   "language": "sT", "access": "mPublic", "body": "iVal := 1;\n"}
    gvl_data = {"identity": "g1", "name": "G1", "variablesGroups": [
        {"type": "globalVars", "variables": [{"name": "gCount", "type": "INT"}], "variablesCount": 1}]}
    action_data = {"identity": "a1", "parentIdentity": "fb1", "name": "A1", "language": "sT", "body": ""}
    enum_data = {"identity": "e1", "name": "E1", "type": 3, "enums": [{"name": "enum1"}]}

    def export(data):
        return {"message": "成功", "data": state.get(data["nodeId"], "")}

    def imp(data):
        state[data["nodeId"]] = data["stString"]
        return {"message": "成功", "data": True}

    def update_ok(data):
        return {"message": "成功", "data": True}

    children = {
        "DEV1": [{"identity": "PROG", "name": "编程", "type": "Logic_ProgramManager"}],
        "PROG": [
            {"identity": "main", "name": "Main", "type": "Logic_PRG"},
            {"identity": "fb1", "name": "FB1", "type": "Logic_FB"},
            {"identity": "g1", "name": "G1", "type": "Logic_GV"},
            {"identity": "e1", "name": "E1", "type": "Logic_Enum"},
        ],
        "fb1": [
            {"identity": "m1", "name": "M1", "type": "Logic_POU_Method"},
            {"identity": "a1", "name": "A1", "type": "Logic_POU_Action"},
        ],
    }
    handlers = {
        (DEVICE, "GetAllDeviceInfos"): {"message": "成功", "data": [
            {"sDeviceId": "DEV1", "sName": "PLC_1", "iCategory": 1}]},
        (LOGIC, "GetLogicChildrenNodes"): lambda data: {
            "message": "成功", "data": children.get(data.get("parentNodeId"), [])},
        (LOGIC, "ExportSTSourceFile"): export,
        (LOGIC, "ImportSTSourceFile"): imp,
        (LOGIC, "GetGlobalVarsTable"): lambda data: {"message": "成功", "data": gvl_data},
        (LOGIC, "UpdateGlobalVarsTable"): update_ok,
        (LOGIC, "GetSTProgram"): lambda data: {"message": "成功", "data": {
            "language": "sT", "type": "program", "body": "gCount := gCount + 1;\n",
            "programUnit": {"identity": "main", "name": "Main", "variablesGroups": []}}},
        (LOGIC, "GetSTFunctionBlock"): lambda data: {"message": "成功", "data": fb_data},
        (LOGIC, "UpdateSTFunctionBlock"): update_ok,
        (LOGIC, "GetSTMethod"): lambda data: {"message": "成功", "data": method_data},
        (LOGIC, "UpdateSTMethod"): lambda data: update_ok(data),
        (LOGIC, "GetSTAction"): lambda data: {"message": "成功", "data": action_data},
        (LOGIC, "UpdateSTAction"): update_ok,
        (LOGIC, "GetEnumType"): lambda data: {"message": "成功", "data": enum_data},
        (LOGIC, "UpdateEnumType"): update_ok,
        (LOGIC, "DeleteLogicNode"): update_ok,
    }
    return FakeClient(handlers), state


def calls(client, method):
    return [c for c in client.calls if c[1] == method]


class ObjectOpsTests(unittest.TestCase):
    def test_rename_object_method_action_fb_enum(self):
        client, _ = make_client()
        res = rename_object(client, "method", "M1", "M2", parent_name="FB1")
        self.assertTrue(res["ok"], res)
        upd = calls(client, "UpdateSTMethod")[0][2]
        self.assertEqual(upd["nodeId"], "m1")
        self.assertEqual(upd["method"]["name"], "M2")
        self.assertEqual(res["object"]["path"], "PLC_1/编程/FB1.M2")

        client, _ = make_client()
        res = rename_object(client, "action", "A1", "A2", parent_name="FB1")
        self.assertTrue(res["ok"], res)
        self.assertEqual(calls(client, "UpdateSTAction")[0][2]["action"]["name"], "A2")

        client, _ = make_client()
        res = rename_object(client, "fb", "FB1", "FB2")
        self.assertTrue(res["ok"], res)
        upd = calls(client, "UpdateSTFunctionBlock")[0][2]
        self.assertEqual(upd["sTFunctionBlock"]["programUnit"]["name"], "FB2")

        client, _ = make_client()
        res = rename_object(client, "enum", "E1", "E2")
        self.assertTrue(res["ok"], res)
        upd = calls(client, "UpdateEnumType")[0][2]
        self.assertEqual(upd["enumType"]["name"], "E2")

        client, _ = make_client()
        res = rename_object(client, "method", "M1", "M2")
        self.assertFalse(res["ok"])
        self.assertEqual(res["stage"], "validate")
        self.assertEqual(calls(client, "UpdateSTMethod"), [])

    def test_rename_global_variable_updates_references_skipping_comments_strings_members(self):
        client, state = make_client()
        res = rename_variable(client, "gCount", "gNew", "gvl", "G1")
        self.assertTrue(res["ok"], res)
        self.assertIn("gNew : INT;", state["g1"])
        self.assertIn("gNew := gNew + 1;", state["main"])
        self.assertIn("// gCount 注释", state["main"])
        self.assertIn("'gCount'", state["main"])
        self.assertIn("obj.gCount := 1;", state["main"])
        self.assertIn("gNew := 2;", state["fb1"])
        paths = set(res["updated"])
        self.assertEqual(paths, {"PLC_1/编程/G1", "PLC_1/编程/Main", "PLC_1/编程/FB1"})
        self.assertIn("iVal := 1;", state["m1"])  # method body had no gCount

    def test_rename_local_variable_in_fb_and_method(self):
        client, state = make_client()
        res = rename_variable(client, "iVal", "iNew", "function_block", "FB1")
        self.assertTrue(res["ok"], res)
        self.assertIn("iNew : INT;", state["fb1"])
        self.assertIn("iNew := iNew + 1;", state["fb1"])
        upd = calls(client, "UpdateSTMethod")[0][2]
        self.assertEqual(upd["nodeId"], "m1")
        self.assertEqual(upd["method"]["body"], "iNew := 1;\n")
        self.assertIn("PLC_1/编程/FB1.M1", res["updated"])

    def test_rename_variable_validation(self):
        client, _ = make_client()
        res = rename_variable(client, "nope", "x", "gvl", "G1")
        self.assertFalse(res["ok"])
        self.assertEqual(res["stage"], "validate")
        res = rename_variable(client, "gCount", "gNew", "action", "A1", parent_name="FB1")
        self.assertFalse(res["ok"])
        res = rename_variable(client, "gCount", "gCount", "gvl", "G1")
        self.assertFalse(res["ok"])

    def test_delete_fb_requires_recursive_and_deletes_members_first(self):
        client, _ = make_client()
        res = delete_object(client, "function_block", "FB1")
        self.assertFalse(res["ok"])
        self.assertEqual(res["stage"], "validate")
        self.assertIn("M1", res["error"])
        self.assertEqual(calls(client, "DeleteLogicNode"), [])

        client, _ = make_client()
        res = delete_object(client, "fb", "FB1", recursive=True)
        self.assertTrue(res["ok"], res)
        deleted_ids = [c[2]["nodeId"] for c in calls(client, "DeleteLogicNode")]
        self.assertEqual(deleted_ids, ["m1", "a1", "fb1"])
        self.assertEqual([d["node_id"] for d in res["deleted"]], ["m1", "a1", "fb1"])

    def test_delete_method_and_program(self):
        client, _ = make_client()
        res = delete_object(client, "method", "M1", parent_name="FB1")
        self.assertTrue(res["ok"], res)
        self.assertEqual(calls(client, "DeleteLogicNode")[0][2]["nodeId"], "m1")

        client, _ = make_client()
        res = delete_object(client, "program", "Main")
        self.assertTrue(res["ok"], res)
        self.assertEqual(calls(client, "DeleteLogicNode")[0][2]["nodeId"], "main")

    def test_prg_action_rename_variable_and_delete(self):
        prg = ("PROGRAM PRG_Sample\nVAR\n    iStep : INT;\nEND_VAR\n\nBody\n"
               "iStep := iStep + 1;\ngCount := 1;\n\nEndBody\n"
               "(*{\"Version\":\"1.0.0.0\",\"Path\":\"PRG_Sample\"}*)\nEND_PROGRAM")
        prg_act = ("ACTION Act_Cyclic\nBody\niStep := 2;\ngCount := 3;\n\nEndBody\n"
                   "(*{\"Version\":\"1.0.0.0\",\"Path\":\"PRG_Sample.Act_Cyclic\"}*)\nEND_ACTION")
        state = {"g1": GVL, "prg1": prg, "pa1": prg_act}
        children = {
            "DEV1": [{"identity": "PROG", "name": "编程", "type": "Logic_ProgramManager"}],
            "PROG": [
                {"identity": "f_mod", "name": "ModuleA", "type": "Logic_Folder"},
                {"identity": "g1", "name": "G1", "type": "Logic_GV"},
            ],
            "f_mod": [{"identity": "prg1", "name": "PRG_Sample", "type": "Logic_PRG"}],
            "prg1": [{"identity": "pa1", "name": "Act_Cyclic", "type": "Logic_POU_Action"}],
        }
        client = FakeClient({
            (DEVICE, "GetAllDeviceInfos"): {"message": "成功", "data": [
                {"sDeviceId": "DEV1", "sName": "PLC_1", "iCategory": 1}]},
            (LOGIC, "GetLogicChildrenNodes"): lambda data: {
                "message": "成功", "data": children.get(data.get("parentNodeId"), [])},
            (LOGIC, "ExportSTSourceFile"): lambda data: {"message": "成功", "data": state[data["nodeId"]]},
            (LOGIC, "ImportSTSourceFile"): lambda data: (
                state.__setitem__(data["nodeId"], data["stString"]) or {"message": "成功", "data": True}),
            (LOGIC, "GetGlobalVarsTable"): lambda data: {"message": "成功", "data": {
                "identity": "g1", "name": "G1", "variablesGroups": [
                    {"type": "globalVars", "variables": [{"name": "gCount", "type": "INT"}], "variablesCount": 1}]}},
            (LOGIC, "GetSTProgram"): lambda data: {"message": "成功", "data": {
                "language": "sT", "type": "program", "body": "",
                "programUnit": {"identity": "prg1", "name": "PRG_Sample", "variablesGroups": [
                    {"type": "localVars", "variables": [{"name": "iStep", "type": "INT"}], "variablesCount": 1}]}}},
            (LOGIC, "GetSTAction"): lambda data: {"message": "成功", "data": {
                "identity": "pa1", "parentIdentity": "prg1", "name": "Act_Cyclic", "language": "sT", "body": ""}},
            (LOGIC, "UpdateSTAction"): lambda data: {"message": "成功", "data": True},
            (LOGIC, "DeleteLogicNode"): lambda data: {"message": "成功", "data": True},
        })

        # Rename PRG Action
        res = rename_object(client, "action", "Act_Cyclic", "Act_Main", parent_name="PRG_Sample")
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["object"]["path"], "PLC_1/编程/ModuleA/PRG_Sample.Act_Main")

        # Rename PRG local variable updates PRG Action too
        res = rename_variable(client, "iStep", "iState", "program", "PRG_Sample")
        self.assertTrue(res["ok"], res)
        self.assertIn("iState := 2;", state["pa1"])
        self.assertIn("PLC_1/编程/ModuleA/PRG_Sample.Act_Cyclic", res["updated"])

        # Rename GVL variable updates PRG Action too
        res = rename_variable(client, "gCount", "gTotal", "gvl", "G1")
        self.assertTrue(res["ok"], res)
        self.assertIn("gTotal := 3;", state["pa1"])
        self.assertIn("PLC_1/编程/ModuleA/PRG_Sample.Act_Cyclic", res["updated"])

        # Delete PRG with Action requires recursive=True
        res = delete_object(client, "program", "PRG_Sample")
        self.assertFalse(res["ok"])
        self.assertEqual(res["stage"], "validate")
        self.assertIn("Act_Cyclic", res["error"])

        res = delete_object(client, "program", "PRG_Sample", recursive=True)
        self.assertTrue(res["ok"], res)
        self.assertEqual([d["node_id"] for d in res["deleted"]], ["pa1", "prg1"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
