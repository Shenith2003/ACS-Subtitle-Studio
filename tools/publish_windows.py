"""Publish a tested Windows build using the GitHub CLI in Actions."""

import hashlib
import json
import os
import shutil
import subprocess
from pathlib import Path


ASSET = "ACS-Subtitle-Studio.exe"


def gh(*args):
    return subprocess.check_output(["gh", *args], text=True, encoding="utf-8").strip()


def release(tag):
    return json.loads(gh("release", "view", tag, "--json", "targetCommitish,isDraft,assets,url"))


def matches(info, size, digest):
    return any(asset["name"] == ASSET and asset["state"] == "uploaded"
               and asset["size"] == size and asset["digest"] == "sha256:" + digest
               for asset in info["assets"])


def publish(exe, tag, sha):
    size = exe.stat().st_size
    with exe.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    title = f"ACS Subtitle Studio {tag} for Windows"
    notes = (
        f"Download **{ASSET}** for Windows 11 x64. Open the EXE directly. "
        "Python, FFmpeg and ffprobe are included. WebView2 Runtime is required. "
        "On first launch, Studio downloads all six AI models in the background "
        "(4.54 GB on a new PC). Open **Models** to see progress, pause or resume. "
        "Previously downloaded models are reused.\n\n"
        "**Automatic updates on other PCs**\n\n"
        "Copy the EXE to a writable folder and open it. No GitHub account, token or setup is required. "
        "Newer stable releases download when Studio starts and install on normal exit. "
        "If you have v1.0.3 or earlier, replace the old EXE once to switch to public updates.\n\n"
        f"Built from commit {sha}.\n\nSHA-256 **{digest}**"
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

    if not matches(info, size, digest):
        shutil.copyfile(exe, exe.with_name(ASSET))
        gh("release", "upload", tag, str(exe.with_name(ASSET)), "--clobber")
        if not matches(release(tag), size, digest):
            raise RuntimeError("GitHub asset verification failed. The release remains a draft.")
    current = gh("api", "repos/{owner}/{repo}/commits/main", "--jq", ".sha")
    latest = "true" if current == sha else "false"
    print(gh("release", "edit", tag, "--notes", notes, "--draft=false", "--latest=" + latest))


if __name__ == "__main__":
    publish(Path("dist/ACS Subtitle Studio.exe"), "v1.0." + os.environ["GITHUB_RUN_NUMBER"], os.environ["GITHUB_SHA"])
