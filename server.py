"""Lightweight local server for the astonat.cloud splash & command portal."""

import ctypes
import http.server
import json
import os
import re
import shutil
import socket
import socketserver
import subprocess
import threading
import time
import urllib.error
import urllib.request
import winreg
from datetime import datetime
from pathlib import Path

PORT = int(os.environ.get("ASTONAT_PORTAL_PORT", "8888"))
PUBLIC_DIR = Path(__file__).resolve().parent / "public"
LOG_FILE = Path(__file__).resolve().parent / "connection_drops.log"
CHECK_PORTS = [1984, 8085, 8096, 8384, 8765, 47990, 48720, 48920]

NET_LOCK = threading.Lock()
NET_STATE = {
    "router_ok": True,
    "router_ms": None,
    "internet_ok": True,
    "internet_ms": None,
    "last_check": None,
    "drops": [],
}

LAUNCHERS = {
    "copilot": {
        "exe": r"C:\ArtemisSuite\ArtemisSuite_AllInOne\ArtemisSuite\support-copilot\pc-bridge\Start_Copilot_Bridge.bat",
        "args": [],
        "cwd": r"C:\ArtemisSuite\ArtemisSuite_AllInOne\ArtemisSuite\support-copilot\pc-bridge",
    },
    "deckvault": {
        "exe": r"C:\DeckVault\app\DeckVault.exe",
        "args": ["--app"],
        "cwd": r"C:\DeckVault\app",
    },
}


class MEMORYSTATUSEX(ctypes.Structure):
    _fields_ = [
        ("dwLength", ctypes.c_ulong),
        ("dwMemoryLoad", ctypes.c_ulong),
        ("ullTotalPhys", ctypes.c_ulonglong),
        ("ullAvailPhys", ctypes.c_ulonglong),
        ("ullTotalPageFile", ctypes.c_ulonglong),
        ("ullAvailPageFile", ctypes.c_ulonglong),
        ("ullTotalVirtual", ctypes.c_ulonglong),
        ("ullAvailVirtual", ctypes.c_ulonglong),
        ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
    ]


