import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from ifaeasy.tools_st import ST_TOOL_SPECS, create_object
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


if __name__ == "__main__":
    unittest.main(verbosity=2)
