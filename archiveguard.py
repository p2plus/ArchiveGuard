#!/usr/bin/env python3
"""ArchiveGuard P1: inspect one explicitly selected MP4/MOV and same-path backups."""
from __future__ import annotations

import argparse
import errno
import json
import math
import os
from pathlib import Path, PurePosixPath
import shutil
import stat
import subprocess
import tempfile

EXTENSIONS = {".mp4", ".mov"}
NOTE = "Decodable candidate, not proven identity, integrity against an original, or restorable backup."
VERSION = "0.1.0-pilot"


def parts(relative: str) -> tuple[str, ...]:
    # The explicit path only, never relative traversal or a glob.
    if not relative or "\x00" in relative or "\\" in relative:
        raise ValueError("Provide a non-empty POSIX relative path")
    split = tuple(relative.split("/"))
    if any(p in {"", ".", ".."} for p in split):
        raise ValueError("Absolute paths, empty components and dot traversal are forbidden")
    return split


def close(fd: int | None) -> None:
    if fd is not None:
        os.close(fd)


def open_regular(root: str | Path, relative: tuple[str, ...]) -> int:
    """Open via directory descriptors so a link swap can't redirect the decode."""
    directory = os.path.abspath(os.fspath(root))
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    fd = os.open("/", flags)
    try:
        for component in (*Path(directory).parts[1:], *relative[:-1]):
            following = os.open(component, flags, dir_fd=fd)
            os.close(fd)
            fd = following
        # O_NONBLOCK prevents waiting on a FIFO before the regular-file check.
        return os.open(relative[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
    finally:
        os.close(fd)


def identity(st: os.stat_result) -> tuple[int, ...]:
    return (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns)


def decode(fd: int, timeout: float) -> tuple[bool, str, int]:
    """Decode all actual video and audio streams; never request network or external tracks."""
    exe = shutil.which("ffmpeg")
    if not exe:
        raise FileNotFoundError("FFmpeg not available")
    # Pass a pinned descriptor. Force the MOV/MP4 demuxer and disallow external tracks.
    cmd = [
        exe, "-nostdin", "-hide_banner", "-v", "error", "-xerror",
        "-err_detect", "explode", "-protocol_whitelist", "file",
        "-f", "mov", "-enable_drefs", "0", "-use_absolute_path", "0",
        "-threads", "1", "-i", f"/dev/fd/{fd}", "-map", "0:V", "-map", "0:a?",
        "-nostats", "-progress", "pipe:1", "-f", "null", "-",
    ]
    with tempfile.TemporaryFile() as diagnostic:
        result = subprocess.run(cmd, pass_fds=(fd,), stdout=subprocess.PIPE,
                                stderr=diagnostic, timeout=timeout, check=False)
        diagnostic.seek(0)
        error = diagnostic.read(2048).decode("utf-8", "replace").strip()
    frames = 0
    for line in result.stdout.splitlines():
        if line.startswith(b"frame="):
            try:
                frames = max(frames, int(line.split(b"=", 1)[1]))
            except ValueError:
                continue
    return result.returncode == 0 and not error and frames > 0, error, frames


def inspect(root: str | Path, relative: tuple[str, ...], timeout: float) -> dict:
    report = {"root": os.path.abspath(os.fspath(root)), "relative": "/".join(relative)}
    fd = None
    try:
        fd = open_regular(root, relative)
        original = os.fstat(fd)
        if not stat.S_ISREG(original.st_mode):
            close(fd)
            return {**report, "status": "not_regular"}
        report.update(size_bytes=original.st_size, mtime_ns=original.st_mtime_ns)
    except FileNotFoundError:
        close(fd)
        return {**report, "status": "missing"}
    except OSError as exc:
        close(fd)
        # ENOTDIR includes an unsafe intermediate symlink or non-directory component.
        return {**report, "status": "unsafe_path" if exc.errno in {errno.ELOOP, errno.ENOTDIR} else "unreadable",
                "diagnostic": exc.strerror or str(exc)}
    try:
        try:
            ok, error, frames = decode(fd, timeout)
            status = "decodable" if ok else "decode_failed"
            report.update(decoded_frames=frames, diagnostic=error)
        except subprocess.TimeoutExpired:
            status = "timeout"
        except OSError as exc:
            status = "tool_error"
            report["diagnostic"] = str(exc)
        # Report indeterminate instead of marking a changing or replaced file as a candidate.
        verify = None
        try:
            verify = open_regular(root, relative)
            if identity(os.fstat(fd)) != identity(original) or identity(os.fstat(verify)) != identity(original):
                status = "changed"
        except OSError:
            status = "changed"
        finally:
            close(verify)
        return {**report, "status": status}
    finally:
        close(fd)


def check(current: str | Path, backups: list[str | Path], relative: str, timeout: float) -> dict:
    path_parts = parts(relative)
    if not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("Timeout must be positive")
    result = {"version": VERSION, "relative": relative, "current": {},
              "backups": [], "candidates": [], "interpretation": NOTE}
    if PurePosixPath(relative).suffix.lower() not in EXTENSIONS:
        result["current"] = {"root": os.path.abspath(os.fspath(current)), "relative": relative,
                             "status": "unsupported_extension"}
        return result
    result["current"] = inspect(current, path_parts, timeout)
    if result["current"]["status"] == "decodable":
        return result
    seen = {os.path.abspath(os.fspath(current))}
    for root in backups:
        absolute = os.path.abspath(os.fspath(root))
        if absolute not in seen:
            seen.add(absolute)
            result["backups"].append(inspect(root, path_parts, timeout))
    result["candidates"] = sorted((entry for entry in result["backups"] if entry["status"] == "decodable"),
                                  key=lambda entry: entry["mtime_ns"], reverse=True)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--current", required=True, help="Primary directory")
    parser.add_argument("--backup", action="append", required=True, help="Backup directory; repeat for more")
    parser.add_argument("--relative", required=True, help="Exact relative MP4/MOV path, e.g. media/clip.mp4")
    parser.add_argument("--timeout", type=float, default=120, help="Per file decode timeout in seconds")
    args = parser.parse_args()
    if not hasattr(os, "O_NOFOLLOW") or not hasattr(os,"O_DIRECTORY"):
        parser.error("This pilot requires a POSIX platform with no-follow descriptors")
    if not shutil.which("ffmpeg"):
        parser.error("FFmpeg must already be locally available")
    try:
        result = check(args.current, args.backup, args.relative, args.timeout)
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0  # Successful reporting, not proof of media integrity.


if __name__ == "__main__":
    raise SystemExit(main())
