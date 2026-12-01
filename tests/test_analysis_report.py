"""
Analysis report ("Informe de análisis", November 2026) and typed evidence.

Protects: the checks made on the report's answer (only the five types,
framework areas 1-5, quotes verified word for word, limits), the typed
quotes on the lens cards (including short loaded labels, accepted only as
whole words), that a failed report never stops the lens cards from being
shown, and that the printable page never contains the original text.
"""

import threading
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from services import analysis_report as ar
from services.evidence import verify_quotes

SAFE = ("[PERSONA 1] es muy dócil y agradecida, como suele pasar con las mujeres de su cultura. "
        "Cumple con todo lo que se le pide.")


class TypedEvidenceTests(unittest.TestCase):
    def test_type_is_kept_when_valid(self):
        verified, bad = verify_quotes(
            [{"quote": "como suele pasar con las mujeres de su cultura", "type": "stereotype"}], SAFE)
        self.assertEqual(bad, 0)
        self.assertEqual(verified, [{"quote": "como suele pasar con las mujeres de su cultura",
                                     "type": "stereotype"}])

    def test_unknown_type_is_dropped_but_quote_kept(self):
        verified, _ = verify_quotes([{"quote": "Cumple con todo lo que se le pide", "type": "verdict"}], SAFE)
        self.assertEqual(verified, [{"quote": "Cumple con todo lo que se le pide"}])

    def test_old_plain_string_evidence_still_works(self):
        verified, bad = verify_quotes(["Cumple con todo lo que se le pide"], SAFE)
        self.assertEqual((verified, bad), ([{"quote": "Cumple con todo lo que se le pide"}], 0))

    def test_short_loaded_label_is_accepted_as_a_whole_word(self):
        verified, bad = verify_quotes([{"quote": "dócil", "type": "loaded_label"}], SAFE)
        self.assertEqual((verified, bad), ([{"quote": "dócil", "type": "loaded_label"}], 0))

    def test_short_quote_inside_a_word_or_untyped_is_refused(self):
        verified, bad = verify_quotes([{"quote": "ócil", "type": "loaded_label"}], SAFE)
        self.assertEqual((verified, bad), ([], 1))
        verified, bad = verify_quotes([{"quote": "dócil", "type": "bias"}], SAFE)
        self.assertEqual((verified, bad), ([], 1))

    def test_invented_quote_is_still_dropped(self):
        verified, bad = verify_quotes([{"quote": "es una persona conflictiva", "type": "loaded_label"}], SAFE)
        self.assertEqual((verified, bad), ([], 1))


class ValidateReportTests(unittest.TestCase):
    def test_good_report(self):
        report = ar.validate_report({
            "summary": "El texto describe a la persona desde la docilidad.",
            "items": [
                {"type": "loaded_label", "area": 5, "quote": "dócil", "why": "Premia la sumisión."},
                {"type": "stereotype", "area": "1", "quote": "como suele pasar con las mujeres de su cultura",
                 "why": "Generaliza por cultura."},
                {"type": "bias", "area": 2, "quote": "", "why": "No se nombran sus deseos."},
            ],
            "questions": ["¿Qué valor tiene que cumpla?", "¿Dónde está su voz?", "Una tercera"],
        }, SAFE)
        self.assertEqual(len(report["items"]), 3)
        self.assertEqual(report["items"][1]["area"], 1)
        self.assertEqual(report["items"][2]["quote"], "")
        # December 2026 (testers' feedback): the report keeps no questions
        # of its own; any the AI still sends are ignored.
        self.assertNotIn("questions", report)
        self.assertEqual(report["unverified_quote_count"], 0)

    def test_bad_items_are_dropped_and_invented_quotes_removed(self):
        report = ar.validate_report({
            "summary": "s",
            "items": [
                {"type": "verdict", "area": 1, "quote": "", "why": "x"},          # bad type
                {"type": "bias", "area": 9, "quote": "", "why": "x"},             # bad area
                {"type": "bias", "area": 1, "quote": "", "why": ""},              # no reason
                {"type": "prejudice", "area": 3, "quote": "no aparece en el texto", "why": "y"},
                "not a dict",
            ],
            "questions": [],
        }, SAFE)
        self.assertEqual(len(report["items"]), 1)
        self.assertEqual(report["items"][0]["quote"], "")
        self.assertEqual(report["unverified_quote_count"], 1)

    def test_at_most_six_items(self):
        # December 2026 (testers' feedback): was 10.
        self.assertEqual(ar.MAX_ITEMS, 6)
        items = [{"type": "bias", "area": 1, "quote": "", "why": f"r{i}"} for i in range(15)]
        kept = ar.validate_report({"items": items}, SAFE)["items"]
        self.assertEqual([i["why"] for i in kept], [f"r{i}" for i in range(6)])   # first = most important

    def test_unusable_answers(self):
        # Questions alone no longer make a report usable.
        for answer in (None, [], {"error": "x"}, {"summary": "", "items": [], "questions": []},
                       {"summary": "", "items": [], "questions": ["¿Sola?"]}):
            self.assertIsNone(ar.validate_report(answer, SAFE), answer)


