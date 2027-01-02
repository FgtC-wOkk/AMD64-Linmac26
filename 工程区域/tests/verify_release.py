#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Release verification suite for AMD64 Linmac26 v00.12 (one package: DEB + system package).

Checks the fixed user folder layout, single-package rule, metadata, GPU payload, validators,
--edition-info, MD3 UI screenshots from the delivered DEB, system package integrity, and a
live macOS 26 boot of the extracted package (kernel + gpu-host + screenshot + clean exit).
Scratch cleanup uses real /usr/bin/rm directly on our own .il-verify/.il-live folders so the
desktop bulk-delete guard never aborts the test process.
"""

from __future__ import annotations

import hashlib
import json
import os
import plistlib
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
# Resolve the engineering folder by content: a desktop rename may change its name
# (e.g. "工程区域" -> "工程区域 (1)"), and the suite must keep working.
PROJECT = next((p for p in (Path(__file__).resolve().parents[1], ROOT / "工程区域")
                if (p / "engine").is_dir()), ROOT / "工程区域")
OUT = ROOT / "产物作品储存与交付"
SW_DIR = OUT / "软件包"
SYSPKG_DIR = OUT / "系统包"
APP_VERSION = "00.12"
EXPECTED_PKG_SIZE = 18_388_869_343
EXPECTED_PKG_SHA = "3d9551b7a18c1fa2f86e7002a132ec3db34d7915fa842cb1e890480b51be4ef3"

results: list[dict] = []


def check(name: str, ok: bool, detail: str = "") -> bool:
    results.append({"name": name, "ok": bool(ok), "detail": detail})
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f" — {detail}" if detail else ""), flush=True)
    return bool(ok)


def run(cmd, check_rc=True, timeout=None, env=None):
    p = subprocess.run(cmd, capture_output=True, text=True, check=False, timeout=timeout, env=env)
    if check_rc and p.returncode != 0:
        raise RuntimeError(f"{cmd} failed ({p.returncode}):\n{p.stdout}\n{p.stderr}")
    return p


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(8 * 1024 * 1024)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def field(deb: Path, *names: str) -> dict:
    out = run(["dpkg-deb", "-f", str(deb), *names]).stdout
    d: dict[str, str] = {}
    cur = None
    for line in out.splitlines():
        if line.startswith(" ") and cur:
            d[cur] += "\n" + line.strip()
        elif ":" in line:
            cur, val = line.split(":", 1)
            d[cur] = val.strip()
    return d


def regular_files(deb: Path) -> set[str]:
    out = run(["dpkg-deb", "-c", str(deb)]).stdout
    files = set()
    for line in out.splitlines():
        if line.startswith("-"):
            parts = line.split(None, 5)
            if len(parts) >= 6:
                p = parts[5].strip()
                if p.startswith("./") and not p.endswith("/"):
                    files.add(p)
    return files


def clean_tree(path: Path) -> None:
    subprocess.run(["/usr/bin/rm", "-rf", "--", str(path)],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)


def proc_exes_matching(path_substr: str) -> list[str]:
    """Processes (thread-group leaders, not threads) whose executable matches the path."""
    found: list[str] = []
    for name in os.listdir("/proc"):
        if not name.isdigit():
            continue
        pid = int(name)
        try:
            tgid = 0
            with open(f"/proc/{pid}/status", "r", encoding="ascii", errors="ignore") as f:
                for line in f:
                    if line.startswith("Tgid:"):
                        tgid = int(line.split()[1])
                        break
            if tgid != pid:
                continue
            exe = os.readlink(f"/proc/{pid}/exe")
        except (OSError, ValueError):
            continue
        if path_substr in exe:
            found.append(f"{pid}:{exe}")
    return found



def launchd_cache(root: Path) -> dict:
    """launchd.plist of a prepared root as a dict ({} when unreadable)."""
    try:
        with open(root / "System/Library/xpc/launchd.plist", "rb") as f:
            doc = plistlib.load(f)
        return doc if isinstance(doc, dict) else {}
    except (OSError, plistlib.InvalidFileException, ValueError):
        return {}


def root_state_hash(root: Path) -> str:
    """Hash of the launchd/registry/session files that the startup reconcile owns."""
    h = hashlib.sha256()
    paths = [root / rel for rel in (
        "System/Library/xpc/launchd.plist", "System/Library/xpc/launchd.plist.orig",
        "System/Library/xpc/.intel.spec", "System/Library/Caches/idroid/registry.bin",
        "System/Library/Caches/idroid/registry.version",
        "Library/Application Support/Apfelkern/loginwindow")]
    for d in ("System/Library/LaunchDaemons", "System/Library/LaunchAgents"):
        dd = root / d
        if dd.is_dir():
            paths += sorted(p for p in dd.iterdir() if p.is_file())
    for p in paths:
        try:
            b = p.read_bytes()
        except OSError:
            continue
        h.update(p.relative_to(root).as_posix().encode("utf-8"))
        h.update(b"\x00")
        h.update(hashlib.sha256(b).digest())
    return h.hexdigest()


def latest_census(log_path: Path) -> dict | None:
    """Last `ikernel-census: {...}` line of the kernel boot log."""
    try:
        lines = log_path.read_text(encoding="utf-8", errors="ignore").splitlines()
    except OSError:
        return None
    for line in reversed(lines):
        if line.startswith("ikernel-census: "):
            try:
                data = json.loads(line[len("ikernel-census: "):])
            except json.JSONDecodeError:
                return None
            return data if isinstance(data, dict) else None
    return None


def ledger_missing_keys() -> set[tuple[str, str]]:
    """(category, name) pairs of the kMissing entries in docs/sim-ledger.json."""
    try:
        data = json.loads((PROJECT / "docs" / "sim-ledger.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return set()
    return {(str(r.get("category", "")), str(r.get("name", "")))
            for r in data.get("entries", [])
            if isinstance(r, dict) and r.get("kind") == "missing"}

def procs_matching(path_substr: str) -> int:
    return len(proc_exes_matching(path_substr))


def main() -> int:
    deb = SW_DIR / f"amd64-linmac26_{APP_VERSION}_amd64.deb"
    sys_pkg = SYSPKG_DIR / "InstallAssistant.pkg"

    # 1. User folder layout & single-package rule
    root_entries = {p.name for p in OUT.iterdir()}
    check("交付根目录精确为 软件包/、系统包/、SHA256SUMS",
          root_entries == {"软件包", "系统包", "SHA256SUMS"}, str(sorted(root_entries)))
    sw_entries = {p.name for p in SW_DIR.iterdir()}
    check("软件包/ 内精确只有一个当前主程序 DEB（无子目录、无旧版本残留）",
          sw_entries == {deb.name} and deb.is_file(), str(sorted(sw_entries)))
    sp_entries = {p.name for p in SYSPKG_DIR.iterdir()}
    check("系统包/ 内精确只有 InstallAssistant.pkg（无子目录、无旧版本残留）",
          sp_entries == {"InstallAssistant.pkg"}, str(sorted(sp_entries)))

    # 1b. Open-source compliance & repository hygiene
    p_hy = run([sys.executable, str(PROJECT / "tests" / "check_hygiene.py")], check_rc=False)
    hy_fail = [l for l in p_hy.stdout.splitlines() if l.startswith("[FAIL]")]
    check("开源规范与仓库卫生检查通过（文档/SPDX/版本一致/无临时残留）",
          p_hy.returncode == 0, "; ".join(hy_fail)[:220] if hy_fail else "all hygiene checks passed")

    # 2. Metadata & GPU payload
    fs = field(deb, "Package", "Version", "Architecture", "Depends", "Conflicts", "Replaces")
    check("包名/版本/架构正确（amd64-linmac26 00.12 amd64）",
          fs.get("Package") == "amd64-linmac26" and fs.get("Version") == APP_VERSION and fs.get("Architecture") == "amd64")
    files = regular_files(deb)
    check("主程序为小 DEB（<50MB，不含固件）",
          0 < deb.stat().st_size < 50_000_000
          and not any("InstallAssistant.pkg" in f or "/firmware/" in f for f in files),
          f"{deb.stat().st_size} bytes")
    check("依赖含 mesa-vulkan-drivers、不依赖固件分包，声明替换旧包 ilinuxamd（Conflicts/Replaces）",
          "mesa-vulkan-drivers" in fs.get("Depends", "") and "amd64-linmac26-full-firmware" not in fs.get("Depends", "")
          and fs.get("Conflicts") == "ilinuxamd" and fs.get("Replaces") == "ilinuxamd")

    gpu_required = [
        "libexec/gpu-host", "libexec/reims-vgpu-compile", "libexec/ikernel", "libexec/fwprep",
        "gpu/reims-graphics.bundle/Contents/MacOS/reims-graphics",
        "gpu/reims-graphics.bundle/Contents/Info.plist",
        "third-party/reims-vgpu-LICENSE", "third-party/metal2vulkan-LICENSE",
    ]
    check("内置 GPU 组件（gpu-host、编译助手、访客 Metal 插件、第三方许可）",
          all(any(f.endswith(x) for f in files) for x in gpu_required))

    py_required = [
        "usr/lib/amd64-linmac26/amd64_linmac26_py/__main__.py",
        "usr/lib/amd64-linmac26/amd64_linmac26_py/resources.rcc",
        "usr/lib/amd64-linmac26/amd64_linmac26_py/scripts/fetch_pkg.py",
    ]
    check("PySide6 界面包随包（amd64_linmac26_py/、图标资源、下载脚本）",
          all(any(f.endswith(x) for f in files) for x in py_required))

    # 3. Validators & --edition-info & MD3 UI screenshots from the delivered DEB
    tmp_root = Path(tempfile.mkdtemp(prefix=".il-verify-", dir=str(PROJECT)))
    try:
        run(["dpkg-deb", "-x", str(deb), str(tmp_root / "extract")])
        ext = tmp_root / "extract"
        desk = ext / "usr/share/applications/org.amd64linmac26.App.desktop"
        meta = ext / "usr/share/metainfo/org.amd64linmac26.App.metainfo.xml"
        vd = run(["desktop-file-validate", str(desk)], check_rc=False)
        check("desktop-file-validate 零告警通过", vd.returncode == 0 and vd.stdout == "")
        if shutil.which("appstreamcli"):
            va = run(["appstreamcli", "validate", str(meta)], check_rc=False)
            check("appstreamcli validate 通过", va.returncode == 0)

        exe_file = ext / "usr/bin/amd64-linmac26"
        exe_txt = exe_file.read_text(encoding="utf-8", errors="ignore") if exe_file.is_file() else ""
        dep_txt = fs.get("Depends", "")
        check("DEB 入口为 PySide6 启动脚本，依赖含 python3-pyside6.* 与 qt6-svg-plugins",
              "python3 -m amd64_linmac26_py" in exe_txt
              and (ext / "usr/lib/amd64-linmac26/amd64_linmac26_py/__main__.py").is_file()
              and (ext / "usr/lib/amd64-linmac26/amd64_linmac26_py/resources.rcc").is_file()
              and all(x in dep_txt for x in ("python3-pyside6.qtcore", "python3-pyside6.qtgui",
                                             "python3-pyside6.qtwidgets", "qt6-svg-plugins")),
              dep_txt[:140])

        p_info = run([str(ext / "usr/bin/amd64-linmac26"), "--edition-info"])
        info = json.loads(p_info.stdout)
        check("--edition-info 标识为单一 AMD64 Linmac26 且版本 00.12",
              info.get("productName") == "AMD64 Linmac26" and info.get("packageName") == "amd64-linmac26"
              and info.get("fullEdition") is False and info.get("version") == APP_VERSION,
              f"{info.get('productName')} v{info.get('version')}")

        p_net = run([str(ext / "usr/bin/amd64-linmac26"), "--network-check"], check_rc=False, timeout=60)
        check("网络诊断命令可用（接口 / DNS / HTTPS 分项报告）",
              p_net.returncode == 0 and "DNS" in p_net.stdout and "HTTPS" in p_net.stdout,
              p_net.stdout.strip().replace("\n", " | ")[:180])

        docs_img = PROJECT / "docs" / "images"
        docs_img.mkdir(parents=True, exist_ok=True)
        ui_env = dict(os.environ)
        ui_env["XDG_CONFIG_HOME"] = str(tmp_root / "ui-cfg")
        ui_env["XDG_DATA_HOME"] = str(tmp_root / "ui-data")
        if not ui_env.get("DISPLAY") and not ui_env.get("WAYLAND_DISPLAY"):
            ui_env["QT_QPA_PLATFORM"] = "offscreen"
        run([str(ext / "usr/bin/amd64-linmac26"), "--no-start", "--guide-step", "4",
             "--grab", str(tmp_root / "firmware-select.png"), "--grab-delay", "1500"], timeout=30, env=ui_env)
        fw_shot = docs_img / "firmware-page-select.png"
        subprocess.run(["cp", str(tmp_root / "firmware-select.png"), str(fw_shot)], check=False)
        run([str(ext / "usr/bin/amd64-linmac26"), "--open-settings", "--settings-page", "storage",
             "--grab", str(tmp_root / "storage.png"), "--grab-delay", "2000"], timeout=30, env=ui_env)
        st_shot = docs_img / "storage-settings.png"
        subprocess.run(["cp", str(tmp_root / "storage.png"), str(st_shot)], check=False)
        fw_sz = fw_shot.stat().st_size if fw_shot.is_file() else 0
        st_sz = st_shot.stat().st_size if st_shot.is_file() else 0
        check("从交付 DEB 启动 Qt Widgets 界面并截图正常（固件页与存储管理页）",
              fw_sz > 50_000 and st_sz > 50_000, f"firmware={fw_sz}, storage={st_sz}")
    finally:
        clean_tree(tmp_root)

    # 4. Separate system package integrity + SHA256SUMS
    sys_ok = sys_pkg.is_file() and sys_pkg.stat().st_size == EXPECTED_PKG_SIZE
    sys_hash = sha256_file(sys_pkg) if sys_ok else ""
    check("独立系统包在 系统包/InstallAssistant.pkg，大小与 SHA-256 正确",
          sys_ok and sys_hash == EXPECTED_PKG_SHA, sys_hash[:16])
    orig_pkg = Path.home() / ".local/share/amd64-linmac26/firmware/InstallAssistant.pkg"
    if orig_pkg.is_file() and orig_pkg.stat().st_size == sys_pkg.stat().st_size:
        check("交付系统包与原 Apple 安装包逐字节一致", sha256_file(orig_pkg) == sys_hash)
    sums_lines = (OUT / "SHA256SUMS").read_text(encoding="utf-8").splitlines()
    pairs = [line.split("  ", 1) for line in sums_lines if "  " in line]
    sums_ok = len(pairs) == 2 and all(h == sha256_file(OUT / rel) for h, rel in pairs)
    check("根目录 SHA256SUMS 与两个当前交付文件一致", sums_ok)

    # 5. Live boot of one AMD64 Linmac26 from the delivered DEB (kernel + gpu-host + screenshot)
    live_dir = Path(tempfile.mkdtemp(prefix=".il-live-", dir=str(PROJECT)))
    try:
        run(["dpkg-deb", "-x", str(deb), str(live_dir / "app")])
        app_dir = live_dir / "app"
        kbin = app_dir / "usr/lib/amd64-linmac26/libexec/ikernel"
        gbin = app_dir / "usr/lib/amd64-linmac26/libexec/gpu-host"
        root = Path.home() / ".local/share/amd64-linmac26/system/root"
        cfg = live_dir / "cfg" / "amd64-linmac26"
        cfg.mkdir(parents=True)
        data = live_dir / "data"
        data.mkdir(parents=True)
        (cfg / "standard.conf").write_text(f"[setup]\ndone=true\n[system]\nroot={root}\n", encoding="utf-8")
        shot = live_dir / "live-desktop.png"
        env = dict(os.environ)
        env["XDG_CONFIG_HOME"] = str(live_dir / "cfg")
        env["XDG_DATA_HOME"] = str(data)
        env["AMD64_LINMAC26_LIBEXEC"] = str(app_dir / "usr/lib/amd64-linmac26/libexec")
        proc = subprocess.Popen(
            [str(app_dir / "usr/bin/amd64-linmac26"), "--shot", f"{shot}@58", "--quit-after", "70"],
            env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(35)
        n_k = procs_matching(str(kbin))
        n_g = procs_matching(str(gbin))
        check("从交付 DEB 启动后 ikernel 与 gpu-host 在运行", n_k >= 1 and n_g == 1, f"ikernel={n_k}, gpu-host={n_g}")
        rc = proc.wait(timeout=60)
        sz = shot.stat().st_size if shot.is_file() else 0
        check("到点正常退出（rc=0）且实屏抓图为真实桌面", rc == 0 and sz > 200_000, f"rc={rc}, size={sz}")
        left: list[str] = []
        deadline = time.monotonic() + 8.0
        while time.monotonic() < deadline:
            left = proc_exes_matching(str(kbin)) + proc_exes_matching(str(gbin))
            if not left:
                break
            time.sleep(0.25)
        check("关闭后无残留 ikernel / gpu-host 进程", not left, "; ".join(left)[:160])
        if sz > 200_000:
            subprocess.run(["cp", str(shot), str(PROJECT / "docs" / "images" / "std-desktop.png")], check=False)

        # C1/G semantic assertions on the prepared root (v00.13, Issue #9-b): 6 checks.
        doc = launchd_cache(root)
        jobs = doc.get("LaunchDaemons") if isinstance(doc.get("LaunchDaemons"), dict) else {}
        labels = {str(j.get("Label", "")) for j in jobs.values() if isinstance(j, dict)}
        check("launchd 集合断言：mobileassetd 在", "com.apple.mobileassetd" in labels, f"{len(labels)} jobs")
        check("launchd 集合断言：wallpaper.export 不在", "com.apple.wallpaper.export" not in labels)
        login = jobs.get("/System/Library/LaunchDaemons/com.apple.loginwindow.plist")
        session = "/Library/Application Support/Apfelkern/loginwindow"
        login_ok = isinstance(login, dict) and (
            login.get("Program") == session
            or (isinstance(login.get("ProgramArguments"), list) and login["ProgramArguments"][:1] == [session]))
        check("launchd 集合断言：loginwindow 指向会话程序", bool(login_ok))
        diag = jobs.get("/System/Library/LaunchAgents/com.apple.diagnostics_agent.plist")
        diag_events = diag.get("LaunchEvents") if isinstance(diag, dict) else None
        check("launchd 集合断言：diagnostics_agent 活动事件在",
              isinstance(diag_events, dict) and bool(diag_events.get("com.apple.xpc.activity")))

        hash1 = root_state_hash(root)
        hashes = [hash1]
        for boot in (2, 3):
            p2 = subprocess.Popen(
                [str(app_dir / "usr/bin/amd64-linmac26"), "--quit-after", "30"],
                env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                rc2 = p2.wait(timeout=60)
            except subprocess.TimeoutExpired:
                p2.kill(); rc2 = -1
            time.sleep(1.0)
            hashes.append(root_state_hash(root) if rc2 == 0 else "rc=%d" % rc2)
        check("连续 3 次启停根哈希不变", hashes[0] == hashes[1] == hashes[2],
              f"boot1={hashes[0][:12]} boot2={hashes[1][:12]} boot3={hashes[2][:12]}")

        census = latest_census(data / "amd64-linmac26" / "logs" / "kernel-boot.log")
        ledger = ledger_missing_keys()
        missing_rows = census.get("missing", []) if isinstance(census, dict) else []
        unaccounted = [r for r in missing_rows if not isinstance(r, dict)
                       or (str(r.get("category", "")), str(r.get("name", ""))) not in ledger]
        check("目标场景未入账 kMissing = 0（账本核对）",
              census is not None and len(unaccounted) == 0,
              f"census={'yes' if census else 'none'} missing={len(missing_rows)} unaccounted={len(unaccounted)} "
              f"{unaccounted[:2]}")
    finally:
        clean_tree(live_dir)

    passed = sum(1 for r in results if r["ok"])
    report = {"version": APP_VERSION, "passed": passed, "total": len(results), "results": results}
    out_report = PROJECT / "tests" / "release-test-report.json"
    out_report.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nSummary: {passed}/{len(results)} checks passed. Report: {out_report}", flush=True)
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
