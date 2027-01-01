#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Compile resources.qrc into resources.rcc with Qt's rcc binary tool.

Usage: python3 工程区域/engine/apfelkern/amd64_linmac26_py/build_resources.py
Uses pyside6-rcc when present, otherwise the system Qt 6 rcc (/usr/lib/qt6/libexec/rcc).
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def main() -> int:
    qrc = os.path.join(HERE, "resources.qrc")
    out = os.path.join(HERE, "resources.rcc")
    tool = shutil.which("pyside6-rcc") or "/usr/lib/qt6/libexec/rcc"
    if not os.path.isfile(tool) and not shutil.which(tool):
        print("rcc not found (install pyside6-tools or Qt 6 rcc)", file=sys.stderr)
        return 1
    subprocess.run([tool, "-binary", qrc, "-o", out], check=True)
    print(f"wrote {out} ({os.path.getsize(out)} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
