"""
30 November 2026 -- the Rate feature was removed (product owner's decision).

What these tests protect:
  - no screen offers a rating any more, and the ratings module is gone;
  - every rating text is gone from Spanish, Basque and English (and the
    demo texts no longer mention ratings);
  - STORED DATA IS KEPT: the `feedback` table is still created, and ratings
    saved earlier stay;
  - privacy still holds: "Erase all data" still empties `feedback`, and
    erasing a reflection now also erases any rating saved with its code;
  - nothing else reads ratings.
"""
import re
import unittest
from pathlib import Path
from unittest.mock import MagicMock

ROOT = Path(__file__).resolve().parents[1]

REMOVED_KEYS = (
    "rs_feedback_popover_button", "rs_feedback_optional_note", "rs_feedback_already_sent",
    "rs_feedback_failed", "feedback_prompt_title", "feedback_rating_label",
    "feedback_comment_label", "feedback_submit_button", "feedback_thanks",
    "pr_rating_line", "pr_rating_none",
)


def _read(*parts):
    return ROOT.joinpath(*parts).read_text(encoding="utf-8")


def _code_files():
    for folder in ("pages", "services", "rdi", "navigation"):
        for path in ROOT.joinpath(folder).rglob("*.py"):
            yield path
    yield ROOT / "app.py"


def _langs():
    from services.locales.es import LANG_ES
    from services.locales.eu import LANG_EU
    from services.locales.en import LANG_EN
    return (("es", LANG_ES), ("eu", LANG_EU), ("en", LANG_EN))


class RateIsGoneTests(unittest.TestCase):
    def test_the_ratings_module_is_gone_and_nothing_imports_it(self):
        self.assertFalse(ROOT.joinpath("services", "feedback_store.py").exists())
        for path in _code_files():
            code = "\n".join(line for line in path.read_text(encoding="utf-8").splitlines()
                             if not line.strip().startswith("#"))
            self.assertNotRegex(code, r"(import|from)\s+[\w.]*feedback_store", path.name)
            for name in ("save_feedback(", "get_feedback_summary(", "get_all_feedback("):
                self.assertNotIn(name, code, f"{name} still called in {path.name}")

    def test_no_screen_offers_a_rating(self):
        for rel in (("pages", "reflection_space.py"), ("pages", "pattern_explorer.py"),
                    ("pages", "help.py"), ("pages", "growth_dashboard.py"),
                    ("pages", "system_administration.py")):
            source = _read(*rel)
            self.assertNotIn("st.popover(", source, rel)
            for key in REMOVED_KEYS:
                self.assertNotIn(key, source, (rel, key))
        for path in ROOT.joinpath("pages", "admin_sections").glob("*.py"):
            source = path.read_text(encoding="utf-8")
            self.assertNotIn('["ratings"]', source, path.name)

    def test_every_rating_text_is_gone_in_three_languages(self):
        for name, lang in _langs():
            for key in REMOVED_KEYS:
                self.assertNotIn(key, lang, (name, key))
            for key, value in lang.items():
                if isinstance(value, str):
                    self.assertNotIn("{ratings}", value, (name, key))
            body = lang["help"]["reflection_section_body"]
            for word in ('"Rate"', "«Valorar»", "«Baloratu»"):
                self.assertNotIn(word, body, name)

    def test_finish_reflection_is_unchanged(self):
        page = _read("pages", "reflection_space.py")
        finish = page[page.index('if st.button(T["rs_finish_button"]'):]
        self.assertIn('_start_fresh(flash=T["rs_finished_success"])', finish.split("\n\n")[0])
        for _, lang in _langs():
            self.assertTrue(lang["rs_finish_button"])

    def test_no_fictional_ratings_are_loaded_any_more(self):
        source = _read("services", "demo_data.py")
        self.assertNotIn("INSERT INTO feedback", source)
        self.assertNotIn("DEMO_RATINGS = [", _read("services", "demo_texts.py"))


class StoredRatingsAreKeptTests(unittest.TestCase):
    def test_the_table_is_still_created(self):
        schema = _read("services", "db_schema.py")
        self.assertIn("CREATE TABLE IF NOT EXISTS feedback (", schema)
        self.assertIn("rating INTEGER", schema)
        for forbidden in ("DROP TABLE feedback", "DROP TABLE IF EXISTS feedback", "DROP COLUMN rating"):
            self.assertNotIn(forbidden, schema)

    def test_nothing_drops_or_empties_the_table_except_the_erasure_steps(self):
        for path in _code_files():
            source = path.read_text(encoding="utf-8")
            if re.search(r"DROP TABLE[^\n]*feedback", source):
                self.fail(f"{path.name} drops the feedback table")
            for match in re.finditer(r"DELETE FROM feedback[^\"']*", source):
                self.assertIn(path.name, ("reflection_records.py", "demo_data.py"), (path.name, match.group()))


class ErasureStillCoversRatingsTests(unittest.TestCase):
    def test_erase_all_data_still_empties_the_ratings(self):
        from services import data_reset
        self.assertIn("feedback", data_reset.DATA_TABLES)

    def _cursor(self, table_exists=True):
        cursor = MagicMock()
        cursor.fetchall.return_value = [("RS-ABC123",)]
        cursor.fetchone.return_value = ("feedback" if table_exists else None,)
        return cursor

    def test_erasing_a_reflection_erases_its_rating_in_the_same_transaction(self):
        from services import reflection_records
        cursor = self._cursor()
        reflection_records._erase_runs(cursor, [7])
        deletes = [c for c in cursor.execute.call_args_list
                   if c.args[0].startswith("DELETE FROM feedback")]
        self.assertEqual(len(deletes), 1)
        sql, params = deletes[0].args
        self.assertIn("draft_ids = ANY(%s)", sql)
        self.assertEqual(params, (["RS-ABC123"],))
        # Before the reflection row itself goes.
        statements = [c.args[0] for c in cursor.execute.call_args_list]
        self.assertLess(statements.index(sql), statements.index("DELETE FROM reflection_runs WHERE id = ANY(%s)"))

    def test_a_database_without_the_table_is_skipped(self):
        from services import reflection_records
        cursor = self._cursor(table_exists=False)
        reflection_records._erase_runs(cursor, [7])
        self.assertFalse(any(c.args[0].startswith("DELETE FROM feedback")
                             for c in cursor.execute.call_args_list))


class NothingElseReadsRatingsTests(unittest.TestCase):
    def test_only_the_safety_lock_and_the_erasure_steps_touch_the_table(self):
        users = set()
        for path in _code_files():
            if re.search(r"\bFROM feedback\b|\bINTO feedback\b", path.read_text(encoding="utf-8")):
                users.add(path.name)
        # demo_data: the "is this database empty?" safety lock and removing
        # old demo ratings; reflection_records: erasure.
        self.assertEqual(users, {"demo_data.py", "reflection_records.py"})


if __name__ == "__main__":
    unittest.main()
