# SPDX-License-Identifier: GPL-3.0-or-later
"""Read the kernel's simulation-boundary census (C2, Issue #6-a) from the boot log.

The kernel appends one line `ikernel-census: {...}` on guest exit and periodically while
running: {"version":1,"missing":[{"category","name","position","count"}...],
"tolerant":[...]}. The support page shows the Top-N of both lists.
"""

from __future__ import annotations

import json

PREFIX = "ikernel-census: "


def parse_line(line: str) -> dict | None:
    """Parse one `ikernel-census: {...}` line, or None when it is not one."""
    if not line.startswith(PREFIX):
        return None
    try:
        data = json.loads(line[len(PREFIX):])
    except (json.JSONDecodeError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def latest_census(log_path: str) -> dict | None:
    """The last census summary in the kernel boot log, or None when there is none."""
    try:
        with open(log_path, "rb") as f:
            raw = f.read()
    except OSError:
        return None
    for line in reversed(raw.decode("utf-8", "replace").splitlines()):
        if line.startswith(PREFIX):
            return parse_line(line)
    return None


def top_entries(data: dict, kind: str, limit: int = 8) -> list[dict]:
    """The `limit` entries of `kind` ("missing" or "tolerant") by count, descending."""
    rows = data.get(kind)
    if not isinstance(rows, list):
        return []
    clean = [r for r in rows if isinstance(r, dict)]
    clean.sort(key=lambda r: int(r.get("count", 0) or 0), reverse=True)
    return clean[:limit]


def format_summary(data: dict, limit: int = 8) -> str:
    """Human-readable Top-N of missing and tolerant hits, one entry per line."""
    lines: list[str] = []
    for kind, title in (("missing", "kMissing 未实现/降级"), ("tolerant", "宽容命中（成功+零填充）")):
        rows = top_entries(data, kind, limit)
        if not rows:
            lines.append(f"{title}: 暂无命中")
            continue
        lines.append(f"{title} Top-{limit}:")
        for r in rows:
            lines.append(f"  {int(r.get('count', 0) or 0):>8}  [{r.get('category', '?')}] "
                         f"{r.get('name', '?')}  ({r.get('position', '?')})")
    return "\n".join(lines)
