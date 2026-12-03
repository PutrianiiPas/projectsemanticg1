"""Getting the target repository's source code onto disk.

Supported sources:
  * a local directory path
  * a Git URL (https://... or git@...), cloned shallowly with the ``git`` CLI
  * an uploaded .zip archive (extracted with zip-slip protection)
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import zipfile
from pathlib import Path


class RepoSourceError(Exception):
    pass


_GIT_URL = re.compile(r"^(https?://|git@|ssh://)[\w.@:/\-~]+?(\.git)?/?$")


def is_git_url(source: str) -> bool:
    return bool(_GIT_URL.match(source.strip()))


def clone_git(url: str, dest: Path, branch: str | None = None, timeout: int = 600) -> Path:
    if not is_git_url(url):
        raise RepoSourceError(f"Not a valid Git URL: {url}")
    if shutil.which("git") is None:
        raise RepoSourceError("git is not installed on the server")
    if dest.exists():
        shutil.rmtree(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    cmd = ["git", "clone", "--depth", "1"]
    if branch:
        cmd += ["--branch", branch]
    cmd += ["--", url.strip(), str(dest)]
    try:
        env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_LFS_SKIP_SMUDGE": "1"}
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=env)
    except subprocess.TimeoutExpired as exc:
        raise RepoSourceError("git clone timed out") from exc
    if proc.returncode != 0:
        raise RepoSourceError(f"git clone failed: {proc.stderr.strip()[-500:]}")
    return dest


def extract_zip(zip_path: Path, dest: Path, max_total_bytes: int = 500 * 1024 * 1024) -> Path:
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)
    root = dest.resolve()
    try:
        with zipfile.ZipFile(zip_path) as zf:
            total = sum(info.file_size for info in zf.infolist())
            if total > max_total_bytes:
                raise RepoSourceError("Archive is too large when extracted")
            for info in zf.infolist():
                target = (dest / info.filename).resolve()
                if not str(target).startswith(str(root)):
                    raise RepoSourceError(f"Unsafe path in archive: {info.filename}")
                if info.is_dir():
                    target.mkdir(parents=True, exist_ok=True)
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(info) as src, open(target, "wb") as out:
                    shutil.copyfileobj(src, out)
    except zipfile.BadZipFile as exc:
        raise RepoSourceError("Uploaded file is not a valid .zip archive") from exc

    # GitHub-style archives wrap everything in a single top folder; unwrap it.
    entries = [p for p in dest.iterdir() if not p.name.startswith("__MACOSX")]
    if len(entries) == 1 and entries[0].is_dir():
        return entries[0]
    return dest


def resolve_local(path: str) -> Path:
    p = Path(path).expanduser().resolve()
    if not p.is_dir():
        raise RepoSourceError(f"Directory not found: {path}")
    return p
