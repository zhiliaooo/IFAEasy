# -*- coding: utf-8 -*-
"""Reflective gRPC client for iFA Evolution and connection singleton."""
import socket
import time

import grpc
from grpc_reflection.v1alpha import reflection_pb2, reflection_pb2_grpc
from google.protobuf import descriptor_pb2, descriptor_pool, json_format, message_factory

from ifaeasy import discovery

LOGIC = "OpenApiLogic.v1.ILogicDeviceService"
EXT = "OpenApiLogic.Extension.v1.ILogicDeviceExtentionService"
DEVICE = "DeviceSystem.v1.IDeviceSystemService"
PROJECT = "Project.v1.IProjectService"

CORE_SERVICES = [
    LOGIC,
    EXT,
    DEVICE,
    PROJECT,
    "General.v1.IGeneralService",
]
CALL_TIMEOUT = discovery.CALL_TIMEOUT_MS / 1000.0


def raw_channel_call(channel, service, method, payload, timeout=60.0):
    return channel.unary_unary(
        "/%s/%s" % (service, method),
        request_serializer=lambda m: m,
        response_deserializer=lambda b: b,
    )(payload, timeout=timeout)


def _find_field(desc, key):
    for f in desc.fields:
        if f.name == key or str(f.number) == str(key):
            return f
    return None


def fill_message(msg, data):
    """Fill protobuf message from dict keyed by field name or field number string."""
    desc = msg.DESCRIPTOR
    for k, v in (data or {}).items():
        if str(k).startswith("__"):
            continue
        f = _find_field(desc, k)
        if f is None:
            raise KeyError("field %r not in %s" % (k, desc.full_name))
        if f.is_repeated:
            cont = getattr(msg, f.name)
            for item in v:
                if f.message_type:
                    if isinstance(item, dict):
                        fill_message(cont.add(), item)
                    else:
                        cont.add().CopyFrom(item)
                elif f.enum_type:
                    if isinstance(item, str):
                        cont.append(f.enum_type.values_by_name[item].number)
                    else:
                        cont.append(item)
                else:
                    cont.append(item)
        else:
            if f.message_type:
                sub = getattr(msg, f.name)
                if isinstance(v, dict):
                    fill_message(sub, v)
                elif v is not None:
                    sub.CopyFrom(v)
            elif f.enum_type:
                if isinstance(v, str):
                    setattr(msg, f.name, f.enum_type.values_by_name[v].number)
                else:
                    setattr(msg, f.name, v)
            elif v is not None:
                setattr(msg, f.name, v)
    return msg


def _field_info(f):
    if f.message_type:
        tname = f.message_type.full_name
    elif f.enum_type:
        tname = "enum:" + f.enum_type.full_name
    else:
        tname = str(f.type)
    return {"number": f.number, "name": f.name, "type": tname, "repeated": bool(f.is_repeated)}


