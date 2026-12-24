import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from ifaeasy import tools_device as D
from tests.fake_client import FakeClient

DEVICE = "DeviceSystem.v1.IDeviceSystemService"
LOGIC = "OpenApiLogic.v1.ILogicDeviceService"

TYPES = [
    {"name": "EVO410-A12P16(N16)", "versions": ["V1.8", "V1.7", "V1.5"]},
    {"name": "EVO523-0808TN(TP)", "versions": ["V1.8", "V1.6"]},
]


def make_client():
    items = [{"identity": "dev1", "name": "PLC_1", "deviceMD5": "md5-1", "diviceType": 1, "rootDeviceId": "dev1"}]

    def get_items(data):
        return {"message": "成功", "data": [dict(x) for x in items]}

    def create(data):
        if data["deviceName"] == "PLC_1":
            return {"code": 20012, "message": "相同名称的对象已存在！"}
        item = {"identity": "dev-" + data["deviceName"], "name": data["deviceName"],
                "deviceMD5": "md5-new", "diviceType": 1, "rootDeviceId": "dev-" + data["deviceName"]}
        items.append(item)
        return {"message": "成功", "data": item}

    def rename(data):
        for it in items:
            if it["identity"] == data["deviceId"]:
                it["name"] = data["name"]
        # real API sometimes returns this odd error even though rename took effect
        return {"code": 2, "message": "Interceptors failed to set a return value"}

    def delete(data):
        items[:] = [it for it in items if it["identity"] != data["deviceId"]]
        return {"message": "成功", "data": True}

    def md5_by_model(data):
        if data["deviceModel"] == "EVO410-A12P16(N16)":
            return {"message": "成功", "data": '"md5-1"'}
        if data["deviceModel"] == "EVO523-0808TN(TP)":
            return {"message": "成功", "data": '"md5-2"'}
        return {"code": 10038, "message": "获取Md5码失败！"}

    def replace_type(data):
        for it in items:
            if it["identity"] == data["deviceId"]:
                it["deviceMD5"] = data["deviceTypeMd5Code"]
        return {"message": "成功", "data": True}

    handlers = {
        (DEVICE, "GetDeviceItems"): get_items,
        (DEVICE, "GetAllControllerDeviceTypeInfos"): {"message": "成功", "data": TYPES},
        (DEVICE, "CreateDeviceByTypeName"): create,
        (DEVICE, "RenameDevice"): rename,
        (DEVICE, "DeleteDevice"): delete,
        (DEVICE, "GetMd5CodeByDeviceName"): md5_by_model,
        (DEVICE, "ReplaceDeviceType"): replace_type,
        (DEVICE, "GetDevicePortItems"): {"message": "成功", "data": [
            {"portName": "LAN1", "portID": "port-lan1", "portType": 196608}]},
        (DEVICE, "GetDeviceProtocolItems"): {"message": "成功"},
        (LOGIC, "GetDeviceIPInProject"): {"message": "成功", "data": [
            {"lanName": "LAN1", "IsUseGateway": True, "IpAddress": "192.168.1.88",
             "SubnetMask": "255.255.255.0", "Gateway": "192.168.1.1"}]},
        (LOGIC, "GetHardwareNodes"): {"message": "成功", "data": [
            {"identity": "hw1", "name": "Inovance_Bus", "type": "Logic_Port_LocalBus",
             "children": [{"identity": "hw2", "name": "Module_1", "type": "Logic_HardwareDevice"}]}]},
        (LOGIC, "GetModuleInfo"): lambda data: {
            "message": "成功",
            "data": {"deviceInfo": {"deviceId": data.get("nodeId"), "name": "node-" + str(data.get("nodeId"))},
                     "attribute": {"Disabled": "False"}, "busTask": {}}},
    }
    return FakeClient(handlers)


