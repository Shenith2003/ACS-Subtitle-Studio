import sys
import unittest
import weakref
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import engine
from subtitles import srt_bytes


def transcript(language, text, probability=.95):
    info = SimpleNamespace(language=language, language_probability=probability)
    word = SimpleNamespace(start=0, end=.16, word=text)
    segment = SimpleNamespace(words=[word], start=0, end=.16, no_speech_prob=0)
    return iter([segment] if text else []), info


class RecognitionTests(unittest.TestCase):
    def setUp(self):
        self.model = Mock()
        module = SimpleNamespace(WhisperModel=Mock(return_value=self.model))
        self.enterContext(patch.dict(sys.modules, faster_whisper=module))
        self.enterContext(patch("engine.model_files", return_value=Path("model")))
        self.enterContext(patch("engine.wave.open"))
        self.enterContext(patch("engine.audio_slice", side_effect=lambda reader, left, right: (left, right)))
        self.enterContext(patch("engine.emit"))
        self.settings = dict(language="multi", model="small", modelCache="cache")

    def test_boundaries_and_samples_do_not_duplicate_speech(self):
        spans = [(58_000, 60_000), (60_000, 61_000), (61_100, 64_000), (83_000, 92_000)]
        windows = [(55_000, 60_000), (60_000, 65_000), (88_000, 89_000)]
        self.assertEqual(engine.speech_regions(spans, windows, 100_000), [
            (58_000, 61_000, 57_820, 61_050), (61_100, 64_000, 61_050, 64_180),
            (88_000, 89_000, 88_000, 89_000)])
        long = engine.speech_regions([(0, 36_000)], [(0, 36_000)], 36_000)
        self.assertEqual([region[:2] for region in long], [(0, 12000), (12000, 24000), (24000, 36000)])
        self.assertEqual(long[1][2:], (11820, 24180))

    def test_detects_each_utterance_and_keeps_original_language_on_translation_fallback(self):
        self.model.transcribe.side_effect = [
            transcript("en", "First"), transcript("es", "Hola", .4),
            transcript("bo", "ལམ་"), transcript("en", "Travel"), transcript("it", "")]
        spans = [(500, 2000), (3000, 5000), (5500, 7300), (7900, 9500)]
        cues, languages = engine.recognize("video.wav", 10000, [(0, 10000)], self.settings, True, spans)
        calls = self.model.transcribe.call_args_list
        self.assertEqual([call.kwargs["language"] for call in calls], [None, None, None, "bo", None])
        self.assertTrue(all(not call.kwargs["vad_filter"] for call in calls))
        self.assertEqual(calls[3].kwargs["task"], "translate")
        self.assertEqual([cue["start"] for cue in cues], [500, 3000, 5500])
        self.assertEqual([cue["detectedLanguage"] for cue in cues], ["en", "es", "bo"])
        self.assertEqual([cue["language"] for cue in cues], ["en", "es", "en"])
        self.assertEqual([cue["languageReview"] for cue in cues], [False, True, False])
        self.assertEqual(set(languages), {"en", "es", "bo"})

    def test_short_utterance_needs_review_and_silence_is_skipped(self):
        self.model.transcribe.return_value = transcript("es", "Sí")
        cues, _ = engine.recognize("v", 5000, [(0, 5000)], self.settings, spans=[(1200, 1700)])
        self.assertTrue(cues[0]["languageReview"])
        self.assertEqual(engine.recognize("v", 5000, [(0, 5000)], self.settings, spans=[]), ([], []))
        self.model.transcribe.assert_called_once()

    def test_auto_and_manual_keep_window_detection(self):
        for setting, expected in [("auto", None), ("en", "en")]:
            with self.subTest(setting=setting):
                self.model.transcribe.return_value = transcript("en", "Hello")
                cues, _ = engine.recognize("v", 5000, [(0, 5000)], dict(self.settings, language=setting))
                options = self.model.transcribe.call_args.kwargs
                self.assertEqual(options["language"], expected)
                self.assertTrue(options["vad_filter"])
                self.assertNotIn("detectedLanguage", cues[0])


