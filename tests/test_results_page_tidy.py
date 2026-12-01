"""
1 December 2026 -- tidier results page (testers' feedback).

  1. The "Text with highlighted signals" section ("Texto con señales
     destacadas", "Testua, seinaleak nabarmenduta") is gone, in all three
     languages, and the Help page no longer mentions it.
  2. "View anonymised text" (with its privacy explanation) and "What was
     detected" (coloured quotes, type labels, explanations) still work.
  3. The on-screen analysis report is inside ONE folded section, closed
     by default, whose bar says what is inside; Summary, What was detected
     and Questions to reflect on are all inside it. The download button
     and its explanation are the last thing inside it (moved inside the
     same day); there is no download while the report is being prepared
     or after it failed.

The report part is run for real (pages/reflection_space.py), with a
pretend Streamlit that records what is drawn and whether it is inside the
fold. No AI and no database.
"""
import ast
import contextlib
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import MagicMock

from services.ai_text import as_text
from services.analysis_report import area_text, report_items
from services.findings_ui import md_escape
from services.highlight import quote_html, type_badge_html
from services.locales.en import LANG_EN
from services.locales.es import LANG_ES
from services.locales.eu import LANG_EU
from services.reflection_report_html import build_reflection_report_html

ROOT = Path(__file__).resolve().parents[1]
PAGE = (ROOT / "pages" / "reflection_space.py").read_text(encoding="utf-8")
LANGS = (("es", LANG_ES), ("eu", LANG_EU), ("en", LANG_EN))
REMOVED_KEYS = ("hl_header", "hl_legend_title", "hl_intro", "hl_none_found")
REMOVED_TITLES = ("Texto con señales destacadas", "Testua, seinaleak nabarmenduta",
                  "Text with highlighted signals")


class HighlightedTextRemovedTests(unittest.TestCase):
    def test_section_is_gone_from_the_results_page(self):
        self.assertNotIn("_render_highlighted_text", PAGE)
        self.assertNotIn("highlight_html", PAGE)
        self.assertNotIn("legend_html", PAGE)
        for key in REMOVED_KEYS:
            self.assertNotIn(f'T["{key}"]', PAGE, key)

    def test_its_texts_are_gone_in_three_languages(self):
        for name, lang in LANGS:
            for key in REMOVED_KEYS:
                self.assertNotIn(key, lang, (name, key))
            flat = repr(lang)
            for title in REMOVED_TITLES:
                self.assertNotIn(title, flat, (name, title))

    def test_help_page_no_longer_mentions_the_highlighted_text(self):
        words = ("destacados por colores", "koloreekin nabarmenduta", "highlighted in colour")
        for name, lang in LANGS:
            for key in ("reflection_section_body", "cards_note"):
                for word in words:
                    self.assertNotIn(word, lang["help"][key], (name, key))

    def test_view_anonymised_text_is_still_there(self):
        self.assertIn('st.toggle(T["rs_anonymised_preview_label"]', PAGE)
        self.assertIn('st.caption(T["rs_anonymised_preview_help"])', PAGE)
        self.assertIn("plain_text_html(session.safe_text)", PAGE)
        for name, lang in LANGS:
            self.assertTrue(lang.get("rs_anonymised_preview_label"), name)
            self.assertTrue(lang.get("rs_anonymised_preview_help"), name)


class FoldTitleTests(unittest.TestCase):
    def test_fold_title_in_three_languages(self):
        self.assertEqual(LANG_ES["ar_fold_header"],
                         "Informe de análisis: resumen, lo que se ha detectado y preguntas para reflexionar")
        self.assertTrue(LANG_EU["ar_fold_header"])
        self.assertEqual(LANG_EN["ar_fold_header"],
                         "Analysis report: summary, what was detected and questions to reflect on")


# ---------------------------------------------------------------------------
# Running the real report part with a pretend Streamlit.
# ---------------------------------------------------------------------------
class _RecordingStreamlit:
    """Records every drawn piece, and the folds it sits in."""

    def __init__(self):
        self.drawn = []          # (kind, text, open folds)
        self.folds = []          # (label, expanded)
        self._open = []
        self.session_state = MagicMock(lang="es")

    def _add(self, kind, text=""):
        self.drawn.append((kind, str(text), tuple(self._open)))

    @contextlib.contextmanager
    def expander(self, label, expanded=False):
        self.folds.append((label, expanded))
        self._open.append(label)
        try:
            yield
        finally:
            self._open.pop()

    @contextlib.contextmanager
    def container(self, **_kwargs):
        yield

    def subheader(self, text):
        self._add("subheader", text)

    def markdown(self, text, **_kwargs):
        self._add("markdown", text)

    def write(self, text):
        self._add("write", text)

    def caption(self, text):
        self._add("caption", text)

    def info(self, text):
        self._add("info", text)

    def button(self, label, **_kwargs):
        self._add("button", label)
        return False

    def download_button(self, label, **_kwargs):
        self._add("download", label)


REPORT_FUNCTIONS = ("_render_analysis_report", "_render_report_download")


def _report_function():
    found = {node.name: node for node in ast.walk(ast.parse(PAGE))
             if isinstance(node, ast.FunctionDef) and node.name in REPORT_FUNCTIONS}
    missing = [name for name in REPORT_FUNCTIONS if name not in found]
    if missing:
        raise AssertionError(f"not found: {missing}")
    return compile(ast.Module(body=[found[name] for name in REPORT_FUNCTIONS], type_ignores=[]),
                   "reflection_space.py", "exec")


