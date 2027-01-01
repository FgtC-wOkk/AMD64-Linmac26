#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Export the simulation-boundary ledger (C2, Issue #6-a) mechanically from the kernel source.

Scans kernel/*.cpp for `ILOG(kMissing, "...")` sites and `NOTE_TOLERANT("category", "...")`
hits and writes 工程区域/docs/sim-ledger.json: one row per candidate with position, reason,
class and regression test. The ledger is the baseline the later flip (Issue #6-b) must
reference; a new tolerant path has to add its row here.

Usage:
  python3 工程区域/tests/export_sim_ledger.py          # write the ledger
  python3 工程区域/tests/export_sim_ledger.py --check  # fail if the ledger is stale
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
KERNEL = ROOT / "工程区域" / "engine" / "apfelkern" / "kernel"
OUT = ROOT / "工程区域" / "docs" / "sim-ledger.json"

KMISSING = re.compile(r'ILOG\(kMissing,\s*"((?:[^"\\]|\\.)*)"', re.S)
TOLERANT = re.compile(r'NOTE_TOLERANT\(\s*"([^"]+)"\s*,\s*"((?:[^"\\]|\\.)*)"', re.S)

# The tolerant paths of the C2 survey (《根因收口与契约化方案》§2.3 / §4.2).
TOLERANT_INFO = {
    "iokit/accepting": ("accepting() 白名单 7 类：未专门处理的 selector 返回成功 + 零输出",
                        "IO/ACCEPTING", "scripts/test-root.sh; 工程区域/tests/l2_acceptance.py"),
    "iokit/fb_method": ("fb_method 默认 selector <= 21 返回 0", "IO/FB-METHOD", "scripts/test-root.sh"),
    "iokit/lifs": ("LiveFS 无模块挂载：调用成功 + 零输出", "FS/LIFS", "scripts/test-root.sh"),
    "mig/host_info": ("未知 host_info flavor 零填充", "MACH/HOST-INFO", "scripts/test-root.sh"),
    "mig/task_info": ("未知 task_info flavor 零填充", "MACH/TASK-INFO", "scripts/test-root.sh"),
    "bsd_sysctl": ("sysctlbyname 写入 kept", "BSD/SYSCTL", "scripts/test-root.sh"),
    "bsd_fs": ("mount/unmount/fmount/funmount pretended", "BSD/FS-MOUNT", "scripts/test-root.sh"),
}


def unescape(s: str) -> str:
    return s.replace('\\"', '"').replace("\\\\", "\\")


def collect() -> list[dict]:
    rows: list[dict] = []
    for path in sorted(KERNEL.glob("*.cpp")):
        text = path.read_text(encoding="utf-8", errors="ignore")
        for m in KMISSING.finditer(text):
            n = text.count("\n", 0, m.start()) + 1
            fmt = unescape(m.group(1))
            rows.append({
                "kind": "missing",
                "category": path.stem,
                "name": fmt,
                "position": f"{path.name}:{n}",
                "reason": "kMissing 日志点（未实现或降级路径；详见源码注释）",
                "class": f"missing/{path.stem}",
                "regression": "待 v00.13 类登记台账补齐",
            })
        for m in TOLERANT.finditer(text):
            n = text.count("\n", 0, m.start()) + 1
            category, fmt = m.group(1), unescape(m.group(2))
            reason, cls, regression = TOLERANT_INFO.get(
                category, (f"宽容命中（{category}）", f"tolerant/{category}", "待 v00.13 类登记台账补齐"))
            rows.append({
                "kind": "tolerant",
                "category": category,
                "name": fmt,
                "position": f"{path.name}:{n}",
                "reason": reason,
                "class": cls,
                "regression": regression,
            })
    rows.sort(key=lambda r: (r["kind"], r["category"], r["name"], r["position"]))
    return rows


def render(rows: list[dict]) -> str:
    ledger = {
        "version": 1,
        "issue": "#6-a",
        "note": "机械导出的仿真边界账本初版：每条为 kernel/*.cpp 的一个 kMissing 日志点或 NOTE_TOLERANT 命中点。",
        "entries": rows,
    }
    return json.dumps(ledger, ensure_ascii=False, indent=2) + "\n"


def main() -> int:
    text = render(collect())
    if "--check" in sys.argv[1:]:
        if not OUT.is_file() or OUT.read_text(encoding="utf-8") != text:
            print(f"sim-ledger.json is stale; run {Path(__file__).name}", file=sys.stderr)
            return 1
        print("sim-ledger.json is up to date")
        return 0
    OUT.write_text(text, encoding="utf-8")
    rows = json.loads(text)["entries"]
    kinds = {k: sum(1 for r in rows if r["kind"] == k) for k in ("missing", "tolerant")}
    print(f"wrote {OUT} ({len(rows)} entries: {kinds})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
