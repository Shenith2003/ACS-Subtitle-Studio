import unittest
from pathlib import Path

from batch_match import match_episodes


class EpisodeMatchingTests(unittest.TestCase):
    def test_season_order_and_mixed_release_names(self):
        videos = [Path("New_Town.S01E10.1080p.mkv"), Path("New.Town.S01E02.The.Road.720p.mp4"),
                  Path("New Town - S1 E1 - Start.mkv"), Path("New Town S2E01.mkv")]
        subtitles = [Path("new-town.Season 1 Episode 1.WEB.srt"), Path("New Town 1x02.si.srt"),
                     Path("New.Town.S01E10-Bluray.SRT"), Path("New Town S02E01.srt")]
        rows = match_episodes(videos, list(reversed(subtitles)))
        self.assertEqual([r["episode"] for r in rows], ["S01E01", "S01E02", "S01E10", "S02E01"])
        self.assertEqual([r["subtitle"] for r in rows], subtitles)
        self.assertTrue(all(not r["reason"] for r in rows))

    def test_exact_stem_and_explicit_sinhala_have_priority(self):
        video = Path("Town.S01E01.1080p.mkv")
        other = Path("Town.S01E01.720p.srt")
        exact = video.with_suffix(".srt")
        sinhala = Path("Town.S01E01.1080p.si.srt")
        for files, selected in (([other, exact], exact), ([exact, sinhala, other], sinhala)):
            row, = match_episodes([video], files)
            self.assertEqual(row["subtitle"], selected)
            self.assertCountEqual(row["candidates"], files)

    def test_bare_episode_and_season_folder(self):
        videos = [Path("Season 2/Town Ep03.mp4"), Path("S01/Town E03.mkv")]
        subtitles = [Path("Season 1/03.srt"), Path("Town.S02E03.Sinhala.srt")]
        rows = match_episodes(videos, subtitles)
        self.assertEqual([r["subtitle"] for r in rows], subtitles)
        self.assertEqual([r["episode"] for r in rows], ["S01E03", "S02E03"])

    def test_no_cross_show_season_or_episode_matching(self):
        files = [Path("Other.S01E01.srt"), Path("Town.S02E01.srt"), Path("Town.S01E10.srt")]
        row, = match_episodes([Path("Town S01E01.mkv")], files)
        self.assertEqual(row["candidates"], [])
        self.assertIsNone(row["subtitle"])
        self.assertTrue(row["reason"])

    def test_ambiguous_subtitles_need_manual_choice(self):
        subtitles = [Path("Town.S1E02.WEB.srt"), Path("Town.S1E02.HD.srt")]
        row, = match_episodes([Path("Town.S1E02.mkv")], subtitles)
        self.assertIsNone(row["subtitle"])
        self.assertCountEqual(row["candidates"], subtitles)
        self.assertTrue(row["reason"])

    def test_shared_subtitle_needs_unique_best_video(self):
        videos = [Path("Town.S1E02.HD.mkv"), Path("Town.S1E02.WEB.mp4")]
        for order in (videos, list(reversed(videos))):
            ambiguous = match_episodes(order, [Path("Town.S01E02.srt")])
            self.assertTrue(all(r["subtitle"] is None and r["reason"] for r in ambiguous))
            exact = videos[1].with_suffix(".srt")
            rows = match_episodes(order, [exact])
            self.assertEqual([r["video"] for r in rows if r["subtitle"]], [videos[1]])

    def test_multiple_episodes_do_not_match_a_single_episode(self):
        for tag in ("S01E02E03", "S01E02-03", "S01E02-E03", "S01E02+S01E03"):
            with self.subTest(tag=tag):
                pair = Path(f"Town.{tag}.mkv")
                single = Path("Town.S01E02.mkv")
                for a, b in ((pair, single), (single, pair)):
                    row, = match_episodes([a], [b.with_suffix(".srt")])
                    self.assertIsNone(row["subtitle"])
                    self.assertTrue(row["reason"])

    def test_stem_only_and_resolution_numbers(self):
        videos = [Path("A Trip.mkv"), Path("Town 1920x1080.mkv"), Path("Another 720p.mp4")]
        exact = Path("A_Trip.si.srt")
        rows = match_episodes(videos, [exact, Path("Other 1920x1080.srt"), Path("Unknown 720p.srt")])
        self.assertEqual([r["subtitle"] for r in rows if r["subtitle"]], [exact])
        self.assertTrue(all(not r["episode"] for r in rows))
