import html
import re
import unicodedata
from pathlib import Path


TIME = r"(\d{1,5}:\d{2}:\d{2}[,.]\d{1,3})"
TIMING = re.compile(rf"^\s*{TIME}\s*-->\s*{TIME}(.*)$")
TAGS = re.compile(r"<[^>]*>|\{\\[^}]*\}")


def timestamp_ms(value):
    hours, minutes, seconds = value.replace(",", ".").split(":")
    seconds, fraction = seconds.split(".")
    if int(minutes) > 59 or int(seconds) > 59:
        raise ValueError("A subtitle timestamp has an invalid minute or second.")
    return (int(hours) * 3600 + int(minutes) * 60 + int(seconds)) * 1000 + int(fraction.ljust(3, "0"))


def srt_time(milliseconds):
    seconds, fraction = divmod(milliseconds, 1000)
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours:02}:{minutes:02}:{seconds:02},{fraction:03}"


def parse_srt(source):
    cues, _ = parse_srt_with_stats(source)
    return cues


def parse_srt_with_stats(source):
    source = source.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n").strip("\n")
    blocks = re.split(r"\n[ \t]*\n(?:[ \t]*\n)*", source)
    cues = []
    skipped_empty = 0
    for number, block in enumerate(blocks, 1):
        if not block.strip():
            continue
        lines = block.split("\n")
        if lines[0].strip().isdigit():
            lines = lines[1:]
        match = TIMING.fullmatch(lines[0]) if lines else None
        if not match:
            raise ValueError(f"Subtitle block {number} needs a valid timestamp.")
        start, end = map(timestamp_ms, match.group(1, 2))
        if end <= start:
            raise ValueError(f"Subtitle block {number} ends before or at its start.")
        # Some releases leave a timed placeholder where a line was removed.
        text = "\n".join(lines[1:])
        if not text.strip():
            skipped_empty += 1
            continue
        cues.append({"start": start, "end": end, "text": text, "suffix": match[3]})
    if not cues:
        raise ValueError("The SRT contains no subtitle cues with dialogue.")
    return sorted(cues, key=lambda cue: cue["start"]), skipped_empty


def load_srt(path):
    return load_srt_with_stats(path)[0]


def load_srt_with_stats(path):
    if path.stat().st_size > 8_000_000:
        raise ValueError("Choose an SRT file smaller than 8 MB.")
    try:
        return parse_srt_with_stats(path.read_text(encoding="utf-8-sig"))
    except UnicodeError as error:
        raise ValueError("Save the subtitle as UTF-8 and reopen it.") from error


def cleaned_text(text):
    text = re.sub(r"<br\s*/?>", " ", text, flags=re.IGNORECASE)
    return " ".join(html.unescape(TAGS.sub("", text)).split())


def display_length(text):
    return sum(unicodedata.category(char)[0] not in "MC" for char in text)


def subtitle_lines(text, width=42):
    words = text.split()
    if len(words) < 2 or display_length(" ".join(words)) <= width:
        return " ".join(words)
    candidates = [(" ".join(words[:cut]), " ".join(words[cut:])) for cut in range(1, len(words))]
    def score(pair):
        left, right = map(display_length, pair)
        sentence_bonus = 4 if pair[0].endswith((".", "!", "?", ",", "…")) else 0
        return max(left, right) * 2 + abs(left - right) - sentence_bonus
    return "\n".join(min(candidates, key=score))


def srt_bytes(cues):
    if not isinstance(cues, list) or len(cues) > 50_000:
        raise ValueError("The subtitle cue list is invalid.")
    sanitized = []
    for cue in cues:
        if not isinstance(cue, dict):
            raise ValueError("A cue has an invalid format.")
        start, end = cue.get("start"), cue.get("end")
        text, suffix = cue.get("text"), cue.get("suffix", "")
        if type(start) is not int or type(end) is not int or max(abs(start), abs(end)) > 359_999_999_999:
            raise ValueError("A cue has an invalid timestamp.")
        if end <= 0 or end <= start:
            continue
        if not isinstance(text, str) or not isinstance(suffix, str) or "\n" in suffix or "\r" in suffix:
            raise ValueError("A cue has invalid subtitle text.")
        text = "\n".join(line for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n") if line.strip())
        if text:
            sanitized.append((max(start, 0), end, text, suffix))
    if not sanitized:
        raise ValueError("There are no cues on the timeline to save.")
    blocks = []
    for number, (start, end, text, suffix) in enumerate(sorted(sanitized, key=lambda cue: cue[0]), 1):
        blocks.append(f"{number}\n{srt_time(start)} --> {srt_time(end)}{suffix}\n{text}")
    return ("\n\n".join(blocks) + "\n").replace("\n", "\r\n").encode("utf-8")


def save_generated(video, cues):
    return _save_unique(Path(video), cues, [".srt", ".si.srt"], ".si")


def save_synced(video, cues):
    return _save_unique(Path(video), cues, [".synced.srt"], ".synced")


def _save_unique(video, cues, suffixes, prefix):
    data = srt_bytes(cues)
    for index in range(10_000):
        suffix = suffixes[index] if index < len(suffixes) else f"{prefix}.{index - len(suffixes) + 2}.srt"
        path = video.with_suffix(suffix)
        try:
            with path.open("xb") as stream:
                try:
                    stream.write(data)
                    stream.flush()
                except OSError:
                    stream.close()
                    path.unlink(missing_ok=True)
                    raise
            return str(path)
        except FileExistsError:
            continue
    raise OSError("Could not find an available SRT filename beside the video.")