class TranslationTests(unittest.TestCase):
    def test_compact_releases_each_model_and_keeps_timeline_and_language_flags(self):
        live = weakref.WeakSet()
        loads = []
        batches = []
        outputs = {"Welcome": "ආයුබෝවන්", "Gracias": "ස්තූතියි", "Sleep well": "හොඳට නිදාගන්න"}

        class Translator:
            def __init__(self, folder, **options):
                loads.append((folder, len(live)))
                live.add(self)

            def translate_batch(self, encoded, **options):
                batches.append((encoded, options))
                for tokens in encoded:
                    text = tokens[1] if tokens[0] == "__es__" else tokens[0].removeprefix("- ")
                    yield SimpleNamespace(hypotheses=[[outputs[text]]], scores=[-1.2 if text == "Gracias" else -.3])

        tokenizer = SimpleNamespace(encode=lambda text, **kw: [text], decode=lambda tokens: tokens[0])
        self.enterContext(patch.dict(sys.modules, ctranslate2=SimpleNamespace(Translator=Translator),
                                     sentencepiece=SimpleNamespace(SentencePieceProcessor=lambda **kw: tokenizer)))
        self.enterContext(patch("engine.english_model", return_value=Path("en")))
        self.enterContext(patch("engine.model_files", return_value=Path("multi")))
        compare = self.enterContext(patch("engine.sentence_vectors", return_value=None))
        self.enterContext(patch("engine.emit"))
        source = [dict(start=i * 2000, end=i * 2000 + 1000, language=code, detectedLanguage=code,
                       text=text, languageReview=i == 1) for i, (code, text) in enumerate([
                           ("en", "Welcome"), ("es", "Gracias"), ("si", "හරි"), ("en", "Sleep well")])]
        cues = engine.to_sinhala(source, {"modelCache": "cache", "translationMode": "compact"})
        self.assertEqual(loads, [("multi", 0), ("en", 0)])
        self.assertFalse(live)
        self.assertEqual(batches[0][0], [["__es__", "Gracias", "</s>"]] * 2)
        self.assertEqual(batches[0][1]["target_prefix"], [["__si__"], ["__en__"]])
        compare.assert_called_once()
        self.assertEqual([cue["text"] for cue in cues], ["ආයුබෝවන්", "ස්තූතියි", "හරි", "හොඳට නිදාගන්න"])
        self.assertTrue(cues[1]["review"])
        for original, translated in zip(source, cues):
            self.assertEqual(translated["source"], original["text"])
            for field in ("start", "end", "detectedLanguage", "languageReview"):
                self.assertEqual(original[field], translated[field])


class SyncLanguageTests(unittest.TestCase):
    def test_silent_retry_clears_stale_labels_without_running_whisper(self):
        original = dict(start=200, end=1000, text="ආයුබෝවන්", detectedLanguage="es",
                        languageProbability=.4, languageReview=True)
        settings = dict(action="sync", language="multi", speedOnly=False, precise=False,
                        audio=__file__, video="video.mp4", cues=[original])
        self.enterContext(patch("engine.audio_duration", return_value=15000))
        self.enterContext(patch("engine.voice_spans", return_value=[]))
        recognize = self.enterContext(patch("engine.recognize"))
        result = engine.run(settings)
        recognize.assert_not_called()
        self.assertEqual(result["sync"]["confidence"], "Review")
        self.assertEqual(result["cues"], [dict(start=200, end=1000, text="ආයුබෝවන්")])
        self.assertEqual(original["detectedLanguage"], "es")

    def test_labels_use_adjusted_overlap_without_guessing_in_sample_gaps(self):
        lines = [
            dict(start=1000, end=2000, detectedLanguage="en", languageProbability=.95, languageReview=False),
            dict(start=2150, end=3650, detectedLanguage="es", languageProbability=.9, languageReview=False),
            dict(start=8100, end=9150, detectedLanguage="de", languageProbability=.5, languageReview=True),
        ]
        cues = [dict(start=a, end=b, text="ආයුබෝවන්") for a, b in
                [(8100, 9240), (950, 2180), (4500, 6500), (1400, 3600)]]
        before = srt_bytes(cues)
        engine.label_dialogue(cues, lines)
        self.assertEqual([cue.get("detectedLanguage") for cue in cues], ["de", "en", None, "es"])
        self.assertEqual([cue.get("languageReview") for cue in cues], [True, False, None, True])
        self.assertEqual(srt_bytes(cues), before)

    def test_cannot_join_different_source_languages_with_same_translation_route(self):
        lines = [dict(language="zh", detectedLanguage=code, text=code, start=t, end=t + 500)
                 for code, t in [("zh", 0), ("yue", 700)]]
        self.assertEqual(engine.candidates_from(lines), lines)
