import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from ifaeasy import st_layout as L

PRG = "PROGRAM Main\nVAR\n    // 声明注释\n    xTest : BOOL; // 行尾\nEND_VAR\n\nBody\n// 第一行注释\nxTest := TRUE;\n\nEndBody\n(*{\"Version\":\"1.0.0.0\",\"Path\":\"Main\",\"ObjectType\":\"Program\"}*)\nEND_PROGRAM"
FB = "FUNCTION_BLOCK FB_Probe2\nVAR\nEND_VAR\n\nBody\n\nEndBody\n(*{\"Version\":\"1.0.0.0\",\"Path\":\"FB_Probe2\",\"ObjectType\":\"FunctionBlock\"}*)\nEND_FUNCTION_BLOCK"
FC = "FUNCTION FC_Probe : INT\n\nBody\nFC_Probe := 1;\n\nEndBody\n(*{\"Version\":\"1.0.0.0\",\"Path\":\"FC_Probe\",\"ObjectType\":\"Function\"}*)\nEND_FUNCTION"
METHOD = "METHOD PUBLIC M_Add\n\nBody\nM_Add := 1;\n\nEndBody\n(*{\"Version\":\"1.0.0.0\",\"Path\":\"FB_Probe2.M_Add\",\"ObjectType\":\"Method\"}*)\nEND_METHOD"
ACTION = "ACTION A_Probe\nBody\nx := 1;\n\nEndBody\n(*{\"Version\":\"1.0.0.0\",\"Path\":\"FB_Probe2.A_Probe\",\"ObjectType\":\"Action\"}*)\nEND_ACTION"
GVL = "VAR_GLOBAL\n    // 全局注释\n    gxRun : BOOL; // 行尾\nEND_VAR\n(*{\"Version\":\"1.0.0.0\",\"Path\":\"默认变量表\",\"ObjectType\":\"Global\"}*)\nEND_VAR_GLOBAL"
ENUM = "{attribute 'qualified_only'}\n{attribute 'strict'}\nTYPE DUT_Enum :\n(\n    enum1 := 0\n) ;\n(*{\"Version\":\"1.0.0.0\",\"Path\":\"DUT_Enum\",\"ObjectType\":\"Enum\"}*)\nEND_TYPE"
UNION = "TYPE DUT_Union :\nUNION\n    iA : INT;\nEND_UNION\n(*{\"Version\":\"1.0.0.0\",\"Path\":\"DUT_Union\",\"ObjectType\":\"Struct\"}*)\nEND_TYPE"


class StLayoutTests(unittest.TestCase):
    def test_split_prg_decl_and_body(self):
        out = L.split_native_st(PRG)
        self.assertEqual(out["decl"], "PROGRAM Main\nVAR\n    // 声明注释\n    xTest : BOOL; // 行尾\nEND_VAR\n")
        self.assertEqual(out["body"], "// 第一行注释\nxTest := TRUE;\n")
        self.assertEqual(L.assemble_native(out["decl"], out["body"], out["meta_tail"]), PRG)

    def test_roundtrip_all_kinds(self):
        for text in (PRG, FB, FC, METHOD, GVL, ENUM, UNION):
            out = L.split_native_st(text)
            self.assertEqual(L.assemble_native(out["decl"], out["body"], out["meta_tail"]), text)
        a = L.split_native_st(ACTION)
        self.assertEqual(a["body"], "x := 1;\n")
        self.assertEqual(L.assemble_native(None, a["body"], a["meta_tail"], is_action=True,
                                           action_header="ACTION A_Probe"), ACTION)

    def test_empty_body_and_trailing_blank_lines(self):
        fb = L.split_native_st(FB)
        self.assertEqual(fb["body"], "")
        text = "FUNCTION_BLOCK X\nVAR\nEND_VAR\n\nBody\nx := 1;\n\n\nEndBody\n(*{}*)\nEND_FUNCTION_BLOCK"
        out = L.split_native_st(text)
        self.assertEqual(out["body"], "x := 1;\n\n")
        self.assertEqual(L.assemble_native(out["decl"], out["body"], out["meta_tail"]), text)

    def test_missing_metadata_raises(self):
        with self.assertRaises(ValueError):
            L.split_native_st("PROGRAM Main\nVAR\nEND_VAR\nBody\nx := 1;\nEndBody\nEND_PROGRAM")

    def test_object_file_paths(self):
        self.assertEqual(L.object_file_paths(["PLC_1", "编程"], "Main", "Logic_PRG")["files"],
                         {"decl": "PLC_1/编程/Main/Main.decl.st", "impl": "PLC_1/编程/Main/Main.st"})
        self.assertEqual(L.object_file_paths(["PLC_1", "编程", "FB_Probe2"], "M_Add", "Logic_POU_Method",
                                             parent_name="FB_Probe2")["files"],
                         {"decl": "PLC_1/编程/FB_Probe2/FB_Probe2.M_Add.decl.st",
                          "impl": "PLC_1/编程/FB_Probe2/FB_Probe2.M_Add.st"})
        self.assertEqual(L.object_file_paths(["PLC_1", "编程", "FB_Probe2"], "A_Probe", "Logic_POU_Action",
                                             parent_name="FB_Probe2")["files"],
                         {"decl": None, "impl": "PLC_1/编程/FB_Probe2/FB_Probe2.A_Probe.st"})
        self.assertEqual(L.object_file_paths(["PLC_1", "编程"], "DUT_Enum", "Logic_Enum")["files"],
                         {"decl": "PLC_1/编程/DUT_Enum.decl.st", "impl": None})

    def test_manifest_and_text_helpers(self):
        with tempfile.TemporaryDirectory() as tmp:
            L.save_manifest(tmp, {"version": 1, "objects": []})
            self.assertEqual(L.load_manifest(tmp), {"version": 1, "objects": []})
            p = os.path.join(tmp, "a", "b.txt")
            L.write_text(p, "x\r\ny\n")
            self.assertEqual(L.read_text(p), "x\ny\n")
        self.assertEqual(len(L.sha256_text("abc")), 64)


if __name__ == "__main__":
    unittest.main(verbosity=2)
