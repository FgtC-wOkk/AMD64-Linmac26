#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check the Intel identity properties of a prepared root's IOKit registry (C1, Issue #5-a).

Usage:
  python3 工程区域/tests/check_intel_root.py ROOT [--fwprep PATH] [--fix]

With --fwprep PATH and --fix, `fwprep intel -fix ROOT` is run first (on a copy root, never
on the maintainer's real root); then ROOT/System/Library/Caches/idroid/registry.bin is
parsed read-only and the properties of `intel_registry.go` are checked:

  * root node: IOPlatformUUID, IOPlatformSerialNumber (non-empty strings),
    OSKernelCPUType == 0x01000007, OSKernelCPUSubtype == 3;
  * IOPlatformExpertDevice node: model, board-id, manufacturer, product-name,
    serial-number (non-empty data or string).

Exit code 0 when all checks pass, 1 otherwise.
"""

from __future__ import annotations

import argparse
import os
import struct
import subprocess
import sys

S_DICT, S_ARRAY, S_NUMBER, S_SYMBOL, S_STRING, S_DATA, S_BOOL = (
    0x01000000, 0x02000000, 0x04000000, 0x08000000, 0x09000000, 0x0A000000, 0x0B000000)
S_END = 0x80000000

ROOT_STRINGS = ["IOPlatformUUID", "IOPlatformSerialNumber"]
PLATFORM_PROPS = ["model", "board-id", "manufacturer", "product-name", "serial-number"]
CPU_TYPE = 0x01000007
CPU_SUBTYPE = 3


class RegistryError(Exception):
    pass


class Reader:
    def __init__(self, data: bytes) -> None:
        self.data = data
        self.off = 0

    def take(self, n: int) -> bytes:
        if self.off + n > len(self.data):
            raise RegistryError("truncated registry")
        b = self.data[self.off:self.off + n]
        self.off += n
        return b

    def value(self, depth: int = 0):
        if depth > 128:
            raise RegistryError("registry nested too deeply")
        tag = struct.unpack("<I", self.take(4))[0] & ~S_END
        kind, n = tag & 0x7F000000, tag & 0x00FFFFFF
        if kind in (S_STRING, S_SYMBOL, S_DATA):
            raw = self.take((n + 3) & ~3)[:n]
            if kind == S_DATA:
                return bytes(raw)
            if kind == S_SYMBOL and (not raw or raw[-1] != 0):
                raise RegistryError("invalid registry symbol")
            return raw.rstrip(b"\x00").decode("utf-8", "replace") if kind == S_SYMBOL else raw.decode("utf-8", "replace")
        if kind == S_NUMBER:
            raw = self.take(8)
            if n == 32:
                return struct.unpack("<Q", raw)[0] & 0xFFFFFFFF
            if n == 64:
                return struct.unpack("<Q", raw)[0]
            raise RegistryError(f"negative number size {n}")
        if kind == S_BOOL:
            if n <= 1:
                return n == 1
            raise RegistryError(f"invalid bool size {n}")
        if kind in (S_DICT, S_ARRAY):
            count = n * 2 if kind == S_DICT else n
            if count > (len(self.data) - self.off) // 4:
                raise RegistryError("truncated registry collection")
            items = [self.value(depth + 1) for _ in range(count)]
            if kind == S_ARRAY:
                return items
            out = {}
            for i in range(n):
                key, val = items[2 * i], items[2 * i + 1]
                if not isinstance(key, str):
                    raise RegistryError("invalid registry dictionary key")
                out[key] = val
            return out
        raise RegistryError(f"unsupported registry tag {tag:#x}")


def read_registry(path: str) -> dict:
    with open(path, "rb") as f:
        raw = f.read()
    if len(raw) < 8 or struct.unpack("<I", raw[:4])[0] != 0xD3:
        raise RegistryError("invalid registry signature")
    r = Reader(raw[4:])
    v = r.value()
    if not isinstance(v, dict) or "children" not in v or not isinstance(v["children"], list):
        raise RegistryError("invalid registry root")
    if r.off != len(r.data):
        raise RegistryError("trailing bytes after the registry root")
    return v


def find_class(node: dict, cls: str):
    if node.get("class") == cls:
        return node
    for child in node.get("children", []):
        if isinstance(child, dict):
            found = find_class(child, cls)
            if found is not None:
                return found
    return None


def non_empty(props: dict, key: str) -> bool:
    v = props.get(key)
    if isinstance(v, bytes):
        return len(v) > 0
    if isinstance(v, str):
        return v != ""
    return False


def main() -> int:
    ap = argparse.ArgumentParser(description="Check the Intel identity properties of a root registry")
    ap.add_argument("root", help="prepared root (use a copy, never the maintainer's real root)")
    ap.add_argument("--fwprep", help="fwprep binary for --fix")
    ap.add_argument("--fix", action="store_true", help="run `fwprep intel -fix ROOT` before checking")
    args = ap.parse_args()

    root = os.path.abspath(args.root)
    failures = 0

    def check(name: str, ok: bool, detail: str = "") -> None:
        nonlocal failures
        print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f" — {detail}" if detail else ""))
        if not ok:
            failures += 1

    if args.fix:
        if not args.fwprep:
            print("--fix needs --fwprep PATH", file=sys.stderr)
            return 2
        p = subprocess.run([args.fwprep, "intel", "-fix", root], capture_output=True, text=True)
        check("fwprep intel -fix exits 0", p.returncode == 0, (p.stderr or p.stdout).strip()[:160])

    path = os.path.join(root, "System", "Library", "Caches", "idroid", "registry.bin")
    if not os.path.isfile(path):
        check("registry.bin exists", False, path)
        return 1
    try:
        reg = read_registry(path)
    except (OSError, RegistryError) as e:
        check("registry.bin parses", False, str(e))
        return 1
    check("registry.bin parses", True)

    root_props = reg.get("props", {})
    check("root props dictionary", isinstance(root_props, dict))
    if not isinstance(root_props, dict):
        return 1
    for key in ROOT_STRINGS:
        check(f"root {key} is a non-empty string", isinstance(root_props.get(key), str) and root_props.get(key) != "")
    check("root OSKernelCPUType is 0x01000007", root_props.get("OSKernelCPUType") == CPU_TYPE,
          f"{root_props.get('OSKernelCPUType')!r}")
    check("root OSKernelCPUSubtype is 3", root_props.get("OSKernelCPUSubtype") == CPU_SUBTYPE,
          f"{root_props.get('OSKernelCPUSubtype')!r}")

    platform = find_class(reg, "IOPlatformExpertDevice")
    check("IOPlatformExpertDevice node exists", platform is not None)
    if platform is not None:
        props = platform.get("props", {})
        if not isinstance(props, dict):
            props = {}
        for key in PLATFORM_PROPS:
            check(f"IOPlatformExpertDevice {key} is non-empty", non_empty(props, key))

    print(f"Intel root registry: {'PASS' if failures == 0 else 'FAIL'} ({failures} failures)")
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
