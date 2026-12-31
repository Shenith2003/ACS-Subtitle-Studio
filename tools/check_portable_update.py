"""Download a public release without signing in and update a disposable copy."""

import tempfile
from pathlib import Path

from portable_updates import Updater, file_digest


def main():
    with tempfile.TemporaryDirectory(prefix="ACS update test ") as folder:
        root = Path(folder)
        target = root / "Renamed Studio.exe"
        target.write_bytes(b"old test file")
        updater = Updater(target, "v0.0.0", root)
        updater.worker.join(300)
        state = updater.snapshot()
        if state["state"] != "ready":
            raise RuntimeError("Anonymous release check failed. " + state["message"])
        expected = updater.pending[1]
        if target.read_bytes() != b"old test file":
            raise RuntimeError("The updater replaced an open session")
        updater.finish()
        if "sha256:" + file_digest(target) != expected:
            raise RuntimeError("Installed EXE mismatch")
        updater.cleanup()
        if updater.backup.exists():
            raise RuntimeError("Previous version was not cleaned up")
        print("Downloaded and verified the public release without credentials", state["latest"])


if __name__ == "__main__":
    main()
