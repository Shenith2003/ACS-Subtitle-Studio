"""Release updates for standalone Windows copies, independent of Git and gh."""

import ctypes
import hashlib
import http.client
import json
import os
import re
import tempfile
import threading
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

import update_credentials as credentials


API = "https://api.github.com/repos/Shenith2003/ACS-Subtitle-Studio/releases"
ASSET = "ACS-Subtitle-Studio.exe"
NO_ACCESS = "GitHub access failed. Disconnect and reconnect with a valid token for this repository."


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


def request(path, token, binary=False):
    req = urllib.request.Request(API + path, headers={
        "User-Agent": "ACS-Subtitle-Studio",
        "Accept": "application/octet-stream" if binary else "application/vnd.github+json",
    })
    # The signed asset URL is served by a different host. Only the API gets the token.
    req.add_unredirected_header("Authorization", "Bearer " + token)
    try:
        return urllib.request.build_opener(AssetRedirect).open(req, timeout=45 if binary else 15)
    except urllib.error.HTTPError as exc:
        exc.close()
        if exc.code in (401, 403, 404):
            raise UpdateError(NO_ACCESS) from None
        raise UpdateError("GitHub could not serve this release. Try again later.") from None


def version_number(tag):
    if not isinstance(tag, str) or not re.fullmatch(r"v[0-9]{1,9}\.[0-9]{1,9}\.[0-9]{1,9}", tag):
        raise UpdateError("The release version is invalid.")
    return tuple(map(int, tag[1:].split(".")))


def latest(token):
    with request("/latest", token) as response:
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


def download(asset, token, output, progress):
    digest = hashlib.sha256()
    size = 0
    with request(f"/assets/{asset['id']}", token, binary=True) as response:
        while chunk := response.read(1024 * 1024):
            size += len(chunk)
            if size > asset["size"] or (size == len(chunk) and not chunk.startswith(b"MZ")):
                raise UpdateError("The download is not the expected Windows EXE.")
            progress(size * 100 // asset["size"])
            digest.update(chunk)
            output.write(chunk)
    if size != asset["size"] or "sha256:" + digest.hexdigest() != asset["digest"]:
        raise UpdateError("Download verification failed. Your installed version is unchanged.")


def connect():
    # Runs only in the native picker subprocess. No token in argv, IPC or WebView.
    token = credentials.prompt_token()
    if not token:
        return False
    try:
        latest(token)
        credentials.save_token(token)
    except UpdateError as error:
        return str(error)
    except (OSError, ValueError, KeyError, TypeError, http.client.HTTPException):
        return "Could not verify or save access. Check your connection and Windows Credential Manager."
    return True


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
        self.status = dict(version=version, state="setup", enabled=not self.paused.exists(),
                           connected=False, latest="", percent=None, message="")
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

    def action(self, action, prompt):
        if action == "connect":
            result = prompt("updates")
            if result is not True:
                if result:
                    raise ValueError(result)
                return self.snapshot()
        with self.lock:
            if action == "disconnect":
                credentials.delete_token()
            elif action == "disable":
                self.paused.parent.mkdir(exist_ok=True, parents=True)
                self.paused.touch()
            elif action in ("enable", "connect"):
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
            token = credentials.read_token()
            report(connected=bool(token))
            if not manual and self.paused.exists():
                report(state="disabled")
                return
            if not token:
                report(state="setup")
                return
            tag, asset = latest(token)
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
            download(asset, token, stream, lambda n: report(percent=n))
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
        finally:
            if candidate is not None:
                candidate.unlink(missing_ok=True)
