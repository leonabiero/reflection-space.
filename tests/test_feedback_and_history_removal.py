"""
The removal of the feedback step and of Reflection History (15 November
2026), and of the Rate feature itself (30 November 2026).

  - "Finish reflection" leads to no feedback step. Since 30 November 2026
    there is no Rate button at all (product owner's decision); ratings
    saved earlier stay in the database (see tests/test_rate_removed.py).
  - Reflection History (pages/case_history.py) was removed: the AI's
    observations and questions are no longer saved, so it had no job left.
    The System Administrator no longer had Manager mode (given back with
    Pattern Review in December 2026 -- see
    tests/test_admin_pattern_review_access.py).
  - The sentence about the saved original text on the results screen now
    also says it is used, anonymised again, in Pattern Review.
  - Every text used here exists in Spanish, Basque and English.
"""

import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

KEYS = (
    "rs_original_saved_note",
)

RETIRED_KEYS = (
    "rs_summary_status", "ch_details_expander", "ch_summary_ai_note", "ch_summary_missing",
    "ch_summary_create_button", "ch_original_text_in_patterns_note", "ch_show_anonymised_text",
    "nav_case_history", "case_history_title", "ch_reflections_intro", "ch_delete_confirm",
    "feedback_section_header",
    # The Rate feature (removed 30 November 2026).
    "rs_feedback_popover_button", "rs_feedback_optional_note", "rs_feedback_already_sent",
    "rs_feedback_failed", "feedback_prompt_title", "feedback_rating_label",
    "feedback_comment_label", "feedback_submit_button", "feedback_thanks",
    "pr_rating_line", "pr_rating_none",
)


def _read(*parts):
    return ROOT.joinpath(*parts).read_text(encoding="utf-8")


def _load_locale(lang):
    spec = importlib.util.spec_from_file_location(f"loc_{lang}", ROOT / "services" / "locales" / f"{lang}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return next(v for v in vars(module).values() if isinstance(v, dict) and "rs_finish_button" in v)


class HistoryRemovedTests(unittest.TestCase):
    def test_page_and_links_are_gone(self):
        self.assertFalse((ROOT / "pages" / "case_history.py").exists())
        for rel in (("navigation", "menus.py"), ("navigation", "permissions.py"), ("pages", "help.py")):
            self.assertNotIn("case_history", _read(*rel).split('"""', 2)[-1].replace("Case History", ""))

    def test_pattern_review_no_longer_shows_a_rating(self):
        page = _read("pages", "pattern_explorer.py")
        self.assertNotIn("get_feedback_summary", page)
        self.assertNotIn("pr_rating_", page)

    def test_results_sentence_mentions_pattern_review(self):
        for lang, word in (("es", "Revisión de patrones"), ("eu", "Patroien berrikuspen"), ("en", "Pattern Review")):
            note = _load_locale(lang)["rs_original_saved_note"]
            self.assertIn(word, note)
            self.assertIn("{months}", note)


class FeedbackTests(unittest.TestCase):
    def test_no_feedback_step_and_no_rate_button(self):
        page = _read("pages", "reflection_space.py")
        self.assertNotIn("st.popover(", page)
        self.assertNotIn("save_feedback", page)
        self.assertNotIn("awaiting_feedback", page)
        self.assertNotIn("feedback_skip_button", page)
        finish = page[page.index('if st.button(T["rs_finish_button"]'):]
        self.assertIn('_start_fresh(flash=T["rs_finished_success"])', finish.split("\n\n")[0])

    def test_no_summary_is_written_any_more(self):
        self.assertNotIn("reflection_summary", _read("pages", "reflection_space.py"))
        self.assertFalse((ROOT / "services" / "reflection_summary.py").exists())

    def test_texts_exist_in_all_three_languages_and_old_ones_are_gone(self):
        for lang in ("es", "eu", "en"):
            texts = _load_locale(lang)
            for key in KEYS:
                self.assertTrue(texts.get(key), f"{key} missing in {lang}")
            for key in RETIRED_KEYS:
                self.assertNotIn(key, texts, f"{key} still in {lang}")
            self.assertNotIn("case_history_section_title", texts["help"])


if __name__ == "__main__":
    unittest.main()
