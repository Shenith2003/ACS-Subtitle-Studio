import unittest
from unittest.mock import patch

import engine
from spoken import (alternative_english, contextual_answer, dialogue_parts, gloss, issues,
                    select_translations, spoken_sinhala)
from subtitles import srt_bytes


class SpokenTests(unittest.TestCase):
    def test_whole_words_respect_register_and_negation(self):
        self.assertEqual(spoken_sinhala("ඔබට කුමක්ද අවශ් යයි?"), "ඔයාට මොකක්ද ඕනේ?")
        self.assertEqual(spoken_sinhala("මම හැමදාම පාසලට යන්නෙමි."), "මම හැමදාම පාසලට යනවා.")
        self.assertEqual(spoken_sinhala("ඔබ දෙදෙනා කොහේද?"), "ඔබ දෙදෙනා කොහෙද?")
        self.assertEqual(spoken_sinhala("ඔබ වහන්සේ"), "ඔබ වහන්සේ")
        self.assertEqual(spoken_sinhala("මට යන්න නොහැක."), "මට යන්න බැහැ.")
        self.assertEqual(spoken_sinhala("දොර වහපන්!", "Please close it."), "දොර වහන්න!")
        self.assertEqual(spoken_sinhala("දොර වහපන්!", "Shut it!"), "දොර වහපන්!")
        self.assertEqual(spoken_sinhala("-5°C", prompted=True), "-5°C")
        self.assertEqual(spoken_sinhala("-  5°C", prompted=True), "-  5°C")

    def test_kinship_and_objects_use_source_evidence(self):
        self.assertEqual(spoken_sinhala("මගේ සහෝදරයා", "My sister"), "මගේ සහෝදරිය")
        self.assertEqual(spoken_sinhala("මගේ නංගි", "My younger sister"), "මගේ නංගි")
        self.assertEqual(spoken_sinhala("අක්කයි මල්ලියි", "My sister and brother"), "අක්කයි මල්ලියි")
        self.assertEqual(spoken_sinhala("මගේ රැවුල", "my beard"), "මගේ රැවුල")
        self.assertEqual(spoken_sinhala("මගේ රැවුල", "my umbrella"), "මගේ කුඩේ")
        self.assertEqual(gloss("எனக்கு தண்ணீர் வேண்டும்.", "ta"), "எனக்கு தண்ணீர் (water) வேண்டும்.")
        self.assertEqual(gloss("தண்ணீரில்", "ta"), "தண்ணீரில்")

    def test_preserve_both_clauses_and_avoid_unrelated_farewells(self):
        self.assertEqual(dialogue_parts("Good morning, the bus leaves at 9 in the morning."),
                         ("සුබ උදෑසනක්!", "the bus leaves at 9 AM.", ""))
        self.assertEqual(dialogue_parts("Thank you very much and have a nice day!"),
                         ("", "Thank you very much.", "සුබ දවසක්!"))
        for text in ("I hope to rest and have a good day.", "Will you have a good trip?",
                     "My sister will visit me in May.", "I'll see you on Monday."):
            self.assertEqual(dialogue_parts(text), ("", text, ""))
            self.assertEqual(alternative_english(text), text)

    def test_object_context_only_for_explicit_location_questions(self):
        answer = "They're under the bed."
        self.assertEqual(contextual_answer(answer, "Where did we leave the keys?"),
                         "The keys are under the bed.")
        self.assertEqual(contextual_answer("We found them!", "The keys are under the bed."),
                         "We found the keys!")
        self.assertEqual(contextual_answer("We found them!", "The children are at home."), "We found them!")
        for previous in ("Where are the people with the keys?", "Where did they sell tickets?", ""):
            self.assertEqual(contextual_answer(answer, previous), answer)

    def test_meaning_checks_and_numeric_suffixes(self):
        for original, target, expected in [
            ("Don't pay $15.50.", "ඩොලර් 15.50ක් ගෙවන්න එපා.", []),
            ("I'll be there at 9:30.", "මම 9.30ට එන්නම්.", []),
            ("I never met him.", "මට එයාව නොවැම්බර් මාසෙ හම්බ වුණා.", ["Check negation"]),
            ("Meet me at 8.", "මාව 9ට හම්බවෙන්න.", ["Check numbers or time"]),
            ("It is -5°C.", "දැන් 5°C.", ["Check numbers or time"]),
            ("My sister is here.", "මගේ සහෝදරයා මෙහෙ.", ["Check sister"]),
            ("We are in Spain.", "අපි ඉන්නේ ලංකාවේ.", ["Check place name"]),
        ]:
            with self.subTest(original=original):
                self.assertEqual(issues(original, original, target), expected)

    def test_select_retains_time_and_original_and_prefers_preserved_details(self):
        cue = dict(start=1500, end=3500, language="es", text="No pagues 50 euros.", speechReview=True)
        options = [[("යුරෝ 10ක් ගෙවන්න.", -.2, "direct"), ("යුරෝ 50ක් ගෙවන්න එපා.", -.8, "dialogue")]]
        result = select_translations([cue], options, {0: "Don't pay 50 euros."}, lambda texts: None)
        self.assertEqual(result[0]["text"], "යුරෝ 50ක් ගෙවන්න එපා.")
        self.assertEqual(result[0]["source"], cue["text"])
        self.assertEqual(result[0]["reviewReasons"], ["Check recognized words"])
        exported = srt_bytes(result).decode("utf-8")
        self.assertIn("00:00:01,500 --> 00:00:03,500", exported)
        self.assertNotIn("Check", exported)
        self.assertNotIn("euros", exported)

    def test_sinhala_bypasses_all_models_and_style_rewrites(self):
        source = [dict(start=0, end=1000, language="si", text="ඔබේ නම කුමක්ද?")]
        with patch("engine.translation_pass") as translate, patch("engine.sentence_vectors") as vectors:
            output = engine.to_sinhala(source, {})
        translate.assert_not_called()
        vectors.assert_not_called()
        self.assertEqual(output[0]["text"], source[0]["text"])

    def test_direct_translation_still_works_offline(self):
        source = [dict(start=0, end=1000, language="fr", text="Bonjour.")]
        def model(backend, entries, settings):
            self.assertEqual(backend, "m2m")
            for entry in entries:
                yield entry, [("ආයුබෝවන්" if entry[-1] == "si" else "Hello", -.1)]
        with patch("engine.translation_pass", model), patch("engine.english_model", side_effect=ValueError), \
                patch("engine.sentence_vectors", side_effect=ValueError), patch("engine.emit"):
            output = engine.to_sinhala(source, {"modelCache": "missing"})
        self.assertEqual(output[0]["text"], "ආයුබෝවන්")
