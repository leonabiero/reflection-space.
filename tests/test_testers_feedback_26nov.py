"""
Testers' feedback of 26 November 2026 (Alexander, Markel, Anne; direction
approved by the project lead).

1. The eight lenses repeated the same finding: each lens is now told what
   the other seven cover and keeps to its own angle.
2. The analysis report was too long: at most 6 detected items, no
   questions of its own; the lenses' questions are gathered under it; the
   download holds only the report; the highlighted text is folded.
3. Contradictions were labelled "Sesgo": new fifth type "incoherence"
   ("Incoherencia"), green, with its own legend entry.
4. Small items: the area is shown by name ("Área: ..."), the Berriz loaded
   labels are always flagged, and the new reminder sentence.
"""

import unittest
from pathlib import Path

from rdi.companions import COMPANIONS
from rdi.companions import prompt_builder as pb
from services import analysis_report as ar
from services.evidence import EVIDENCE_TYPES, clean_type, verify_quotes
from services.locales.en import LANG_EN
from services.locales.es import LANG_ES
from services.locales.eu import LANG_EU

ROOT = Path(__file__).resolve().parents[1]
PAGE = (ROOT / "pages" / "reflection_space.py").read_text(encoding="utf-8")


class LensesKeepToTheirOwnAngleTests(unittest.TestCase):
    def test_each_lens_lists_the_other_seven_but_not_itself(self):
        for c in COMPANIONS:
            prompt = pb.build_companion_prompt(c)
            block = prompt.split("What each of them covers:")[1].split("Choose the findings")[0]
            others = [o for o in COMPANIONS if o["key"] != c["key"]]
            self.assertEqual(len(others), 7)
            for o in others:
                self.assertIn(f"- {o['label']}: {o['covers']}", block, c["key"])
            self.assertNotIn(f"- {c['label']}:", block, c["key"])

    def test_every_lens_has_a_short_covers_line(self):
        for c in COMPANIONS:
            self.assertTrue(c.get("covers"), c["key"])
            self.assertLess(len(c["covers"]), 160, c["key"])

    def test_the_rule_and_everything_else_is_kept(self):
        for c in COMPANIONS:
            prompt = pb.build_companion_prompt(c)
            self.assertIn("Choose the findings that best fit your own angle.", prompt)
            self.assertIn("Leave an issue to the lens it clearly belongs to, unless it is also "
                          "central to your own angle -- then analyse it only from your own angle", prompt)
            self.assertIn("If nothing is your own, stay empty", prompt)
            # Kept: may stay empty, frank tone, no plans/rewording, Berriz,
            # exact quotes, 1-2 questions.
            self.assertIn("do not invent something just to fill the section", prompt)
            self.assertIn("Be direct and frank", prompt)
            self.assertIn("Do not include recommendations, action plans or suggested wording.", prompt)
            self.assertIn("EDE framework for reflective practice analysis", prompt)
            self.assertIn("copied EXACTLY, word for word", prompt)
            self.assertIn("1 or 2 questions", prompt)

    def test_a_companion_without_a_covers_line_still_works(self):
        prompt = pb.build_companion_prompt({"key": "x", "label": "X", "focus": "f"})
        self.assertIn("What each of them covers:", prompt)

    def test_version_bumped(self):
        # -4 since the live test of 29 Nov 2026 (tests/test_testers_feedback_29nov.py).
        self.assertEqual(pb.PROMPT_VERSION, "2026-11-frank-analysis-4")


