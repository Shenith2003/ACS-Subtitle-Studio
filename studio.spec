# Build on Windows x64 with PyInstaller. All inputs are explicit to exclude local
# clips, subtitles, model caches, logs and credentials from the executable.
import os
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs

root = Path(SPECPATH)
sys.path.insert(0, str(root))
from app import ASSETS, dependencies_installed
from desktop import ICON
from media import tool

if sys.platform != "win32" or sys.maxsize <= 2**32:
    raise SystemExit("Build ACS Subtitle Studio using 64-bit Python on Windows.")
if not dependencies_installed():
    raise SystemExit("Install the versions in requirements.txt before building.")

assets = [(str(root / "web" / name), "web") for name, _ in ASSETS.values()]
assets.append((str(ICON), "web"))
if os.environ.get("GITHUB_RUN_NUMBER"):
    number = int(os.environ["GITHUB_RUN_NUMBER"])
    version_file = Path(workpath) / "release-version.txt"
    version_file.write_text(f"v1.0.{number}", encoding="ascii")
    assets.append((str(version_file), "."))
for name in ("ffmpeg", "ffprobe"):
    program = Path(tool(name))
    assets.append((str(program), "."))
    license_file = program.parent.parent / "LICENSE"
    if name == "ffmpeg" and license_file.is_file():
        assets.append((str(license_file), "licenses/ffmpeg"))

# Silero VAD and the .NET bridge load these files by path.
assets += collect_data_files("faster_whisper", subdir="assets")
assets += collect_data_files("pythonnet", subdir="runtime")
native = collect_dynamic_libs("pythonnet") + collect_dynamic_libs("ctranslate2")

a = Analysis(
    [str(root / "app.py")],
    binaries=native,
    datas=assets,
    hiddenimports=["webview.platforms.winforms", "webview.platforms.edgechromium",
                   "clr", "ctranslate2.specs", "ctranslate2.converters.marian"],
    excludes=["pip", "pytest", "IPython"],
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, a.binaries, a.datas, [],
    name="ACS Subtitle Studio",
    icon=str(ICON),
    console=False,
    upx=False,
)