class DeviceToolTests(unittest.TestCase):
    def test_device_types_and_keyword_filter(self):
        client = make_client()
        res = D.device_types(client)
        self.assertTrue(res["ok"])
        self.assertEqual(res["count"], 2)
        res = D.device_types(client, "evo523")
        self.assertEqual(res["count"], 1)
        self.assertEqual(res["types"][0]["name"], "EVO523-0808TN(TP)")

    def test_create_device_default_and_explicit_version(self):
        client = make_client()
        res = D.create_device(client, "EVO410-A12P16(N16)", "PLC_2")
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["device"]["identity"], "dev-PLC_2")
        self.assertEqual(res["device"]["version"], "V1.8")
        cr = [c for c in client.calls if c[1] == "CreateDeviceByTypeName"][0][2]
        self.assertEqual(cr, {"typeName": "EVO410-A12P16(N16)", "deviceName": "PLC_2",
                              "deviceVersion": "V1.8", "parentNodeId": ""})

        client = make_client()
        res = D.create_device(client, "EVO410-A12P16(N16)", "PLC_3", "V1.5")
        self.assertTrue(res["ok"], res)
        cr = [c for c in client.calls if c[1] == "CreateDeviceByTypeName"][0][2]
        self.assertEqual(cr["deviceVersion"], "V1.5")

        res = D.create_device(client, "EVO410-A12P16(N16)", "PLC_1")
        self.assertFalse(res["ok"])
        self.assertEqual(res["stage"], "validate")
        res = D.create_device(client, "NOPE", "PLC_4")
        self.assertFalse(res["ok"])
        self.assertEqual(res["stage"], "validate")
        res = D.create_device(client, "EVO410-A12P16(N16)", "PLC_4", "V9.9")
        self.assertFalse(res["ok"])
        self.assertEqual(res["stage"], "validate")

    def test_rename_device_verifies_by_readback_despite_odd_response(self):
        client = make_client()
        res = D.rename_device(client, "PLC_1", "PLC_1R")
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["device"]["name"], "PLC_1R")
        calls = [c for c in client.calls if c[1] == "GetDeviceItems"]
        self.assertEqual(len(calls), 2)
        self.assertTrue(res["warnings"])

        client = make_client()
        res = D.rename_device(client, "PLC_1", "PLC_1")
        self.assertFalse(res["ok"])
        res = D.rename_device(client, "NoSuch", "X")
        self.assertFalse(res["ok"])
        self.assertEqual(res["stage"], "validate")

    def test_delete_device(self):
        client = make_client()
        res = D.delete_device(client, "PLC_1")
        self.assertTrue(res["ok"], res)
        self.assertEqual([c for c in client.calls if c[1] == "DeleteDevice"][0][2], {"deviceId": "dev1"})
        res = D.delete_device(client, "PLC_1")
        self.assertFalse(res["ok"])
        self.assertEqual(res["stage"], "validate")

    def test_replace_device_type(self):
        client = make_client()
        res = D.replace_device_type(client, "PLC_1", "EVO523-0808TN(TP)")
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["stage"], "replaced")
        self.assertEqual(res["device"]["old_md5"], "md5-1")
        self.assertEqual(res["device"]["new_md5"], "md5-2")
        rr = [c for c in client.calls if c[1] == "ReplaceDeviceType"][0][2]
        self.assertEqual(rr, {"deviceId": "dev1", "deviceTypeMd5Code": "md5-2"})
        # already same type
        res2 = D.replace_device_type(client, "PLC_1", "EVO523-0808TN(TP)")
        self.assertTrue(res2["ok"])
        self.assertEqual(res2["stage"], "unchanged")
        # unknown type
        res3 = D.replace_device_type(client, "PLC_1", "NOPE")
        self.assertFalse(res3["ok"])
        self.assertEqual(res3["stage"], "validate")

    def test_device_info_collects_ports_ip_and_hardware(self):
        client = make_client()
        res = D.device_info(client, "PLC_1")
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["device"]["name"], "PLC_1")
        self.assertEqual(res["ports"][0]["portName"], "LAN1")
        self.assertEqual(res["ip"][0]["IpAddress"], "192.168.1.88")
        self.assertEqual(res["hardware_nodes"][0]["name"], "Inovance_Bus")
        self.assertEqual(res["protocols"], [])

    def test_add_io_module(self):
        client = FakeClient({
            (DEVICE, "GetDeviceItems"): {"message": "成功", "data": [
                {"identity": "dev1", "name": "PLC_1", "deviceMD5": "md5-1", "diviceType": 1}]},
            ("Project.Extension.v1.IProjectExtensionService", "AddInputOutputModule"):
                {"message": "成功", "data": [
                    {"identity": "mod1", "name": "GL20_1600END", "deviceMD5": "mod-md5", "diviceType": 3,
                     "rootDeviceId": "mod1"}]},
        })
        res = D.add_io_module(client, "PLC_1", "GL20-1600END", 1)
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["modules"][0]["identity"], "mod1")
        self.assertEqual(res["modules"][0]["name"], "GL20_1600END")
        req = [c for c in client.calls if c[1] == "AddInputOutputModule"][0][2]
        self.assertEqual(req, {"plcName": "PLC_1", "iOTypeName": "GL20-1600END", "count": 1})
        res = D.add_io_module(client, "PLC_1", "", 1)
        self.assertFalse(res["ok"])
        self.assertEqual(res["stage"], "validate")
        res = D.add_io_module(client, "PLC_1", "GL20-1600END", 0)
        self.assertFalse(res["ok"])

    def test_add_subdevice_kinds(self):
        calls = []

        def rec(name):
            def h(data):
                calls.append((name, data))
                return {"message": "成功", "data": [
                    {"identity": "m-" + name, "name": name + "_mod", "deviceMD5": "md5",
                     "diviceType": 3, "rootDeviceId": "root"}]}
            return h

        client = FakeClient({
            (DEVICE, "GetDeviceItems"): {"message": "成功", "data": [
                {"identity": "dev1", "name": "PLC_1", "diviceType": 1}]},
            ("Project.Extension.v1.IProjectExtensionService", "AddInputOutputModule"): rec("AddInputOutputModule"),
            ("Project.Extension.v1.IProjectExtensionService", "AddServoSystem"): rec("AddServoSystem"),
            ("Project.Extension.v1.IProjectExtensionService", "AddNetworkSlaveModule"): rec("AddNetworkSlaveModule"),
            ("Project.Extension.v1.IProjectExtensionService", "AddInputOutputModuleOfCoupler"): rec("AddInputOutputModuleOfCoupler"),
        })
        res = D.add_subdevice(client, "PLC_1", "io_module", "GL20-1600END", count=2)
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["kind"], "io_module")
        res = D.add_subdevice(client, "PLC_1", "servo_system", "SV660N", port_name="EtherCAT", count=1)
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["kind"], "servo_system")
        res = D.add_subdevice(client, "PLC_1", "network_slave", "GL20-1600END", port_name="EtherCAT")
        self.assertTrue(res["ok"], res)
        res = D.add_subdevice(client, "PLC_1", "coupler_io", "GL20-1600END", rtu_name="RTU1")
        self.assertTrue(res["ok"], res)
        by_name = {n: d for n, d in calls}
        self.assertEqual(by_name["AddInputOutputModule"], {"plcName": "PLC_1", "iOTypeName": "GL20-1600END", "count": 2})
        self.assertEqual(by_name["AddServoSystem"], {"plcName": "PLC_1", "portName": "EtherCAT",
                                                     "servoTypeName": "SV660N", "count": 1})
        self.assertEqual(by_name["AddNetworkSlaveModule"], {"plcName": "PLC_1", "portName": "EtherCAT",
                                                            "slaveTypeName": "GL20-1600END", "count": 1})
        self.assertEqual(by_name["AddInputOutputModuleOfCoupler"], {"plcName": "PLC_1", "rtuName": "RTU1",
                                                                   "iOTypeName": "GL20-1600END", "count": 1})

        for kwargs in (
            {"kind": "servo_system", "type_name": "SV660N"},
            {"kind": "network_slave", "type_name": "SV660N"},
            {"kind": "coupler_io", "type_name": "GL20-1600END"},
            {"kind": "bogus", "type_name": "X"},
            {"kind": "io_module", "type_name": "GL20-1600END", "count": 0},
        ):
            r = D.add_subdevice(client, "PLC_1", **kwargs)
            self.assertFalse(r["ok"], kwargs)
            self.assertEqual(r["stage"], "validate")

    def test_delete_subdevice(self):
        nodes = [{"identity": "mod1", "name": "GL20_1600END", "type": "Logic_HardwareDevice"}]

        def get_hw(data):
            return {"message": "成功", "data": [dict(n) for n in nodes]}

        def del_sub(data):
            nodes[:] = [n for n in nodes if n["identity"] != data["subDeviceEntityId"]]
            return {"message": "成功", "data": True}

        client = FakeClient({
            (DEVICE, "GetDeviceItems"): {"message": "成功", "data": [
                {"identity": "dev1", "name": "PLC_1", "deviceMD5": "md5-1", "diviceType": 1}]},
            (LOGIC, "GetHardwareNodes"): get_hw,
            (DEVICE, "DeleteSubDevice"): del_sub,
        })
        res = D.delete_subdevice(client, "PLC_1", "GL20_1600END")
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["subdevice"]["identity"], "mod1")
        self.assertEqual([c for c in client.calls if c[1] == "DeleteSubDevice"][0][2],
                         {"subDeviceEntityId": "mod1"})
        res = D.delete_subdevice(client, "PLC_1", "GL20_1600END")
        self.assertFalse(res["ok"])
        self.assertEqual(res["stage"], "validate")

    def test_module_info_node_lookup_and_all(self):
        client = make_client()
        res = D.module_info(client, "PLC_1", "Module_1")
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["node"]["identity"], "hw2")
        self.assertEqual(res["module"]["deviceInfo"]["deviceId"], "hw2")

        res = D.module_info(client, "PLC_1")
        self.assertTrue(res["ok"], res)
        self.assertEqual(len(res["modules"]), 2)

        # same node appearing both top-level and under parent must be deduped
        dup_client = FakeClient({
            (DEVICE, "GetDeviceItems"): {"message": "成功", "data": [
                {"identity": "dev1", "name": "PLC_1", "diviceType": 1}]},
            (LOGIC, "GetHardwareNodes"): {"message": "成功", "data": [
                {"identity": "bus", "name": "Inovance_Bus", "children": [
                    {"identity": "m1", "name": "GL20_1600END"}]},
                {"identity": "m1", "name": "GL20_1600END"}]},
            (LOGIC, "GetModuleInfo"): {"message": "成功", "data": {"deviceInfo": {"deviceId": "m1"}}},
        })
        res = D.module_info(dup_client, "PLC_1")
        self.assertTrue(res["ok"], res)
        self.assertEqual(len(res["modules"]), 2)  # Inovance_Bus + one GL20_1600END (deduped)

        res = D.module_info(client, "PLC_1", "NoSuch")
        self.assertFalse(res["ok"])
        self.assertIn("Inovance_Bus", res["error"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
