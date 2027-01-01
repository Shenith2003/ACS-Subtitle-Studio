"""Publish a tested Windows build using the GitHub CLI in Actions."""

import hashlib
import json
import os
import shutil
import subprocess
from pathlib import Path


ASSET = "ACS-Subtitle-Studio.exe"
SETUP = "ACS-Subtitle-Studio-Setup.exe"


def gh(*args):
    return subprocess.check_output(["gh", *args], text=True, encoding="utf-8").strip()


def release(tag):
    return json.loads(gh("release", "view", tag, "--json", "targetCommitish,isDraft,assets,url"))


def fingerprint(path):
    with path.open("rb") as stream:
        return path.stat().st_size, hashlib.file_digest(stream, "sha256").hexdigest()


def matches(info, name, size, digest):
    return any(asset["name"] == name and asset["state"] == "uploaded"
               and asset["size"] == size and asset["digest"] == "sha256:" + digest
               for asset in info["assets"])


def publish(exe, tag, sha):
    files = {ASSET: exe, SETUP: exe.with_name(SETUP)}
    expected = {name: fingerprint(path) for name, path in files.items()}
    title = f"ACS Subtitle Studio {tag} for Windows"
    notes = (
        "**Choose one download for Windows 11 x64**\n\n"
        f"- **{SETUP}** installs Studio for your Windows account with a Start Menu shortcut "
        "and an optional Desktop shortcut. Uninstall it from Windows Settings.\n"
        f"- **{ASSET}** is portable. Copy it to a writable folder and open it directly.\n\n"
        "Both include Python, FFmpeg and ffprobe. WebView2 Runtime is required. "
        "On first launch, Studio downloads all six AI models in the background "
        "(4.54 GB on a new PC). Open **Models** to see progress, pause or resume. "
        "Previously downloaded models are reused.\n\n"
        "**Automatic updates**\n\n"
        "Neither version requires a GitHub account or token. "
        "Newer stable releases download when Studio starts and install on normal exit. "
        "If you have v1.0.3 or earlier, replace the old EXE once to switch to public updates.\n\n"
        f"Built from commit {sha}.\n\n**SHA-256**\n\n"
        + "\n".join(f"- {name} `{digest}`" for name, (_, digest) in expected.items())
    )
    # A retry may find a draft left by an interrupted upload. Never replace a
    # published binary, or reuse a tag associated with another commit.
    tags = json.loads(gh("release", "list", "--limit", "100", "--json", "tagName"))
    if not any(item["tagName"] == tag for item in tags):
        gh("release", "create", tag, "--draft", "--target", sha, "--title", title, "--notes", notes)
    info = release(tag)
    if info["targetCommitish"] != sha:
        raise RuntimeError("Release tag already belongs to another commit")
    if not info["isDraft"]:
        print("Already published", info["url"])
        return

    for name, path in files.items():
        if matches(info, name, *expected[name]):
            continue
        upload = path.with_name(name)
        if upload != path:
            shutil.copyfile(path, upload)
        gh("release", "upload", tag, str(upload), "--clobber")
        info = release(tag)
        if info["targetCommitish"] != sha or not info["isDraft"]:
            raise RuntimeError("Release changed during upload")
    # Confirm both assets in the same GitHub response, including any reused uploads.
    for name, signature in expected.items():
        if not matches(info, name, *signature):
            raise RuntimeError(f"GitHub asset verification failed for {name}. The release remains a draft.")
    current = gh("api", "repos/{owner}/{repo}/commits/main", "--jq", ".sha")
    latest = "true" if current == sha else "false"
    print(gh("release", "edit", tag, "--notes", notes, "--draft=false", "--latest=" + latest))


if __name__ == "__main__":
    publish(Path("dist/ACS Subtitle Studio.exe"), "v1.0." + os.environ["GITHUB_RUN_NUMBER"], os.environ["GITHUB_SHA"])