class ReflectiveClient:
    def __init__(self, channel):
        self._channel = channel
        self._stub = reflection_pb2_grpc.ServerReflectionStub(channel)
        self._fds = {}
        self._pool = None
        self._classes = {}
        self._fetched = set()

    def close(self):
        try:
            self._channel.close()
        except Exception:
            pass

    # ---- reflection descriptor loading ----
    @staticmethod
    def _norm_name(name):
        while name.startswith(".Protos/"):
            name = name[len(".Protos/"):]
        return name

    def _collect(self, req):
        out = []
        for r in self._stub.ServerReflectionInfo(iter([req]), timeout=20):
            if r.HasField("file_descriptor_response"):
                for b in r.file_descriptor_response.file_descriptor_proto:
                    fd = descriptor_pb2.FileDescriptorProto()
                    fd.ParseFromString(b)
                    name = self._norm_name(fd.name)
                    deps = [self._norm_name(d) for d in fd.dependency]
                    del fd.dependency[:]
                    fd.dependency.extend(deps)
                    fd.name = name
                    if name not in self._fds:
                        self._fds[name] = fd
                        out.append(fd)
                    else:
                        self._merge_fd(self._fds[name], fd)
            elif r.HasField("error_response"):
                raise RuntimeError(r.error_response.error_message)
        return out

    @staticmethod
    def _merge_fd(dst, src):
        for dep in src.dependency:
            if dep not in dst.dependency:
                dst.dependency.append(dep)
        for attr in ("message_type", "enum_type", "service", "extension"):
            existing = {x.name for x in getattr(dst, attr)}
            for item in getattr(src, attr):
                if item.name not in existing:
                    getattr(dst, attr).add().CopyFrom(item)
                    existing.add(item.name)

    def _fetch_symbol(self, symbol):
        if symbol in self._fetched:
            return
        self._fetched.add(symbol)
        self._collect(reflection_pb2.ServerReflectionRequest(file_containing_symbol=symbol))
        self._fetch_dependencies()

    def _fetch_file(self, name):
        for candidate in (name, ".Protos/" + name):
            try:
                self._collect(reflection_pb2.ServerReflectionRequest(file_by_filename=candidate))
                return
            except Exception:
                continue

    def _fetch_dependencies(self):
        for _ in range(50):
            missing = set()
            for fd in list(self._fds.values()):
                for dep in fd.dependency:
                    if dep not in self._fds:
                        missing.add(dep)
            if not missing:
                return
            progressed = False
            for dep in list(missing):
                before = len(self._fds)
                self._fetch_file(dep)
                if len(self._fds) > before:
                    progressed = True
            if not progressed:
                return

    def _ensure_services(self, services):
        to_fetch = [s for s in services if s not in self._fetched]
        if not to_fetch:
            if self._pool is None:
                self._build_pool()
            return
        for s in to_fetch:
            self._fetch_symbol(s)
        self._build_pool()

    def _build_pool(self):
        pool = descriptor_pool.DescriptorPool()
        # Preload well-known protos (reflection often does not serve them).
        for modname in ("google.protobuf.timestamp_pb2", "google.protobuf.empty_pb2",
                        "google.protobuf.wrappers_pb2", "google.protobuf.any_pb2",
                        "google.protobuf.struct_pb2", "google.protobuf.duration_pb2",
                        "google.protobuf.field_mask_pb2", "google.protobuf.source_context_pb2",
                        "google.protobuf.type_pb2", "google.protobuf.api_pb2"):
            try:
                mod = __import__(modname, fromlist=["DESCRIPTOR"])
                wfd = descriptor_pb2.FileDescriptorProto()
                wfd.ParseFromString(mod.DESCRIPTOR.serialized_pb)
                wname = self._norm_name(wfd.name)
                wfd.name = wname
                if wname not in self._fds:
                    try:
                        pool.Add(wfd)
                    except Exception:
                        pass
            except Exception:
                pass
        pending = list(self._fds.values())
        for _ in range(60):
            rest = []
            for fd in pending:
                try:
                    pool.Add(fd)
                except Exception:
                    rest.append(fd)
            if not rest:
                break
            if len(rest) == len(pending):
                break
            pending = rest
        self._pool = pool
        self._classes = {}

    def ensure_service(self, service):
        self._ensure_services([service])
        if self._pool is None:
            raise RuntimeError("descriptor pool unavailable")
        return self._pool.FindServiceByName(service)

    def message_class(self, full_name):
        if full_name not in self._classes:
            desc = self._pool.FindMessageTypeByName(full_name)
            self._classes[full_name] = message_factory.GetMessageClass(desc)
        return self._classes[full_name]

    def call(self, service, method, data=None, timeout=60.0):
        sd = self.ensure_service(service)
        md = sd.methods_by_name[method]
        req = self.message_class(md.input_type.full_name)()
        fill_message(req, data or {})
        raw = raw_channel_call(self._channel, service, method, req.SerializeToString(), timeout)
        resp = self.message_class(md.output_type.full_name)()
        resp.ParseFromString(raw)
        return json_format.MessageToDict(resp, preserving_proto_field_name=True)

    def list_services(self):
        names = []
        try:
            for r in self._stub.ServerReflectionInfo(
                    iter([reflection_pb2.ServerReflectionRequest(list_services="")]), timeout=10):
                if r.HasField("list_services_response"):
                    for s in r.list_services_response.service:
                        if not s.name.startswith("grpc.reflection"):
                            names.append(s.name)
        except Exception:
            pass
        return names

    def _ensure_all_services(self):
        for svc in self.list_services():
            try:
                self.ensure_service(svc)
            except Exception:
                pass

    def describe(self, service=None, method=None, message=None, enum=None):
        if service:
            sd = self.ensure_service(service)
            if method:
                if method not in sd.methods_by_name:
                    return {"error": "method not found", "methods": [m.name for m in sd.methods]}
                md = sd.methods_by_name[method]
                return {
                    "service": service,
                    "method": method,
                    "input": {"name": md.input_type.name,
                              "fields": [_field_info(f) for f in md.input_type.fields]},
                    "output": {"name": md.output_type.name,
                               "fields": [_field_info(f) for f in md.output_type.fields]},
                }
            return {"service": service,
                    "methods": [{"name": m.name, "input": m.input_type.name,
                                 "output": m.output_type.name} for m in sd.methods]}
        if not message and not enum:
            out = []
            for svc in self.list_services():
                try:
                    sd = self.ensure_service(svc)
                    out.append({"service": svc, "methods": len(sd.methods)})
                except Exception:
                    out.append({"service": svc, "methods": None})
            return {"services": out}
        self._ensure_all_services()
        if message:
            short = message.split(".")[-1]
            for fd in self._fds.values():
                for m in fd.message_type:
                    if m.name == short:
                        full = (fd.package + "." + m.name) if fd.package else m.name
                        try:
                            d = self._pool.FindMessageTypeByName(full)
                            return {"message": full, "fields": [_field_info(f) for f in d.fields]}
                        except KeyError:
                            break
            return {"error": "message not found", "message": message}
        if enum:
            short = enum.split(".")[-1]
            for fd in self._fds.values():
                for e in fd.enum_type:
                    if e.name == short:
                        return {"enum": e.name, "values": {v.name: v.number for v in e.value}}
                for m in fd.message_type:
                    for e in m.enum_type:
                        if e.name == short:
                            return {"enum": e.name, "values": {v.name: v.number for v in e.value}}
            return {"error": "enum not found", "enum": enum}
        return {"services": []}


