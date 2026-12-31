"""Refresh this checkout's registered desktop EXE after a successful main release."""

import hashlib
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from tools.publish_windows import ASSET


REPO = "Shenith2003/ACS-Subtitle-Studio"


def command(*args, timeout=60):
    return subprocess.check_output(args, text=True, encoding="utf-8", timeout=timeout,
                                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).strip()


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def install(target, candidate, expected, sha):
    if digest(candidate) != expected:
        raise RuntimeError("Downloaded EXE checksum mismatch")
    previous = command("git", "config", "--local", "--get", "acs.desktopDigest")
    original = target.stat()
    current = digest(target)
    if current == expected:
        # The portable updater may have installed this same release on exit.
        command("git", "config", "--local", "acs.desktopDigest", expected)
        return
    if current != previous:
        raise RuntimeError("Desktop file changed independently. Leaving it untouched.")
    # Windows may lock the running EXE. Leave the app and any active jobs alone.
    deadline = time.monotonic() + 24 * 3600
    while time.monotonic() < deadline:
        if command("git", "rev-parse", "refs/heads/main") != sha:
            return
        if target.stat().st_mtime_ns != original.st_mtime_ns:
            if digest(target) == expected:
                command("git", "config", "--local", "acs.desktopDigest", expected)
                return
            raise RuntimeError("Desktop file changed while waiting")
        try:
            candidate.replace(target)
        except PermissionError:
            time.sleep(30)
            continue
        command("git", "config", "--local", "acs.desktopDigest", expected)
        print("Updated", target, sha, expected)
        return
    raise TimeoutError("Desktop EXE is still in use")


def refresh(sha):
    target = Path(command("git", "config", "--local", "--get", "acs.desktopPath"))
    if not target.is_absolute() or target.suffix.lower() != ".exe" or not target.is_file():
        raise ValueError("Expected the registered desktop EXE")
    print("Waiting for release", sha, flush=True)
    deadline = time.monotonic() + 3600
    while time.monotonic() < deadline:
        if command("git", "rev-parse", "refs/heads/main") != sha:
            return
        try:
            info = json.loads(command("gh", "api", f"repos/{REPO}/releases/latest"))
            if info["target_commitish"] == sha:
                asset = next(a for a in info["assets"] if a["name"] == ASSET and a["state"] == "uploaded")
                expected = asset["digest"].removeprefix("sha256:")
                print("Downloading", info["tag_name"], flush=True)
                with tempfile.TemporaryDirectory(prefix=".acs-update-", dir=target.parent) as folder:
                    command("gh", "release", "download", info["tag_name"], "--repo", REPO,
                            "--pattern", ASSET, "--dir", folder, timeout=1200)
                    install(target, Path(folder) / ASSET, expected, sha)
                return
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as error:
            print(error, flush=True)
        time.sleep(30)
    raise TimeoutError("No matching release was published within one hour")


if __name__ == "__main__":
    if sys.argv[1] == "--background":
        log = Path(".local-check/desktop-update.log")
        log.parent.mkdir(exist_ok=True)
        with log.open("w", encoding="utf-8") as output:
            subprocess.Popen(
                [sys.executable, "-B", "-u", "-m", "tools.refresh_desktop", sys.argv[2]],
                stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.STDOUT,
                creationflags=subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP,
            )
    else:
        refresh(sys.argv[1])
