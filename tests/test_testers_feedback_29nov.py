"""
Live test of 29 November 2026 (latest push: testers' feedback of 26 Nov).

1. Too many questions in the report: the report call now picks the 4-5
   strongest lens questions BY NUMBER ("question_picks"); it never writes
   or rewrites a question. Without a valid choice (also for an older
   report) the first question of each card is shown, up to 5. Screen and
   download show the same list; each card keeps all its own questions.
2. The same quote on many cards: each lens prefers a passage that fits its
   own angle (never a weaker one), and a deterministic tidy-up keeps a
   passage on at most 2 cards (services/quote_types.py:
   limit_repeated_quotes), never leaving a card without evidence.
"""

import copy
import unittest
from pathlib import Path
from unittest.mock import patch

from rdi import orchestrator
from rdi.companions import COMPANIONS
from rdi.companions import prompt_builder as pb
from services import analysis_report as ar
from services.quote_types import limit_repeated_quotes, agree_types

ROOT = Path(__file__).resolve().parents[1]
PAGE = (ROOT / "pages" / "reflection_space.py").read_text(encoding="utf-8")

CULTURA = ("por su cultura, no muestra interés en formarse ni en buscar empleo, "
           "y depende totalmente de las ayudas")
TEXT = ("[PERSONA 1] llegó en 2024. " + CULTURA + ". Dejó el curso de castellano. "
        "La familia no suele implicarse. Es cumplidora con las normas del piso. "
        "En marzo empezó un curso de cocina. No se registra su opinión.")

# Card order (rdi/conversation_builder.py).
CARD_ORDER = ["client_voice", "observation_vs_interpretation", "labels_and_language",
              "possible_bias", "missing_information", "evidence_for_decisions",
              "continuity", "strengths_and_deficits"]

QUESTIONS = [f"¿Pregunta {n}?" for n in range(1, 17)]


# ---------------------------------------------------------------------
# Problem 1: 4-5 chosen questions
# ---------------------------------------------------------------------
class QuestionPicksTests(unittest.TestCase):
    def test_valid_choice_keeps_order_and_exact_text(self):
        self.assertEqual(ar.clean_question_picks([3, 7, 1, 12], QUESTIONS),
                         ["¿Pregunta 3?", "¿Pregunta 7?", "¿Pregunta 1?", "¿Pregunta 12?"])

    def test_invalid_numbers_repeats_words_and_booleans_are_dropped(self):
        picks = ar.clean_question_picks([0, 99, -1, 3, 3, "x", True, None, "5", 7.0, 2, 8], QUESTIONS)
        self.assertEqual(picks, ["¿Pregunta 3?", "¿Pregunta 5?", "¿Pregunta 7?",
                                 "¿Pregunta 2?", "¿Pregunta 8?"])

    def test_more_than_five_are_cut_to_five(self):
        self.assertEqual(len(ar.clean_question_picks([1, 2, 3, 4, 5, 6, 7], QUESTIONS)), 5)

    def test_fewer_than_four_is_not_a_valid_choice(self):
        self.assertIsNone(ar.clean_question_picks([1, 2, 3], QUESTIONS))
        self.assertIsNone(ar.clean_question_picks([1, 2, 99, "x"], QUESTIONS))
        self.assertIsNone(ar.clean_question_picks("1,2,3,4", QUESTIONS))
        self.assertIsNone(ar.clean_question_picks(None, QUESTIONS))
        self.assertIsNone(ar.clean_question_picks([1, 2, 3, 4], []))

    def test_fewer_allowed_only_when_fewer_questions_exist(self):
        three = QUESTIONS[:3]
        self.assertEqual(ar.clean_question_picks([2, 1, 3], three), ["¿Pregunta 2?", "¿Pregunta 1?", "¿Pregunta 3?"])
        self.assertIsNone(ar.clean_question_picks([2, 1], three))

    def test_validate_report_stores_the_choice_and_never_fails_over_it(self):
        good = ar.validate_report({"summary": "s", "items": [], "question_picks": [2, 4, 6, 8]},
                                  TEXT, QUESTIONS)
        self.assertEqual(good["question_picks"], ["¿Pregunta 2?", "¿Pregunta 4?", "¿Pregunta 6?", "¿Pregunta 8?"])
        bad = ar.validate_report({"summary": "s", "items": [], "question_picks": ["a"]}, TEXT, QUESTIONS)
        self.assertIsNotNone(bad)
        self.assertNotIn("question_picks", bad)
        # Without questions (as before), nothing changes.
        self.assertNotIn("question_picks", ar.validate_report(
            {"summary": "s", "items": [], "question_picks": [1, 2, 3, 4]}, TEXT))


