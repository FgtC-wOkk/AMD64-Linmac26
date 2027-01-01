#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""可断点续传的多线程 HTTP Range 下载器（用于获取 macOS 安装包 InstallAssistant.pkg）。

特点：
  * 把大文件切成若干块并行下载，充分利用按连接限速的 CDN 带宽；
  * 每块单独存放（<out>.chunks/part_XXXX），重启程序或断网后按已完成字节续传；
  * 校验 206 与 Content-Range，避免把错误页写进固件；
  * 所有分块齐全后拼接为最终文件并核对总大小，最后原子替换目标路径。

退出码：0 成功，1 失败（分块目录保留，再次运行即可继续）。
"""

from __future__ import annotations

import argparse
import os
import shutil
import sys
import threading
import time
import urllib.error
import urllib.request

CHUNK_BUF = 1024 * 1024  # 1 MiB


class RangeDownloader:
    def __init__(self, url: str, out: str, size: int, workers: int = 10, chunks: int = 64) -> None:
        self.url = url
        self.out = out
        self.size = size
        self.workers = workers
        self.chunk_dir = out + ".chunks"
        os.makedirs(self.chunk_dir, exist_ok=True)
        self.bounds = []
        base = size // chunks
        pos = 0
        for i in range(chunks):
            end = size if i == chunks - 1 else pos + base
            self.bounds.append((pos, end))
            pos = end
        self.lock = threading.Lock()
        self.stop = threading.Event()
        self.failed = ""
        self.next_index = 0
        self.active = {}  # index -> completed bytes of that chunk
        self.base_done = 0

    def part_path(self, idx: int) -> str:
        return os.path.join(self.chunk_dir, f"part_{idx:04d}")

    def done_bytes(self) -> int:
        with self.lock:
            active_sum = sum(self.active.values())
        return self.base_done + active_sum

    def download_chunk(self, idx: int) -> None:
        start, end = self.bounds[idx]
        length = end - start
        path = self.part_path(idx)
        if os.path.exists(path):
            have = os.path.getsize(path)
            if have == length:
                with self.lock:
                    self.base_done += length
                    self.active.pop(idx, None)
                return
            if have > length:
                os.truncate(path, 0)
                have = 0
        else:
            have = 0
            open(path, "wb").close()

        with self.lock:
            self.active[idx] = have

        attempts = 0
        while have < length and not self.stop.is_set():
            pos = start + have
            req = urllib.request.Request(self.url, headers={
                "Range": f"bytes={pos}-{end - 1}",
                "User-Agent": "AMD64 Linmac26/00.01",
            })
            try:
                with urllib.request.urlopen(req, timeout=60) as resp:
                    status = resp.status
                    if status != 206:
                        raise IOError(f"expected 206, got {status}")
                    cr = resp.headers.get("Content-Range", "")
                    expected_prefix = f"bytes {pos}-"
                    if not cr.startswith(expected_prefix):
                        raise IOError(f"unexpected Content-Range: {cr} (wanted {expected_prefix})")
                    with open(path, "ab", buffering=CHUNK_BUF) as fh:
                        while have < length and not self.stop.is_set():
                            data = resp.read(min(CHUNK_BUF, length - have))
                            if not data:
                                break
                            fh.write(data)
                            have += len(data)
                            with self.lock:
                                self.active[idx] = have
                        fh.flush()
                if have < length:
                    raise IOError(f"connection ended early ({have}/{length} bytes of chunk)")
                attempts = 0
            except Exception as exc:  # network errors, timeouts
                attempts += 1
                if attempts >= 40:
                    with self.lock:
                        self.failed = f"chunk {idx} failed after {attempts} tries: {exc}"
                        self.stop.set()
                    return
                # resume from actual file size in case partial writes were flushed
                have = os.path.getsize(path) if os.path.exists(path) else have
                with self.lock:
                    self.active[idx] = have
                time.sleep(min(20, 2 + attempts))

        if have >= length:
            with self.lock:
                self.base_done += length
                self.active.pop(idx, None)

    def worker(self) -> None:
        while not self.stop.is_set():
            with self.lock:
                if self.next_index >= len(self.bounds):
                    return
                idx = self.next_index
                self.next_index += 1
            self.download_chunk(idx)

    def assemble(self) -> bool:
        tmp = self.out + ".assembling"
        with open(tmp, "wb", buffering=CHUNK_BUF * 4) as out_f:
            for idx in range(len(self.bounds)):
                p = self.part_path(idx)
                with open(p, "rb") as in_f:
                    shutil.copyfileobj(in_f, out_f, CHUNK_BUF * 4)
            out_f.flush()
            os.fsync(out_f.fileno())
        actual = os.path.getsize(tmp)
        if actual != self.size:
            print(f"ERROR: assembled size {actual} != expected {self.size}", flush=True)
            return False
        os.replace(tmp, self.out)
        shutil.rmtree(self.chunk_dir, ignore_errors=True)
        return True

    def run(self) -> int:
        print(f"Fetching {self.url} ({self.size} bytes, {self.workers} parallel chunks, {len(self.bounds)} parts)", flush=True)
        print(f"Output: {self.out}", flush=True)
        print(f"Resume dir: {self.chunk_dir}", flush=True)
        threads = [threading.Thread(target=self.worker, daemon=True) for _ in range(self.workers)]
        t0 = time.time()
        last_bytes = self.done_bytes()
        last_t = t0
        for t in threads:
            t.start()
        while any(t.is_alive() for t in threads):
            time.sleep(10)
            now = time.time()
            done = self.done_bytes()
            dt = max(0.001, now - last_t)
            speed = max(0, (done - last_bytes) / dt)
            pct = done * 100.0 / self.size
            remain = (self.size - done) / speed if speed > 0 else 0
            print(f"[{time.strftime('%H:%M:%S')}] {done/1e9:.3f}/{self.size/1e9:.3f} GB ({pct:.2f}%) · "
                  f"{speed/1e6:.2f} MB/s · 预计剩余 {remain/60:.1f} 分钟", flush=True)
            last_bytes, last_t = done, now
        for t in threads:
            t.join()
        if self.failed or self.stop.is_set():
            print(f"FAILED: {self.failed or 'interrupted'} (resume dir kept: {self.chunk_dir})", flush=True)
            return 1
        print("All chunks complete. Assembling final package…", flush=True)
        if not self.assemble():
            return 1
        print(f"FIRMWARE READY: {self.out} ({self.size} bytes)", flush=True)
        return 0


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--url", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--size", type=int, required=True)
    p.add_argument("--workers", type=int, default=10)
    p.add_argument("--chunks", type=int, default=64)
    args = p.parse_args()
    dl = RangeDownloader(args.url, os.path.abspath(args.out), args.size, args.workers, args.chunks)
    try:
        return dl.run()
    except KeyboardInterrupt:
        print("Interrupted by user; partial chunks kept for resume.", flush=True)
        return 130


if __name__ == "__main__":
    sys.exit(main())
