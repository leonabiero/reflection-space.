"""
Batch 2 (29 November 2026) -- clearing expired texts at most once a day
(services/reflection_records.py: purge_expired_texts_if_due).

What these tests protect:
  - the clean-up runs when it is due (never run, or last run 24 h+ ago);
  - it does not run again within the interval -- and the second time in
    the same process it makes no database call at all;
  - a failure never breaks a reflection and the clean-up is tried again;
  - the page uses the once-a-day rule, in the background save step;
  - every read of a saved text still refuses an expired one.

MOCKED: no database. tests/test_daily_cleanup_postgres.py checks a real one.
"""
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 11, 29, 12, 0, tzinfo=timezone.utc)


class DailyCleanupTests(unittest.TestCase):
    def setUp(self):
        from services import reflection_records, settings_store
        self.rr = reflection_records
        self.rr._cleanup_last_run = None
        self.addCleanup(setattr, self.rr, "_cleanup_last_run", None)
        self.stored = {}
        self.get_setting = MagicMock(side_effect=lambda key, default=None: self.stored.get(key, default))
        self.set_setting = MagicMock(side_effect=lambda key, value: self.stored.__setitem__(key, value))
        self.purge_original = MagicMock(return_value=0)
        self.purge_anonymised = MagicMock(return_value=0)
        for p in (patch.object(settings_store, "get_setting", self.get_setting),
                  patch.object(settings_store, "set_setting", self.set_setting),
                  patch.object(reflection_records, "purge_expired_original_text", self.purge_original),
                  patch.object(reflection_records, "purge_expired_anonymised_text", self.purge_anonymised)):
            p.start()
            self.addCleanup(p.stop)

    def test_runs_when_it_has_never_run(self):
        self.assertTrue(self.rr.purge_expired_texts_if_due(now=NOW))
        self.purge_original.assert_called_once()
        self.purge_anonymised.assert_called_once()
        self.assertEqual(self.stored[self.rr.RETENTION_CLEANUP_SETTING], NOW.isoformat())

    def test_second_time_the_same_day_makes_no_database_call(self):
        self.assertTrue(self.rr.purge_expired_texts_if_due(now=NOW))
        self.get_setting.reset_mock()
        self.assertFalse(self.rr.purge_expired_texts_if_due(now=NOW + timedelta(hours=5)))
        self.get_setting.assert_not_called()
        self.assertEqual(self.purge_original.call_count, 1)

    def test_runs_again_once_a_day_has_passed(self):
        self.assertTrue(self.rr.purge_expired_texts_if_due(now=NOW))
        self.assertTrue(self.rr.purge_expired_texts_if_due(now=NOW + timedelta(hours=24, minutes=1)))
        self.assertEqual(self.purge_original.call_count, 2)

    def test_another_process_ran_it_recently(self):
        self.stored[self.rr.RETENTION_CLEANUP_SETTING] = (NOW - timedelta(hours=2)).isoformat()
        self.assertFalse(self.rr.purge_expired_texts_if_due(now=NOW))
        self.purge_original.assert_not_called()

    def test_another_process_ran_it_more_than_a_day_ago(self):
        self.stored[self.rr.RETENTION_CLEANUP_SETTING] = (NOW - timedelta(hours=25)).isoformat()
        self.assertTrue(self.rr.purge_expired_texts_if_due(now=NOW))
        self.purge_original.assert_called_once()

    def test_a_failure_never_raises_and_is_tried_again(self):
        self.purge_original.side_effect = RuntimeError("database down")
        self.assertFalse(self.rr.purge_expired_texts_if_due(now=NOW))
        self.set_setting.assert_not_called()
        self.purge_original.side_effect = None
        self.assertTrue(self.rr.purge_expired_texts_if_due(now=NOW + timedelta(minutes=1)))

    def test_an_unreadable_setting_means_run(self):
        self.get_setting.side_effect = RuntimeError("database down")
        self.assertTrue(self.rr.purge_expired_texts_if_due(now=NOW))


class PageUsesTheDailyRuleTests(unittest.TestCase):
    def test_the_page_no_longer_purges_on_every_reflection(self):
        page = ROOT.joinpath("pages", "reflection_space.py").read_text(encoding="utf-8")
        self.assertIn("reflection_records.purge_expired_texts_if_due()", page)
        self.assertNotIn("reflection_records.purge_expired_original_text()", page)
        self.assertNotIn("reflection_records.purge_expired_anonymised_text()", page)
        save_step = page[page.index("def _save_after_lenses"):page.index("job = ReflectionJob(")]
        self.assertIn("purge_expired_texts_if_due()", save_step)

    def test_reads_still_refuse_expired_texts(self):
        from services import reflection_records
        self.assertIn("make_interval(months", reflection_records._ORIGINAL_NOT_EXPIRED)
        source = ROOT.joinpath("services", "pattern_text_store.py").read_text(encoding="utf-8")
        self.assertIn("r.created_at >= now() - make_interval(months => %s)", source)

    def test_the_interval_is_one_day_by_default(self):
        import config
        self.assertEqual(config.RETENTION_CLEANUP_INTERVAL_HOURS, 24)


if __name__ == "__main__":
    unittest.main()
