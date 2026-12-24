# -*- coding: utf-8 -*-
"""iFA Evolution install discovery, extension config patch, and process bootstrap."""
import os
import re
import subprocess
import time

DEFAULT_IFA_EXE = r"C:\Inovance\iFA Evolution\Bin\iFA.exe"
DEFAULT_IFA_HOST_EXE = r"C:\Inovance\iFA Evolution\Bin\Api\FA.OpenApi.Host.exe"
COMMON_IFA_ROOTS = (
    r"C:\Inovance\iFA Evolution",
    r"D:\Application\iFA Evolution",
    r"C:\Program Files\Inovance\iFA Evolution",
    r"C:\Program Files (x86)\Inovance\iFA Evolution",
)


def _norm_path(p):
    return p.strip().strip('"').strip() if isinstance(p, str) else ""


def _host_from_exe(exe):
    return os.path.join(os.path.dirname(exe), "Api", "FA.OpenApi.Host.exe")


def _paths_from_root(root):
    root = _norm_path(root)
    if not root:
        return None
    exe = os.path.join(root, "Bin", "iFA.exe")
    if os.path.isfile(exe):
        return exe, _host_from_exe(exe)
    return None


def _paths_from_env_path(p):
    p = _norm_path(p)
    if not p:
        return None
    if os.path.isdir(p):
        return _paths_from_root(p)
    if os.path.isfile(p):
        return p, _host_from_exe(p)
    return None


def _registry_install_locations():
    locs = []
    try:
        import winreg
    except Exception:
        return locs
    paths = [
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
    ]
    for hive, sub in paths:
        try:
            with winreg.OpenKey(hive, sub) as root:
                i = 0
                while True:
                    try:
                        name = winreg.EnumKey(root, i)
                    except OSError:
                        break
                    i += 1
                    try:
                        with winreg.OpenKey(root, name) as k:
                            try:
                                display = winreg.QueryValueEx(k, "DisplayName")[0]
                            except OSError:
                                continue
                            if "ifa evolution" not in str(display).lower():
                                continue
                            loc = ""
                            try:
                                loc = _norm_path(str(winreg.QueryValueEx(k, "InstallLocation")[0] or ""))
                            except OSError:
                                pass
                            if not loc:
                                try:
                                    un = _norm_path(str(winreg.QueryValueEx(k, "UninstallString")[0] or ""))
                                except OSError:
                                    un = ""
                                if un:
                                    loc = os.path.dirname(un)
                            if loc and loc not in locs:
                                locs.append(loc)
                    except OSError:
                        continue
        except OSError:
            continue
    return locs


def discover_ifa():
    """Locate the iFA Evolution install.

    Priority: IFA_EXE/IFA_HOST_EXE env (only if the file exists) ->
    registry InstallLocation -> common install dirs -> legacy default.
    Returns (ifa_exe, host_exe, source).
    """
    env_exe = _norm_path(os.environ.get("IFA_EXE", ""))
    env_host = _norm_path(os.environ.get("IFA_HOST_EXE", ""))

    hit = _paths_from_env_path(env_exe) if env_exe else None
    if hit:
        exe, host = hit
        if env_host and os.path.isfile(env_host):
            host = env_host
        return exe, host, "env"
    if env_host and os.path.isfile(env_host):
        root = os.path.dirname(os.path.dirname(os.path.dirname(env_host)))
        hit = _paths_from_root(root)
        if hit:
            return hit[0], env_host, "env"

    for loc in _registry_install_locations():
        hit = _paths_from_root(loc)
        if hit:
            return hit[0], hit[1], "registry"

    for root in COMMON_IFA_ROOTS:
        hit = _paths_from_root(root)
        if hit:
            return hit[0], hit[1], "common"

    exe = env_exe or DEFAULT_IFA_EXE
    host = env_host or (_host_from_exe(exe) if env_exe else DEFAULT_IFA_HOST_EXE)
    return exe, host, "default"


IFA_EXE, IFA_HOST_EXE, IFA_PATH_SOURCE = discover_ifa()
IFA_HOST_DIR = os.path.dirname(IFA_HOST_EXE)
START_TIMEOUT_MS = int(os.environ.get("IFA_START_TIMEOUT_MS", "300000"))
CALL_TIMEOUT_MS = int(os.environ.get("IFA_CALL_TIMEOUT_MS", "180000"))
AUTO_START = os.environ.get("IFA_AUTO_START", "1") == "1"
FIXED_PORT = os.environ.get("IFA_API_PORT", "").strip()


