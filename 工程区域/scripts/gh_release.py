#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Publish the current AMD64 Linmac26 release to GitHub Releases.

Creates a draft GitHub release for the version declared in
`engine/apfelkern/ilinuxamd/Edition.h` (tag `vXX.XX`, target `main`), uploads the main
application DEB and `SHA256SUMS` from `产物作品储存与交付/`, then publishes the release.
The macOS system package (`InstallAssistant.pkg`) is never uploaded: it is Apple software,
is not redistributable, and exceeds GitHub's asset size limit.

Authentication: the fine-grained token comes from the `GITHUB_TOKEN` environment variable
(Contents: read and write on the repository). It is passed to curl through a stdin
config so it never appears in command-line arguments or output.

Usage:
  GITHUB_TOKEN=... python3 工程区域/scripts/gh_release.py [--repo owner/name] [--dry-run]

`--repo` defaults to the repository of the local `origin` remote. `--dry-run` validates
the version, notes, files and checksums without calling the GitHub API.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[2]
PROJECT = Path(__file__).resolve().parents[1]
EDITION = PROJECT / "engine" / "apfelkern" / "ilinuxamd" / "Edition.h"
DOCS = PROJECT / "docs"
OUT = ROOT / "产物作品储存与交付"

API = "https://api.github.com"
UPLOADS = "https://uploads.github.com"


def curl_json(token: str, method: str, url: str, payload: dict | None = None,
              data_file: Path | None = None, content_type: str | None = None,
              timeout: int = 600) -> tuple[int, dict]:
    """Call the GitHub API with curl; the token travels via a stdin config."""
    config = (
        f'header = "Authorization: Bearer {token}"\n'
        'header = "Accept: application/vnd.github+json"\n'
        'header = "X-GitHub-Api-Version: 2022-11-28"\n'
    )
    args = ["curl", "-sS", "-K", "-", "-X", method, "-w", "\n%{http_code}",
            "--connect-timeout", "30", "--max-time", str(timeout), url]
    tmp: Path | None = None
    try:
        if payload is not None:
            fd, name = tempfile.mkstemp(prefix="il-gh-rel-", suffix=".json")
            os.write(fd, json.dumps(payload, ensure_ascii=False).encode("utf-8"))
            os.close(fd)
            tmp = Path(name)
            args += ["-H", "Content-Type: application/json", "--data-binary", f"@{tmp}"]
        elif data_file is not None:
            args += ["-H", f"Content-Type: {content_type or 'application/octet-stream'}",
                     "--data-binary", f"@{data_file}"]
        proc = subprocess.run(args, input=config, capture_output=True, text=True)
        raw = proc.stdout.rsplit("\n", 1)
        body = raw[0] if len(raw) == 2 else proc.stdout
        code = int(raw[-1]) if raw and raw[-1].strip().isdigit() else 0
        try:
            data = json.loads(body) if body.strip() else {}
        except json.JSONDecodeError:
            data = {"message": body[:400]}
        if proc.returncode != 0 and not data:
            data = {"message": proc.stderr.strip()[:400]}
        return code, data
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)


def version_of(path: Path) -> str:
    m = re.search(r'ILINUXAMD_VERSION\s+"([^"]+)"', path.read_text(encoding="utf-8"))
    if not m:
        raise SystemExit(f"version not found in {path}")
    return m.group(1)


def repo_from_origin() -> str:
    p = subprocess.run(["git", "-C", str(ROOT), "remote", "get-url", "origin"],
                       capture_output=True, text=True)
    m = re.search(r"github\.com[:/]([^/]+/[^/]+?)(?:\.git)?/?$", p.stdout.strip())
    if not m:
        raise SystemExit("cannot derive GitHub repository from git remote 'origin'; use --repo owner/name")
    return m.group(1)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(8 * 1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser(description="Publish the current AMD64 Linmac26 release to GitHub Releases")
    ap.add_argument("--repo", help="GitHub repository as owner/name (default: origin remote)")
    ap.add_argument("--dry-run", action="store_true", help="validate inputs without calling the API")
    args = ap.parse_args()

    version = version_of(EDITION)
    tag = f"v{version}"
    notes_path = DOCS / f"发行说明-v{version}.md"
    deb = OUT / "软件包" / f"amd64-linmac26_{version}_amd64.deb"
    sums = OUT / "SHA256SUMS"
    for p in (notes_path, deb, sums):
        if not p.is_file():
            raise SystemExit(f"missing required file: {p}")
    body = notes_path.read_text(encoding="utf-8")
    deb_hash = sha256_file(deb)
    sums_text = sums.read_text(encoding="utf-8")
    if f"{deb_hash}  {deb.relative_to(OUT)}" not in sums_text and deb_hash not in sums_text:
        raise SystemExit(f"SHA256SUMS does not match {deb.name} ({deb_hash})")
    repo = args.repo or repo_from_origin()
    release_name = f"AMD64 Linmac26 {tag}"
    plan = {
        "repo": repo, "tag": tag, "name": release_name,
        "assets": [deb.name, sums.name],
        "deb_bytes": deb.stat().st_size, "deb_sha256": deb_hash,
    }
    if args.dry_run:
        print(json.dumps({"dry_run": True, **plan}, ensure_ascii=False, indent=2))
        return 0
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if not token:
        raise SystemExit("GITHUB_TOKEN is not set")

    code, rel = curl_json(token, "POST", f"{API}/repos/{repo}/releases", payload={
        "tag_name": tag, "target_commitish": "main", "name": release_name,
        "body": body, "draft": True, "prerelease": False,
    })
    if code not in (200, 201) or "id" not in rel:
        print(f"failed to create release (HTTP {code}): {rel.get('message', rel)}", file=sys.stderr)
        return 1
    rel_id = rel["id"]
    upload_url = f"{UPLOADS}/repos/{repo}/releases/{rel_id}/assets"

    uploaded = []
    for path, ctype in ((deb, "application/octet-stream"), (sums, "text/plain")):
        url = f"{upload_url}?name={quote(path.name)}"
        code, asset = curl_json(token, "POST", url, data_file=path, content_type=ctype)
        if code not in (200, 201) or "id" not in asset:
            print(f"failed to upload {path.name} (HTTP {code}): {asset.get('message', asset)}", file=sys.stderr)
            return 1
        uploaded.append({"name": asset.get("name"), "size": asset.get("size"), "url": asset.get("browser_download_url")})
        digest = asset.get("digest")
        if path is deb and digest and digest != f"sha256:{deb_hash}":
            print(f"asset digest mismatch: {digest} != sha256:{deb_hash}", file=sys.stderr)
            return 1

    code, pub = curl_json(token, "PATCH", f"{API}/repos/{repo}/releases/{rel_id}", payload={"draft": False})
    if code != 200 or pub.get("draft") is not False:
        print(f"failed to publish release (HTTP {code}): {pub.get('message', pub)}", file=sys.stderr)
        return 1
    print(json.dumps({"published": True, **plan, "html_url": pub.get("html_url"), "assets": uploaded},
                     ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
