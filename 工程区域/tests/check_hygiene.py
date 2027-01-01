#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Repository hygiene and open-source compliance checks for iLinuxAMD.

Checks:
  * required top-level and engineering documents exist, and LICENSE holds GPL-3.0;
  * version identifiers in Edition.h, build_deb.py and verify_release.py agree, and the
    release notes / usage documents for that version exist;
  * every first-party source file carries an SPDX-License-Identifier (GPL-3.0-or-later,
    except tools/fwprep/aea/ which keeps MIT);
  * no scratch/cache artefacts remain under 工程区域 (`.il-verify-*`, `.il-live-*`,
    `__pycache__`, files in `.packaging-work`).
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
# Resolve the engineering folder by content: a desktop rename may change its name
# (e.g. "工程区域" -> "工程区域 (1)"), and the checks must keep working.
PROJECT = next((p for p in (Path(__file__).resolve().parents[1], ROOT / "工程区域")
                if (p / "engine").is_dir()), ROOT / "工程区域")
ENGINE = PROJECT / "engine"
APF = ENGINE / "apfelkern"

SOURCE_SUFFIXES = (".cpp", ".h", ".hpp", ".c", ".go", ".py", ".sh")
SKIP_DIRS = {"build", "work", ".gpu-work", ".packaging-work", "__pycache__", ".git"}

failures: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f" — {detail}" if detail else ""))
    if not ok:
        failures.append(name)


def version_of(path: Path, pattern: str) -> str:
    m = re.search(pattern, path.read_text(encoding="utf-8"), re.MULTILINE)
    return m.group(1) if m else ""


def main() -> int:
    # 1. Required documents
    required = [
        ROOT / "README.md",
        ROOT / "LICENSE",
        ROOT / "CONTRIBUTING.md",
        ROOT / "THIRD_PARTY_NOTICES.md",
        ROOT / "AGENTS.md",
        ROOT / "SECURITY.md",
        ROOT / "CODE_OF_CONDUCT.md",
        PROJECT / "README.md",
        PROJECT / "docs" / "架构说明.md",
        PROJECT / "docs" / "版本路线与已知限制.md",
        PROJECT / "docs" / "兼容性矩阵.md",
        PROJECT / "docs" / "组件版本与上游更新.md",
        PROJECT / "docs" / "iDroid对齐记录.md",
        PROJECT / "docs" / "开发历程.md",
        PROJECT / "docs" / "第二阶段规划.md",
    ]
    missing = [str(p.relative_to(ROOT)) for p in required if not p.is_file()]
    check("开源文档齐全（README/LICENSE/CONTRIBUTING/THIRD_PARTY_NOTICES 与工程文档）",
          not missing, ", ".join(missing) or f"{len(required)} files")

    lic = (ROOT / "LICENSE").read_text(encoding="utf-8", errors="ignore") if (ROOT / "LICENSE").is_file() else ""
    check("LICENSE 为 GPL 第 3 版全文",
          "GNU GENERAL PUBLIC LICENSE" in lic and "Version 3" in lic and len(lic) > 30000,
          f"{len(lic)} chars")

    # 2. Version consistency and release documents
    v_ed = version_of(APF / "ilinuxamd" / "Edition.h", r'ILINUXAMD_VERSION\s+"([^"]+)"')
    v_deb = version_of(ROOT / "工具链和资源文件必存档" / "构建与打包" / "build_deb.py",
                       r'^VERSION\s*=\s*"([^"]+)"')
    v_ver = version_of(PROJECT / "tests" / "verify_release.py",
                       r'^APP_VERSION\s*=\s*"([^"]+)"')
    docs = PROJECT / "docs"
    version_ok = bool(v_ed) and v_ed == v_deb == v_ver
    docs_exist = all((docs / f"{kind}-v{v_ed}.{ext}").is_file()
                     for kind, ext in (("发行说明", "md"), ("使用说明", "txt"), ("检验报告", "md")))
    check("版本号一致（Edition.h / build_deb.py / verify_release.py）且该版本文档存在",
          version_ok and docs_exist, f"Edition={v_ed} build={v_deb} verify={v_ver} docs={docs_exist}")

    # 3. SPDX headers on first-party source files
    bad_spdx: list[str] = []
    scanned = 0
    scan_roots = [PROJECT, ROOT / "工具链和资源文件必存档" / "构建与打包"]
    for base in scan_roots:
        for path in sorted(base.rglob("*")):
            if not path.is_file() or path.suffix not in SOURCE_SUFFIXES:
                continue
            if any(part in SKIP_DIRS for part in path.relative_to(base).parts):
                continue
            scanned += 1
            head = path.read_text(encoding="utf-8", errors="ignore")[:600]
            m = re.search(r"SPDX-License-Identifier:\s*([^\s*]+)", head)
            expected = "MIT" if "tools/fwprep/aea/" in path.as_posix() else "GPL-3.0-or-later"
            if not m or m.group(1) != expected:
                bad_spdx.append(str(path.relative_to(ROOT)))
    check("首方源文件 SPDX 许可证头完整且正确",
          not bad_spdx, ", ".join(bad_spdx[:5]) + (f" (+{len(bad_spdx) - 5})" if len(bad_spdx) > 5 else "")
          if bad_spdx else f"{scanned} files")

    # 4. Scratch and cache artefacts
    leftovers: list[str] = []
    eng = PROJECT
    for path in eng.iterdir():
        if path.name.startswith((".il-verify-", ".il-live-")):
            leftovers.append(path.name)
    for sub in ("tests", "scripts"):
        pycache = eng / sub / "__pycache__"
        if pycache.exists():
            leftovers.append(str(pycache.relative_to(ROOT)))
    pkgwork = eng / ".packaging-work"
    if pkgwork.exists() and any(pkgwork.iterdir()):
        leftovers.append(".packaging-work 非空")
    check("工程区域无验收临时目录、__pycache__ 与打包残留文件", not leftovers,
          ", ".join(leftovers) or "")

    # 5. Delivery directory top-level shape (exact files checked by verify_release.py)
    out = ROOT / "产物作品储存与交付"
    out_ok = out.is_dir() and {p.name for p in out.iterdir()} == {"软件包", "系统包", "SHA256SUMS"}
    check("交付目录顶层结构符合约定", out_ok, "" if out_ok else "unexpected entries")

    if failures:
        print(f"\nHygiene: {len(failures)} check(s) failed")
        return 1
    print("\nHygiene: all checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