class GenerateReportTests(unittest.TestCase):
    def test_two_attempts_then_failure(self):
        calls = []

        def fake(safe, lens, lang):
            calls.append(lang)
            raise RuntimeError("network")

        with patch("services.reflection_service.generate_analysis_report", fake):
            outcome = ar.generate_report(SAFE, [], "Euskera")
        self.assertEqual(len(calls), ar.MAX_ATTEMPTS)
        self.assertIn("error", outcome)
        self.assertEqual(calls, ["Euskera", "Euskera"])

    def test_success_after_a_bad_reply(self):
        replies = iter([{"error": "Failed to parse JSON"},
                        {"summary": "ok", "items": [], "questions": ["¿Por qué?"]}])
        with patch("services.reflection_service.generate_analysis_report", lambda *a: next(replies)):
            outcome = ar.generate_report(SAFE, [], "Español")
        self.assertEqual(outcome["report"]["summary"], "ok")

    def test_lens_text_contains_only_what_the_lenses_said(self):
        text = ar.build_lens_results_text([{
            "module": "possible_bias", "observation": "Análisis.", "questions": ["¿P?"],
            "evidence": [{"quote": "dócil", "type": "loaded_label"}],
        }], {"possible_bias": "Possible Bias"})
        self.assertIn("## Possible Bias", text)
        self.assertIn('Quote (loaded_label): "dócil"', text)
        # December 2026: the report writes no questions, so the lenses'
        # questions are no longer sent to it.
        self.assertNotIn("¿P?", text)


class OrchestratorReportTests(unittest.TestCase):
    """A failed report never stops the lens cards from being shown."""

    def _run(self, report_outcome):
        from rdi import orchestrator
        logged = []
        fake_ar = SimpleNamespace(
            generate_report=lambda *a, **k: report_outcome,
            log_report_failure=lambda *a, **k: logged.append(a),
        )
        with patch.multiple(
            orchestrator,
            COMPANIONS=[{"key": "possible_bias", "label": "Bias", "focus": ""}],
            anonymize=lambda text, *a, **k: text,
            generate_companion_reflection=lambda c, t, l: {
                "observation": "obs", "questions": ["q"],
                "evidence": [{"quote": "dócil", "type": "loaded_label"}]},
            log_error=lambda **kw: (1, 2),
            analysis_report=fake_ar,
            _reflection_semaphore=threading.Semaphore(8),
        ):
            return orchestrator.run_reflection(SAFE, "Español"), logged

    def test_report_is_returned(self):
        report = {"summary": "s", "items": [], "questions": [], "unverified_quote_count": 0}
        result, logged = self._run({"report": report})
        self.assertEqual(result["analysis_report"], report)
        self.assertFalse(result["analysis_report_failed"])
        self.assertEqual(logged, [])
        self.assertEqual(result["findings"][0]["evidence"], [{"quote": "dócil", "type": "loaded_label"}])

    def test_failed_report_keeps_the_cards_and_is_logged_once(self):
        result, logged = self._run({"error": "API call failed", "raw": "", "traceback": None})
        self.assertIsNone(result["analysis_report"])
        self.assertTrue(result["analysis_report_failed"])
        self.assertEqual(len(result["opportunities"]), 1)
        self.assertEqual(len(logged), 1)