def is_port_open(port: int) -> bool:
    """Return True if localhost TCP port accepts a connection."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.25)
        return sock.connect_ex(("127.0.0.1", port)) == 0


def ping_host(host: str) -> tuple[bool, int | None]:
    """Ping a host once without flashing a console window; return (ok, latency_ms)."""
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    try:
        res = subprocess.run(
            ["ping", "-n", "1", "-w", "1500", host],
            capture_output=True,
            text=True,
            timeout=3,
            creationflags=flags,
        )
        ok = res.returncode == 0
        m = re.search(r"time[=<]\s*(\d+)\s*ms", res.stdout, re.IGNORECASE)
        ms = int(m.group(1)) if m else (0 if ok and "time<1ms" in res.stdout.lower() else None)
        return ok, ms
    except Exception:
        return False, None


def connection_monitor_loop():
    """Continuously ping router and 1.1.1.1 every 5s and log drops."""
    active_drop = None
    while True:
        r_ok, r_ms = ping_host("192.168.0.1")
        i_ok, i_ms = ping_host("1.1.1.1")
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        now_ts = time.time()

        with NET_LOCK:
            NET_STATE["router_ok"] = r_ok
            NET_STATE["router_ms"] = r_ms
            NET_STATE["internet_ok"] = i_ok
            NET_STATE["internet_ms"] = i_ms
            NET_STATE["last_check"] = now_str

            if not r_ok or not i_ok:
                cause = "Router / Local Network (192.168.0.1 failed)" if not r_ok else "ISP / Modem (router OK, 1.1.1.1 failed)"
                if active_drop is None:
                    active_drop = {"start": now_str, "start_ts": now_ts, "cause": cause}
                elif not r_ok:
                    active_drop["cause"] = cause
            elif active_drop is not None:
                dur = max(1, int(round(now_ts - active_drop["start_ts"])))
                entry = {
                    "start": active_drop["start"],
                    "end": now_str,
                    "duration_s": dur,
                    "cause": active_drop["cause"],
                }
                NET_STATE["drops"].insert(0, entry)
                NET_STATE["drops"] = NET_STATE["drops"][:50]
                try:
                    with LOG_FILE.open("a", encoding="utf-8") as fh:
                        fh.write(f"[{entry['start']} -> {entry['end']}] ({dur}s) {entry['cause']}\n")
                except Exception:
                    pass
                active_drop = None

        time.sleep(5)


def get_cpu_name() -> str | None:
    """Read CPU model name from Windows registry."""
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as key:
            name, _ = winreg.QueryValueEx(key, "ProcessorNameString")
            return " ".join(str(name).split())
    except Exception:
        return None


def get_cpu_pct() -> int | None:
    """Measure total CPU usage % over a short 150ms window using Win32 GetSystemTimes."""
    class FILETIME(ctypes.Structure):
        _fields_ = [("dwLowDateTime", ctypes.c_ulong), ("dwHighDateTime", ctypes.c_ulong)]

    def _read():
        idle, kernel, user = FILETIME(), FILETIME(), FILETIME()
        ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user))
        i = (idle.dwHighDateTime << 32) | idle.dwLowDateTime
        k = (kernel.dwHighDateTime << 32) | kernel.dwLowDateTime
        u = (user.dwHighDateTime << 32) | user.dwLowDateTime
        return i, k + u

    try:
        i1, t1 = _read()
        time.sleep(0.15)
        i2, t2 = _read()
        dt = t2 - t1
        di = i2 - i1
        return max(0, min(100, int(round((dt - di) * 100 / dt)))) if dt > 0 else 0
    except Exception:
        return None


def get_gpu_stats() -> dict:
    """Query NVIDIA GPU name, utilization %, and VRAM via nvidia-smi (auto-detects upgrades)."""
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    try:
        res = subprocess.run(
            [
                "nvidia-smi",
                "--query-gpu=name,utilization.gpu,memory.used,memory.total",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            timeout=2,
            creationflags=flags,
        )
        if res.returncode == 0 and res.stdout.strip():
            parts = [p.strip() for p in res.stdout.strip().splitlines()[0].split(",")]
            if len(parts) >= 4:
                name, util, used_mb, total_mb = parts[0], int(float(parts[1])), float(parts[2]), float(parts[3])
                return {
                    "gpu_name": name,
                    "gpu_pct": util,
                    "vram_used_gb": round(used_mb / 1024, 1),
                    "vram_total_gb": round(total_mb / 1024, 1),
                    "vram_pct": int(round(used_mb * 100 / total_mb)) if total_mb > 0 else 0,
                }
    except Exception:
        pass
    return {"gpu_name": None, "gpu_pct": None, "vram_used_gb": None, "vram_total_gb": None, "vram_pct": None}


def get_system_stats() -> dict:
    """Return lightweight live PC telemetry including CPU, RAM, GPU/VRAM, Disk, and Uptime."""
    mem = MEMORYSTATUSEX()
    mem.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(mem))

    total_ram_gb = round(mem.ullTotalPhys / (1024**3), 1)
    used_ram_gb = round((mem.ullTotalPhys - mem.ullAvailPhys) / (1024**3), 1)

    disk = shutil.disk_usage("C:\\")
    total_disk_gb = round(disk.total / (1024**3), 1)
    free_disk_gb = round(disk.free / (1024**3), 1)

    uptime_ms = ctypes.windll.kernel32.GetTickCount64()
    uptime_s = int(uptime_ms // 1000)
    days, rem = divmod(uptime_s, 86400)
    hours, rem = divmod(rem, 3600)
    mins, _ = divmod(rem, 60)
    uptime_str = f"{days}d {hours}h {mins}m" if days else f"{hours}h {mins}m"

    gpu = get_gpu_stats()
    return {
        "hostname": socket.gethostname(),
        "cpu_name": get_cpu_name(),
        "cpu_pct": get_cpu_pct(),
        "ram_used_gb": used_ram_gb,
        "ram_total_gb": total_ram_gb,
        "ram_pct": mem.dwMemoryLoad,
        "disk_free_gb": free_disk_gb,
        "disk_total_gb": total_disk_gb,
        "uptime": uptime_str,
        **gpu,
    }


class PortalHandler(http.server.SimpleHTTPRequestHandler):
    """Serve static portal assets, live port status, system telemetry, and launchers."""

    extensions_map = {
        **http.server.SimpleHTTPRequestHandler.extensions_map,
        ".webmanifest": "application/manifest+json",
    }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(PUBLIC_DIR), **kwargs)

    def _send_json(self, code: int, data: dict):
        payload = json.dumps(data).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        host = (self.headers.get("Host") or "").split(":")[0].lower()
        if self.path == "/api/status":
            self._send_json(200, {str(p): is_port_open(p) for p in CHECK_PORTS})
            return
        if self.path == "/api/system":
            self._send_json(200, get_system_stats())
            return
        if self.path == "/api/network":
            with NET_LOCK:
                snapshot = {
                    "router_ok": NET_STATE["router_ok"],
                    "router_ms": NET_STATE["router_ms"],
                    "internet_ok": NET_STATE["internet_ok"],
                    "internet_ms": NET_STATE["internet_ms"],
                    "last_check": NET_STATE["last_check"],
                    "drops": list(NET_STATE["drops"]),
                }
            self._send_json(200, snapshot)
            return
        if self.path.startswith("/api/tray/"):
            self._proxy_tray("GET")
            return
        if self.path in ("/", "") and host == "portal.astonat.cloud":
            self.path = "/portal.html"
        elif self.path == "/portal":
            self.path = "/portal.html"
        super().do_GET()

    def _proxy_tray(self, method: str):
        target = "http://127.0.0.1:8787/api/" + self.path.split("/api/tray/", 1)[1]
        body = None
        if method == "POST":
            length = int(self.headers.get("Content-Length") or "0")
            body = self.rfile.read(length) if length > 0 else b"{}"
        req = urllib.request.Request(target, data=body, method=method)
        if body is not None:
            req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req, timeout=4) as resp:
                raw = resp.read()
                self.send_response(resp.status)
                self.send_header("Content-Type", resp.headers.get("Content-Type", "application/json"))
                self.send_header("Content-Length", str(len(raw)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(raw)
        except urllib.error.HTTPError as err:
            self._send_json(err.code, {"ok": False, "error": str(err)})
        except Exception as err:
            self._send_json(502, {"ok": False, "error": f"AntiGravityTray unreachable: {err}"})

    def do_POST(self):
        if self.path.startswith("/api/tray/"):
            self._proxy_tray("POST")
            return
        if self.path.startswith("/api/launch/"):
            key = self.path.split("/api/launch/", 1)[1].strip().lower()
            spec = LAUNCHERS.get(key)
            if not spec:
                self._send_json(404, {"ok": False, "error": "Unknown service"})
                return
            exe = Path(spec["exe"])
            if not exe.exists():
                self._send_json(404, {"ok": False, "error": f"Not found: {exe}"})
                return
            creation_flags = getattr(subprocess, "DETACHED_PROCESS", 0x00000008) | getattr(
                subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200
            )
            subprocess.Popen(
                [str(exe), *spec["args"]],
                cwd=spec["cwd"],
                creationflags=creation_flags,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            self._send_json(200, {"ok": True, "launched": key})
            return
        self._send_json(404, {"ok": False, "error": "Not found"})

    def log_message(self, format, *args):
        pass


if __name__ == "__main__":
    threading.Thread(target=connection_monitor_loop, daemon=True).start()
    socketserver.ThreadingTCPServer.allow_reuse_address = True
    with socketserver.ThreadingTCPServer(("127.0.0.1", PORT), PortalHandler) as httpd:
        print(f"Astonat.cloud portal listening on http://127.0.0.1:{PORT}")
        httpd.serve_forever()
