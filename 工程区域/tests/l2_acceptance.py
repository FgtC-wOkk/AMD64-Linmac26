#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""L2 acceptance layer: no Apple firmware, no real root, no NDK (Issue #20).

Fixed path: 工程区域/tests/l2_acceptance.py. Needs Python 3.10+, PySide6 (for the
host CLI and panel encoder) and an `ikernel-stub` binary (built by
`工程区域/engine/apfelkern/scripts/build-kernel.sh` or passed with --stub).

What it checks (the boundary of 《软件工程方向》§4.1 item 5):
  * host CLI: --edition-info, --network-check and the offscreen --no-start --grab screenshot;
  * standard.conf: save/load roundtrip and tolerance of invalid values;
  * panel records: IDFB 16-byte header + w*h*4 RGBA body, and 20-byte client records
    (IDPW/IDPR/IDKY/IDTC/IDCR) per kernel/hostlink.h; the host encoders produce them and
    ikernel-stub consumes them;
  * startup argument assembly of ikernel and gpu-host (`--panel`, `--refresh`, `--log`,
    `--root`, `--panel-port`, `--gpu`, trailing /sbin/launchd).

Negative controls:
  * a panel record with one corrupted magic byte is rejected by the decoder;
  * a standard.conf with a renamed key does not load back as the saved value;
  * `--corrupt panel-magic|conf-key` corrupts that fixture on purpose: the script must
    then FAIL (non-zero exit), proving the checks are not vacuous.

Run:
    python3 -B 工程区域/tests/l2_acceptance.py [--stub PATH] [--corrupt panel-magic|conf-key]
Exit 0 when all checks pass.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PROJECT = Path(__file__).resolve().parents[1]
APF = PROJECT / "engine" / "apfelkern"
if str(APF) not in sys.path:
    sys.path.insert(0, str(APF))

K_PANEL_FRAME = 0x42464449   # 'IDFB'
K_PANEL_POWER = 0x57504449   # 'IDPW'
K_PANEL_TOUCH = 0x43544449   # 'IDTC'
K_PANEL_KEY = 0x594B4449     # 'IDKY'
K_PANEL_WHEEL = 0x52434449   # 'IDCR'
K_PANEL_POINTER = 0x52504449 # 'IDPR'
HEADER_BYTES = 16
CLIENT_BYTES = 20

results: list[tuple[str, bool]] = []


def check(name: str, ok: bool, detail: str = "") -> bool:
    results.append((name, bool(ok)))
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f" — {detail}" if detail else ""), flush=True)
    return bool(ok)


@contextmanager
def env_scope(values: dict[str, str]):
    saved = {k: os.environ.get(k) for k in values}
    os.environ.update(values)
    try:
        yield
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


class ProtocolError(Exception):
    pass


def decode_panel_frame(raw: bytes) -> tuple[int, int, int, bytes]:
    """Decode one host->client panel record (kernel/hostlink.h is the authority).

    IDFB: 16-byte header (magic, width, height, sequence) followed by w*h*4 RGBA bytes.
    Other records are a 16-byte header with no body.
    """
    if len(raw) < HEADER_BYTES:
        raise ProtocolError("record shorter than the 16-byte header")
    magic, a, b, c = struct.unpack_from("<IIII", raw, 0)
    if magic != K_PANEL_FRAME:
        raise ProtocolError(f"unexpected magic {magic:#x}")
    w, h, seq = a, b, c
    if w == 0 or h == 0 or w > 16384 or h > 16384:
        raise ProtocolError(f"bad frame size {w}x{h}")
    body = w * h * 4
    if len(raw) != HEADER_BYTES + body:
        raise ProtocolError(f"frame body {len(raw) - HEADER_BYTES} bytes, want {body}")
    return w, h, seq, raw[HEADER_BYTES:]


def decode_client_record(raw: bytes) -> int:
    if len(raw) != CLIENT_BYTES:
        raise ProtocolError(f"client record is {len(raw)} bytes, want {CLIENT_BYTES}")
    m = struct.unpack_from("<I", raw, 0)[0]
    if m not in (K_PANEL_TOUCH, K_PANEL_KEY, K_PANEL_WHEEL, K_PANEL_POINTER):
        raise ProtocolError(f"unknown client magic {m:#x}")
    return m


def free_port() -> int:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def recv_exact(sock: socket.socket, n: int) -> bytes:
    out = bytearray()
    while len(out) < n:
        chunk = sock.recv(n - len(out))
        if not chunk:
            raise ConnectionError("panel connection closed")
        out.extend(chunk)
    return bytes(out)


