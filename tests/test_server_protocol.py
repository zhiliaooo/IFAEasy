import json
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from ifaeasy import diagnostics, grpc_client, server
from tests.fake_client import FakeClient

OLD_NAMES = {"ifa_health", "ifa_prepare", "ifa_compile", "ifa_call", "ifa_feedback"}
FORBIDDEN = ["小文老师", "发给作者", "作者会据此", "反馈报告", "ifa-feedback"]


class ServerProtocolTests(unittest.TestCase):
    def test_initialize_reports_brand(self):
        resp = server.handle_request({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
        self.assertEqual(resp["result"]["serverInfo"], {"name": "IFAEasy", "version": "0.1.8"})

    def test_tools_list_contains_basic_and_no_old_names(self):
        resp = server.handle_request({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
        names = {t["name"] for t in resp["result"]["tools"]}
        self.assertEqual(len(names), 33)
        self.assertTrue(all(n.startswith("ifaeasy_") for n in names))
        self.assertFalse(names & OLD_NAMES)
        for n in ("ifaeasy_feedback", "ifaeasy_view_tree", "ifaeasy_export_st", "ifaeasy_apply_st",
                  "ifaeasy_create_object", "ifaeasy_rename_object", "ifaeasy_rename_variable",
                  "ifaeasy_delete_object", "ifaeasy_device_types", "ifaeasy_create_device",
                  "ifaeasy_rename_device", "ifaeasy_delete_device", "ifaeasy_replace_device_type",
                  "ifaeasy_device_info", "ifaeasy_module_info", "ifaeasy_add_io_module",
                  "ifaeasy_add_subdevice", "ifaeasy_delete_subdevice",
                  "ifaeasy_list_public_vars", "ifaeasy_verify_symbol_xml"):
            self.assertIn(n, names)

    def test_unknown_method_returns_32601(self):
        resp = server.handle_request({"jsonrpc": "2.0", "id": 3, "method": "nope", "params": {}})
        self.assertEqual(resp["error"]["code"], -32601)

    def test_tool_call_exception_generates_neutral_diagnostic_report(self):
        class BadClient:
            def call(self, *a, **k):
                raise RuntimeError("boom-error")

        with tempfile.TemporaryDirectory() as tmp:
            report_path = os.path.join(tmp, "诊断报告.txt")
            log_path = os.path.join(tmp, "ifaeasy.log")
            with mock.patch.object(diagnostics, "REPORT_FILE", report_path), \
                 mock.patch.object(diagnostics, "LOG_FILE", log_path), \
                 mock.patch.object(diagnostics, "LOG_DIR", tmp):
                resp = server.handle_request({
                    "jsonrpc": "2.0", "id": 4, "method": "tools/call",
                    "params": {"name": "ifaeasy_device_list", "arguments": {}},
                }, client=BadClient())
            result = resp["result"]
            self.assertTrue(result["isError"])
            text = result["content"][0]["text"]
            self.assertIn("【诊断报告已生成】文件:", text)
            self.assertIn("boom-error", text)
            with open(report_path, encoding="utf-8") as f:
                report = f.read()
            self.assertIn("IFAEasy 诊断报告", report)
            for bad in FORBIDDEN:
                self.assertNotIn(bad, report)
                self.assertNotIn(bad, text)

    def test_tool_call_returns_payload(self):
        client = FakeClient({
            ("DeviceSystem.v1.IDeviceSystemService", "GetAllDeviceInfos"):
                {"message": "成功", "data": [{"sDeviceId": "D1", "sName": "PLC_1", "iCategory": 1}]},
        })
        resp = server.handle_request({
            "jsonrpc": "2.0", "id": 5, "method": "tools/call",
            "params": {"name": "ifaeasy_device_list", "arguments": {}},
        }, client=client)
        self.assertFalse(resp["result"]["isError"])
        data = json.loads(resp["result"]["content"][0]["text"])
        self.assertEqual(data["devices"][0]["sName"], "PLC_1")

    def test_tool_call_without_connection_degraded_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            log_path = os.path.join(tmp, "ifaeasy.log")
            with open(log_path, "w", encoding="utf-8") as f:
                f.write("offline-log-marker\n")
            with mock.patch.object(grpc_client, "get_client", side_effect=RuntimeError("no ide")), \
                 mock.patch.object(diagnostics, "LOG_FILE", log_path):
                fb = server.handle_request({
                    "jsonrpc": "2.0", "id": 6, "method": "tools/call",
                    "params": {"name": "ifaeasy_feedback", "arguments": {}},
                }, client=None)
                self.assertFalse(fb["result"]["isError"])
                self.assertIn("offline-log-marker", fb["result"]["content"][0]["text"])
                hl = server.handle_request({
                    "jsonrpc": "2.0", "id": 7, "method": "tools/call",
                    "params": {"name": "ifaeasy_health", "arguments": {}},
                }, client=None)
                self.assertFalse(hl["result"]["isError"])
                hdata = json.loads(hl["result"]["content"][0]["text"])
                self.assertIsNone(hdata["project_active"])
                self.assertIn("no ide", hdata["last_error"])
                ex = server.handle_request({
                    "jsonrpc": "2.0", "id": 8, "method": "tools/call",
                    "params": {"name": "ifaeasy_export_st", "arguments": {"plc_name": "PLC_1"}},
                }, client=None)
                self.assertTrue(ex["result"]["isError"])
                body = ex["result"]["content"][0]["text"].split("\n\n【诊断报告已生成】")[0]
                edata = json.loads(body)
                self.assertEqual(edata["stage"], "connection")

    def test_validate_stage_error_does_not_generate_diagnostic_report(self):
        client = FakeClient({
            ("DeviceSystem.v1.IDeviceSystemService", "GetAllDeviceInfos"): {"message": "成功", "data": [
                {"sDeviceId": "D1", "sName": "PLC_1", "iCategory": 1},
                {"sDeviceId": "D2", "sName": "PLC_2", "iCategory": 1},
            ]},
        })
        with tempfile.TemporaryDirectory() as tmp:
            report_path = os.path.join(tmp, "诊断报告.txt")
            log_path = os.path.join(tmp, "ifaeasy.log")
            with mock.patch.object(diagnostics, "REPORT_FILE", report_path), \
                 mock.patch.object(diagnostics, "LOG_FILE", log_path), \
                 mock.patch.object(diagnostics, "LOG_DIR", tmp):
                resp = server.handle_request({
                    "jsonrpc": "2.0", "id": 9, "method": "tools/call",
                    "params": {"name": "ifaeasy_export_st", "arguments": {}},
                }, client=client)
            result = resp["result"]
            self.assertTrue(result["isError"])
            text = result["content"][0]["text"]
            self.assertNotIn("【诊断报告已生成】", text)
            self.assertFalse(os.path.exists(report_path))
            data = json.loads(text)
            self.assertEqual(data["stage"], "validate")
            self.assertIn("PLC_1", data["error"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
