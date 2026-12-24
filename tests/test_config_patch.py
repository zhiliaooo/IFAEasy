import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from ifaeasy import discovery as d


class ConfigPatchTests(unittest.TestCase):
    def test_patches_false_with_space_before_slash(self):
        new, status = d.patch_openapi_config_text('    <add key="OpenAPIExtension" value="False" />\n')
        self.assertEqual(status, "patched")
        self.assertIn('value="True"', new)
        self.assertNotIn('value="False"', new)

    def test_patches_compact_form(self):
        new, status = d.patch_openapi_config_text('<add key="OpenAPIExtension" value="False"/>\n')
        self.assertEqual(status, "patched")
        self.assertIn('value="True"', new)

    def test_already_enabled(self):
        text = '<add key="OpenAPIExtension" value="True" />\n'
        self.assertEqual(d.patch_openapi_config_text(text), (text, "already-enabled"))

    def test_key_missing(self):
        text = "<configuration/>\n"
        self.assertEqual(d.patch_openapi_config_text(text), (text, "key-not-found"))

    def test_other_keys_untouched(self):
        text = '<add key="Other" value="False" />\n<add key="OpenAPIExtension" value="False" />\n'
        new, status = d.patch_openapi_config_text(text)
        self.assertEqual(status, "patched")
        self.assertIn('<add key="Other" value="False" />', new)

    def test_ensure_openapi_enabled_patches_with_backup(self):
        with tempfile.TemporaryDirectory() as tmp:
            bin_dir = os.path.join(tmp, "Bin")
            os.makedirs(bin_dir)
            exe = os.path.join(bin_dir, "iFA.exe")
            open(exe, "w").close()
            cfg = os.path.join(bin_dir, "iFA.dll.config")
            with open(cfg, "w", encoding="utf-8") as f:
                f.write('<add key="OpenAPIExtension" value="False" />\n')
            self.assertEqual(d.read_openapi_config_state(exe), "disabled")
            out = d.ensure_openapi_enabled(exe)
            self.assertEqual(out["status"], "patched")
            self.assertTrue(os.path.isfile(out["backup"]))
            self.assertEqual(d.read_openapi_config_state(exe), "enabled")
            self.assertEqual(d.ensure_openapi_enabled(exe)["status"], "already-enabled")


if __name__ == "__main__":
    unittest.main(verbosity=2)
