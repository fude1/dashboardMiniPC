#!/usr/bin/env python3
"""Mini PC local status dashboard — LAN-reachable."""

from __future__ import annotations

import json
import os
import platform
import socket
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

import psutil
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from casa_proxy import get_proxy

BOOT_TS = psutil.boot_time()
STATIC = Path(__file__).resolve().parent / "static"

app = FastAPI(title="aicodelinux status", docs_url=None, redoc_url=None)
app.mount("/static", StaticFiles(directory=STATIC), name="static")


def _run(cmd: list[str], timeout: float = 2.0) -> str:
    try:
        out = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        return (out.stdout or "").strip()
    except (OSError, subprocess.TimeoutExpired):
        return ""


def wifi_info() -> dict:
    link = _run(["iw", "wlp3s0", "link"])
    if "Not connected" in link or not link:
        # try any wireless iface
        for iface in psutil.net_if_addrs():
            if iface.startswith(("wl", "wlan")):
                link = _run(["iw", iface, "link"])
                if link and "Not connected" not in link:
                    break
        else:
            return {"connected": False}

    info: dict = {"connected": True, "iface": "wlp3s0"}
    for line in link.splitlines():
        line = line.strip()
        if line.startswith("Connected to "):
            info["bssid"] = line.split()[2]
        elif line.startswith("SSID:"):
            info["ssid"] = line.split(":", 1)[1].strip()
        elif line.startswith("signal:"):
            # e.g. signal: -50 dBm
            parts = line.split()
            try:
                info["signal_dbm"] = int(parts[1])
            except (IndexError, ValueError):
                pass
        elif line.startswith("freq:"):
            try:
                info["freq_mhz"] = float(line.split(":")[1].strip())
            except (IndexError, ValueError):
                pass
        elif "tx bitrate:" in line:
            info["tx_bitrate"] = line.split(":", 1)[1].strip()
        elif line.startswith("RX:") and "bytes" in line:
            info["rx"] = line
        elif line.startswith("TX:") and "bytes" in line:
            info["tx"] = line
    return info


def tailscale_info() -> dict:
    raw = _run(["tailscale", "status", "--json"], timeout=3.0)
    if not raw:
        active = _run(["systemctl", "is-active", "tailscaled"])
        return {"running": active == "active", "self": None, "peers_online": 0}
    try:
        data = json.loads(raw)
    except Exception:
        return {"running": True, "self": None, "peers_online": 0}

    self_node = data.get("Self") or {}
    peers = data.get("Peer") or {}
    online = sum(1 for p in peers.values() if p.get("Online"))
    addrs = self_node.get("TailscaleIPs") or []
    return {
        "running": True,
        "hostname": self_node.get("HostName"),
        "ips": addrs,
        "peers_online": online,
        "peers_total": len(peers),
        "dns_name": (self_node.get("DNSName") or "").rstrip("."),
    }


def cpu_temp_c() -> float | None:
    try:
        temps = psutil.sensors_temperatures()
    except Exception:
        return None
    if not temps:
        return None
    for key in ("coretemp", "cpu_thermal", "acpitz", "k10temp"):
        if key in temps and temps[key]:
            return float(temps[key][0].current)
    # any first reading
    for entries in temps.values():
        if entries:
            return float(entries[0].current)
    return None


def net_ifaces() -> list[dict]:
    stats = psutil.net_if_stats()
    addrs = psutil.net_if_addrs()
    result = []
    for name, addr_list in addrs.items():
        if name == "lo":
            continue
        st = stats.get(name)
        ipv4 = [
            a.address
            for a in addr_list
            if a.family == socket.AF_INET
        ]
        ipv6 = [
            a.address
            for a in addr_list
            if a.family == socket.AF_INET6 and not a.address.startswith("fe80")
        ]
        result.append(
            {
                "name": name,
                "up": bool(st.isup) if st else False,
                "speed_mbps": st.speed if st else 0,
                "ipv4": ipv4,
                "ipv6": ipv6,
            }
        )
    return result


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/casa")
def casa_page():
    """Sezione Casa (luci/presenza) — UI da DashboardGardaTech HomeLights."""
    return FileResponse(STATIC / "casa.html")


