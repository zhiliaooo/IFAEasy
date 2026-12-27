import json
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from ifaeasy import diagnostics, tools_basic as basic
from tests.fake_client import FakeClient

EXPECTED_NAMES = {
    "ifaeasy_health", "ifaeasy_prepare", "ifaeasy_restart", "ifaeasy_project_open",
    "ifaeasy_project_save", "ifaeasy_project_close", "ifaeasy_project_create",
    "ifaeasy_device_list", "ifaeasy_view_tree", "ifaeasy_logic_tree", "ifaeasy_compile",
    "ifaeasy_messages", "ifaeasy_feedback", "ifaeasy_call", "ifaeasy_schema",
}


def _payload(result):
    return json.loads(result["content"][0]["text"])


class BasicToolsTests(unittest.TestCase):
    def test_specs_exact_names(self):
        names = {s["name"] for s in basic.BASIC_TOOL_SPECS}
        self.assertEqual(names, EXPECTED_NAMES)
        for spec in basic.BASIC_TOOL_SPECS:
            self.assertIn("description", spec)
            self.assertIn("inputSchema", spec)

    def test_logic_tree_root_uses_device_id_as_parent(self):
        client = FakeClient({
            ("OpenApiLogic.v1.ILogicDeviceService", "GetLogicDeviceIdByName"): {"data": "DEV1"},
            ("OpenApiLogic.v1.ILogicDeviceService", "GetLogicChildrenNodes"):
                {"message": "成功", "data": [{"identity": "N1", "name": "Main"}]},
        })
        res = basic.handle_basic_tool("ifaeasy_logic_tree", {"device_name": "PLC_1"}, client)
        self.assertFalse(res["isError"])
        self.assertEqual(client.calls[1][2], {"deviceId": "DEV1", "parentNodeId": "DEV1"})
        data = _payload(res)
        self.assertEqual(len(data["children"]), 1)
        self.assertEqual(data["message"], "成功")
        self.assertNotIn("code", data)

    def test_logic_tree_exposes_nonzero_error_code_and_message(self):
        client = FakeClient({
            ("OpenApiLogic.v1.ILogicDeviceService", "GetLogicDeviceIdByName"): {"data": "DEV2"},
            ("OpenApiLogic.v1.ILogicDeviceService", "GetLogicChildrenNodes"):
                {"code": 20005, "message": "查找节点失败!"},
        })
        res = basic.handle_basic_tool("ifaeasy_logic_tree", {"device_name": "PLC_2"}, client)
        self.assertFalse(res["isError"])
        data = _payload(res)
        self.assertEqual(data["children"], [])
        self.assertEqual(data["code"], 20005)
        self.assertEqual(data["message"], "查找节点失败!")

    def test_compile_resolves_name_to_guid(self):
        client = FakeClient({
            ("OpenApiLogic.v1.ILogicDeviceService", "GetLogicDeviceIdByName"): {"data": "DEV1"},
            ("DeviceSystem.v1.IDeviceSystemService", "Compile"): {"message": "成功", "data": True},
            ("DeviceSystem.v1.IDeviceSystemService", "GetCompileInfo"): {"message": "成功", "data": [
                {"type": "WARNING", "name": "Main", "info": "w1", "dateTime": "t"},
                {"type": "INFO", "name": "PLC_1", "info": "构建完成——0 错误，1 警告。", "dateTime": "t"},
            ]},
        })
        res = basic.handle_basic_tool("ifaeasy_compile", {"device_id": "PLC_1"}, client)
        self.assertFalse(res["isError"])
        self.assertEqual(client.calls[1][2], {"deviceId": "DEV1"})
        data = _payload(res)
        self.assertTrue(data["ok"])
        self.assertTrue(data["waited"])
        self.assertEqual(data["error_count"], 0)
        self.assertEqual(data["warning_count"], 1)
        self.assertEqual(data["summary"], "构建完成——0 错误，1 警告。")

    def test_compile_wait_false_returns_immediately(self):
        client = FakeClient({
            ("OpenApiLogic.v1.ILogicDeviceService", "GetLogicDeviceIdByName"): {"data": "DEV1"},
            ("DeviceSystem.v1.IDeviceSystemService", "Compile"): {"message": "成功", "data": True},
        })
        res = basic.handle_basic_tool("ifaeasy_compile", {"device_id": "PLC_1", "wait": False}, client)
        self.assertFalse(res["isError"])
        data = _payload(res)
        self.assertFalse(data["waited"])
        self.assertEqual([c[1] for c in client.calls], ["GetLogicDeviceIdByName", "Compile"])

    def test_compile_multi_plc_requires_device_id(self):
        client = FakeClient({
            ("OpenApiLogic.v1.ILogicDeviceService", "GetAllLogicDevices"): {"data": [
                {"identity": "D1", "name": "PLC_1"}, {"identity": "D2", "name": "PLC_2"}]},
        })
        with self.assertRaises(ValueError) as ctx:
            basic.handle_basic_tool("ifaeasy_compile", {}, client)
        self.assertIn("PLC_1", str(ctx.exception))
        self.assertIn("PLC_2", str(ctx.exception))

    def test_messages_uses_compile_info_without_device(self):
        client = FakeClient({
            ("DeviceSystem.v1.IDeviceSystemService", "GetCompileInfo"):
                {"message": "成功", "data": [
                    {"type": "WARNING", "name": "Main", "info": "w1"},
                    {"type": "INFO", "info": "构建完成——0 错误，1 警告。"},
                ]},
        })
        res = basic.handle_basic_tool("ifaeasy_messages", {"device_id": "PLC_1"}, client)
        self.assertFalse(res["isError"])
        self.assertEqual(client.calls[0][2], {})
        data = _payload(res)
        self.assertEqual(data["messages"][1]["info"], "构建完成——0 错误，1 警告。")
        self.assertEqual(data["summary"], "构建完成——0 错误，1 警告。")
        self.assertEqual(data["error_count"], 0)
        self.assertEqual(data["warning_count"], 1)

    def test_feedback_returns_recent_log(self):
        with tempfile.TemporaryDirectory() as tmp:
            log_path = os.path.join(tmp, "ifaeasy.log")
            with open(log_path, "w", encoding="utf-8") as f:
                f.write("hello-log-marker\n")
            with mock.patch.object(diagnostics, "LOG_FILE", log_path):
                res = basic.handle_basic_tool("ifaeasy_feedback", {}, FakeClient({}))
            self.assertFalse(res["isError"])
            self.assertIn("hello-log-marker", _payload(res)["log"])

    def test_call_forwards_raw_request(self):
        client = FakeClient({
            ("Some.Service", "SomeMethod"): {"message": "成功", "data": {"x": 1}},
        })
        res = basic.handle_basic_tool("ifaeasy_call", {
            "service": "Some.Service", "method": "SomeMethod", "request": {"a": 1},
        }, client)
        self.assertFalse(res["isError"])
        self.assertEqual(client.calls[0][0:3], ("Some.Service", "SomeMethod", {"a": 1}))
        self.assertEqual(_payload(res)["response"]["data"], {"x": 1})

    def test_schema_delegates_to_describe(self):
        client = FakeClient({})
        res = basic.handle_basic_tool("ifaeasy_schema", {"service": "S", "method": "M"}, client)
        self.assertFalse(res["isError"])
        self.assertTrue(_payload(res)["described"])

    def test_health_degrades_without_connection(self):
        class BadClient:
            def call(self, *a, **k):
                raise RuntimeError("no connection")

        res = basic.handle_basic_tool("ifaeasy_health", {}, BadClient())
        self.assertFalse(res["isError"])
        data = _payload(res)
        self.assertIsNone(data["project_active"])
        self.assertIn("no connection", data["last_error"])

    def test_unknown_name_returns_none(self):
        self.assertIsNone(basic.handle_basic_tool("nope", {}, FakeClient({})))

    def test_view_tree_forwards_device_and_parent(self):
        client = FakeClient({
            ("OpenApiView.v1.IViewDeviceProtoService", "GetViewDeviceIdByName"):
                {"message": "成功", "data": "VIEW1"},
            ("OpenApiView.v1.IViewDeviceProtoService", "GetViewChildrenNodes"):
                {"message": "成功", "data": [{"name": "Screen1"}]},
        })
        res = basic.handle_basic_tool("ifaeasy_view_tree", {"device_name": "HMI_1"}, client)
        self.assertFalse(res["isError"])
        self.assertEqual(client.calls[1][2], {"1": "VIEW1", "2": ""})
        self.assertEqual(_payload(res)["children"][0]["name"], "Screen1")

    def test_health_with_no_active_project_is_false_not_none(self):
        client = FakeClient({
            ("Project.v1.IProjectService", "HasActiveProject"): {"message": "成功"},
        })
        res = basic.handle_basic_tool("ifaeasy_health", {}, client)
        data = _payload(res)
        self.assertIs(data["project_active"], False)
        self.assertEqual(data["last_error"], "")
        self.assertIn("ifaeasy_project_open", data["hint"])

    def test_prepare_skips_restart_when_already_ready_and_supports_project_path(self):
        client = FakeClient({
            ("Project.v1.IProjectService", "HasActiveProject"): [
                {"message": "成功", "data": False},
                {"message": "成功", "data": True},
            ],
            ("Project.v1.IProjectService", "Open"): {"message": "成功", "data": True},
        })
        with mock.patch.object(basic.discovery, "ensure_openapi_enabled",
                               return_value={"status": "already-enabled"}), \
             mock.patch.object(basic.discovery, "proc_exists", return_value=True), \
             mock.patch.object(basic.discovery, "restart_ide") as m_restart:
            res = basic.handle_basic_tool("ifaeasy_prepare", {"project_path": r"C:\demo\a.fasln"}, client)
        self.assertFalse(res["isError"])
        m_restart.assert_not_called()
        data = _payload(res)
        self.assertFalse(data["restarted"])
        self.assertTrue(data["health"]["project_active"])
        self.assertEqual(data["hint"], "")
        self.assertTrue(data["project_open"]["data"])

    def test_prepare_restarts_when_config_patched_and_hints_when_no_project(self):
        client = FakeClient({
            ("Project.v1.IProjectService", "HasActiveProject"): {"message": "成功", "data": False},
        })
        with mock.patch.object(basic.discovery, "ensure_openapi_enabled",
                               return_value={"status": "patched"}), \
             mock.patch.object(basic.discovery, "proc_exists", return_value=True), \
             mock.patch.object(basic.discovery, "restart_ide") as m_restart, \
             mock.patch.object(basic.grpc_client, "reset_client") as m_reset, \
             mock.patch.object(basic.grpc_client, "get_client", return_value=client):
            res = basic.handle_basic_tool("ifaeasy_prepare", {}, None)
        self.assertFalse(res["isError"])
        m_reset.assert_called_once()
        m_restart.assert_called_once()
        data = _payload(res)
        self.assertTrue(data["restarted"])
        self.assertIs(data["health"]["project_active"], False)
        self.assertIn("ifaeasy_project_open", data["hint"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
