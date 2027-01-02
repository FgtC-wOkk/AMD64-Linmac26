#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Repository hygiene and open-source compliance checks for AMD64 Linmac26.

Checks:
  * required top-level and engineering documents exist, and LICENSE holds GPL-3.0;
  * version identifiers in Edition.h, edition.py, build_deb.py, verify_release.py,
    SECURITY.md and README.md agree, and the release notes / usage documents for that
    version exist;
  * every first-party source file carries an SPDX-License-Identifier (GPL-3.0-or-later,
    except tools/fwprep/aea/ which keeps MIT);
  * no scratch/cache artefacts remain under 工程区域 (`.il-verify-*`, `.il-live-*`,
    `__pycache__`, files in `.packaging-work`);
  * remediation classification (修复判类 / 根因收口) stays wired into the entry
    documents (AGENTS.md, 第二阶段规划.md, CONTRIBUTING.md) and the PR template, so
    deleting those rules breaks the gate;
  * the Git workflow (Git工作流规范) stays wired into AGENTS.md, CONTRIBUTING.md,
    README.md, 工程区域/README.md, 第二阶段规划.md, the PR template and the
    lightweight CI workflow (.github/workflows/ci.yml);
  * 工程意识与教训.md is present and keeps its four core clauses (根因优先,
    同类问题不再复现, 对外扩展, 单一来源), so deleting a clause breaks the gate;
  * 软件工程方向.md is present and keeps its four markers (v00.12, 退出条件,
    止损线, 对外扩展), so deleting the direction document or a marker breaks the gate.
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
    # CI checks out tracked files only; `--source-checkout` skips the checks that need
    # ignored delivery binaries while still rejecting unexpected delivery entries.
    source_checkout = "--source-checkout" in sys.argv[1:]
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
        PROJECT / "docs" / "根因收口与契约化方案.md",
        PROJECT / "docs" / "Git工作流规范.md",
        PROJECT / "docs" / "工程意识与教训.md",
        PROJECT / "docs" / "软件工程方向.md",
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
    v_py = version_of(APF / "amd64_linmac26_py" / "edition.py", r'^VERSION\s*=\s*"([^"]+)"')
    v_deb = version_of(ROOT / "工具链和资源文件必存档" / "构建与打包" / "build_deb.py",
                       r'^VERSION\s*=\s*"([^"]+)"')
    v_ver = version_of(PROJECT / "tests" / "verify_release.py",
                       r'^APP_VERSION\s*=\s*"([^"]+)"')
    v_sec = version_of(ROOT / "SECURITY.md", r"当前受支持版本为\s*\*\*v([0-9.]+)\*\*")
    v_readme = version_of(ROOT / "README.md", r"当前版本：\*\*v([0-9.]+)\*\*")
    docs = PROJECT / "docs"
    version_ok = bool(v_ed) and v_ed == v_py == v_deb == v_ver == v_sec == v_readme
    docs_exist = all((docs / f"{kind}-v{v_ed}.{ext}").is_file()
                     for kind, ext in (("发行说明", "md"), ("使用说明", "txt"), ("检验报告", "md")))
    check("版本号一致（Edition.h / edition.py / build_deb.py / verify_release.py / SECURITY.md / README.md）且该版本文档存在",
          version_ok and docs_exist,
          f"Edition={v_ed} edition.py={v_py} build={v_deb} verify={v_ver} security={v_sec} readme={v_readme} docs={docs_exist}")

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
    out_names = {p.name for p in out.iterdir()} if out.is_dir() else set()
    if source_checkout:
        # CI tracks only SHA256SUMS: the DEB and InstallAssistant.pkg are ignored binaries,
        # so the two delivery subdirectories are absent from a source checkout. Unexpected
        # entries are still rejected; the exact shape is mandatory in local/release checks.
        out_ok = "SHA256SUMS" in out_names and out_names <= {"软件包", "系统包", "SHA256SUMS"}
        out_detail = ("source checkout: delivery binaries absent" if out_ok
                      else f"entries={sorted(out_names)}")
    else:
        out_ok = out_names == {"软件包", "系统包", "SHA256SUMS"}
        out_detail = "" if out_ok else f"entries={sorted(out_names)}"
    check("交付目录顶层结构符合约定", out_ok, out_detail)

    # 6. 修复判类 (remediation classification) wired into entry documents and PR
    # template — printed check 7. Deleting the rule from the docs (or dropping the
    # section from the PR template) makes this gate fail, so the rule survives
    # without anyone having to read the docs.
    marker_docs = [
        (ROOT / "AGENTS.md", ("修复判类", "根因收口与契约化方案", "类登记号")),
        (PROJECT / "docs" / "第二阶段规划.md", ("根因收口与契约化方案",)),
        (ROOT / "CONTRIBUTING.md", ("根因收口与契约化方案", "类登记号", "同类清点")),
        (ROOT / ".github" / "pull_request_template.md", ("修复判类", "类登记号")),
    ]
    missing_markers: list[str] = []
    marker_total = 0
    for path, markers in marker_docs:
        # A renamed/removed document simply counts as "marker missing".
        text = path.read_text(encoding="utf-8", errors="ignore") if path.is_file() else ""
        for marker in markers:
            marker_total += 1
            if marker not in text:
                missing_markers.append(f"{path.relative_to(ROOT)}:{marker}")
    check("修复判类已接入入口文档与 PR 模板",
          not missing_markers,
          ", ".join(missing_markers[:5])
          + (f" (+{len(missing_markers) - 5})" if len(missing_markers) > 5 else "")
          if missing_markers else f"{len(marker_docs)} files / {marker_total} markers")

    # 7. Git workflow wired into entry documents, templates and lightweight CI —
    # printed check 8. Deleting the rule from any entry point or removing the
    # workflow file makes the gate fail.
    git_docs = [
        (ROOT / "AGENTS.md", ("Git工作流规范", "Closes #", "Squash", "一个分支、一个写者")),
        (ROOT / "CONTRIBUTING.md", ("Git工作流规范", "Closes #", "Squash")),
        (ROOT / "README.md", ("Git工作流规范",)),
        (PROJECT / "README.md", ("Git工作流规范",)),
        (PROJECT / "docs" / "第二阶段规划.md", ("Git工作流规范",)),
        (ROOT / ".github" / "pull_request_template.md", ("Closes #", "轻量 CI")),
        (PROJECT / "docs" / "Git工作流规范.md",
         ("Issue → 分支 → 提交 → PR", "修复判类", "类登记号", "Squash and merge")),
    ]
    missing_git: list[str] = []
    git_markers = 0
    for path, markers in git_docs:
        text = path.read_text(encoding="utf-8", errors="ignore") if path.is_file() else ""
        for marker in markers:
            git_markers += 1
            if marker not in text:
                missing_git.append(f"{path.relative_to(ROOT)}:{marker}")
    ci_path = ROOT / ".github" / "workflows" / "ci.yml"
    ci_text = ci_path.read_text(encoding="utf-8", errors="ignore") if ci_path.is_file() else ""
    for marker in ("check_hygiene.py", "gofmt", "go test ./..."):
        git_markers += 1
        if marker not in ci_text:
            missing_git.append(f".github/workflows/ci.yml:{marker}")
    check("Git 工作流已接入入口文档、模板与轻量 CI",
          not missing_git,
          ", ".join(missing_git[:5])
          + (f" (+{len(missing_git) - 5})" if len(missing_git) > 5 else "")
          if missing_git else f"{len(git_docs)} files + ci.yml / {git_markers} markers")

    # 8. 工程意识与教训 (engineering consciousness and lessons) deposit and its four
    # core clauses — printed check 9. A missing/renamed document counts as four
    # missing markers, so deleting the document or a clause makes the gate fail.
    consciousness = [(PROJECT / "docs" / "工程意识与教训.md",
                     ("根因优先", "同类问题不再复现", "对外扩展", "单一来源"))]
    missing_consciousness: list[str] = []
    consciousness_markers = 0
    for path, markers in consciousness:
        text = path.read_text(encoding="utf-8", errors="ignore") if path.is_file() else ""
        for marker in markers:
            consciousness_markers += 1
            if marker not in text:
                missing_consciousness.append(f"{path.relative_to(ROOT)}:{marker}")
    check("工程意识与教训已落盘并保留核心条款",
          not missing_consciousness,
          ", ".join(missing_consciousness[:5])
          + (f" (+{len(missing_consciousness) - 5})" if len(missing_consciousness) > 5 else "")
          if missing_consciousness
          else f"{len(consciousness)} file / {consciousness_markers} markers")

    # 10. 软件工程方向 (direction document) wired into the gate (Issue #22)
    direction = [PROJECT / "docs" / "软件工程方向.md"]
    direction_markers = ("v00.12", "退出条件", "止损线", "对外扩展")
    missing_direction: list[str] = []
    direction_markers_total = 0
    for path in direction:
        text = path.read_text(encoding="utf-8", errors="ignore") if path.is_file() else ""
        for marker in direction_markers:
            direction_markers_total += 1
            if marker not in text:
                missing_direction.append(f"{path.relative_to(ROOT)}:{marker}")
    check("软件工程方向文档已落盘并保留核心条款",
          not missing_direction,
          ", ".join(missing_direction[:5])
          + (f" (+{len(missing_direction) - 5})" if len(missing_direction) > 5 else "")
          if missing_direction
          else f"{len(direction)} file / {direction_markers_total} markers")

    if failures:
        print(f"\nHygiene: {len(failures)} check(s) failed")
        return 1
    print("\nHygiene: all checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