def host_env(tmp: Path) -> dict[str, str]:
    env = dict(os.environ)
    env["HOME"] = str(tmp / "home")
    env["XDG_CONFIG_HOME"] = str(tmp / "cfg")
    env["XDG_DATA_HOME"] = str(tmp / "data")
    env["PYTHONPATH"] = str(APF) + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["LANG"] = "zh_CN.UTF-8"
    env.pop("LC_ALL", None)
    env.pop("LC_MESSAGES", None)
    if not env.get("DISPLAY") and not env.get("WAYLAND_DISPLAY"):
        env["QT_QPA_PLATFORM"] = "offscreen"
    return env


def run_host(args: list[str], env: dict[str, str], timeout: float = 40) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-B", "-m", "amd64_linmac26_py", *args], cwd=str(ROOT),
                          env=env, capture_output=True, text=True, timeout=timeout)


class FakeSock:
    def __init__(self) -> None:
        self.sent: list[bytes] = []

    def sendall(self, data: bytes) -> None:
        self.sent.append(bytes(data))


def main() -> int:
    ap = argparse.ArgumentParser(description="L2 no-firmware acceptance layer")
    ap.add_argument("--stub", help="ikernel-stub binary (default: build/bin/ikernel-stub)")
    ap.add_argument("--corrupt", choices=["panel-magic", "conf-key"],
                    help="negative meta-test: corrupt the fixture so the script must exit non-zero")
    args = ap.parse_args()

    try:
        from PySide6 import QtCore
    except Exception as e:  # noqa: BLE001
        check("PySide6 is importable (host CLI + panel encoder)", False, str(e))
        return 1
    check("PySide6 is importable (host CLI + panel encoder)", True, QtCore.__version__)

    from amd64_linmac26_py import edition, panel_link
    from amd64_linmac26_py.config import HostConfig

    stub = args.stub or str(APF / "build" / "bin" / "ikernel-stub")
    if not (os.path.isfile(stub) and os.access(stub, os.X_OK)):
        check("ikernel-stub binary found", False, stub)
        return 1
    check("ikernel-stub binary found", True, stub)

    tmp = Path(tempfile.mkdtemp(prefix="l2-acc-"))
    try:
        env = host_env(tmp)

        # 1. Host CLI: --edition-info
        p = run_host(["--edition-info"], env)
        info = {}
        try:
            info = json.loads(p.stdout)
        except json.JSONDecodeError:
            pass
        check("--edition-info exits 0 and names AMD64 Linmac26 / amd64-linmac26",
              p.returncode == 0 and info.get("productName") == "AMD64 Linmac26"
              and info.get("packageName") == "amd64-linmac26"
              and info.get("desktopId") == "org.amd64linmac26.App"
              and info.get("iconName") == "amd64-linmac26"
              and info.get("version") == edition.VERSION,
              f"rc={p.returncode} {info}")
        check("--edition-info paths stay inside the XDG temp folder",
              str(info.get("configPath", "")).startswith(str(tmp / "cfg") + os.sep)
              and str(info.get("dataDir", "")).startswith(str(tmp / "data") + os.sep),
              f"{info.get('configPath')} | {info.get('dataDir')}")

        # 2. Host CLI: --network-check
        p = run_host(["--network-check"], env, timeout=40)
        check("--network-check exits 0 and reports DNS + HTTPS sections",
              p.returncode == 0 and "DNS" in p.stdout and "HTTPS" in p.stdout,
              f"rc={p.returncode} {p.stdout.strip().splitlines()[:1]}")

        # 3. Host CLI: offscreen screenshot without a root or kernel
        shot = tmp / "shot.png"
        p = run_host(["--no-start", "--grab", str(shot), "--grab-delay", "900"], env, timeout=40)
        png = shot.read_bytes()[:8] if shot.is_file() else b""
        check("--no-start --grab writes a PNG offscreen",
              p.returncode == 0 and len(png) == 8 and png == b"\x89PNG\r\n\x1a\n"
              and shot.stat().st_size > 5_000,
              f"rc={p.returncode} size={shot.stat().st_size if shot.is_file() else 0}")

        # 4-6. standard.conf save/load roundtrip and tolerance
        xdg = tmp / "conf-tmp"
        with env_scope({"XDG_CONFIG_HOME": str(xdg), "XDG_DATA_HOME": str(tmp / "conf-data")}):
            cfg = HostConfig(setup_done=True, root="/copy/root", panel="800x600", refresh=60,
                             port=27100, clipboard=False, gpu=False, share="/tmp/share",
                             theme="light", lang="zh", guest_locale="en",
                             download_connections=8, log_cats=["kMissing", "io"])
            cfg.save()
            conf_path = Path(edition.config_path())
            check("standard.conf lives at <XDG_CONFIG_HOME>/amd64-linmac26/standard.conf",
                  conf_path == xdg / "amd64-linmac26" / "standard.conf" and conf_path.is_file(),
                  str(conf_path))
            if args.corrupt == "conf-key":
                text = conf_path.read_text(encoding="utf-8")
                conf_path.write_text(text.replace("panel = 800x600", "panex = 800x600"), encoding="utf-8")
            loaded = HostConfig.load()
            check("standard.conf save/load roundtrip preserves every field",
                  loaded == cfg and conf_path.read_text(encoding="utf-8").count("panel = 800x600") == 1,
                  f"panel={loaded.panel} log_cats={loaded.log_cats}")

            bad = xdg / "amd64-linmac26" / "standard.conf"
            bad.write_text("[display]\nrefresh = nope\nport = 70000\n[ui]\ntheme = NEON\nlang = fr\n"
                           "[firmware]\nconnections = 99\n[advanced]\nlogCats = @Invalid()\n",
                           encoding="utf-8")
            tolerant = HostConfig.load()
            check("standard.conf tolerates invalid values (defaults + clamping)",
                  tolerant.refresh == 120 and tolerant.port == (70000 & 0xFFFF)
                  and tolerant.theme == "dark" and tolerant.lang == "auto"
                  and tolerant.download_connections == 6 and tolerant.log_cats == [],
                  f"refresh={tolerant.refresh} port={tolerant.port} theme={tolerant.theme}")

        # 7. Panel constants and host encoders vs hostlink.h
        app = QtCore.QCoreApplication.instance() or QtCore.QCoreApplication(["l2"])
        consts_ok = (panel_link.K_PANEL_FRAME == K_PANEL_FRAME and panel_link.K_PANEL_POWER == K_PANEL_POWER
                     and panel_link.K_PANEL_POINTER == K_PANEL_POINTER and panel_link.K_PANEL_KEY == K_PANEL_KEY
                     and panel_link.K_PANEL_TOUCH == K_PANEL_TOUCH and panel_link.K_PANEL_WHEEL == K_PANEL_WHEEL)
        link = panel_link.PanelLink()
        fake = FakeSock()
        link.sock = fake
        link.send_pointer(0.25, 0.75, 1)
        link.send_key(0x07, 0x04, True)
        link.send_wheel(1.5)
        link.send_touch(0, 0, 0.5, 0.5)
        encoded = fake.sent
        try:
            magics = [decode_client_record(b) for b in encoded]
            enc_ok = all(len(b) == CLIENT_BYTES for b in encoded) and magics == [
                K_PANEL_POINTER, K_PANEL_KEY, K_PANEL_WHEEL, K_PANEL_TOUCH]
        except ProtocolError:
            enc_ok = False
        check("panel host encoders emit 20-byte IDPR/IDKY/IDCR/IDTC records",
              consts_ok and enc_ok and len(encoded) == 4, f"{[len(b) for b in encoded]}")

        # 8-11. ikernel-stub panel link: IDFB header/body + IDPR/IDKY/IDTC accepted
        port = free_port()
        stub_log = tmp / "stub.log"
        with open(stub_log, "w", encoding="utf-8") as logf:
            stub_proc = subprocess.Popen(
                [stub, "--panel", "320x320", "--panel-port", str(port), "--root", str(tmp / "stub-root")],
                stdout=subprocess.DEVNULL, stderr=logf, stdin=subprocess.DEVNULL, start_new_session=True)
        try:
            sock = None
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                try:
                    sock = socket.create_connection(("127.0.0.1", port), timeout=1)
                    break
                except OSError:
                    time.sleep(0.05)
            if sock is None:
                check("ikernel-stub panel link accepts a connection", False, "no connection")
            else:
                check("ikernel-stub panel link accepts a connection", True)
                try:
                    # First record may be the IDPW power header before the first frame.
                    head = recv_exact(sock, HEADER_BYTES)
                    magic, a, b, c = struct.unpack("<IIII", head)
                    if magic == K_PANEL_FRAME:
                        body = recv_exact(sock, a * b * 4)
                        frame_raw = head + body
                    else:
                        # IDPW (16 bytes): on, refresh, 0; then the first frame follows.
                        check("stub sends initial IDPW power record",
                              magic == K_PANEL_POWER and a in (0, 1) and b > 0, f"{magic:#x} {a} {b}")
                        head2 = recv_exact(sock, HEADER_BYTES)
                        m2, w2, h2, s2 = struct.unpack("<IIII", head2)
                        body = recv_exact(sock, w2 * h2 * 4) if m2 == K_PANEL_FRAME else b""
                        frame_raw = head2 + body
                    if args.corrupt == "panel-magic":
                        frame_raw = bytes([frame_raw[0] ^ 0xFF]) + frame_raw[1:]
                    try:
                        w, h, seq, pixels = decode_panel_frame(frame_raw)
                        frame_ok = (w, h) == (320, 320) and len(pixels) == 320 * 320 * 4 and seq >= 0
                        if frame_ok:
                            frame_ok = pixels[3] == 255  # stub frames are RGBA 255 alpha
                    except ProtocolError as e:
                        frame_ok = False
                        pixels = b""
                    check("IDFB record: 16-byte header + 320*320*4 byte RGBA body",
                          frame_ok, f"w/h ok, alpha={pixels[3] if pixels else None}")

                    # Send the three client records the host emits; read a frame after each so
                    # the stub is never blocked writing into a full socket.
                    sent = [
                        (struct.pack("<IffII", K_PANEL_POINTER, 0.25, 0.5, 1, 0), "client→"),
                        (struct.pack("<IIIII", K_PANEL_KEY, 0x07, 0x04, 1, 0), "client→"),
                        (struct.pack("<IIIff", K_PANEL_TOUCH, 0, 0, 0.5, 0.5), "client→"),
                    ]
                    for rec, _ in sent:
                        sock.sendall(rec)
                        # Drain the next frame(s) until 320*320*4 + 16 bytes arrive.
                        need = HEADER_BYTES + 320 * 320 * 4
                        got = b""
                        sock.settimeout(3)
                        while len(got) < need:
                            chunk = sock.recv(min(1 << 20, need - len(got)))
                            if not chunk:
                                break
                            got += chunk
                    sock.close()
                    time.sleep(0.2)
                finally:
                    try:
                        sock.close()
                    except OSError:
                        pass
            stub_proc.terminate()
            try:
                stub_proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                stub_proc.kill()
        finally:
            if stub_proc.poll() is None:
                stub_proc.kill()
        log_text = stub_log.read_text(encoding="utf-8", errors="ignore")
        check("ikernel-stub logs the IDPR record (buttons 0x1 at 0.250 0.500)",
              "pointer buttons 0x1 at 0.250 0.500" in log_text, log_text.strip().splitlines()[-3:])
        check("ikernel-stub logs the IDKY record (page 0x7 usage 0x4 down)",
              "key page 0x7 usage 0x4 down" in log_text)
        check("ikernel-stub logs the IDTC record (finger 0 phase 0 at 0.500 0.500)",
              "touch finger 0 phase 0 at 0.500 0.500" in log_text,
              log_text.strip().splitlines()[-1] if log_text.strip() else "")

        # 12-13. Startup argument assembly: ikernel-stub (panel/refresh/log/root/port/launchd)
        from amd64_linmac26_py.engine import HostEngine

        with env_scope({"XDG_CONFIG_HOME": str(tmp / "eng-cfg"), "XDG_DATA_HOME": str(tmp / "eng-data")}):
            cfg = HostConfig(panel="800x600", refresh=60, root=str(tmp / "stub-root"),
                             log_cats=["kMissing", "io"], gpu=False)
            engine = HostEngine()
            started = engine.start(cfg, kernel_override=stub, stub_demo=True, allow_gpu=False)
            boot_log = tmp / "eng-data" / "amd64-linmac26" / "logs" / "kernel-boot.log"
            log = boot_log.read_text(encoding="utf-8", errors="ignore") if boot_log.is_file() else ""
            engine.stop()
            head_line = log.splitlines()[0] if log else ""
            check("HostEngine.start builds the ikernel argument list (stub)",
                  started and "--scratch " in head_line and "--root " in head_line
                  and "--panel-port " in head_line and "--panel 800x600" in head_line
                  and "--refresh 60" in head_line and "--log kMissing,io" in head_line
                  and head_line.rstrip().endswith("/sbin/launchd") and "--gpu" not in head_line,
                  head_line[-160:])

        # 14. GPU host startup args: a fake gpu-host holding the abstract socket
        libexec = tmp / "libexec"
        libexec.mkdir()
        fake_gpu = libexec / "gpu-host"
        fake_gpu.write_text(
            "#!/usr/bin/env python3\n"
            "import socket, sys, time\n"
            "s = socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET)\n"
            "s.bind('\\0' + sys.argv[1].lstrip('@'))\n"
            "s.listen(1)\n"
            "time.sleep(30)\n", encoding="utf-8")
        fake_gpu.chmod(0o755)
        fake_kernel_dir = tmp / "fakekernel"
        fake_kernel_dir.mkdir()
        fake_kernel = fake_kernel_dir / "ikernel"
        shutil.copy2(stub, fake_kernel)
        fake_kernel.chmod(0o755)
        fake_root = tmp / "fake-root"
        (fake_root / "sbin").mkdir(parents=True)
        (fake_root / "sbin" / "launchd").write_text("", encoding="utf-8")
        with env_scope({"XDG_CONFIG_HOME": str(tmp / "eng-cfg2"),
                        "XDG_DATA_HOME": str(tmp / "eng-data2"),
                        "AMD64_LINMAC26_LIBEXEC": str(libexec)}):
            cfg = HostConfig(panel="640x480", refresh=0, root=str(fake_root), gpu=True,
                             log_cats=[])
            engine = HostEngine()
            started = engine.start(cfg, kernel_override=str(fake_kernel), allow_gpu=True)
            boot_log = tmp / "eng-data2" / "amd64-linmac26" / "logs" / "kernel-boot.log"
            log = boot_log.read_text(encoding="utf-8", errors="ignore") if boot_log.is_file() else ""
            head_line = log.splitlines()[0] if log else ""
            gpu_pid = engine.gpu.pid if engine.gpu is not None else 0
            gpu_cmdline = ""
            if gpu_pid:
                try:
                    gpu_cmdline = Path(f"/proc/{gpu_pid}/cmdline").read_bytes().replace(b"\0", b" ").decode()
                except OSError:
                    pass
            want_gpu = f"--gpu @amd64-linmac26-gpu-"
            gpu_ok = (started and want_gpu in head_line and gpu_pid > 0
                      and f"@amd64-linmac26-gpu-" in gpu_cmdline
                      and head_line.rstrip().endswith("/sbin/launchd"))
            engine.stop()
            time.sleep(0.2)
            gpu_gone = gpu_pid > 0 and not os.path.exists(f"/proc/{gpu_pid}")
            check("HostEngine.start starts gpu-host and passes --gpu <socket> to ikernel",
                  gpu_ok and gpu_gone, head_line[-150:])

        # 15. Negative control: one corrupted magic byte is rejected by the decoder
        good = struct.pack("<IIII", K_PANEL_FRAME, 2, 2, 0) + bytes(16)
        bad_magic = bytes([0x00]) + good[1:]
        bad_body = good[:-1]
        rejected = False
        try:
            decode_panel_frame(bad_magic)
        except ProtocolError:
            rejected = True
        rejected_body = False
        try:
            decode_panel_frame(bad_body)
        except ProtocolError:
            rejected_body = True
        # The saved conf was saved with panel = 800x600; a renamed key must not come back as 800x600.
        conf_text = (xdg / "amd64-linmac26" / "standard.conf")
        conf_negative = False
        with env_scope({"XDG_CONFIG_HOME": str(xdg), "XDG_DATA_HOME": str(tmp / "conf-data")}):
            # restore a valid file for this isolated check
            clean = HostConfig(panel="800x600")
            clean.save()
            text = Path(edition.config_path()).read_text(encoding="utf-8")
            Path(edition.config_path()).write_text(text.replace("panel = 800x600", "panex = 800x600"), encoding="utf-8")
            conf_negative = HostConfig.load().panel != "800x600"
        check("negative: a panel record with 1 corrupted magic byte is rejected",
              rejected and rejected_body, "magic + truncated body both raise ProtocolError")
        check("negative: standard.conf with a renamed key does not load back the saved value",
              conf_negative)
        _ = conf_text
    finally:
        if args.corrupt not in (None,):
            pass
        shutil.rmtree(tmp, ignore_errors=True)

    failed = [name for name, ok in results if not ok]
    print(f"\nL2: {len(results) - len(failed)}/{len(results)} checks passed", flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