class ShorterReportTests(unittest.TestCase):
    def test_report_prompt_six_items_no_questions(self):
        prompt = pb.build_analysis_report_prompt()
        self.assertIn("most important first, at most 6", prompt)
        self.assertIn("Do not write questions", prompt)
        self.assertNotIn('"questions"', prompt)
        self.assertNotIn("at most 10", prompt)

    def test_lens_questions_are_gathered_in_card_order_without_duplicates(self):
        gathered = ar.gather_lens_questions([
            ["¿Dónde está su voz?", "¿Qué dice ella?"],
            [],
            ["  ¿dónde está SU voz ? ", {"question": "¿Qué falta?", "type": "bias"}],
            "not a list",
            ["¿Qué dice ella"],
            ["¿Qué falta?", ""],
        ])
        self.assertEqual(gathered[:3], ["¿Dónde está su voz?", "¿Qué dice ella?", "¿Qué falta?"])
        self.assertNotIn("¿Qué dice ella", gathered)
        self.assertEqual(len(gathered), len(set(ar._question_key(q) for q in gathered)))

    def test_nothing_gathered_from_nothing(self):
        self.assertEqual(ar.gather_lens_questions(None), [])
        self.assertEqual(ar.gather_lens_questions([[], None]), [])

    def test_an_older_report_shows_at_most_six_items(self):
        old = {"summary": "s", "items": [{"type": "bias", "area": 1, "quote": "", "why": str(i)}
                                         for i in range(10)], "questions": ["¿Vieja?"]}
        self.assertEqual(len(ar.report_items(old)), 6)
        self.assertEqual(ar.report_items(None), [])
        self.assertEqual(ar.report_items({"summary": "s"}), [])

    def test_screen_shows_lens_questions_and_no_highlighted_text(self):
        # 1 December 2026: the highlighted text (folded since 26 Nov) was
        # removed from the results page.
        body = PAGE[PAGE.index("def _render_analysis_report"):PAGE.index("# Which stage are we in?")]
        self.assertIn("lens_questions = _lens_questions(session)", body)
        self.assertIn("_render_questions(lens_questions)", body)
        self.assertNotIn('report.get("questions")', body)
        self.assertIn("items = report_items(report)", body)
        self.assertNotIn("_render_highlighted_text", PAGE)
        self.assertNotIn('T["hl_header"]', PAGE)

    def test_cards_still_show_their_own_questions(self):
        self.assertIn("for q in questions:", PAGE)
        self.assertIn("T['workspace_questions_header']", PAGE)


class IncoherenceTypeTests(unittest.TestCase):
    def test_fifth_type_everywhere(self):
        self.assertEqual(EVIDENCE_TYPES, pb.EVIDENCE_TYPES)
        self.assertIn("incoherence", EVIDENCE_TYPES)
        self.assertEqual(clean_type("Incoherence"), "incoherence")
        self.assertEqual(clean_type("contradiction"), "incoherence")

    def test_definition_given_to_lenses_and_report(self):
        for prompt in (pb.build_companion_prompt(COMPANIONS[0]), pb.build_analysis_report_prompt()):
            self.assertIn('"incoherence": a contradiction or inconsistency within the documentation', prompt)
            self.assertIn('Use "incoherence", not "bias", for a contradiction within the text.', prompt)
            self.assertIn('"incoherence"', prompt.split("Give each passage" if "Give each passage" in prompt
                                                        else '"type": one of')[1][:200])

    def test_quote_and_report_item_accepted(self):
        text = "No hay ningún avance. En marzo empezó un curso de cocina."
        verified, bad = verify_quotes([{"quote": "No hay ningún avance", "type": "incoherence"}], text)
        self.assertEqual((verified, bad), ([{"quote": "No hay ningún avance", "type": "incoherence"}], 0))
        report = ar.validate_report({"summary": "s", "items": [
            {"type": "incoherence", "area": 3, "quote": "No hay ningún avance", "why": "Contradice el curso."}]},
            text)
        self.assertEqual(report["items"][0]["type"], "incoherence")

    def test_agreed_type_rule_uses_incoherence(self):
        from services.quote_types import agree_types
        text = "No hay ningún avance. En marzo empezó un curso de cocina."
        lenses, report = agree_types(
            text,
            [[{"quote": "No hay ningún avance", "type": "bias"}],
             [{"quote": "No hay ningún avance", "type": "bias"}]],
            {"items": [{"quote": "No hay ningún avance", "type": "incoherence"}]},
        )
        self.assertEqual([lenses[0][0]["type"], lenses[1][0]["type"]], ["incoherence", "incoherence"])
        # Without the report, lenses agreeing on "incoherence" win too.
        lenses, _ = agree_types(text, [[{"quote": "No hay ningún avance", "type": "incoherence"}],
                                       [{"quote": "ningún avance", "type": "incoherence"}],
                                       [{"quote": "No hay ningún avance", "type": "bias"}]], None)
        self.assertEqual({e[0]["type"] for e in lenses}, {"incoherence"})

    def test_green_colour_legend_and_badge(self):
        from services.highlight import TYPE_STYLES, legend_html, type_badge_html, highlight_html
        background, underline, colour = TYPE_STYLES["incoherence"]
        self.assertEqual((background, underline, colour), ("#4ADE80", "wavy", "#15803D"))
        labels = LANG_ES["evidence_type_labels"]
        legend = legend_html(labels, "Leyenda:")
        self.assertIn("[Incoherencia]", legend)
        self.assertIn(background, legend)
        self.assertIn("text-decoration:underline wavy #15803D", legend)
        self.assertIn(background, type_badge_html("incoherence", "Incoherencia"))
        html = highlight_html("No hay ningún avance aquí.",
                              [{"quote": "No hay ningún avance", "type": "incoherence"}], labels)
        self.assertIn("[Incoherencia]", html)

    def test_translated(self):
        self.assertEqual(LANG_ES["evidence_type_labels"]["incoherence"], "Incoherencia")
        self.assertEqual(LANG_EU["evidence_type_labels"]["incoherence"], "Inkoherentzia")
        self.assertEqual(LANG_EN["evidence_type_labels"]["incoherence"], "Inconsistency")