# ---- connection singleton ----
_state = {"client": None, "channel": None, "port": None, "last_error": ""}


def _port_listening(port):
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(0.4)
    try:
        s.connect(("127.0.0.1", port))
        return True
    except Exception:
        return False
    finally:
        s.close()


def _is_openapi_port(port, timeout=1.5):
    ch = grpc.insecure_channel("127.0.0.1:%d" % port)
    try:
        grpc.channel_ready_future(ch).result(timeout=timeout)
        raw_channel_call(ch, PROJECT, "HasActiveProject", b"", timeout=3.0)
        return True
    except Exception:
        return False
    finally:
        ch.close()


def discover_api_port():
    if discovery.FIXED_PORT:
        try:
            p = int(discovery.FIXED_PORT)
            if _is_openapi_port(p, 2.0):
                return p
        except Exception:
            pass
    for port in range(9000, 9011):
        if _port_listening(port) and _is_openapi_port(port, 1.0):
            return port
    return None


def _wait_for_port(deadline):
    while time.time() < deadline:
        port = discover_api_port()
        if port:
            return port
        time.sleep(2.0)
    return None


def get_client(auto_start=None):
    if _state["client"] is not None:
        return _state["client"]
    if auto_start is None:
        auto_start = discovery.AUTO_START
    port = discover_api_port()
    if port is None and auto_start:
        discovery.launch_ide_via_host(discovery.IFA_HOST_EXE)
        discovery.start_ide(discovery.IFA_EXE)
        port = _wait_for_port(time.time() + discovery.START_TIMEOUT_MS / 1000.0)
    if port is None:
        _state["last_error"] = "iFA Evolution API port not found"
        raise RuntimeError("iFA Evolution API port not found. Start the IDE or check IFA_EXE / IFA_AUTO_START.")
    ch = grpc.insecure_channel("127.0.0.1:%d" % port)
    grpc.channel_ready_future(ch).result(timeout=10)
    client = ReflectiveClient(ch)
    _state.update({"client": client, "channel": ch, "port": port, "last_error": ""})
    return client


def reset_client():
    if _state["channel"] is not None:
        try:
            _state["channel"].close()
        except Exception:
            pass
    _state.update({"client": None, "channel": None, "port": None})


def current_port():
    return _state.get("port")
