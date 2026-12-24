import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from ifaeasy import discovery as d


class DiscoveryTests(unittest.TestCase):
    def setUp(self):
        self._env = {k: os.environ.get(k) for k in ("IFA_EXE", "IFA_HOST_EXE")}
        os.environ.pop("IFA_EXE", None)
        os.environ.pop("IFA_HOST_EXE", None)

    def tearDown(self):
        for k, v in self._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def test_env_override_takes_priority(self):
        with tempfile.TemporaryDirectory() as tmp:
            exe = os.path.join(tmp, "iFA.exe")
            host = os.path.join(tmp, "FA.OpenApi.Host.exe")
            open(exe, "w").close()
            open(host, "w").close()
            os.environ["IFA_EXE"] = exe
            os.environ["IFA_HOST_EXE"] = host
            self.assertEqual(d.discover_ifa(), (exe, host, "env"))

    def test_missing_env_falls_back_to_registry(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = os.path.join(tmp, "iFA Evolution")
            os.makedirs(os.path.join(root, "Bin"))
            exe = os.path.join(root, "Bin", "iFA.exe")
            open(exe, "w").close()
            os.environ["IFA_EXE"] = os.path.join(tmp, "NoSuchDir", "iFA.exe")
            with mock.patch.object(d, "_registry_install_locations", lambda: [root]):
                self.assertEqual(
                    d.discover_ifa(),
                    (exe, os.path.join(root, "Bin", "Api", "FA.OpenApi.Host.exe"), "registry"),
                )

    def test_registry_missing_falls_back_to_common_dirs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = os.path.join(tmp, "iFA Evolution")
            os.makedirs(os.path.join(root, "Bin"))
            exe = os.path.join(root, "Bin", "iFA.exe")
            open(exe, "w").close()
            os.environ["IFA_EXE"] = os.path.join(tmp, "NoSuchDir", "iFA.exe")
            with mock.patch.object(d, "_registry_install_locations", lambda: []), \
                 mock.patch.object(d, "COMMON_IFA_ROOTS", (root,)):
                self.assertEqual(
                    d.discover_ifa(),
                    (exe, os.path.join(root, "Bin", "Api", "FA.OpenApi.Host.exe"), "common"),
                )

    def test_nothing_found_falls_back_to_default(self):
        os.environ["IFA_EXE"] = r"C:\NoSuchDir\iFA.exe"
        with mock.patch.object(d, "_registry_install_locations", lambda: []), \
             mock.patch.object(d, "COMMON_IFA_ROOTS", (r"C:\NoSuchDir\iFA",)):
            e, h, src = d.discover_ifa()
        self.assertEqual(src, "default")
        self.assertEqual(e, r"C:\NoSuchDir\iFA.exe")
        self.assertEqual(h, r"C:\NoSuchDir\Api\FA.OpenApi.Host.exe")

    def test_module_level_paths_are_discovered(self):
        self.assertEqual(d.IFA_EXE, d.discover_ifa()[0])
        self.assertEqual(os.path.basename(d.IFA_EXE), "iFA.exe")
        self.assertIn(d.IFA_PATH_SOURCE, {"env", "registry", "common", "default"})


if __name__ == "__main__":
    unittest.main(verbosity=2)