class SmallItemsTests(unittest.TestCase):
    def test_area_by_name_without_number(self):
        self.assertEqual(ar.area_text(2, LANG_ES["ar_area_names"], LANG_ES["ar_area_label"]),
                         "Área: Sistema de valores implícito")
        self.assertEqual(ar.area_text("2", LANG_EU["ar_area_names"], LANG_EU["ar_area_label"]),
                         "Eremua: Balio-sistema inplizitua")
        self.assertEqual(ar.area_text(2, LANG_EN["ar_area_names"], LANG_EN["ar_area_label"]),
                         "Area: Implicit value system")
        self.assertEqual(ar.area_text(None, LANG_ES["ar_area_names"], LANG_ES["ar_area_label"]), "")
        self.assertIn('area_text(item.get("area"), areas, T["ar_area_label"])', PAGE)

    def test_berriz_labels_always_flagged_in_any_form(self):
        for word in ("fácil de controlar", "controladoras", "buen pobre", "víctima", "dócil", "sumiso/a",
                     "cumplidor/a", "responde al teléfono", "agradecido/a", "pobres", "fracasos",
                     "vulnerable"):
            self.assertIn(f'"{word}"', pb.LOADED_LABELS_RULE)
        self.assertIn("in any gender or number form", pb.LOADED_LABELS_RULE)
        self.assertIn("cumplidora", pb.LOADED_LABELS_RULE)
        for c in COMPANIONS:
            self.assertIn(pb.LOADED_LABELS_RULE, pb.build_companion_prompt(c), c["key"])
        labels_lens = next(c for c in COMPANIONS if c["key"] == "labels_and_language")
        self.assertIn("always quote every such label that appears", pb.build_companion_prompt(labels_lens))
        report = pb.build_analysis_report_prompt()
        self.assertIn(pb.LOADED_LABELS_RULE, report)
        self.assertIn("Always include such labels among the items", report)

    def test_a_feminine_label_quote_is_accepted(self):
        verified, bad = verify_quotes([{"quote": "cumplidora", "type": "loaded_label"}],
                                      "Es cumplidora con las normas del piso.")
        self.assertEqual((verified, bad), ([{"quote": "cumplidora", "type": "loaded_label"}], 0))

    def test_new_reminder_sentence(self):
        self.assertEqual(LANG_ES["workspace_reminder"],
                         "Este análisis apoya tu reflexión; decidir si cambias algo en la documentación "
                         "depende de tu criterio profesional.")
        self.assertTrue(LANG_EU["workspace_reminder"].startswith("Analisi honek zure hausnarketa babesten du"))
        self.assertTrue(LANG_EN["workspace_reminder"].startswith("This analysis supports your reflection"))
        for texts in (LANG_ES, LANG_EU, LANG_EN):
            self.assertNotIn("invitación", texts["workspace_reminder"])
        self.assertEqual(PAGE.count('st.caption(T["workspace_reminder"])'), 2)


if __name__ == "__main__":
    unittest.main()
