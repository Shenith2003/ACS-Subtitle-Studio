"""Pinned model downloads shared by the editor and the AI worker."""

import errno
import hashlib
import http.client
import os
import shutil
import threading
import time
import urllib.request
from contextlib import contextmanager
from functools import partial
from pathlib import Path
from typing import NamedTuple


class Model(NamedTuple):
    label: str
    repo: str
    revision: str
    files: dict[str, tuple[int, str]]  # bytes, SHA-256


# Compact and alignment first. Large detailed translation weights come last.
MODELS = {
    "small": Model("Whisper Small", "Systran/faster-whisper-small",
        "536b0662742c02347bc0e980a01041f333bce120", {
            "config.json": (2_370, "b55496ac7940a7ae47d2c01eab40edfd8701feec1229d9cce3b40014383fb828"),
            "model.bin": (483_546_902, "3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671"),
            "tokenizer.json": (2_203_239, "fb7b63191e9bb045082c79fd742a3106a12c99513ab30df4a0d47fa6cb6fd0ab"),
            "vocabulary.txt": (459_861, "34ce3fe1c5041027b3f8d42912270993f986dbc4bb34cf27f951e34a1e453913"),
        }),
    "hplt": Model("English to Sinhala", "HPLT/translate-en-si-v2.0-hplt_opus",
        "6662991a9b3f292c42dcb0e7fff5f700e607edf7", {
            "model.en-si.spm": (1_766_797, "8d601007fcba1bc0c3c171912cfe1e7550dcfecb5e88a37821e7609ff337e7f4"),
            "model.en-si.vocab": (1_583_319, "ddb85a33cc4ea4daf8135543a6119fb10d75b4959ac70f41e463a6e7fbec9cdb"),
            "model.npz.best-chrf.npz": (307_935_566, "ebee7c774bf13d0fca4feb0e58a009ae2122cd39b3b6c164d65bdd029b0bc855"),
        }),
    "e5": Model("Dialogue matching", "Xenova/multilingual-e5-small",
        "761b726dd34fb83930e26aab4e9ac3899aa1fa78", {
            "tokenizer.json": (17_082_730, "0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39"),
            "onnx/model_quantized.onnx": (118_308_185, "f80102d3f2a1229f387d3c81909990d8945513e347b0eab049f7de3c6f98c193"),
        }),
    "translation": Model("Multilingual translation", "mydubber-org/m2m100-418M-ct2-int8",
        "71ff251591f41fa743595db5577a144460d77296", {
            "config.json": (233, "72901fbd8abd89fb5cf4a388f26fc681f5c4c58a1e1a88b30b879f107270e7ee"),
            "model.bin": (490_667_752, "590e9c7e229e84de8affe7b15487660a286d3d76e44a4ca10e33099b198d9a76"),
            "sentencepiece.bpe.model": (2_423_393, "d8f7c76ed2a5e0822be39f0a4f95a55eb19c78f4593ce609e2edbc2aea4d380a"),
            "shared_vocabulary.json": (2_924_622, "18916ac68f9ac8fbd5250ca603dcb3861aac8672924d93a8dadc82eb3147f941"),
        }),
    "base": Model("Whisper Base", "Systran/faster-whisper-base",
        "ebe41f70d5b6dfa9166e2c581c45c9c0cfc57b66", {
            "config.json": (2_309, "56a6d8110d311f19c8f0471e562832c7527f146b567275bfca59fcf7c184da9a"),
            "model.bin": (145_217_532, "d01c3014881c9c6f3133c182f3d2887eb6ca1c789a7538c5c007196857a0a6a9"),
            "tokenizer.json": (2_203_239, "fb7b63191e9bb045082c79fd742a3106a12c99513ab30df4a0d47fa6cb6fd0ab"),
            "vocabulary.txt": (459_861, "34ce3fe1c5041027b3f8d42912270993f986dbc4bb34cf27f951e34a1e453913"),
        }),
    "madlad": Model("Detailed Sinhala translation", "Zoowr/madlad400-3b-mt-ct2-int8",
        "dc87a252892a42d835675f68543d574709d1d8f1", {
            "config.json": (234, "5b74d87fd940afd7074813842dd5ca399fe288381e5a35d73fdef957cb6083b9"),
            "model.bin": (2_950_208_324, "2725586867e4ed59b2d16ecdfb58ed80086c9d60084572e64afd8765d62cac3f"),
            "spiece.model": (4_427_844, "ef11ac9a22c7503492f56d48dce53be20e339b63605983e9f27d2cd0e0f3922c"),
            "shared_vocabulary.json": (5_733_100, "96a87e56790161e612568fd3a9917c3eb05100632dbda0eb0f202dfc1890d91d"),
        }),
}


def _size(path):
    try:
        return path.stat().st_size
    except OSError:
        return 0


def _partial(path, sha):
    return path.with_name(f".{path.name}.{sha[:12]}.part")


@contextmanager
def _download_lock(cache, checkpoint):
    """One writer across Studio instances and AI workers. Closing releases the lock."""
    with (cache / ".acs-download.lock").open("a+b") as handle:
        while True:
            checkpoint()
            try:
                if os.name == "nt":
                    import msvcrt
                    handle.seek(0)
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError as error:
                if error.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                    raise
                time.sleep(0.2)
        yield


