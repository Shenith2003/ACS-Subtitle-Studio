"""Release updates for standalone Windows copies, independent of Git and gh."""

import ctypes
import hashlib
import json
import os
import re
import tempfile
import threading
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit


API = "https://api.github.com/repos/Shenith2003/ACS-Subtitle-Studio/releases"
ASSET = "ACS-Subtitle-Studio.exe"


class UpdateError(Exception):
    """A message safe to show in the editor."""


class AssetRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        url = urlsplit(newurl)
        if url.scheme != "https" or url.netloc not in {
            "release-assets.githubusercontent.com", "objects.githubusercontent.com",
            "github-releases.githubusercontent.com",
        }:
            raise UpdateError("GitHub returned an unexpected download location.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def request(path, binary=False):
    req = urllib.request.Request(API + path, headers={
        "User-Agent": "ACS-Subtitle-Studio",
        "Accept": "application/octet-stream" if binary else "application/vnd.github+json",
    })
    try:
        return urllib.request.build_opener(AssetRedirect).open(req, timeout=45 if binary else 15)
    except urllib.error.HTTPError as exc:
        exc.close()
        if exc.code in (403, 429):
            raise UpdateError("GitHub temporarily limited update requests. Try again later.") from None
        raise UpdateError("GitHub could not serve this release. Try again later.") from None


def version_number(tag):
    if not isinstance(tag, str) or not re.fullmatch(r"v[0-9]{1,9}\.[0-9]{1,9}\.[0-9]{1,9}", tag):
        raise UpdateError("The release version is invalid.")
    return tuple(map(int, tag[1:].split(".")))


def latest():
    with request("/latest") as response:
        data = json.loads(response.read(2_000_000))
    version_number(data["tag_name"])
    if data["draft"] or data["prerelease"]:
        raise UpdateError("No stable release is available.")
    for asset in data["assets"]:
        if asset["name"] == ASSET and asset["state"] == "uploaded":
            if (type(asset["id"]) is int and asset["id"] > 0 and type(asset["size"]) is int
                    and 0 < asset["size"] < 2**31 and re.fullmatch(r"sha256:[0-9a-f]{64}", asset["digest"] or "")):
                return data["tag_name"], asset
    raise UpdateError("The release has no verifiable Windows EXE.")


def download(asset, output, progress):
    digest = hashlib.sha256()
    size = 0
    with request(f"/assets/{asset['id']}", binary=True) as response:
        while chunk := response.read(1024 * 1024):
            size += len(chunk)
            if size > asset["size"] or (size == len(chunk) and not chunk.startswith(b"MZ")):
                raise UpdateError("The download is not the expected Windows EXE.")
            progress(size * 100 // asset["size"])
            digest.update(chunk)
            output.write(chunk)
    if size != asset["size"] or "sha256:" + digest.hexdigest() != asset["digest"]:
        raise UpdateError("Download verification failed. Your installed version is unchanged.")


def file_digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def replace_executable(target, candidate, backup):
    # Windows can rename the mapped EXE, but cannot delete it until this process exits.
    if not ctypes.windll.kernel32.ReplaceFileW(str(target), str(candidate), str(backup), 0, None, None):
        error = ctypes.WinError()
        if not target.exists() and backup.is_file():
            backup.rename(target)
        raise error


def update_installed_version(target, tag):
    """Refresh Windows Installed apps only for the copy owned by Setup."""
    if os.name != "nt" or target.name != "ACS Subtitle Studio.exe":
        return
    import winreg
    path = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\ACSSubtitleStudio_is1"
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_QUERY_VALUE | winreg.KEY_SET_VALUE) as key:
            folder = winreg.QueryValueEx(key, "InstallLocation")[0]
            if isinstance(folder, str) and Path(folder) == target.parent:
                winreg.SetValueEx(key, "DisplayVersion", 0, winreg.REG_SZ, tag.removeprefix("v"))
    except OSError:
        pass  # A portable copy has no installation record.


class Updater:
    def __init__(self, target, version, settings):
        self.target = target
        self.version = version
        self.original = target.stat()
        self.paused = settings / "updates-disabled"
        self.backup = target.with_name(f".{target.name}.acs-previous")
        key = hashlib.sha256(str(target).casefold().encode()).hexdigest()
        self.receipt = settings / "updates" / (key + ".sha256")
        self.lock = threading.RLock()
        self.pending = None
        self.worker = None
        self.generation = 0
        self.status = dict(version=version, state="checking", enabled=not self.paused.exists(),
                           latest="", percent=None, message="")
        self.start()

    def snapshot(self):
        with self.lock:
            return self.status.copy()

    def start(self, manual=False):
        with self.lock:
            self.generation += 1
            if self.pending:
                self.pending[0].close()
                self.pending = None
            self.status.update(state="checking", message="", latest="", percent=None)
            self.worker = threading.Thread(target=self.check, args=(self.generation, manual), daemon=True)
            self.worker.start()

    def action(self, action):
        with self.lock:
            if action == "disable":
                self.paused.parent.mkdir(exist_ok=True, parents=True)
                self.paused.touch()
            elif action == "enable":
                self.paused.unlink(missing_ok=True)
            elif action != "check":
                raise ValueError("Unknown update action.")
            self.status["enabled"] = not self.paused.exists()
            self.start(manual=action == "check")
            return self.snapshot()

    def cleanup(self):
        # Never remove a similarly named file without a receipt and matching contents.
        if self.receipt.exists() and self.backup.exists() and not self.backup.is_symlink():
            if self.receipt.read_text(encoding="ascii") == file_digest(self.backup):
                self.backup.unlink()
                self.receipt.unlink(missing_ok=True)

    def check(self, generation, manual):
        def report(**fields):
            with self.lock:
                if generation != self.generation:
                    raise InterruptedError
                self.status.update(fields)

        stream = None
        try:
            try:
                self.cleanup()
            except (OSError, ValueError):
                pass  # A second Studio window may still be using the previous version.
            if not manual and self.paused.exists():
                report(state="disabled")
                return
            tag, asset = latest()
            if version_number(tag) <= version_number(self.version):
                report(state="current", latest=tag)
                return
            report(state="downloading", latest=tag, percent=0)
            if self.backup.exists():
                raise UpdateError("Close all Studio windows and try again. The previous EXE is still present.")
            try:
                # Windows deletes this temporary file on close, even after a partial download.
                stream = tempfile.TemporaryFile(dir=self.target.parent)
            except OSError:
                raise UpdateError("Move the EXE to a writable folder to update it.") from None
            download(asset, stream, lambda n: report(percent=n))
            with self.lock:
                report(state="ready", percent=100)
                self.pending = (stream, asset["digest"])
                stream = None
        except InterruptedError:
            return
        except Exception as error:
            with self.lock:
                if generation == self.generation:
                    message = str(error) if isinstance(error, UpdateError) else "Check your internet connection and free disk space, then try again."
                    self.status.update(state="error", message=message, percent=None)
        finally:
            if stream is not None:
                stream.close()

    def finish(self):
        """Called after normal window shutdown and worker cleanup, never during a job."""
        with self.lock:
            self.generation += 1
            pending, self.pending = self.pending, None
            tag = self.status["latest"]
        if not pending:
            return
        stream, expected = pending
        candidate = None
        try:
            with stream:
                stream.seek(0)
                with tempfile.NamedTemporaryFile(dir=self.target.parent, prefix=".acs-", delete=False) as output:
                    candidate = Path(output.name)
                    digest = hashlib.sha256()
                    while chunk := stream.read(1024 * 1024):
                        digest.update(chunk)
                        output.write(chunk)
                    output.flush()
                    os.fsync(output.fileno())
            if "sha256:" + digest.hexdigest() != expected:
                raise UpdateError("The staged update failed verification.")
            self.receipt.parent.mkdir(parents=True, exist_ok=True)
            current = self.target.stat()
            if (not os.path.samestat(current, self.original) or current.st_mtime_ns != self.original.st_mtime_ns
                    or self.backup.exists() or self.backup.is_symlink()):
                raise UpdateError("The installed EXE changed. Open Studio again to check its version.")
            self.receipt.write_text(file_digest(self.target), encoding="ascii")
            replace_executable(self.target, candidate, self.backup)
            update_installed_version(self.target, tag)
        finally:
            if candidate is not None:
                candidate.unlink(missing_ok=True)
