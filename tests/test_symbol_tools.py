import json
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from ifaeasy import grpc_client, server, tools_symbol as S
from tests.fake_client import FakeClient

LOGIC = "OpenApiLogic.v1.ILogicDeviceService"
DEVICE = "DeviceSystem.v1.IDeviceSystemService"

SAMPLE_XML = """<?xml version="1.0" encoding="utf-8"?>
<Symbolconfiguration>
  <Header>
    <ProjectInfo name="plc" devicename="PLC_1" appname="Application"
                 codeId="11111111-0000-0000-0000-000000000000"
                 dataId="22222222-0000-0000-0000-000000000000"
                 identity="33333333-0000-0000-0000-000000000000"
                 buildMode="0" version="1.4.0.0" />
  </Header>
  <TypeList>
    <TypeSimple name="T_BOOL" size="1" iecname="BOOL" typeclass="Bool" />
    <TypeSimple name="T_INT" size="2" iecname="INT" typeclass="Int" />
    <TypeSimple name="T_REAL" size="4" iecname="REAL" typeclass="Real" />
    <TypeUserDef name="T_ST_Axis" size="16" iecname="ST_AXIS" typeclass="Userdef" pouclass="STRUCTURE">
      <UserDefElement name="xCmdRun" iecname="xCmdRun" type="T_BOOL" access="readwrite" byteoffset="0" />
      <UserDefElement name="rSetSpeed" iecname="rSetSpeed" type="T_REAL" access="readwrite" byteoffset="4" />
      <UserDefElement name="xFault" iecname="xFault" type="T_BOOL" access="readonly" byteoffset="8" />
    </TypeUserDef>
    <TypeArray name="T_ARRAY_AXIS" size="64" iecname="ARRAY [1..4] OF ST_AXIS" typeclass="Array" basetype="T_ST_Axis">
      <ArrayDim minrange="1" maxrange="4" />
    </TypeArray>
    <TypeArray name="T_ARRAY_2D" size="12" iecname="ARRAY [0..1, 1..3] OF INT" typeclass="Array" basetype="T_INT">
      <ArrayDim minrange="0" maxrange="1" />
      <ArrayDim minrange="1" maxrange="3" />
    </TypeArray>
    <TypeUserDef name="T_E_Mode" size="2" iecname="E_MODE" typeclass="Enum" basetype="T_INT" pouclass="ENUM">
      <UserDefElement name="eManual" iecname="eManual" type="T_INT" value="0" />
      <UserDefElement name="eAuto" iecname="eAuto" type="T_INT" value="1" />
    </TypeUserDef>
  </TypeList>
  <NodeList>
    <Node name="Application">
      <Node name="GVL_HMI">
        <Node name="xStart" type="T_BOOL" access="readwrite" offset="100" />
        <Node name="eRunMode" type="T_E_Mode" access="readonly" offset="102" />
        <Node name="stMain" type="T_ST_Axis" access="public" offset="1000" />
        <Node name="stReadOnly" type="T_ST_Axis" access="readonly" offset="1100" />
        <Node name="astAxis" type="T_ARRAY_AXIS" access="public" offset="2000" />
        <Node name="aGrid" type="T_ARRAY_2D" access="readwrite" offset="3000" />
      </Node>
    </Node>
  </NodeList>
</Symbolconfiguration>
"""


def make_plc_client():
    children = {
        "DEV1": [{"identity": "PROG", "name": "编程", "type": "Logic_ProgramManager"}],
        "PROG": [
            {"identity": "g1", "name": "GVL_HMI", "type": "Logic_GV"},
            {"identity": "g2", "name": "GVL_Cfg", "type": "Logic_GV"},
            {"identity": "sys", "name": "SYS_VAR", "type": "Logic_GV"},
            {"identity": "p1", "name": "PRG_Main", "type": "Logic_PRG"},
        ],
    }
    gvls = {
        "g1": {
            "name": "GVL_HMI",
            "variablesGroups": [
                {
                    "type": "globalVars",
                    "isRetain": False,
                    "isConstant": False,
                    "variables": [
                        {"name": "xStart", "type": "BOOL", "symbol": "readWrite", "documentation": "启动命令"},
                        {"name": "xInternal", "type": "BOOL", "symbol": "default"},
                        {"name": "rActual", "type": "REAL", "symbol": "readOnly", "documentation": "实际速度"},
                    ],
                },
            ],
        },
        "g2": {
            "name": "GVL_Cfg",
            "variablesGroups": [
                {
                    "type": "globalVars",
                    "isRetain": True,
                    "variables": [
                        {"name": "iRecipe", "type": "INT",
                         "attributes": [{"name": "NetAccess", "value": "writeonly"}], "documentation": "配方号"},
                    ],
                },
            ],
        },
    }
    prg_data = {
        "programUnit": {
            "name": "PRG_Main",
            "variablesGroups": [
                {
                    "type": "localVars",
                    "variables": [
                        {"name": "iStep", "type": "INT", "symbol": "readOnly", "documentation": "当前步号"},
                        {"name": "iLocal", "type": "INT"},
                    ],
                },
            ],
        }
    }
    return FakeClient({
        (DEVICE, "GetAllDeviceInfos"): {"message": "成功", "data": [
            {"sDeviceId": "DEV1", "sName": "PLC_1", "iCategory": 1}]},
        (LOGIC, "GetLogicChildrenNodes"): lambda data: {
            "message": "成功", "data": children.get(data.get("parentNodeId"), [])},
        (LOGIC, "GetGlobalVarsTable"): lambda data: {"message": "成功", "data": gvls[data["nodeId"]]},
        (LOGIC, "GetSTProgram"): lambda data: {"message": "成功", "data": prg_data},
    })


