import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from ifaeasy import st_method as M

BODY = "// 方法体\niTmp := xA + xB;\nM_Add := iTmp;\n"


class StMethodTests(unittest.TestCase):
    def test_parse_public_with_return_type_and_groups(self):
        decl = ("METHOD PUBLIC M_Add : INT\n"
                "VAR_INPUT\n"
                "    // 输入\n"
                "    xA : INT;\n"
                "    xB : INT := 5;\n"
                "END_VAR\n"
                "VAR\n"
                "    iTmp : INT;\n"
                "END_VAR\n")
        out = M.parse_method_text(decl, BODY)
        self.assertEqual(out["name"], "M_Add")
        self.assertEqual(out["access"], "mPublic")
        self.assertEqual(out["ReturnChoiceType"], "INT")
        self.assertEqual(out["language"], "sT")
        self.assertEqual(out["varsGroupCount"], 2)
        self.assertEqual([g["type"] for g in out["variablesGroups"]], ["inputVars", "localVars"])
        g0 = out["variablesGroups"][0]
        self.assertEqual(g0["variablesCount"], 2)
        self.assertEqual(g0["variables"][0]["name"], "xA")
        self.assertIn("输入", g0["variables"][0]["documentation"])
        self.assertEqual(g0["variables"][1]["name"], "xB")
        self.assertEqual(g0["variables"][1]["type"], "INT")
        self.assertEqual(g0["variables"][1]["initialvalue"], {"simpleValue": {"value": "5"}})
        self.assertEqual(out["body"], BODY)

    def test_access_modifiers_and_no_return_type(self):
        for word, enum in [("PRIVATE", "mPrivate"), ("PROTECTED", "mProtected"),
                           ("INTERNAL", "mInternal"), ("", "mNone")]:
            header = "METHOD %s Foo" % word if word else "METHOD Foo"
            out = M.parse_method_text(header + "\nVAR\nEND_VAR\n", "Foo := 1;\n")
            self.assertEqual(out["access"], enum)
            self.assertEqual(out["name"], "Foo")
            self.assertFalse(out.get("ReturnChoiceType"))

    def test_all_var_groups_and_inline_comment(self):
        decl = ("METHOD Foo\n"
                "VAR_OUTPUT\n    xOut : BOOL; // 输出注释\nEND_VAR\n"
                "VAR_IN_OUT\n    iIO : INT;\nEND_VAR\n"
                "VAR\n    iLoc : INT;\nEND_VAR\n"
                "VAR_TEMP\n    iTmp : INT;\nEND_VAR\n")
        out = M.parse_method_text(decl, "Foo := 1;\n")
        self.assertEqual([g["type"] for g in out["variablesGroups"]],
                         ["outputVars", "inOutVars", "localVars", "tempVars"])
        self.assertIn("输出注释", out["variablesGroups"][0]["variables"][0]["documentation"])

    def test_invalid_header_or_var_raises(self):
        for decl in ("FUNCTION_BLOCK X\nVAR\nEND_VAR\n", "METHOD PUBLIC\nVAR\nEND_VAR\n",
                     "METHOD Foo\nVAR\n    x : ;\nEND_VAR\n", "METHOD Foo\nVAR\n    badline\nEND_VAR\n"):
            with self.assertRaises(ValueError):
                M.parse_method_text(decl, "Foo := 1;\n")

    def test_build_request_keeps_identity_and_drops_stale_return_type(self):
        current = {"name": "M_Add", "identity": "MID", "parentIdentity": "FID",
                   "language": "sT", "access": "mPublic", "ReturnChoiceType": "DWORD", "body": "old\n"}
        parsed = M.parse_method_text("METHOD PRIVATE M_Add\nVAR\nEND_VAR\n", "new body\n")
        req = M.build_method_update_request("DEV1", "MID", current, parsed)
        self.assertEqual(req["deviceId"], "DEV1")
        self.assertEqual(req["nodeId"], "MID")
        method = req["method"]
        self.assertEqual(method["identity"], "MID")
        self.assertEqual(method["parentIdentity"], "FID")
        self.assertEqual(method["access"], "mPrivate")
        self.assertNotIn("ReturnChoiceType", method)
        self.assertNotIn("returnType", method)
        self.assertEqual(method["body"], "new body\n")

    def test_header_attributes_block_comments_and_var_modifiers(self):
        decl = ("{attribute 'qualified_only'}\n"
                "METHOD PUBLIC Foo : INT // 行尾注释\n"
                "(* 多行\n   块注释 *)\n"
                "VAR_INPUT RETAIN CONSTANT\n"
                "    {attribute 'symbol' := 'readwrite'}\n"
                "    // 输入\n"
                "    iA : INT := 1;\n"
                "END_VAR\n")
        out = M.parse_method_text(decl, "Foo := iA;\n")
        self.assertEqual(out["name"], "Foo")
        self.assertEqual(out["ReturnChoiceType"], "INT")
        self.assertEqual(out["access"], "mPublic")
        g = out["variablesGroups"][0]
        self.assertEqual(g["type"], "inputVars")
        self.assertTrue(g.get("isRetain"))
        self.assertTrue(g.get("isConstant"))
        v = g["variables"][0]
        self.assertEqual(v["type"], "INT")
        self.assertEqual(v["attributes"], [{"name": "symbol", "value": "readwrite"}])
        self.assertIn("输入", v["documentation"])

    def test_build_request_merges_current_metadata_and_sets_both_return_fields(self):
        current = {"name": "M_Add", "identity": "MID", "parentIdentity": "FID",
                   "language": "sT", "access": "mPublic", "returnType": "INT",
                   "ReturnChoiceType": "INT",
                   "variablesGroups": [{"type": "inputVars", "variables": [
                       {"name": "xA", "type": "INT", "address": "IW0", "varType": "input",
                        "attributes": [{"name": "a", "value": "b"}]}], "variablesCount": 1}],
                   "varsGroupCount": 1, "body": "old\n"}
        parsed = M.parse_method_text("METHOD PUBLIC M_Add : DWORD\nVAR_INPUT\n    xA : INT;\nEND_VAR\n", "new\n")
        req = M.build_method_update_request("DEV1", "MID", current, parsed)
        method = req["method"]
        self.assertEqual(method["returnType"], "DWORD")
        self.assertEqual(method["ReturnChoiceType"], "DWORD")
        var = method["variablesGroups"][0]["variables"][0]
        self.assertEqual(var["address"], "IW0")
        self.assertEqual(var["varType"], "input")
        self.assertEqual(var["attributes"], [{"name": "a", "value": "b"}])

    def test_triple_slash_doc_comments_do_not_leave_extra_slash(self):
        decl = ("METHOD PUBLIC M_Doc : BOOL\n"
                "VAR_INPUT\n"
                "    /// 输入参数\n"
                "    xIn : BOOL;\n"
                "    iVal : INT; /// 行尾文档\n"
                "END_VAR\n")
        out = M.parse_method_text(decl, "M_Doc := xIn;\n")
        vs = out["variablesGroups"][0]["variables"]
        self.assertEqual(vs[0]["documentation"], " 输入参数")
        self.assertFalse(vs[0]["documentation"].lstrip().startswith("/"))
        self.assertEqual(vs[1]["documentation"], " 行尾文档")
        self.assertFalse(vs[1]["documentation"].lstrip().startswith("/"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