class FallbackAndDisplayTests(unittest.TestCase):
    LISTS = [
        ["¿Dónde está su voz?", "¿Qué dice ella?"],
        ["¿Qué es hecho y qué es interpretación?", "¿Otra?"],
        ["  ¿dónde está SU voz ? ", "¿Por qué 'cumplidora'?"],
        ["¿Qué supuesto cultural hay?"],
        ["¿Qué falta?"],
        ["¿En qué se basa la decisión?"],
        ["¿Hay contradicción con el curso?"],
    ]

    def test_fallback_first_question_of_each_card_without_repeats_up_to_five(self):
        self.assertEqual(ar.fallback_questions(self.LISTS), [
            "¿Dónde está su voz?", "¿Qué es hecho y qué es interpretación?",
            "¿Qué supuesto cultural hay?", "¿Qué falta?", "¿En qué se basa la decisión?",
        ])
        self.assertEqual(ar.fallback_questions(None), [])
        self.assertEqual(ar.fallback_questions([[], ["", "¿B?"], None]), ["¿B?"])

    def test_report_choice_is_shown_word_for_word(self):
        report = {"summary": "s", "items": [], "question_picks": [
            "¿Hay contradicción con el curso?", "¿Qué falta?", "¿Por qué 'cumplidora'?", "¿Dónde está su voz?"]}
        self.assertEqual(ar.questions_to_show(report, self.LISTS), report["question_picks"])

    def test_older_report_or_unusable_choice_uses_the_fallback(self):
        expected = ar.fallback_questions(self.LISTS)
        self.assertEqual(ar.questions_to_show({"summary": "s", "items": []}, self.LISTS), expected)
        self.assertEqual(ar.questions_to_show(None, self.LISTS), expected)
        # A choice that no longer matches the lens questions is not shown.
        self.assertEqual(ar.questions_to_show(
            {"question_picks": ["¿Inventada?", "¿Otra inventada?", "¿Qué falta?", "¿x?"]}, self.LISTS), expected)
        self.assertLessEqual(len(expected), 5)

    def test_screen_and_download_use_the_same_chosen_list(self):
        body = PAGE[PAGE.index("def _lens_questions"):PAGE.index("def _render_analysis_report")]
        self.assertIn('questions_to_show(getattr(session, "analysis_report", None), lists)', body)
        report = PAGE[PAGE.index("def _render_analysis_report"):PAGE.index("def _render_highlighted_text")]
        self.assertIn("lens_questions = _lens_questions(session)", report)
        self.assertIn("_render_questions(lens_questions)", report)
        self.assertIn("report, lens_questions,", report)        # the download
        # Each card still shows all its own questions.
        self.assertIn("for q in questions:", PAGE)


class ReportCallTests(unittest.TestCase):
    FINDINGS = [  # COMPANIONS order, as the orchestrator gives them
        {"module": "possible_bias", "observation": "o", "questions": ["¿Sesgo 1?", "¿Sesgo 2?"], "evidence": []},
        {"module": "client_voice", "observation": "o", "questions": ["¿Voz 1?", "¿Voz 2?"], "evidence": []},
        {"module": "continuity", "observation": "o", "questions": ["¿Cont 1?"], "evidence": []},
    ]

    def test_numbered_questions_sent_in_card_order_and_choice_kept(self):
        seen = {}

        def fake(safe_text, lens_text, lang):
            seen["lens_text"] = lens_text
            return {"summary": "ok", "items": [], "question_picks": [5, 1, 3, 4]}

        with patch("services.reflection_service.generate_analysis_report", fake):
            outcome = ar.generate_report(TEXT, self.FINDINGS, "Español")
        text = seen["lens_text"]
        self.assertIn("LENS QUESTIONS (numbered", text)
        for line in ("1. ¿Voz 1?", "2. ¿Voz 2?", "3. ¿Sesgo 1?", "4. ¿Sesgo 2?", "5. ¿Cont 1?"):
            self.assertIn(line, text)
        self.assertEqual(outcome["report"]["question_picks"],
                         ["¿Cont 1?", "¿Voz 1?", "¿Sesgo 1?", "¿Sesgo 2?"])
        # The lens results part itself still carries no questions.
        self.assertNotIn("¿Voz 1?", ar.build_lens_results_text(self.FINDINGS))

    def test_no_questions_no_numbered_section(self):
        seen = {}

        def fake(safe_text, lens_text, lang):
            seen["lens_text"] = lens_text
            return {"summary": "ok", "items": []}

        with patch("services.reflection_service.generate_analysis_report", fake):
            outcome = ar.generate_report(TEXT, [], "Español")
        self.assertNotIn("LENS QUESTIONS", seen["lens_text"])
        self.assertNotIn("question_picks", outcome["report"])

    def test_report_instructions_pick_by_number_only(self):
        prompt = pb.build_analysis_report_prompt()
        self.assertIn('"question_picks"', prompt)
        self.assertIn("Do not write, rewrite, merge or translate questions.", prompt)
        self.assertIn("Do not write questions", prompt)
        self.assertIn("most important first, at most 6", prompt)
        self.assertNotIn('"questions"', prompt)


