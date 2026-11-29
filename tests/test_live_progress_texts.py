"""
Batch 2 (29 November 2026) -- every new text exists in Spanish (the master
language), Basque and English, with the same placeholders, and the live
progress line and the timing screen use them.
"""
import re
import unittest

NEW_KEYS = (
    "rs_progress_anonymised", "rs_progress_waiting_place", "rs_progress_lenses",
    "rs_progress_lenses_done", "rs_progress_report_writing", "rs_progress_report_waiting",
    "rs_progress_help", "rs_report_preparing", "rs_report_preparing_help",
    "rs_finish_caption_saving", "rs_finish_report_pending_note",
)
NEW_STEPS = ("page_sign_in", "capacity_wait", "first_results_visible", "report_visible")


def _langs():
    from services.locales.es import LANG_ES
    from services.locales.eu import LANG_EU
    from services.locales.en import LANG_EN
    return (("es", LANG_ES), ("eu", LANG_EU), ("en", LANG_EN))


class NewTextsTests(unittest.TestCase):
    def test_every_new_text_exists_in_three_languages_with_the_same_placeholders(self):
        langs = _langs()
        spanish = langs[0][1]
        for name, lang in langs:
            for key in NEW_KEYS:
                self.assertTrue(lang.get(key), (name, key))
                self.assertEqual(set(re.findall(r"{(\w+)}", lang[key])),
                                 set(re.findall(r"{(\w+)}", spanish[key])), (name, key))
            for step in NEW_STEPS:
                self.assertTrue(lang["admin_timing_step_names"].get(step), (name, step))
        self.assertEqual(spanish["rs_progress_lenses"].format(done=5, total=8), "Analizando (5 de 8 lentes)")

    def test_the_progress_line(self):
        from rdi.reflection_job import progress_line, STAGE_WAITING_FOR_PLACE, STAGE_LENSES
        for name, T in _langs():
            waiting = progress_line({"stage": STAGE_WAITING_FOR_PLACE, "lenses_done": 0,
                                     "lenses_total": 8, "result": None}, T)
            self.assertIn(T["rs_progress_waiting_place"], waiting)
            self.assertIn(T["rs_progress_report_waiting"], waiting)
            running = progress_line({"stage": STAGE_LENSES, "lenses_done": 5,
                                     "lenses_total": 8, "result": None}, T)
            self.assertTrue(running.startswith(T["rs_progress_anonymised"]))
            self.assertIn(T["rs_progress_lenses"].format(done=5, total=8), running)
            done = progress_line({"stage": "lenses_done", "lenses_done": 8, "lenses_total": 8,
                                  "result": {}}, T)
            self.assertIn(T["rs_progress_lenses_done"], done)
            self.assertIn(T["rs_progress_report_writing"], done)
        from services.locales.en import LANG_EN
        self.assertEqual(
            progress_line({"stage": STAGE_LENSES, "lenses_done": 5, "lenses_total": 8, "result": None}, LANG_EN),
            "Text anonymised ✓ · Analysing (5 of 8 lenses) · Analysis report: waiting",
        )

    def test_short_steps_show_two_decimals_on_the_timing_screen(self):
        from pages.admin_sections.reflection_timing import _seconds
        from services.locales.en import LANG_EN
        self.assertEqual(_seconds(LANG_EN, 40), "0.04 s")
        self.assertEqual(_seconds(LANG_EN, 0), "0.00 s")
        self.assertEqual(_seconds(LANG_EN, 18400), "18.4 s")
        self.assertEqual(_seconds(LANG_EN, None), "–")


if __name__ == "__main__":
    unittest.main()
