import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


def read_text(path):
    with open(path, encoding="utf-8", errors="replace") as f:
        return f.read()
BANNED_NAMES = ["一键注册.cmd", "启动.cmd", "start.cmd", "傻瓜操作指南.md", "反馈报告.txt",
                "mcp_server.py", "schema_dump.json"]
BANNED_REL = ["logs/反馈日志.txt"]
BANNED_DIRS = ["protos", "config-examples"]
REQUIRED_FILES = ["README.md", "pyproject.toml", "ifaeasy/__init__.py"]
FORBIDDEN_TEXT = ["小文老师", "发给作者", "作者会据此", "ifa_feedback", "ifa-evolution",
                  "iFA-MCP", "iFA Evolution MCP", "iFA MCP", "反馈报告", "傻瓜操作指南", "一键注册"]


class ProjectCleanTests(unittest.TestCase):
    def test_author_wrappers_removed_and_standard_layout(self):
        for name in BANNED_NAMES:
            self.assertFalse(os.path.exists(os.path.join(ROOT, name)), name)
        for rel in BANNED_REL:
            self.assertFalse(os.path.exists(os.path.join(ROOT, rel)), rel)
        for name in BANNED_DIRS:
            self.assertFalse(os.path.exists(os.path.join(ROOT, name)), name)
        for rel in REQUIRED_FILES:
            self.assertTrue(os.path.exists(os.path.join(ROOT, rel)), rel)
        cmds = [fn for fn in os.listdir(ROOT)
                if os.path.isfile(os.path.join(ROOT, fn)) and fn.lower().endswith(".cmd")]
        self.assertEqual(cmds, [], "正常 MCP 工程不应有一键/启动 .cmd 包装脚本")

    def test_brand_constants(self):
        import ifaeasy
        self.assertEqual(ifaeasy.SERVER_NAME, "IFAEasy")
        self.assertEqual(ifaeasy.__version__, "0.1.4")

    def test_pyproject_and_readme_are_ours(self):
        pyproject = read_text(os.path.join(ROOT, "pyproject.toml"))
        self.assertIn('name = "ifaeasy"', pyproject)
        self.assertIn('version = "0.1.4"', pyproject)
        readme = read_text(os.path.join(ROOT, "README.md"))
        self.assertIn("IFAEasy", readme)

    def test_no_forbidden_copy_in_project_text_files(self):
        skip_dirs = {"runtime", "runtime_pkgs", "__pycache__", "tests", ".ifa-st",
                     "docs", "work", ".git", ".superpowers", "logs"}
        exts = {".py", ".md", ".txt", ".json", ".yml", ".yaml", ".toml"}
        for dirpath, dirnames, filenames in os.walk(ROOT):
            dirnames[:] = [d for d in dirnames if d not in skip_dirs]
            for fn in filenames:
                if os.path.splitext(fn)[1].lower() not in exts:
                    continue
                text = read_text(os.path.join(dirpath, fn))
                for bad in FORBIDDEN_TEXT:
                    self.assertNotIn(bad, text, "%s contains %r" % (fn, bad))


if __name__ == "__main__":
    unittest.main(verbosity=2)
