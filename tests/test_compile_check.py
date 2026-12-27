import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from ifaeasy.compile_check import compile_and_check
from tests.fake_client import FakeClient

DEVICE = "DeviceSystem.v1.IDeviceSystemService"


class CompileCheckTests(unittest.TestCase):
    def test_compile_success_with_completion_info(self):
        client = FakeClient({
            (DEVICE, "Compile"): {"message": "成功", "data": True},
            (DEVICE, "GetCompileInfo"): [
                {"message": "成功", "data": [{"type": "INFO", "name": "PLC_1", "info": "------ 开始构建", "dateTime": "t1"}]},
                {"message": "成功", "data": [{"type": "INFO", "name": "PLC_1", "info": "构建完成——0 错误，0 警告。", "dateTime": "t2"}]},
            ],
        })
        res = compile_and_check(client, "DEV1", timeout_s=2, poll_interval_s=0)
        self.assertTrue(res["ok"])
        self.assertEqual(res["errors"], [])
        info_calls = [c for c in client.calls if c[1] == "GetCompileInfo"]
        self.assertEqual(len(info_calls), 2)
        self.assertEqual(info_calls[0][2], {})
        self.assertEqual([c for c in client.calls if c[1] == "Compile"][0][2], {"deviceId": "DEV1"})

    def test_compile_collects_error_messages(self):
        client = FakeClient({
            (DEVICE, "Compile"): {"message": "成功", "data": True},
            (DEVICE, "GetCompileInfo"): [
                {"message": "成功", "data": [{"type": "ERROR", "name": "Main", "info": "未知的类型: 'MC_Power'", "dateTime": "t"}]},
            ],
        })
        res = compile_and_check(client, "DEV1", timeout_s=2, poll_interval_s=0)
        self.assertFalse(res["ok"])
        self.assertEqual(res["errors"][0]["object"], "Main")
        self.assertIn("MC_Power", res["errors"][0]["text"])

    def test_compile_failure_response_still_collects_errors(self):
        client = FakeClient({
            (DEVICE, "Compile"): {"code": 10045, "message": "编译失败或取消，请检查当前工程。"},
            (DEVICE, "GetCompileInfo"): [
                {"message": "成功", "data": [{"type": "ERROR", "name": "Main", "info": "语法错误", "dateTime": "t"}]},
            ],
        })
        res = compile_and_check(client, "DEV1", timeout_s=2, poll_interval_s=0)
        self.assertFalse(res["ok"])
        self.assertTrue(res["errors"])

    def test_compile_timeout_returns_error(self):
        client = FakeClient({
            (DEVICE, "Compile"): {"message": "成功", "data": True},
            (DEVICE, "GetCompileInfo"): lambda data: {
                "message": "成功", "data": [{"type": "INFO", "name": "PLC_1", "info": "开始构建", "dateTime": "t"}]},
        })
        res = compile_and_check(client, "DEV1", timeout_s=0.02, poll_interval_s=0)
        self.assertFalse(res["ok"])
        self.assertTrue(any("超时" in e["text"] for e in res["errors"]))

    def test_compile_data_false_is_failure(self):
        client = FakeClient({
            (DEVICE, "Compile"): {"message": "成功", "data": False},
            (DEVICE, "GetCompileInfo"): [
                {"message": "成功", "data": [{"type": "INFO", "name": "PLC_1", "info": "构建完成——0 错误，0 警告。", "dateTime": "t"}]},
            ],
        })
        res = compile_and_check(client, "DEV1", timeout_s=0.02, poll_interval_s=0)
        self.assertFalse(res["ok"])
        self.assertTrue(res["errors"])

    def test_stale_completion_message_ignored(self):
        client = FakeClient({
            (DEVICE, "Compile"): {"message": "成功", "data": True},
            (DEVICE, "GetCompileInfo"): lambda data: {
                "message": "成功", "data": [{"type": "INFO", "name": "PLC_1",
                                             "info": "构建完成——0 错误，0 警告。", "dateTime": "2000-01-01 00:00:00"}]},
        })
        res = compile_and_check(client, "DEV1", timeout_s=0.02, poll_interval_s=0)
        self.assertFalse(res["ok"])
        self.assertTrue(any("超时" in e["text"] for e in res["errors"]))

    def test_stale_error_ignored_until_fresh_completion(self):
        client = FakeClient({
            (DEVICE, "Compile"): {"message": "成功", "data": True},
            (DEVICE, "GetCompileInfo"): [
                {"message": "成功", "data": [
                    {"type": "ERROR", "name": "OldPrg", "info": "旧编译残留错误", "dateTime": "2000-01-01 00:00:00"},
                ]},
                {"message": "成功", "data": [
                    {"type": "WARNING", "name": "Main", "info": "警告1", "dateTime": "t"},
                    {"type": "WARNING", "name": "Main", "info": "警告2", "dateTime": "t"},
                    {"type": "INFO", "name": "PLC_1", "info": "构建完成——0 错误，2 警告。", "dateTime": "t"},
                ]},
            ],
        })
        res = compile_and_check(client, "DEV1", timeout_s=2, poll_interval_s=0)
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["error_count"], 0)
        self.assertEqual(res["warning_count"], 2)
        self.assertEqual(res["summary"], "构建完成——0 错误，2 警告。")

    def test_done_with_errors_returns_all_errors_and_summary(self):
        client = FakeClient({
            (DEVICE, "Compile"): {"message": "成功", "data": True},
            (DEVICE, "GetCompileInfo"): [
                {"message": "成功", "data": [
                    {"type": "ERROR", "name": "M1", "info": "错误1", "dateTime": "t"},
                    {"type": "ERROR", "name": "M2", "info": "错误2", "dateTime": "t"},
                    {"type": "WARNING", "name": "M1", "info": "警告1", "dateTime": "t"},
                    {"type": "INFO", "name": "PLC_1", "info": "构建完成——2 错误，1 警告。", "dateTime": "t"},
                ]},
            ],
        })
        res = compile_and_check(client, "DEV1", timeout_s=2, poll_interval_s=0)
        self.assertFalse(res["ok"])
        self.assertEqual(res["error_count"], 2)
        self.assertEqual(res["warning_count"], 1)
        self.assertEqual(res["summary"], "构建完成——2 错误，1 警告。")

    def test_incremental_build_retains_cached_timestamp_warnings_on_completion(self):
        client = FakeClient({
            (DEVICE, "Compile"): {"message": "成功", "data": True},
            (DEVICE, "GetCompileInfo"): [
                {"message": "成功", "data": [
                    {"type": "WARNING", "name": "CachedPou", "info": "既有警告", "dateTime": "2000-01-01 00:00:00"},
                    {"type": "WARNING", "name": "NewPou", "info": "新警告", "dateTime": "t"},
                    {"type": "INFO", "name": "PLC_1", "info": "构建完成——0 错误，2 警告。", "dateTime": "t"},
                ]},
            ],
        })
        res = compile_and_check(client, "DEV1", timeout_s=2, poll_interval_s=0)
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["warning_count"], 2)
        self.assertEqual(res["summary"], "构建完成——0 错误，2 警告。")


if __name__ == "__main__":
    unittest.main(verbosity=2)