def _download(url, destination, size, sha, report):
    partial = _partial(destination, sha)
    offset = _size(partial)
    if offset > size:
        partial.unlink()
        offset = 0
    report(offset)
    if offset < size:
        if shutil.disk_usage(destination.parent).free < size - offset:
            raise ValueError("Free up disk space on the model drive and retry.")
        headers = {"Range": f"bytes={offset}-"} if offset else {}
        request = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(request, timeout=30) as response:
            if response.status == 200:  # Some hosts ignore Range. Never append a full response.
                offset = 0
            elif (response.status != 206 or
                  response.headers.get("Content-Range") != f"bytes {offset}-{size - 1}/{size}"):
                raise ValueError("The server returned an unexpected byte range. Retry the download.")
            report(offset)
            with partial.open("ab" if offset else "wb") as output:
                while chunk := response.read(256 * 1024):
                    if offset + len(chunk) > size:
                        raise ValueError("Unexpected download size. Retry the download.")
                    output.write(chunk)
                    offset += len(chunk)
                    report(offset)
        if offset != size:
            raise ValueError("The connection closed early. Retry to continue the download.")

    # A complete partial can also be left by a shutdown during verification.
    digest = hashlib.sha256()
    with partial.open("rb") as source:
        while chunk := source.read(1024 * 1024):
            digest.update(chunk)
            report(size)
    if digest.hexdigest() != sha:
        partial.unlink()
        raise ValueError("Verification failed. Retry to download a fresh copy.")
    partial.replace(destination)


def ensure_model(key, cache, progress):
    """Reuse completed files. Only a verified download may replace a cached file."""
    model = MODELS[key]
    folder = cache / key
    for name, (size, sha) in model.files.items():
        path = folder / name
        if _size(path) == size:
            continue

        def report(count):
            progress(name, count, size)

        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            with _download_lock(cache, lambda: report(_size(_partial(path, sha)))):
                if _size(path) != size:
                    url = f"https://huggingface.co/{model.repo}/resolve/{model.revision}/{name}"
                    _download(url, path, size, sha, report)
        except (OSError, http.client.HTTPException, ValueError) as error:
            if isinstance(error, ValueError):
                detail = str(error)
            elif isinstance(error, OSError) and error.errno == errno.ENOSPC:
                detail = "Free up disk space and retry."
            else:
                detail = "Check your internet connection and model folder permissions, then retry."
            raise ValueError(f"Could not download {model.label} ({name}). {detail}") from error
    return folder


class _Interrupted(Exception):
    """Release the HTTP connection and cache lock while setup is suspended."""


def _progress(downloaded, total, ready):
    return dict(downloaded=downloaded, total=total,
                percent=100 if ready else min(99, downloaded * 100 // total))


class ModelSetup:
    """Download sequentially, yielding to subtitle jobs and explicit user pauses."""

    def __init__(self, cache):
        self.cache = cache
        self.condition = threading.Condition()
        self.thread = None
        self.stopping = False
        self.paused = False
        self.busy = False
        self.error = ""
        self.current = self.file = ""
        self.count = 0

    def action(self, command):
        with self.condition:
            if command not in ("start", "pause", "resume", "retry"):
                raise ValueError("Unknown model download action.")
            if command == "pause":
                self.paused = True
            elif command in ("resume", "retry"):
                self.paused = False
                self.error = ""
            if not self.stopping and not (self.thread and self.thread.is_alive()):
                self.thread = threading.Thread(target=self._run, name="Model setup", daemon=True)
                self.thread.start()
            self.condition.notify_all()
        return self.snapshot()

    def set_busy(self, busy):
        with self.condition:
            self.busy = busy
            self.condition.notify_all()

    def stop(self):
        with self.condition:
            self.stopping = True
            self.condition.notify_all()
        if self.thread:
            self.thread.join(timeout=1)

    def _report(self, key, name, count, total):
        with self.condition:
            if self.stopping or self.busy or self.paused:
                raise _Interrupted
            self.current, self.file, self.count = key, name, count

    def _run(self):
        while True:
            with self.condition:
                while (self.busy or self.paused or self.error) and not self.stopping:
                    self.condition.wait()
                if self.stopping:
                    return
            try:
                for key in MODELS:
                    ensure_model(key, self.cache, partial(self._report, key))
                with self.condition:
                    self.current = self.file = ""
                return
            except _Interrupted:
                continue
            except ValueError as error:
                with self.condition:
                    self.error = str(error)
                    self.count = 0

    def snapshot(self):
        with self.condition:
            current, file, count = self.current, self.file, self.count
            message = self.error
            if self.paused:
                state = "paused"
            elif self.error:
                state = "error"
            elif self.busy:
                state = "waiting"
                message = "Downloads for your subtitle job take priority. Setup will continue when it finishes."
            else:
                state = "downloading" if current else "checking"
                if current and count == MODELS[current].files[file][0]:
                    message = "Verifying the downloaded file…"

        models = []
        for key, model in MODELS.items():
            ready = True
            downloaded = total = 0
            for name, (size, sha) in model.files.items():
                path = self.cache / key / name
                total += size
                if _size(path) == size:
                    downloaded += size
                else:
                    ready = False
                    received = _size(_partial(path, sha))
                    if (key, name) == (current, file) and state == "downloading":
                        received = max(received, count)
                    downloaded += min(size, received)
            status = "done" if ready else state if key == current else "pending"
            models.append(dict(key=key, label=model.label, state=status,
                               **_progress(downloaded, total, ready)))
        completed = sum(row["state"] == "done" for row in models)
        ready = completed == len(models)
        if ready:
            state, message, current, file = "done", "", "", ""
        return dict(state=state, message=message, current=current, file=file, completed=completed,
                    models=models, **_progress(sum(row["downloaded"] for row in models),
                                              sum(row["total"] for row in models), ready))