def patch_openapi_config_text(text):
    """Enable the extension switch in iFA.dll.config text.

    Returns (new_text, status): status is "patched", "already-enabled" or
    "key-not-found".
    """
    if re.search(r'key=["\']OpenAPIExtension["\'][^>]*value=["\']False["\']', text):
        new_text, n = re.subn(
            r'(key=["\']OpenAPIExtension["\'][^>]*value=["\'])False(["\'])',
            r'\g<1>True\g<2>', text)
        if n:
            return new_text, "patched"
    if re.search(r'key=["\']OpenAPIExtension["\'][^>]*value=["\']True["\']', text):
        return text, "already-enabled"
    return text, "key-not-found"


def _config_path(ifa_exe):
    return os.path.join(os.path.dirname(ifa_exe), "iFA.dll.config")


def read_openapi_config_state(ifa_exe):
    cfg = _config_path(ifa_exe)
    if not os.path.isfile(cfg):
        return "missing"
    try:
        with open(cfg, "r", encoding="utf-8") as f:
            text = f.read()
    except Exception:
        return "unknown"
    _, status = patch_openapi_config_text(text)
    if status == "already-enabled":
        return "enabled"
    if status == "patched":
        return "disabled"
    return "unknown"


def ensure_openapi_enabled(ifa_exe):
    cfg = _config_path(ifa_exe)
    out = {"status": "missing", "config": cfg, "backup": None}
    if not os.path.isfile(cfg):
        return out
    try:
        with open(cfg, "r", encoding="utf-8") as f:
            text = f.read()
        new_text, status = patch_openapi_config_text(text)
        out["status"] = status
        if status == "patched":
            bak = cfg + ".bak-ifaeasy"
            if not os.path.isfile(bak):
                with open(bak, "w", encoding="utf-8") as f:
                    f.write(text)
                out["backup"] = bak
            with open(cfg, "w", encoding="utf-8") as f:
                f.write(new_text)
    except Exception as e:
        out["status"] = "error"
        out["error"] = repr(e)
    return out


def proc_exists(exe_path):
    base = os.path.basename(exe_path)
    name = os.path.splitext(base)[0].lower()
    try:
        out = subprocess.check_output(
            ["tasklist", "/FI", "IMAGENAME eq %s" % base],
            shell=True, stderr=subprocess.STDOUT, creationflags=0x08000000)
        return name.encode() in out.lower()
    except Exception:
        return False


def start_host(host_exe):
    if not os.path.isfile(host_exe):
        return False
    try:
        subprocess.Popen([host_exe], cwd=os.path.dirname(host_exe),
                         creationflags=0x08000000 | 0x00000008)
        return True
    except Exception:
        return False


def start_ide(ifa_exe):
    if proc_exists(ifa_exe):
        return
    if os.path.isfile(ifa_exe):
        try:
            subprocess.Popen([ifa_exe], creationflags=0x00000008)
        except Exception:
            pass


def _raw_call(channel, service, method, payload, timeout):
    return channel.unary_unary(
        "/%s/%s" % (service, method),
        request_serializer=lambda m: m,
        response_deserializer=lambda b: b,
    )(payload, timeout=timeout)


def launch_ide_via_host(host_exe):
    try:
        import grpc
    except Exception:
        return False
    start_host(host_exe)
    for _ in range(20):
        ch = grpc.insecure_channel("127.0.0.1:5000")
        try:
            grpc.channel_ready_future(ch).result(timeout=1.5)
            _raw_call(ch, "Application.v1.IFaApplicationService", "RunAsWindow", b"", timeout=15)
            ch.close()
            return True
        except Exception:
            ch.close()
            time.sleep(1.0)
    return False


def restart_ide(ifa_exe, host_exe):
    try:
        subprocess.call(["taskkill", "/F", "/IM", os.path.basename(ifa_exe)],
                        creationflags=0x08000000)
    except Exception:
        pass
    deadline = time.time() + 10.0
    while proc_exists(ifa_exe) and time.time() < deadline:
        time.sleep(0.5)
    time.sleep(1.0)
    launch_ide_via_host(host_exe)
    start_ide(ifa_exe)