class PrintablePageTests(unittest.TestCase):
    def _T(self):
        from services.locales.es import LANG_ES
        return LANG_ES

    def test_page_has_only_the_report(self):
        """December 2026 (testers' feedback of 26 Nov 2026): the download
        holds only the report -- summary, detected items, the lenses'
        questions. No lens cards, no highlighted text, no original."""
        from services.reflection_report_html import build_reflection_report_html
        T = self._T()
        report = {"summary": "Resumen <b>", "items": [
            {"type": "loaded_label", "area": 5, "quote": "dócil", "why": "Porque sí."}],
            "questions": ["¿Pregunta antigua del informe?"]}
        page = build_reflection_report_html(
            T, "Español", "RS-TEST", "23/11/2026", report, ["¿Pregunta de la lente?"])
        self.assertIn("Informe de análisis", page)
        self.assertIn("Resumen &lt;b&gt;", page)             # escaped
        self.assertIn("Área: Lenguaje, categorías y construcción de la realidad", page)
        self.assertNotIn("5 · Lenguaje", page)               # no area number
        self.assertIn(">Etiqueta cargada<", page)            # the type badge
        self.assertIn("<li>¿Pregunta de la lente?</li>", page)
        self.assertNotIn("¿Pregunta antigua del informe?", page)
        self.assertNotIn(T["rr_lenses_header"], page)        # no lens cards
        self.assertNotIn("Texto con señales destacadas", page)  # no highlighted text
        self.assertNotIn("Leyenda:", page)
        self.assertNotIn("Cumple con todo", page)            # the text is not included
        self.assertNotIn("<script", page)
        self.assertNotIn("http", page.split("Content-Security-Policy")[1].split(">", 1)[1])

    def test_an_older_report_shows_its_first_six_items(self):
        from services.reflection_report_html import build_reflection_report_html
        report = {"summary": "S", "items": [
            {"type": "bias", "area": 1, "quote": "", "why": f"Motivo {i}."} for i in range(10)]}
        page = build_reflection_report_html(self._T(), "Español", "RS-TEST", "23/11/2026", report, [])
        self.assertIn("Motivo 5.", page)
        self.assertNotIn("Motivo 6.", page)

    def test_page_works_without_a_report(self):
        from services.reflection_report_html import build_reflection_report_html
        page = build_reflection_report_html(self._T(), "Español", "RS-TEST", "23/11/2026", None, [])
        self.assertIn(self._T()["ar_failed_notice"], page)

    def test_colours_are_kept_when_printed(self):
        # 24 Nov 2026: browsers drop background colours when printing
        # unless the page asks them to keep them.
        from services.reflection_report_html import build_reflection_report_html
        from services import pattern_report_html
        page = build_reflection_report_html(self._T(), "Español", "RS-TEST", "23/11/2026", None, [])
        for style in (page, pattern_report_html._STYLE):
            self.assertIn("print-color-adjust: exact", style)
            self.assertIn("-webkit-print-color-adjust: exact", style)


class ObjectStyleItemsTests(unittest.TestCase):
    """24 Nov 2026: the AI sometimes sends a question (or another text) as
    a small object, e.g. {"question": "...", "type": "bias"}. That crashed
    the report ('dict' object has no attribute 'replace'). The report must
    build with plain text, with objects, and with a mix of both."""

    def _T(self):
        from services.locales.es import LANG_ES
        return LANG_ES

    def _build(self, lens_questions, summary="Resumen.", why="Porque sí.", on_problem=None):
        from services.reflection_report_html import build_reflection_report_html
        report = {"summary": summary, "items": [
            {"type": "loaded_label", "area": 5, "quote": "dócil", "why": why}]}
        return build_reflection_report_html(
            self._T(), "Español", "RS-TEST", "24/11/2026", report, lens_questions,
            on_problem=on_problem,
        )

    def test_plain_text(self):
        page = self._build(["¿Pregunta de la lente?"])
        self.assertIn("<li>¿Pregunta de la lente?</li>", page)

    def test_object_style_items(self):
        page = self._build(
            [{"question": "¿Pregunta de la lente?", "type": "bias"},
             {"text": "¿Otra?", "bias": "stereotype", "colour": "#123456"}],
            summary={"text": "Resumen en objeto."},
            why={"why": "Motivo en objeto."},
        )
        self.assertIn("¿Pregunta de la lente?", page)
        self.assertIn("¿Otra?", page)
        self.assertIn("Resumen en objeto.", page)
        self.assertIn("Motivo en objeto.", page)
        from html import escape
        self.assertIn(escape(self._T()["evidence_type_labels"]["bias"]), page)  # app's own badge
        self.assertNotIn("{'", page)                        # never a raw object dump
        self.assertNotIn("#123456", page)                   # AI colours are ignored
        self.assertNotIn(self._T()["rr_part_unreadable"], page)

    def test_mix_and_junk(self):
        problems = []
        page = self._build(
            ["¿Texto?", {"pregunta": "¿Objeto?"}, None, 7, {"x": {"y": "¿Anidada?"}}, ""],
            on_problem=problems.append,
        )
        for text in ("¿Texto?", "¿Objeto?", "¿Anidada?"):
            self.assertIn(text, page)
        self.assertIn("<mark", page)                        # the coloured report quote
        self.assertEqual(problems, [])

    def test_a_broken_part_is_skipped_and_the_rest_is_shown(self):
        from services import reflection_report_html as rr
        problems = []
        with patch.object(rr, "_item_block", side_effect=RuntimeError("boom")):
            page = self._build(["¿Pregunta?"], on_problem=problems.append)
        self.assertIn(self._T()["rr_part_unreadable"], page)
        self.assertIn("¿Pregunta?", page)                   # the rest of the report
        self.assertIn("Resumen.", page)
        self.assertEqual(len(problems), 1)
        self.assertNotIn("dócil", problems[0])              # never case text in the log

    def test_report_checker_ignores_the_ais_own_questions(self):
        # December 2026: the report writes no questions; object-style or
        # plain, any it still sends are dropped without breaking anything.
        report = ar.validate_report(
            {"summary": "S", "items": [],
             "questions": [{"question": "¿Uno?", "type": "bias"}, "¿Dos?", {"text": "¿Tres?"}]},
            SAFE,
        )
        self.assertEqual(report["summary"], "S")
        self.assertNotIn("questions", report)

    def test_lens_answers_become_plain_text(self):
        from rdi import orchestrator
        from rdi.companions import COMPANIONS
        key = COMPANIONS[0]["key"]
        _, opportunities, findings, _ = orchestrator._merge_results(
            {key: {"observation": {"text": "Obs."},
                   "questions": [{"question": "¿Uno?", "type": "bias"}, "¿Dos?"],
                   "evidence": []}},
            SAFE, "",
        )
        self.assertEqual(findings[0]["observation"], "Obs.")
        self.assertEqual(findings[0]["questions"], ["¿Uno?", "¿Dos?"])
        self.assertEqual(opportunities[0].invitation, ["¿Uno?", "¿Dos?"])