# ---------------------------------------------------------------------
# Problem 2a: the lens rule
# ---------------------------------------------------------------------
class LensRuleTests(unittest.TestCase):
    def test_rule_present_and_old_rules_kept(self):
        for c in COMPANIONS:
            prompt = pb.build_companion_prompt(c)
            self.assertIn(pb.PASSAGE_CHOICE_RULE, prompt, c["key"])
            self.assertIn("never choose a weaker or less relevant passage just to be different", prompt)
            self.assertIn("an empty section is better than a forced one", prompt)
            # Unchanged rules.
            self.assertIn("do not invent something just to fill the section", prompt)
            self.assertIn("copied EXACTLY, word for word", prompt)
            self.assertIn("Never paraphrase, correct, shorten", prompt)
            self.assertIn("never invent or approximate a quotation", prompt)
            # The new rule sits between the exact-quote rules and the
            # "not in the text" rule.
            self.assertLess(prompt.index("copied EXACTLY"), prompt.index("Choosing your passage"))
            self.assertLess(prompt.index("Choosing your passage"), prompt.index("NOT in the text"))

    def test_version(self):
        self.assertEqual(pb.PROMPT_VERSION, "2026-11-frank-analysis-4")


# ---------------------------------------------------------------------
# Problem 2b: the tidy-up
# ---------------------------------------------------------------------
def _ev(*quotes):
    return [{"quote": q, "type": t} for q, t in quotes]