def _casa_forward(method: str, path: str, payload: dict | None = None):
    proxy = get_proxy()
    if not proxy.configured():
        raise HTTPException(
            503,
            "Casa API non configurata (CASA_API_PASSWORD / CASA_API_BASE)",
        )
    try:
        return proxy.request(method, path, payload)
    except Exception as e:
        raise HTTPException(502, str(e)) from e


@app.get("/api/home/lan")
def api_home_lan():
    return _casa_forward("GET", "/api/home/lan")


@app.put("/api/home/lan/commands")
async def api_home_lan_commands(request: Request):
    body = await request.json()
    lights = body.get("lights") if isinstance(body, dict) else None
    return _casa_forward("PUT", "/api/home/lan/commands", {"lights": lights})


@app.get("/api/home/boiler")
def api_home_boiler():
    return _casa_forward("GET", "/api/home/boiler")


@app.put("/api/home/boiler")
async def api_home_boiler_put(request: Request):
    body = await request.json()
    if not isinstance(body, dict):
        raise HTTPException(400, "body non valido")
    return _casa_forward("PUT", "/api/home/boiler", body)


@app.get("/api/casa/meta")
def api_casa_meta():
    proxy = get_proxy()
    return {
        "configured": proxy.configured(),
        "upstream": proxy.base,
        "user": proxy.username,
    }


@app.get("/api/status")
def status():
    # prime cpu percent
    cpu_pct = psutil.cpu_percent(interval=0.15)
    per_cpu = psutil.cpu_percent(interval=None, percpu=True)
    vm = psutil.virtual_memory()
    swap = psutil.swap_memory()
    disk = psutil.disk_usage("/")
    load1, load5, load15 = os.getloadavg()
    now = time.time()

    return {
        "host": {
            "hostname": socket.gethostname(),
            "pretty": "aicodelinux",
            "platform": platform.platform(),
            "kernel": platform.release(),
            "arch": platform.machine(),
            "cpu_model": _cpu_model(),
            "cpu_count": psutil.cpu_count(logical=True),
            "boot_time": datetime.fromtimestamp(BOOT_TS, tz=timezone.utc).isoformat(),
            "uptime_sec": int(now - BOOT_TS),
            "now": datetime.now(tz=timezone.utc).isoformat(),
        },
        "cpu": {
            "percent": cpu_pct,
            "per_cpu": per_cpu,
            "load": {"1": load1, "5": load5, "15": load15},
            "temp_c": cpu_temp_c(),
            "freq_mhz": _cpu_freq(),
        },
        "memory": {
            "total": vm.total,
            "used": vm.used,
            "available": vm.available,
            "percent": vm.percent,
            "swap_total": swap.total,
            "swap_used": swap.used,
            "swap_percent": swap.percent,
        },
        "disk": {
            "path": "/",
            "total": disk.total,
            "used": disk.used,
            "free": disk.free,
            "percent": disk.percent,
            "device": _root_device(),
        },
        "network": {
            "interfaces": net_ifaces(),
            "wifi": wifi_info(),
            "tailscale": tailscale_info(),
        },
    }


def _cpu_model() -> str:
    try:
        with open("/proc/cpuinfo", encoding="utf-8") as f:
            for line in f:
                if line.startswith("model name"):
                    return line.split(":", 1)[1].strip()
    except OSError:
        pass
    return platform.processor() or "unknown"


def _cpu_freq() -> float | None:
    try:
        f = psutil.cpu_freq()
        return float(f.current) if f else None
    except Exception:
        return None


def _root_device() -> str:
    src = _run(["findmnt", "-n", "-o", "SOURCE", "/"])
    return src or "/"


if __name__ == "__main__":
    import uvicorn

    host = os.environ.get("DASHBOARD_HOST", "0.0.0.0")
    port = int(os.environ.get("DASHBOARD_PORT", "8787"))
    uvicorn.run("app:app", host=host, port=port, reload=False)