class SymbolToolsTests(unittest.TestCase):
    def test_list_public_vars_filters_and_paginates(self):
        client = make_plc_client()
        res = S.list_public_vars(client)
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["total"], 3)
        symbols = [it["symbol"] for it in res["items"]]
        self.assertEqual(symbols, [
            "Application.GVL_HMI.xStart",
            "Application.GVL_HMI.rActual",
            "Application.GVL_Cfg.iRecipe",
        ])
        self.assertEqual(res["items"][0]["access"], "readwrite")
        self.assertEqual(res["items"][1]["access"], "readonly")
        self.assertEqual(res["items"][2]["access"], "writeonly")
        self.assertTrue(res["items"][2]["retain"])

        # include_pou=True adds PRG public var
        res_pou = S.list_public_vars(client, include_pou=True)
        self.assertEqual(res_pou["total"], 4)
        self.assertIn("Application.PRG_Main.iStep", [it["symbol"] for it in res_pou["items"]])

        # container & keyword filter & pagination
        res_f = S.list_public_vars(client, container="gvl_hmi", keyword="速度")
        self.assertEqual(res_f["total"], 1)
        self.assertEqual(res_f["items"][0]["name"], "rActual")

        res_page = S.list_public_vars(client, offset=1, limit=1)
        self.assertEqual(res_page["total"], 3)
        self.assertEqual(res_page["returned"], 1)
        self.assertEqual(res_page["items"][0]["name"], "rActual")

    def test_verify_symbol_xml_offline_resolves_scalars_structs_and_arrays(self):
        with tempfile.TemporaryDirectory() as tmp:
            xml_path = os.path.join(tmp, "plc.PLC_1.Application.xml")
            with open(xml_path, "w", encoding="utf-8") as f:
                f.write(SAMPLE_XML)
            with mock.patch.object(grpc_client, "get_client", side_effect=RuntimeError("offline")):
                res = S.verify_symbol_xml(
                    xml_path,
                    plc_name="PLC_1",
                    expected_symbols=[
                        "Application.GVL_HMI.xStart",
                        {"symbol": "GVL_HMI.stMain.rSetSpeed", "access": "readwrite", "type": "REAL"},
                        {"symbol": "Application.GVL_HMI.stReadOnly.rSetSpeed", "access": "readonly", "type": "REAL"},
                        {"symbol": "Application.GVL_HMI.astAxis[2].xCmdRun", "access": "readwrite", "type": "BOOL"},
                        {"symbol": "Application.GVL_HMI.astAxis[4].xFault", "access": "readonly", "type": "BOOL"},
                        {"symbol": "Application.GVL_HMI.aGrid[1,2]", "access": "readwrite", "type": "INT"},
                    ],
                )
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["stage"], "verified")
        self.assertFalse(res["freshness"]["checked"])
        self.assertEqual(len(res["matched"]), 6)
        by_sym = {m["symbol"]: m for m in res["matched"]}
        self.assertEqual(by_sym["Application.GVL_HMI.xStart"]["offset"], 100)
        self.assertEqual(by_sym["Application.GVL_HMI.stMain.rSetSpeed"]["offset"], 1004)
        self.assertEqual(by_sym["Application.GVL_HMI.stReadOnly.rSetSpeed"]["access"], "readonly")
        self.assertEqual(by_sym["Application.GVL_HMI.astAxis[2].xCmdRun"]["offset"], 2016)
        self.assertEqual(by_sym["Application.GVL_HMI.astAxis[4].xFault"]["offset"], 2056)
        self.assertEqual(by_sym["Application.GVL_HMI.aGrid[1,2]"]["offset"], 3008)
        self.assertEqual(res["handoff"]["plc_name"], "PLC_1")
        self.assertEqual(res["handoff"]["code_id"], "11111111-0000-0000-0000-000000000000")
        self.assertEqual(len(res["handoff"]["symbols"]), 6)

    def test_verify_symbol_xml_catches_missing_oob_mismatches_and_bad_xml(self):
        with tempfile.TemporaryDirectory() as tmp:
            xml_path = os.path.join(tmp, "plc.PLC_1.Application.xml")
            with open(xml_path, "w", encoding="utf-8") as f:
                f.write(SAMPLE_XML)
            res = S.verify_symbol_xml(
                xml_path,
                plc_name="PLC_2",
                check_freshness=False,
                expected_symbols=[
                    "Application.GVL_HMI.astAxis[5].xCmdRun",
                    "Application.GVL_HMI.stMain.noSuchField",
                    {"symbol": "Application.GVL_HMI.stMain.xFault", "access": "readwrite"},
                    {"symbol": "Application.GVL_HMI.xStart", "type": "REAL"},
                ],
            )
            self.assertFalse(res["ok"])
            self.assertEqual(res["stage"], "validate")
            self.assertIn("PLC_2", res["error"])
            self.assertEqual(len(res["missing"]), 2)
            self.assertIn("越界", res["missing"][0]["reason"])
            self.assertEqual(len(res["mismatches"]), 2)

            bad_path = os.path.join(tmp, "bad.xml")
            with open(bad_path, "w", encoding="utf-8") as f:
                f.write("<OtherRoot />")
            res_bad = S.verify_symbol_xml(bad_path, check_freshness=False)
            self.assertFalse(res_bad["ok"])
            self.assertEqual(res_bad["stage"], "validate")

    def test_verify_symbol_xml_online_freshness_check(self):
        with tempfile.TemporaryDirectory() as tmp:
            xml_path = os.path.join(tmp, "plc.PLC_1.Application.xml")
            with open(xml_path, "w", encoding="utf-8") as f:
                f.write(SAMPLE_XML)

            # Stale XML (compile time newer than XML mtime)
            stale_client = FakeClient({
                (DEVICE, "GetCompileInfo"): {"message": "成功", "data": [
                    {"type": "INFO", "name": "PLC_1", "info": "构建完成——0 错误，0 警告。",
                     "dateTime": "2099-01-01 00:00:00"},
                ]},
            })
            res_stale = S.verify_symbol_xml(xml_path, client=stale_client)
            self.assertFalse(res_stale["ok"])
            self.assertEqual(res_stale["stage"], "validate")
            self.assertTrue(res_stale["freshness"]["checked"])
            self.assertFalse(res_stale["freshness"]["is_fresh"])
            self.assertIn("导出公开变量", res_stale["error"])

            # Fresh XML (compile time older than XML mtime)
            fresh_client = FakeClient({
                (DEVICE, "GetCompileInfo"): {"message": "成功", "data": [
                    {"type": "INFO", "name": "PLC_1", "info": "构建完成——0 错误，0 警告。",
                     "dateTime": "2000-01-01 00:00:00"},
                ]},
            })
            res_fresh = S.verify_symbol_xml(xml_path, client=fresh_client)
            self.assertTrue(res_fresh["ok"], res_fresh)
            self.assertTrue(res_fresh["freshness"]["checked"])
            self.assertTrue(res_fresh["freshness"]["is_fresh"])

    def test_verify_symbol_xml_via_mcp_server_works_offline(self):
        with tempfile.TemporaryDirectory() as tmp:
            xml_path = os.path.join(tmp, "plc.PLC_1.Application.xml")
            with open(xml_path, "w", encoding="utf-8") as f:
                f.write(SAMPLE_XML)
            with mock.patch.object(grpc_client, "get_client", side_effect=RuntimeError("no ide")):
                resp = server.handle_request({
                    "jsonrpc": "2.0", "id": 10, "method": "tools/call",
                    "params": {"name": "ifaeasy_verify_symbol_xml",
                               "arguments": {"xml_path": xml_path, "expected_symbols": ["Application.GVL_HMI.xStart"]}},
                }, client=None)
        self.assertFalse(resp["result"]["isError"])
        data = json.loads(resp["result"]["content"][0]["text"])
        self.assertTrue(data["ok"])
        self.assertEqual(data["handoff"]["symbols"][0]["symbol"], "Application.GVL_HMI.xStart")


if __name__ == "__main__":
    unittest.main(verbosity=2)