class TranslationTests(unittest.TestCase):
    KEYS = ("workspace_analysis_header", "ar_header", "ar_summary_header", "ar_items_header",
            "ar_questions_header", "ar_failed_notice", "ar_retry_button", "ar_missing_quote",
            "ar_unverified_notice", "ar_area_names", "ar_area_label", "evidence_type_labels",
            "ar_fold_header", "rr_download_button", "rr_download_help",
            "rr_print_title", "rr_print_confidential", "rr_print_meta", "rr_print_footer",
            "rr_lenses_header", "anon_placeholders", "rr_part_unreadable")

    def test_every_new_key_exists_in_three_languages(self):
        from services.locales.es import LANG_ES
        from services.locales.eu import LANG_EU
        from services.locales.en import LANG_EN
        for texts in (LANG_ES, LANG_EU, LANG_EN):
            for key in self.KEYS:
                self.assertTrue(texts.get(key), key)
            self.assertEqual(set(texts["evidence_type_labels"]),
                             {"bias", "stereotype", "prejudice", "loaded_label", "incoherence"})
            self.assertEqual(set(texts["ar_area_names"]), {"1", "2", "3", "4", "5"})
            # December 2026: the area is shown by name only, never by number.
            for name in texts["ar_area_names"].values():
                self.assertFalse(name[0].isdigit(), name)
            self.assertIn("{name}", texts["ar_area_label"])
        self.assertEqual(LANG_ES["ar_header"], "Informe de análisis")


class ScreenOrderTests(unittest.TestCase):
    def test_folded_report_first_then_optional_download(self):
        # 1 December 2026: the report is folded and the download is the
        # last thing inside the fold; the highlighted text is gone.
        from pathlib import Path
        page = (Path(__file__).resolve().parents[1] / "pages" / "reflection_space.py").read_text(encoding="utf-8")
        body = page[page.index("def _render_analysis_report"):page.index("# Which stage are we in?")]
        self.assertLess(body.index('st.expander(T["ar_fold_header"], expanded=False)'),
                        body.index("st.download_button("))
        self.assertIn("_render_analysis_report(session)\n", page)
        self.assertNotIn("_render_highlighted_text", page)
        # December 2026: the download holds only the report -- no text at
        # all, so certainly never the original.
        download_call = body[body.index("build_reflection_report_html("):body.index("st.download_button(")]
        self.assertNotIn("session.safe_text", download_call)
        self.assertNotIn("session.case_text", body)


if __name__ == "__main__":
    unittest.main()