class TidyUpTests(unittest.TestCase):
    def _six_cards(self, strengths_only=False):
        stereo = (CULTURA, "stereotype")
        return [
            ("client_voice", _ev(stereo, ("No se registra su opinión", "bias"))),
            ("observation_vs_interpretation", _ev(stereo, ("La familia no suele implicarse", "prejudice"))),
            ("labels_and_language", _ev(stereo, ("cumplidora", "loaded_label"))),
            ("possible_bias", _ev(stereo, ("Dejó el curso de castellano", "bias"))),
            ("evidence_for_decisions", _ev(stereo, ("Dejó el curso de castellano", "bias"))),
            ("strengths_and_deficits", _ev(stereo) if strengths_only
             else _ev(stereo, ("En marzo empezó un curso de cocina", "bias"))),
        ]

    @staticmethod
    def _has(evidence, quote):
        return any(e["quote"] == quote for e in evidence)

    def test_example_of_the_29_nov_test_ends_on_two_cards(self):
        cards = self._six_cards()
        result = limit_repeated_quotes(TEXT, cards)
        keep = [key for (key, _), ev in zip(cards, result) if self._has(ev, CULTURA)]
        self.assertEqual(keep, ["client_voice", "possible_bias"])
        # Every card still has evidence; nothing was added.
        for (key, before), after in zip(cards, result):
            self.assertTrue(after, key)
            self.assertTrue(all(e in before for e in after), key)

    def test_a_card_whose_only_quote_it_is_keeps_it(self):
        cards = self._six_cards(strengths_only=True)
        result = limit_repeated_quotes(TEXT, cards)
        keep = [key for (key, _), ev in zip(cards, result) if self._has(ev, CULTURA)]
        # Home card + the card that has nothing else (already 2).
        self.assertEqual(keep, ["possible_bias", "strengths_and_deficits"])

    def test_home_card_for_each_type(self):
        label = ("cumplidora", "loaded_label")
        cards = [("client_voice", _ev(label, ("No se registra su opinión", "bias"))),
                 ("observation_vs_interpretation", _ev(label, ("Dejó el curso de castellano", "bias"))),
                 ("possible_bias", _ev(label, ("La familia no suele implicarse", "prejudice"))),
                 ("labels_and_language", _ev(label, (CULTURA, "stereotype")))]
        result = limit_repeated_quotes(TEXT, cards)
        keep = [key for (key, _), ev in zip(cards, result) if self._has(ev, "cumplidora")]
        self.assertEqual(keep, ["client_voice", "labels_and_language"])

        inco = ("En marzo empezó un curso de cocina", "incoherence")
        cards = [("client_voice", _ev(inco, ("No se registra su opinión", "bias"))),
                 ("observation_vs_interpretation", _ev(inco, ("Dejó el curso de castellano", "bias"))),
                 ("possible_bias", _ev(inco, ("La familia no suele implicarse", "prejudice"))),
                 ("continuity", _ev(inco, (CULTURA, "stereotype")))]
        result = limit_repeated_quotes(TEXT, cards)
        keep = [key for (key, _), ev in zip(cards, result) if self._has(ev, inco[0])]
        self.assertEqual(keep, ["client_voice", "continuity"])

    def test_overlapping_quotes_count_as_one_passage(self):
        cards = [("client_voice", _ev(("no muestra interés en formarse", "stereotype"),
                                      ("No se registra su opinión", "bias"))),
                 ("observation_vs_interpretation", _ev((CULTURA, "stereotype"),
                                                       ("Dejó el curso de castellano", "bias"))),
                 ("missing_information", _ev(("depende totalmente de las ayudas", "stereotype"),
                                             ("La familia no suele implicarse", "prejudice")))]
        result = limit_repeated_quotes(TEXT, cards)
        self.assertEqual(sum(1 for ev in result if len(ev) == 2), 2)
        self.assertEqual(len(result[2]), 1)
        self.assertEqual(result[2][0]["quote"], "La familia no suele implicarse")

    def test_two_cards_or_fewer_are_left_alone(self):
        cards = [("client_voice", _ev((CULTURA, "bias"))), ("possible_bias", _ev((CULTURA, "stereotype")))]
        self.assertEqual(limit_repeated_quotes(TEXT, cards), [ev for _, ev in cards])

    def test_a_card_is_never_emptied_even_when_both_its_quotes_repeat(self):
        a, b = (CULTURA, "stereotype"), ("La familia no suele implicarse", "prejudice")
        cards = [(k, _ev(a, b)) for k in ("client_voice", "observation_vs_interpretation",
                                          "missing_information", "evidence_for_decisions")]
        result = limit_repeated_quotes(TEXT, cards)
        for ev in result:
            self.assertTrue(ev)

    def test_input_never_changed_in_place(self):
        cards = self._six_cards()
        before = copy.deepcopy(cards)
        limit_repeated_quotes(TEXT, cards)
        self.assertEqual(cards, before)
        self.assertEqual(limit_repeated_quotes(TEXT, []), [])
        self.assertEqual(limit_repeated_quotes(TEXT, None), [])

    def test_kept_passage_keeps_its_agreed_type_and_stays_highlighted(self):
        # 4 cards say "stereotype", 2 say "prejudice": the passage is
        # "stereotype" before and after the tidy-up.
        types = ["prejudice", "prejudice", "stereotype", "stereotype", "stereotype", "stereotype"]
        keys = ["client_voice", "observation_vs_interpretation", "labels_and_language",
                "possible_bias", "evidence_for_decisions", "strengths_and_deficits"]
        cards = [(k, _ev((CULTURA, t), ("No se registra su opinión", "bias"))) for k, t in zip(keys, types)]
        before, _ = agree_types(TEXT, [ev for _, ev in cards], None)
        result = limit_repeated_quotes(TEXT, cards)
        after, _ = agree_types(TEXT, result, None)
        kept = [e["type"] for ev in after for e in ev if e["quote"] == CULTURA]
        self.assertEqual(len(kept), 2)
        self.assertEqual(set(kept), {before[0][0]["type"]})
        self.assertEqual(set(kept), {"stereotype"})
        quotes = ar.all_quotes([{"evidence": ev} for ev in result], None, text=TEXT)
        self.assertIn({"quote": CULTURA, "type": "stereotype"}, quotes)


class OrchestratorTidyUpTests(unittest.TestCase):
    def test_merge_removes_repeats_but_keeps_analysis_and_questions(self):
        results = {}
        for key in ["client_voice", "observation_vs_interpretation", "labels_and_language",
                    "possible_bias", "evidence_for_decisions", "strengths_and_deficits"]:
            results[key] = {"observation": f"Análisis {key}.", "questions": [f"¿{key}?"],
                            "evidence": [{"quote": CULTURA, "type": "stereotype"},
                                         {"quote": "No se registra su opinión", "type": "bias"}]}
        results["missing_information"] = {"observation": "", "questions": [], "evidence": []}
        raw, opportunities, findings, status = orchestrator._merge_results(results, TEXT, "ctx")
        with_cultura = [f["module"] for f in findings if any(e["quote"] == CULTURA for e in f["evidence"])]
        self.assertEqual(sorted(with_cultura), ["client_voice", "possible_bias"])
        for f in findings:
            self.assertEqual(f["observation"], f"Análisis {f['module']}.")
            self.assertEqual(f["questions"], [f"¿{f['module']}?"])
            self.assertTrue(f["evidence"])
        by_trigger = {o.trigger: o for o in opportunities}
        for f in findings:
            self.assertEqual(by_trigger[f["module"]].evidence, f["evidence"])
        self.assertEqual(status["missing_information"], "no_finding")
        self.assertEqual(status["continuity"], "failed")


if __name__ == "__main__":
    unittest.main()
