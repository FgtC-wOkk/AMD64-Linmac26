# SPDX-License-Identifier: GPL-3.0-or-later
"""Network diagnostics (interfaces, DNS, HTTPS) with no third-party modules."""

from __future__ import annotations

import socket
import subprocess

from .edition import tr


def _interfaces() -> str:
    parts: list[str] = []
    try:
        out = subprocess.run(["ip", "-o", "-4", "addr", "show", "scope", "global"],
                             capture_output=True, text=True, timeout=5).stdout
        for line in out.splitlines():
            tokens = line.split()
            if len(tokens) >= 4 and "inet" in tokens:
                i = tokens.index("inet")
                name = tokens[1].split("@")[0]
                addr = tokens[i + 1].split("/")[0]
                if parts and parts[-1].startswith(name + " "):
                    parts[-1] = parts[-1].rstrip(")") + ", " + addr + ")"
                else:
                    parts.append(f"{name} ({addr})")
    except (OSError, subprocess.SubprocessError):
        pass
    if not parts:
        try:
            names = [n for _, n in socket.if_nameindex()]
            if names:
                parts = [", ".join(names)]
        except OSError:
            pass
    return " · ".join(parts) if parts else tr("（未找到处于活动状态的网卡）", "No active interface found")


def _dns() -> tuple[bool, str]:
    try:
        infos = socket.getaddrinfo("example.com", 443, type=socket.SOCK_STREAM)
        ips: list[str] = []
        for info in infos:
            ip = info[4][0]
            if ip not in ips:
                ips.append(ip)
        if ips:
            return True, "example.com → " + ", ".join(ips)
        return False, tr("解析失败：没有返回地址", "Lookup failed: no address returned")
    except OSError as e:
        return False, tr("解析失败：%s", "Lookup failed: %s") % (e,)


def _https() -> tuple[bool, str]:
    try:
        p = subprocess.run(
            ["curl", "-sS", "-L", "-I", "--max-time", "8", "-o", "/dev/null",
             "-w", "%{http_code}", "https://example.com/"],
            capture_output=True, text=True, timeout=10)
        code = p.stdout.strip()
        if p.returncode == 0 and code.isdigit() and 200 <= int(code) < 400:
            return True, f"https://example.com/ → {code}"
        why = code if code else (p.stderr.strip() or f"curl {p.returncode}")
        return False, f"https://example.com/ → {why}"
    except (OSError, subprocess.SubprocessError) as e:
        return False, f"https://example.com/ → {e}"


def run_network_check() -> str:
    ok = tr("通过", "passed")
    bad = tr("失败", "failed")
    iface = _interfaces()
    dns_ok, dns_detail = _dns()
    https_ok, https_detail = _https()
    lines = [
        tr("网络接口 · %s", "Interfaces · %s") % iface,
        tr("DNS · %s", "DNS · %s") % (ok if dns_ok else bad) + " — " + dns_detail,
        tr("HTTPS · %s", "HTTPS · %s") % (ok if https_ok else bad) + " — " + https_detail,
    ]
    return "\n".join(lines)
