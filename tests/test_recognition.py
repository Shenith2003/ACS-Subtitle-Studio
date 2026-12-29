import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from recognition import retry_uncertain


def segment(text, score=-0.5, low=0.4):
    words = [SimpleNamespace(word=word, probability=low if i == 1 else 0.96,
                             start=i * 0.5, end=(i + 1) * 0.5)
             for i, word in enumerate(text.split())]
    return SimpleNamespace(words=words, start=0, end=words[-1].end, avg_logprob=score, no_speech_prob=0.01)


class RetryTests(unittest.TestCase):
    def setUp(self):
        self.model = Mock()
        self.audio = bytes(32000)
        self.options = dict(language=None, beam_size=4, word_timestamps=True, vad_filter=False)

    def run_retry(self, original, candidate=None):
        self.model.transcribe.return_value = (iter(candidate or []), None)
        return retry_uncertain(self.model, memoryview(self.audio), self.options, "es", iter(original))

    def test_no_retry_for_silence_clear_speech_or_short_answers(self):
        for source, check in [([], False), ([segment("Todo está bien", low=.9)], False),
                              ([segment("Sí claro")], True), ([segment("Sí")], False)]:
            self.assertEqual(self.run_retry(source), (source, check))
        self.model.transcribe.assert_not_called()

    def test_recovers_weak_phrase_and_restores_word_and_segment_seconds(self):
        first = segment("Necesito comida Madrid.")
        improved = segment("¡Necesito dos billetes Madrid!", -.32, .8)
        result, check = self.run_retry([first], [improved])
        self.assertFalse(check)
        self.assertEqual(len(result), 1)
        self.assertAlmostEqual(result[0].end, 1.6)
        self.assertAlmostEqual(result[0].words[1].start, .4)
        self.assertEqual(improved.end, 2)
        self.assertEqual(result[0].words[2].word, "billetes")
        args, kwargs = self.model.transcribe.call_args
        self.assertEqual(len(args[0]), 40000)
        self.assertEqual(kwargs, dict(self.options, language="es", temperature=0.0))
        self.assertIsNone(self.options["language"])

    def test_unreliable_retries_never_replace_the_source(self):
        first = segment("Tengo 2 entradas mañana.")
        for candidate in [[], [segment("Tengo 2 entradas mañana.", -.45)],
                          [segment("Tengo 3 entradas mañana.", -.2)],
                          [segment("Mañana tengo 2 entradas.", -.2)],
                          [segment("Tengo 2 entradas y muchas reservas para mañana.", -.2)]]:
            with self.subTest(candidate=candidate):
                self.assertEqual(self.run_retry([first], candidate), ([first], True))
        self.assertEqual(self.model.transcribe.call_count, 5)
