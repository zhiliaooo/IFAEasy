import json
import os
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXPECTED = {
    "ifaeasy_health", "ifaeasy_prepare", "ifaeasy_restart", "ifaeasy_project_open",
    "ifaeasy_project_save", "ifaeasy_project_close", "ifaeasy_project_create",
    "ifaeasy_device_list", "ifaeasy_view_tree", "ifaeasy_logic_tree", "ifaeasy_compile",
    "ifaeasy_messages", "ifaeasy_feedback", "ifaeasy_call", "ifaeasy_schema",
    "ifaeasy_export_st", "ifaeasy_apply_st", "ifaeasy_create_object",
    "ifaeasy_rename_object", "ifaeasy_rename_variable", "ifaeasy_delete_object",
    "ifaeasy_device_types", "ifaeasy_create_device", "ifaeasy_rename_device",
    "ifaeasy_delete_device", "ifaeasy_replace_device_type",
    "ifaeasy_device_info", "ifaeasy_module_info",
    "ifaeasy_add_io_module", "ifaeasy_add_subdevice", "ifaeasy_delete_subdevice",
    "ifaeasy_list_public_vars", "ifaeasy_verify_symbol_xml",
}


class ServerSmokeTests(unittest.TestCase):
    def test_stdio_initialize_and_tools_list(self):
        proc = subprocess.Popen(
            [sys.executable, "-X", "utf8", "-m", "ifaeasy.server"],
            cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, text=True, encoding="utf-8")
        try:
            reqs = [
                json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}),
                json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}}),
            ]
            out, _err = proc.communicate("\n".join(reqs) + "\n", timeout=15)
        finally:
            if proc.poll() is None:
                proc.kill()
        lines = [ln for ln in out.splitlines() if ln.strip()]
        self.assertGreaterEqual(len(lines), 2, out)
        init = json.loads(lines[0])
        self.assertEqual(init["result"]["serverInfo"], {"name": "IFAEasy", "version": "0.1.8"})
        tools = json.loads(lines[1])
        names = {t["name"] for t in tools["result"]["tools"]}
        self.assertEqual(names, EXPECTED)


if __name__ == "__main__":
    unittest.main(verbosity=2)
