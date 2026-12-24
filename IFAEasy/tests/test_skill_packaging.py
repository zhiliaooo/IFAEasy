import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

FORBIDDEN = ["小文老师", "发给作者", "作者会据此", "ifa_feedback", "ifa-evolution",
             "iFA-MCP", "iFA Evolution MCP", "iFA MCP", "反馈报告", "傻瓜操作指南", "一键注册"]


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


class SkillPackagingTests(unittest.TestCase):
    def test_skill_exists_with_required_guidance(self):
        path = os.path.join(ROOT, "skills", "ifaeasy-st", "SKILL.md")
        self.assertTrue(os.path.isfile(path), path)
        text = read(path)
        self.assertIn("name: ifaeasy-st", text)
        for kw in ("ifaeasy_export_st", "ifaeasy_apply_st", "ifaeasy_call", "ifaeasy_feedback",
                   "ReplaceStPOU", "SYS_VAR", "ReturnChoiceType", "规范化", "validate", "drift"):
            self.assertIn(kw, text, kw)
        for bad in FORBIDDEN:
            self.assertNotIn(bad, text)

    def test_readme_mentions_basic_and_composite_tools(self):
        text = read(os.path.join(ROOT, "README.md"))
        for kw in ("ifaeasy_export_st", "ifaeasy_apply_st", "skills/ifaeasy-st", "ifaeasy_feedback"):
            self.assertIn(kw, text, kw)
        for bad in FORBIDDEN:
            self.assertNotIn(bad, text)


if __name__ == "__main__":
    unittest.main(verbosity=2)
