"""
English "school" anonymiser bug (1 December 2026).

In a live English test, "Yassin has behavioural problems at school and poor
academic results" became "[ORGANISATION] and poor academic results": the
English rule for names ending in a type word ("... School", "... Hospital")
ignored capitals, so ordinary words and the person's name were swallowed.

Checked here (invented sentences only):
  - ordinary uses of the type words stay visible;
  - named organisations are still hidden;
  - a person's name next to them is still a person;
  - Spanish and Basque generic phrases are unchanged;
  - the first names added for all origins are hidden at the start of a
    sentence, and none of them is an ordinary word;
  - the English report heading matches the cards.
"""

import unittest

from services import anonymizer
from services.anonymizer import anonymize

ENGLISH = "English"


def _en(text):
    return anonymize(text, ENGLISH)


class YassinSentenceTests(unittest.TestCase):

    def test_yassin_sentence(self):
        safe = _en("Yassin has behavioural problems at school and poor academic results")
        self.assertNotIn("Yassin", safe)
        self.assertNotIn("[ORGANISATION]", safe)
        self.assertRegex(safe, r"^\[PERSON \d+\] has behavioural problems at school "
                               r"and poor academic results$")

    def test_name_after_school_is_a_person(self):
        for text in ("After school Yassin plays football.",
                     "We met at the school Yassin attends."):
            safe = _en(text)
            self.assertNotIn("Yassin", safe)
            self.assertNotIn("[ORGANISATION]", safe, text)
            self.assertRegex(safe, r"\[PERSON \d+\]")


class GenericPhrasesStayVisibleTests(unittest.TestCase):

    GENERIC = [
        "He has problems at school every week.",
        "She walks to school with her brother.",
        "The school called the mother.",
        "They spoke to the school yesterday.",
        "The children's school sent a letter.",
        "School results were poor this term.",
        "His school results improved.",
        "He attends primary school.",
        "She has started secondary school.",
        "After school he plays football.",
        "He stays at the club after school.",
    ]

    def test_generic_school_phrases_unchanged(self):
        for text in self.GENERIC:
            self.assertEqual(_en(text), text)

    def test_generic_other_type_words_unchanged(self):
        for text in (
            "He went to hospital last week.",
            "She was taken to the local hospital.",
            "The mental health clinic called.",
            "He works for a cleaning company.",
            "She wants to go to university.",
            "Support came from a charitable foundation.",
            "The organisation helped the family.",
            "He hopes to study at college.",
            "She goes to the youth centre on weekdays.",
            "The day center is closed.",
            "A training institute offered a course.",
            "He joined a football academy.",
            "The neighbours' association met.",
        ):
            self.assertEqual(_en(text), text)


class NamedOrganisationsHiddenTests(unittest.TestCase):

    def assert_hidden(self, text, *names):
        safe = _en(text)
        for name in names:
            self.assertNotIn(name, safe, f"{name!r} left visible in {safe!r}")
        self.assertIn("[ORGANISATION]", safe, safe)
        return safe

    def test_named_schools(self):
        self.assertEqual(_en("He attends St. Mary's School."), "He attends [ORGANISATION].")
        self.assertEqual(_en("She studies at Txurdinaga Primary School."),
                         "She studies at [ORGANISATION].")
        self.assertEqual(_en("He moved to Deusto High School."), "He moved to [ORGANISATION].")

    def test_named_with_small_describing_word(self):
        self.assert_hidden("He goes to Basurto hospital.", "Basurto")
        self.assert_hidden("She left Txurdinaga primary school.", "Txurdinaga")

    def test_named_other_type_words(self):
        for text, name in (
            ("The referral came from City Eye Hospital.", "City Eye"),
            ("She is seen at Ibaiondo Health Clinic.", "Ibaiondo"),
            ("He works at Ibarra Cleaning Company.", "Ibarra"),
            ("She studies at Deusto University.", "Deusto"),
            ("Help came from the Gizakia Foundation.", "Gizakia"),
            ("He applied to Bilbao Arts College.", "Bilbao Arts"),
            ("The Zabala Youth Centre helped.", "Zabala"),
            ("She goes to Santutxu Community Center.", "Santutxu"),
            ("He studies at Uribarri Technical Institute.", "Uribarri"),
            ("He trains at Otxarkoaga Football Academy.", "Otxarkoaga"),
            ("The Amezola Neighbours Association wrote.", "Amezola"),
        ):
            self.assert_hidden(text, name)

    def test_existing_example_still_hidden(self):
        safe = _en("The child attends Olympic Primary School. The referral came from "
                   "City Eye Hospital. The organisation is Acme Foundation.")
        for name in ("Olympic", "City Eye", "Acme"):
            self.assertNotIn(name, safe)

    def test_capitals_still_hidden(self):
        safe = _en("HE ATTENDS TXURDINAGA PRIMARY SCHOOL")
        self.assertNotIn("TXURDINAGA", safe)
        safe = _en("YASSIN HAS PROBLEMS AT SCHOOL")
        self.assertNotIn("YASSIN", safe)
        self.assertIn("AT SCHOOL", safe)

    def test_possessive_person_and_ordinary_school(self):
        safe = _en("Then Yassin's school called.")
        self.assertNotIn("Yassin", safe)
        self.assertIn("school called", safe)
        self.assertNotIn("[ORGANISATION]", safe)


