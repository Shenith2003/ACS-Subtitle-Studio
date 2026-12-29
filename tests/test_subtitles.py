import unittest

from subtitles import parse_srt, parse_srt_with_stats, srt_bytes


class SubtitleImportTests(unittest.TestCase):
    def test_empty_middle_and_final_blocks_keep_sorted_sinhala_cues(self):
        source = (
            "\ufeff6\r\n00:00:05,010 --> 00:00:06,500 X1:12 X2:45\r\nඅපි යමු.\r\n\r\n"
            "7\r\n00:00:03,000 --> 00:00:04,000\r\n\r\n"
            "8\r\n00:00:01,100 --> 00:00:02,250\r\nසුබ උදෑසනක්!\r\nකොහොමද?\r\n\r\n"
            "9\r\n00:00:08,000 --> 00:00:09,000\r\n \t \r\n"
        )
        cues, skipped = parse_srt_with_stats(source)
        self.assertEqual(skipped, 2)
        self.assertEqual(cues, [
            dict(start=1100, end=2250, text="සුබ උදෑසනක්!\nකොහොමද?", suffix=""),
            dict(start=5010, end=6500, text="අපි යමු.", suffix=" X1:12 X2:45"),
        ])

    def test_only_empty_cues_raise(self):
        with self.assertRaises(ValueError):
            parse_srt("1\n00:00:00,000 --> 00:00:01,000\n\n2\n00:00:02,000 --> 00:00:03,000\n \t")

    def test_invalid_timing_still_raises_even_without_text(self):
        valid = "1\n00:00:00,000 --> 00:00:01,000\nආයුබෝවන්!\n\n"
        for timing in (
            "missing timestamp",
            "00:00:61,000 --> 00:01:04,000",
            "00:00:03,000 --> 00:00:03,000",
            "00:00:04,000 --> 00:00:03,000",
        ):
            with self.subTest(timing=timing), self.assertRaises(ValueError):
                parse_srt(valid + "2\n" + timing)

    def test_export_renumbers_remaining_cues_and_round_trips(self):
        source = (
            "1\n00:00:00,000 --> 00:00:01,000\nආයුබෝවන්!\n\n"
            "2\n00:00:01,000 --> 00:00:02,000\n\n"
            "3\n00:00:02,000 --> 00:00:03,000 X1:12\nඔයාට කොහොමද?"
        )
        cues = parse_srt(source)
        exported = srt_bytes(cues).decode("utf-8")
        self.assertEqual(exported.splitlines()[4], "2")
        self.assertEqual(parse_srt_with_stats(exported), (cues, 0))
