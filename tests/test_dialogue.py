import unittest
from types import SimpleNamespace

from alignment import robust_timing
from engine import candidates_from, collapsed_speech, extend_speech_ends


class DialogueTests(unittest.TestCase):
    def test_extend_speech_ends_respects_pauses_and_adjacent_cues(self):
        cues = [dict(start=100, end=1000), dict(start=1800, end=2200),
                dict(start=2300, end=2600), dict(start=3200, end=4000)]
        extend_speech_ends(cues, [(200, 1400), (1800, 2400), (2700, 2900), (3300, 5000)])
        self.assertEqual([cue["end"] for cue in cues], [1400, 2300, 2600, 4000])

    def test_compressed_silence_prediction(self):
        words = [SimpleNamespace(start=0, end=end) for end in (0, 0.16, 0, 0)]
        segment = SimpleNamespace(no_speech_prob=0.69, start=0, end=0.16, words=words)
        self.assertTrue(collapsed_speech(segment))
        segment.no_speech_prob = 0.02
        self.assertFalse(collapsed_speech(segment))
        segment.no_speech_prob = 0.95
        segment.words = words[:2]
        self.assertFalse(collapsed_speech(segment))

    def test_two_sentences_in_one_subtitle(self):
        first = dict(start=1500, end=2200, text="Hello.", language="en")
        second = dict(start=3300, end=4300, text="How are you?", language="en")
        self.assertEqual(candidates_from([first, second]), [
            first, dict(first, end=4300, text="Hello. How are you?"), second,
        ])
        for other in (dict(second, language="si"), dict(second, start=3800)):
            self.assertEqual(candidates_from([first, other]), [first, other])

    def test_short_clip_partial_matches_do_not_create_drift(self):
        # Some subtitles were matched to the second sentence in a pair.
        audio = dict(certain=True, offset=-1520, scale=1)
        pairs = [(7224, 5660), (12806, 13300), (17088, 15520), (21484, 19920),
                 (25637, 25910), (31099, 29470), (34084, 34180), (40087, 40160),
                 (44969, 44980)]
        matches = [dict(source=source, start=start) for source, start in pairs]
        offset, scale, _ = robust_timing(matches, audio)
        self.assertEqual(scale, 1)
        self.assertLess(abs(offset + 1500), 100)

    def test_long_episode_still_corrects_drift(self):
        matches = [dict(source=t, start=round(t * 0.96) - 1500)
                   for t in (5000, 61000, 142000, 305000)]
        offset, scale, agreed = robust_timing(matches, dict(certain=False, offset=0, scale=1))
        self.assertEqual(len(agreed), len(matches))
        self.assertAlmostEqual(scale, 0.96)
        self.assertAlmostEqual(offset, -1500)