REPORT = {
    "summary": "Resumen del caso.",
    "items": [{"type": "loaded_label", "area": 5, "quote": "[PERSONA 1] es dócil",
               "why": "La etiqueta resume a la persona."}],
}


def _run_report(report=REPORT, pending=False, failed=False):
    fake_st = _RecordingStreamlit()
    session = MagicMock()
    session.report_pending.return_value = pending
    session.analysis_report = report
    session.analysis_report_failed = failed
    session.can_retry_analysis_report.return_value = False
    session.case_ref = "RS-TEST"
    session.reflection_lang = "es"
    namespace = {
        "st": fake_st,
        "T": LANG_ES,
        "_agreed": lambda s: ({}, report),
        "_lens_questions": lambda s: ["¿Qué falta en el texto?"],
        "_safe_part": lambda section, render, *args: render(*args),
        "_report_problem": lambda detail: None,
        "_render_questions": lambda qs: [fake_st.markdown(f"- {q}") for q in qs],
        "as_text": as_text,
        "md_escape": md_escape,
        "area_text": area_text,
        "report_items": report_items,
        "type_badge_html": type_badge_html,
        "quote_html": quote_html,
        "build_reflection_report_html": build_reflection_report_html,
        "date": date,
    }
    exec(_report_function(), namespace)
    namespace["_render_analysis_report"](session)
    return fake_st


class FoldedReportTests(unittest.TestCase):
    FOLD = LANG_ES["ar_fold_header"]

    def test_report_is_one_fold_closed_by_default(self):
        st = _run_report()
        self.assertEqual(st.folds, [(self.FOLD, False)])
        # The fold bar replaces the separate heading (no repetition).
        self.assertNotIn(("subheader", LANG_ES["ar_header"]), [(k, t) for k, t, _ in st.drawn])

    def test_all_three_parts_are_inside_the_fold_in_order(self):
        st = _run_report()
        inside = [(k, t) for k, t, folds in st.drawn if self.FOLD in folds]
        texts = [t for _k, t in inside]
        summary = texts.index(f"**{LANG_ES['ar_summary_header']}**")
        items = texts.index(f"**{LANG_ES['ar_items_header']}**")
        questions = texts.index(f"**{LANG_ES['ar_questions_header']}**")
        self.assertLess(summary, items)
        self.assertLess(items, questions)
        self.assertIn("Resumen del caso.", texts)
        self.assertIn("- ¿Qué falta en el texto?", texts)
        self.assertIn(LANG_ES["workspace_reminder"], texts)

    def test_what_was_detected_keeps_badge_coloured_quote_and_explanation(self):
        st = _run_report()
        inside = " ".join(t for _k, t, folds in st.drawn if self.FOLD in folds)
        self.assertIn(type_badge_html("loaded_label", "Etiqueta cargada"), inside)
        self.assertIn("Área: Lenguaje, categorías y construcción de la realidad", inside)
        self.assertIn(quote_html("[PERSONA 1] es dócil", "loaded_label"), inside)
        self.assertIn("<mark", inside)
        self.assertIn("La etiqueta resume a la persona.", inside)

    def test_download_is_inside_the_fold_at_the_end(self):
        st = _run_report()
        # Exactly one download button and one explanation, both inside the
        # fold -- nothing left outside it.
        downloads = [(t, folds) for k, t, folds in st.drawn if k == "download"]
        self.assertEqual(downloads, [(LANG_ES["rr_download_button"], (self.FOLD,))])
        help_lines = [folds for k, t, folds in st.drawn if t == LANG_ES["rr_download_help"]]
        self.assertEqual(help_lines, [(self.FOLD,)])
        # Order: ... questions, reminder, download button, its explanation.
        # Nothing comes after it, inside or outside the fold.
        texts = [t for _k, t, _f in st.drawn]
        self.assertEqual(texts[-3:], [LANG_ES["workspace_reminder"], LANG_ES["rr_download_button"],
                                      LANG_ES["rr_download_help"]])
        self.assertLess(texts.index(f"**{LANG_ES['ar_questions_header']}**"),
                        texts.index(LANG_ES["workspace_reminder"]))
        self.assertTrue(all(self.FOLD in folds for _k, _t, folds in st.drawn))

    def test_report_being_prepared_is_not_folded(self):
        st = _run_report(pending=True)
        self.assertEqual(st.folds, [])
        self.assertIn(("subheader", LANG_ES["ar_header"], ()), st.drawn)

    def test_failed_report_message_is_not_folded(self):
        st = _run_report(report=None, failed=True)
        self.assertEqual(st.folds, [])
        self.assertIn(("info", LANG_ES["ar_failed_notice"], ()), st.drawn)

    def test_no_download_while_preparing_or_after_a_failure(self):
        for label, kwargs in (("preparing", {"pending": True}),
                              ("failed", {"report": None, "failed": True})):
            st = _run_report(**kwargs)
            kinds_and_texts = [(k, t) for k, t, _f in st.drawn]
            self.assertNotIn("download", [k for k, _t in kinds_and_texts], label)
            self.assertNotIn(LANG_ES["rr_download_help"], [t for _k, t in kinds_and_texts], label)


if __name__ == "__main__":
    unittest.main()