class SpanishAndBasqueUnchangedTests(unittest.TestCase):

    def test_generic_phrases_stay_visible(self):
        for text in ("Va al colegio cada día.",
                     "Tiene problemas en el colegio y en casa.",
                     "Fue al hospital ayer.",
                     "Estudia en la escuela de adultos.",
                     "Ikastolan arazoak ditu.",
                     "Ospitalera joan zen."):
            self.assertEqual(anonymize(text), text)

    def test_named_still_hidden(self):
        self.assertNotIn("Txantxiku", anonymize("Estudia en la ikastola Txantxiku."))


class AddedFirstNamesTests(unittest.TestCase):

    SAMPLES = ("Yassin", "Iratxe", "Brayan", "Mamadou", "Ionut", "Imran", "Wei",
               "Valentina", "Fatou", "Oksana", "Ayesha")

    def test_one_name_per_group_hidden_at_sentence_start(self):
        for name in self.SAMPLES:
            safe = _en(f"{name} has problems at home.")
            self.assertNotIn(name, safe)
            self.assertRegex(safe, r"^\[PERSON \d+\] has problems at home\.$")

    def test_added_names_are_on_the_main_list(self):
        self.assertTrue(anonymizer._FIRST_NAMES_ADDED_DEC_2026 <= anonymizer._COMMON_FIRST_NAMES)

    def test_no_added_name_is_an_ordinary_word_or_place(self):
        bad = sorted(
            n for n in anonymizer._FIRST_NAMES_ADDED_DEC_2026
            if anonymizer._is_safe_word(n) or anonymizer._is_known_place(n)
            or n in anonymizer._NOT_SURNAMES)
        self.assertEqual(bad, [])

    def test_excluded_everyday_words_not_on_list(self):
        for word in ("said", "joy", "hope", "grace", "will", "mark", "luz", "paz",
                     "sol", "mar", "cruz", "domingo", "leo", "sana", "rabia",
                     "amets", "ekain", "itsaso", "santiago", "victoria", "li", "jun"):
            self.assertNotIn(word, anonymizer._FIRST_NAMES_ADDED_DEC_2026, word)

    def test_everyday_words_stay_visible(self):
        text = "She said there is hope. Mark the date. Will they come?"
        self.assertEqual(_en(text), text)


class EnglishQuestionsHeadingTests(unittest.TestCase):

    def test_report_heading_matches_cards(self):
        from services.locales import en, es, eu
        en_t = _texts(en)
        self.assertEqual(en_t["ar_questions_header"], "Questions to reflect on")
        self.assertEqual(en_t["ar_questions_header"], en_t["workspace_questions_header"])
        self.assertEqual(_texts(es)["ar_questions_header"], "Preguntas para reflexionar")
        self.assertEqual(_texts(eu)["ar_questions_header"], "Hausnartzeko galderak")


def _texts(module):
    for value in vars(module).values():
        if isinstance(value, dict) and "ar_questions_header" in value:
            return value
    raise AssertionError(f"no texts found in {module.__name__}")


if __name__ == "__main__":
    unittest.main()
