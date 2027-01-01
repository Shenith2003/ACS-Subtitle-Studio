"""Wrap a completed Windows build in a per-user Inno Setup wizard."""

import argparse
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import urllib.request


ROOT = Path(__file__).resolve().parents[1]
COMPILER_URL = "https://github.com/jrsoftware/issrc/releases/download/is-6_7_4/innosetup-6.7.4.exe"
COMPILER_SHA256 = "a549929319f9120716677c685535ca4671e4b937b5fdc87e2585f32d8eb30e8c"


def compiler(folder):
    # Keep the compiler portable. No PATH, registry or machine-wide setup changes.
    package = folder / "innosetup.exe"
    with urllib.request.urlopen(COMPILER_URL, timeout=90) as response, package.open("wb") as output:
        shutil.copyfileobj(response, output)
    with package.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != COMPILER_SHA256:
            raise RuntimeError("Unexpected Inno Setup package checksum")
    tools = folder / "compiler"
    subprocess.run([package, "/PORTABLE=1", "/CURRENTUSER", "/VERYSILENT", "/SUPPRESSMSGBOXES",
                    "/NORESTART", f"/DIR={tools}"], check=True, timeout=120)
    return tools / "ISCC.exe"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe", type=Path, default=ROOT / "dist" / "ACS Subtitle Studio.exe")
    parser.add_argument("--output", type=Path, default=ROOT / "dist")
    args = parser.parse_args()
    exe = args.exe.resolve(strict=True)
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    version = f"1.0.{int(os.environ.get('GITHUB_RUN_NUMBER', '0'))}"
    with tempfile.TemporaryDirectory(prefix="ACS Setup build ") as directory:
        iscc = compiler(Path(directory))
        subprocess.run([iscc, "/Qp", f"/O{output}", f"/DStudioVersion={version}",
                        f"/DStudioExe={exe}", ROOT / "studio.iss"], check=True)


if __name__ == "__main__":
    main()
