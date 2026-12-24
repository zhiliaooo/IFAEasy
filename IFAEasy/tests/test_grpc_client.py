import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import ifaeasy  # noqa: F401  (adds runtime_pkgs to sys.path)
from google.protobuf import descriptor_pb2, descriptor_pool, message_factory

from types import SimpleNamespace
from ifaeasy.grpc_client import ReflectiveClient, fill_message


def _demo_item_class():
    fdp = descriptor_pb2.FileDescriptorProto()
    fdp.name = "demo_test.proto"
    fdp.package = "demo"
    fdp.syntax = "proto3"

    enum = fdp.enum_type.add()
    enum.name = "Color"
    enum.value.add(name="RED", number=0)
    enum.value.add(name="BLUE", number=1)

    inner = fdp.message_type.add()
    inner.name = "Inner"
    f = inner.field.add()
    f.name, f.number, f.label, f.type = "value", 1, 1, 9

    item = fdp.message_type.add()
    item.name = "Item"
    f = item.field.add()
    f.name, f.number, f.label, f.type = "name", 1, 1, 9
    f = item.field.add()
    f.name, f.number, f.label, f.type, f.type_name = "color", 2, 1, 14, ".demo.Color"
    f = item.field.add()
    f.name, f.number, f.label, f.type, f.type_name = "inner", 3, 1, 11, ".demo.Inner"
    f = item.field.add()
    f.name, f.number, f.label, f.type = "tags", 4, 3, 9

    pool = descriptor_pool.DescriptorPool()
    pool.Add(fdp)
    desc = pool.FindMessageTypeByName("demo.Item")
    return message_factory.GetMessageClass(desc)


class GrpcClientTests(unittest.TestCase):
    def test_fill_message_by_name_number_nested_repeated_enum(self):
        Item = _demo_item_class()
        msg = fill_message(Item(), {"name": "a", 2: "BLUE", "inner": {"value": "x"}, "tags": ["t1", "t2"]})
        self.assertEqual(msg.name, "a")
        self.assertEqual(msg.color, 1)
        self.assertEqual(msg.inner.value, "x")
        self.assertEqual(list(msg.tags), ["t1", "t2"])

    def test_fill_message_enum_by_number_and_empty(self):
        Item = _demo_item_class()
        msg = fill_message(Item(), {"color": 1, "inner": {}})
        self.assertEqual(msg.color, 1)
        self.assertEqual(msg.inner.value, "")

    def test_fill_message_unknown_field_raises_key_error(self):
        Item = _demo_item_class()
        with self.assertRaises(KeyError):
            fill_message(Item(), {"nope": 1})

    def test_describe_without_args_uses_list_services(self):
        c = object.__new__(ReflectiveClient)
        c.list_services = lambda: ["S1", "S2"]
        c.ensure_service = lambda name: SimpleNamespace(methods=[1, 2] if name == "S1" else [1])
        out = c.describe()
        self.assertEqual(out["services"], [
            {"service": "S1", "methods": 2},
            {"service": "S2", "methods": 1},
        ])


if __name__ == "__main__":
    unittest.main(verbosity=2)
