import json
import os
import shutil
import subprocess
from pathlib import Path


HOME = Path(__file__).resolve().parent
FFMPEG_OPTIONS = {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}
LOCAL_PROTOCOLS = ["-protocol_whitelist", "file"]
VIDEO_EXTENSIONS = (".mp4", ".mkv", ".webm", ".mov", ".m4v", ".avi", ".ts", ".m2ts", ".mpg", ".mpeg", ".wmv", ".flv", ".mts", ".vob")


def tool(name):
    filename = name + ".exe" if os.name == "nt" else name
    for path in (HOME / filename, HOME / "ffmpeg" / "bin" / filename):
        if path.is_file():
            return str(path)
    path = shutil.which(name)
    if not path:
        raise ValueError(f"{filename} was not found. Add FFmpeg's bin folder to PATH, or put ffmpeg and ffprobe beside Start-ACS-Studio.cmd.")
    return path


def probe(path):
    command = [tool("ffprobe"), "-v", "error", *LOCAL_PROTOCOLS, "-show_streams", "-show_format", "-of", "json", "-i", str(path)]
    process = subprocess.run(command, capture_output=True, timeout=35, **FFMPEG_OPTIONS)
    if process.returncode:
        raise ValueError("FFmpeg could not read this video. " + process.stderr.decode("utf-8", "replace").strip()[-350:])
    result = json.loads(process.stdout)
    stream_list = result.get("streams", [])
    picture = next((stream for stream in stream_list if stream["codec_type"] == "video" and not stream.get("disposition", {}).get("attached_pic")), None)
    if not picture:
        raise ValueError("Choose a movie or episode with a video stream.")
    audio = []
    for stream in stream_list:
        if stream["codec_type"] != "audio":
            continue
        tags = stream.get("tags", {})
        title = tags.get("title", "")
        language = tags.get("language", "")
        audio.append({"index": stream["index"], "codec": stream.get("codec_name", ""), "title": title, "language": language, "default": bool(stream.get("disposition", {}).get("default"))})
    raw_duration = result.get("format", {}).get("duration") or picture.get("duration") or 0
    try:
        duration = max(0, round(float(raw_duration) * 1000))
    except (ValueError, OverflowError):
        duration = 0
    default = next((track["index"] for track in audio if track["default"]), audio[0]["index"] if audio else None)
    return {"name": path.name, "duration": duration, "videoIndex": picture["index"], "videoCodec": picture.get("codec_name", ""), "pixelFormat": picture.get("pix_fmt", ""), "tracks": audio, "defaultTrack": default, "extension": path.suffix.lower()}


def ffmpeg_job(path, duration, options, destination, progress, beginning=0, ending=100):
    command = [tool("ffmpeg"), "-hide_banner", "-nostdin", "-loglevel", "error", "-y", "-progress", "pipe:1", "-nostats", "-copyts", "-start_at_zero", *LOCAL_PROTOCOLS, "-i", str(path), *options, str(destination)]
    process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=None, text=True, encoding="utf-8", errors="replace", **FFMPEG_OPTIONS)
    try:
        for line in process.stdout:
            if duration and line.startswith("out_time_us="):
                try:
                    fraction = max(0, min(0.99, int(line.partition("=")[2]) / (duration * 1000)))
                except ValueError:
                    continue
                progress(beginning + (ending - beginning) * fraction)
        if process.wait():
            raise ValueError("FFmpeg could not process this video or audio track. See the studio console for details.")
    finally:
        if process.poll() is None:
            process.terminate()
            process.wait()
    progress(ending)


def extract_audio(path, stream, duration, destination, progress):
    options = ["-map", f"0:{stream}", "-vn", "-sn", "-dn", "-af", "aresample=16000:async=1:first_pts=0", "-ar", "16000", "-ac", "1", "-c:a", "pcm_s16le"]
    ffmpeg_job(path, duration, options, destination, progress, 0, 100)


def create_preview(path, info, track, destination, progress, force_encode=False):
    options = ["-map", f"0:{info['videoIndex']}"]
    if track is not None:
        options += ["-map", f"0:{track}", "-af", "aresample=async=1:first_pts=0", "-c:a", "aac", "-ac", "2", "-b:a", "128k"]
    if not force_encode and info["videoCodec"] == "h264" and info["pixelFormat"] == "yuv420p":
        options += ["-c:v", "copy"]
    else:
        options += ["-c:v", "libx264", "-preset", "ultrafast", "-crf", "23", "-filter_threads", "1", "-threads", "2", "-vf", "scale=w='min(iw,960)':h='min(ih,540)':force_original_aspect_ratio=decrease:force_divisible_by=2", "-pix_fmt", "yuv420p"]
    options += ["-sn", "-dn", "-map_metadata", "-1", "-map_chapters", "-1", "-movflags", "+faststart"]
    ffmpeg_job(path, info["duration"], options, destination, progress, 0, 100)
