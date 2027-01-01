"""Check per-user Setup and uninstall in an isolated Windows folder."""

import argparse
import ctypes
import hashlib
import os
import subprocess
import tempfile
import time
import winreg
from pathlib import Path


KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\ACSSubtitleStudio_is1"
NAME = "ACS Subtitle Studio"
SILENT = ["/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"]


def registered():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, KEY):
            return True
    except FileNotFoundError:
        return False


def shortcut(folder):
    # Resolve redirected user folders, including desktops synced by OneDrive.
    path = ctypes.create_unicode_buffer(260)
    if ctypes.windll.shell32.SHGetFolderPathW(None, folder, None, 0, path):
        raise RuntimeError("Cannot resolve the Windows shortcut folder")
    return Path(path.value) / (NAME + ".lnk")


def check_link(link, target):
    if not link.is_file():
        raise RuntimeError(f"Missing shortcut {link}")
    destination = subprocess.check_output(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
         "[Console]::OutputEncoding = [Text.Encoding]::UTF8; "
         "(New-Object -ComObject WScript.Shell).CreateShortcut($env:ACS_TEST_LINK).TargetPath"],
        env={**os.environ, "ACS_TEST_LINK": str(link)}, text=True, encoding="utf-8-sig", timeout=30,
    )
    if not target.samefile(destination.strip()):
        raise RuntimeError(f"Unexpected target for {link}")


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").digest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("setup", type=Path)
    parser.add_argument("exe", type=Path)
    args = parser.parse_args()
    start, desktop = shortcut(0x02), shortcut(0x10)
    if registered() or os.path.lexists(start):
        raise RuntimeError("Use a test account without an existing installation or Start Menu shortcut")
    existing = os.path.lexists(desktop)
    original = digest(desktop) if existing else None
    tasks = "/MERGETASKS=!desktopicon" if existing else "/TASKS=desktopicon"
    links = [start] if existing else [start, desktop]
    expected = digest(args.exe)
    with tempfile.TemporaryDirectory(prefix="ACS setup check ") as temp:
        folder = Path(temp) / NAME
        target = folder / (NAME + ".exe")
        uninstaller = folder / "unins000.exe"
        sentinel = folder / "unrelated.txt"
        try:
            subprocess.run([args.setup.resolve(), *SILENT, "/NOCLOSEAPPLICATIONS", f"/DIR={folder}", tasks],
                           check=True, timeout=240)
            if digest(target) != expected:
                raise RuntimeError("Installed EXE differs from the portable build")
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, KEY) as key:
                location = Path(winreg.QueryValueEx(key, "InstallLocation")[0])
                command = Path(winreg.QueryValueEx(key, "UninstallString")[0].strip('"'))
                version = winreg.QueryValueEx(key, "DisplayVersion")[0]
                if version != "1.0." + os.environ.get("GITHUB_RUN_NUMBER", "0"):
                    raise RuntimeError(f"Unexpected installed version {version}")
                if not folder.samefile(location) or not uninstaller.samefile(command):
                    raise RuntimeError("Installed Apps entry points outside the test installation")
            for link in links:
                check_link(link, target)
            sentinel.write_bytes(b"keep")
        finally:
            if uninstaller.is_file():
                subprocess.run([uninstaller, *SILENT], check=True, timeout=120)
        # Inno runs the final cleanup from a temporary copy after the original
        # uninstaller exits, so wait for it to remove its own files.
        deadline = time.monotonic() + 30
        while True:
            remaining = [p.name for p in (target, uninstaller, *links) if p.exists()]
            if registered():
                remaining.append(KEY)
            if not remaining:
                break
            if time.monotonic() >= deadline:
                raise RuntimeError(f"Uninstall left behind {remaining}")
            time.sleep(0.25)
        if sentinel.read_bytes() != b"keep" or (existing and digest(desktop) != original):
            raise RuntimeError("Setup or uninstall changed an unrelated file")
    print("Per-user setup, installed EXE, shortcuts, registration and clean uninstall passed.")


if __name__ == "__main__":
    main()
