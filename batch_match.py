"""Conservative episode matching using filenames only. Ties need a user choice."""

import re
import unicodedata
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path


_EPISODE = re.compile(
    r"(?<![^\W_])(?:"
    r"(?:s(?:eason)?[ ._-]*(\d{1,2})[ ._-]*)?e(?:p(?:isode)?)?[ ._-]*(\d{1,3})"
    r"|(\d{1,2})[ ._-]*x[ ._-]*(\d{1,3})"
    r")(?!\d)", re.I
)
_RANGE = re.compile(r"(?:[ ._-]*e(?:p)?|\s*[-+&]\s*)\s*\d{1,3}(?![^\W_])", re.I)
_SEASON_DIR = re.compile(r"s(?:eason)?[ ._-]*(\d{1,2})", re.I)
_SINHALA = re.compile(r"[ ._\[(-]+(?:si(?:[-_]lk)?|sin|sinhala|සිංහල)[\]) ]*$", re.I)


def _key(text):
    return "".join(c for c in text if c.isalnum() or unicodedata.category(c).startswith("M"))


def _natural(path):
    return tuple(int(s) if s.isdecimal() else s for s in re.split(r"(\d+)", str(path).casefold()))


@dataclass(frozen=True)
class _Name:
    path: Path
    stem: str
    show: str
    season: int | None
    episode: int | None
    sinhala: bool
    multiple: bool

    @property
    def group(self):
        # A file without an episode number requires the same normalized stem.
        return self.episode if self.episode is not None else self.stem

    @property
    def label(self):
        if self.episode is None or self.multiple:
            return ""
        prefix = f"S{self.season:02}" if self.season is not None else ""
        return f"{prefix}E{self.episode:02}"


def _describe(path):
    stem = unicodedata.normalize("NFKC", path.stem).casefold()
    name = _SINHALA.sub("", stem) if path.suffix.casefold() == ".srt" else stem
    season = episode = None
    show = ""
    multiple = False
    match = _EPISODE.search(name)
    if match:
        s, e, sx, ex = match.groups()
        season = int(s or sx) if s or sx else None
        episode = int(e or ex)
        show = _key(name[:match.start()])
        rest = name[match.end():]
        multiple = bool(_EPISODE.search(rest) or _RANGE.match(rest))
    elif re.fullmatch(r"\d{1,2}", name):
        episode = int(name)
    if season is None:
        for folder in path.parents:
            season_dir = _SEASON_DIR.fullmatch(folder.name)
            if season_dir:
                season = int(season_dir[1])
                break
    return _Name(path, _key(name), show, season, episode, name != stem, multiple)


def _rank(video, sub):
    if video.multiple or sub.multiple:
        return None
    if video.season is not None and sub.season is not None and video.season != sub.season:
        return None
    if video.show and sub.show and video.show != sub.show:
        return None
    if video.episode is None and not video.stem:
        return None
    # Ignore episode titles, video resolutions and release groups after the ID.
    return video.stem == sub.stem, bool(video.show and sub.show), video.season == sub.season, sub.sinhala


def match_episodes(videos: list[Path], subtitles: list[Path]) -> list[dict]:
    """Select only unique best matches in both directions, independent of scan order."""
    by_episode = defaultdict(list)
    for sub in map(_describe, sorted(set(subtitles), key=_natural)):
        by_episode[sub.group].append(sub)

    def episode_order(video):
        return (video.episode is None, video.season or 0, video.episode or 0, _natural(video.path))

    rows = []
    pending = []
    claims = defaultdict(list)
    for video in sorted(map(_describe, videos), key=episode_order):
        choices = []
        for sub in by_episode[video.group]:
            rank = _rank(video, sub)
            if rank is not None:
                choices.append((rank, sub.path))
                claims[sub.path].append(rank)
        choices.sort(key=lambda item: item[0], reverse=True)
        row = dict(video=video.path, episode=video.label, subtitle=None,
                   candidates=[path for _, path in choices], reason="")
        rows.append(row)
        if video.multiple:
            row["reason"] = "Multiple episodes in one video"
        elif not choices:
            row["reason"] = "No matching SRT"
        elif len(choices) > 1 and choices[0][0] == choices[1][0]:
            row["reason"] = "Multiple matching SRTs"
        else:
            pending.append((row, choices[0]))

    for row, (rank, path) in pending:
        if rank != max(claims[path]) or claims[path].count(rank) > 1:
            row["reason"] = "SRT matches multiple videos"
        else:
            row["subtitle"] = path
    return rows
