"""REAL-DATABASE test for the once-a-day clean-up (29 November 2026, Batch 2).

SKIPPED unless TEST_DATABASE_URL is set, e.g.

    TEST_DATABASE_URL=postgresql://user:pass@localhost/rs_test \\
        python -m pytest tests/test_daily_cleanup_postgres.py -v

Use a throwaway database: the test creates the app's tables and deletes the
rows it creates. No AI provider is involved.
"""
import os
import unittest
from unittest.mock import patch

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL", "")

try:
    import psycopg2
except Exception:  # pragma: no cover
    psycopg2 = None


@unittest.skipUnless(TEST_DATABASE_URL and psycopg2, "TEST_DATABASE_URL not set -- real-database tests skipped")
class DailyCleanupRealDatabaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from services import db_schema
        cls._connect = staticmethod(lambda: psycopg2.connect(TEST_DATABASE_URL))
        db_schema._schema_ready = False
        with patch.object(db_schema, "get_conn", cls._connect):
            db_schema.ensure_schema()

    def setUp(self):
        from services import reflection_records, settings_store, findings_store
        self.rr = reflection_records
        self.fs = findings_store
        for p in (patch.object(reflection_records, "_get_conn", self._connect),
                  patch.object(settings_store, "_get_conn", self._connect),
                  patch.object(findings_store, "_get_conn", self._connect),
                  patch("services.audit_log.log_action", lambda *a, **k: None)):
            p.start()
            self.addCleanup(p.stop)
        self.rr._cleanup_last_run = None
        self.addCleanup(setattr, self.rr, "_cleanup_last_run", None)
        self._clean()
        self.addCleanup(self._clean)

    def _sql(self, sql, params=()):
        conn = self._connect()
        try:
            with conn.cursor() as c:
                c.execute(sql, params or None)
                rows = c.fetchall() if c.description else None
            conn.commit()
            return rows
        finally:
            conn.close()

    def _clean(self):
        self._sql("DELETE FROM reflection_runs WHERE created_by LIKE 'test_daily_%'")
        self._sql("DELETE FROM app_settings WHERE key = %s", (self.rr.RETENTION_CLEANUP_SETTING,))

    def _save(self, code, text):
        saved = self.fs.save_reflection_run(
            case_ref=code, source_draft_ids=[], language="Español", prompt_version="v",
            model="m", module_status={}, findings=[], created_by="test_daily_ana",
            created_by_role="Social Worker", reflection_code=code,
            original_text=text, text_fingerprint=f"fp-{code}",
        )
        return saved["run_id"]

    def test_expired_texts_are_really_cleared_and_recent_ones_kept(self):
        old = self._save("RS-DLY001", "Texto antiguo")
        new = self._save("RS-DLY002", "Texto reciente")
        self._sql("UPDATE reflection_runs SET created_at = now() - interval '16 months' WHERE id = %s", (old,))

        self.assertTrue(self.rr.purge_expired_texts_if_due())
        rows = dict(self._sql("SELECT id, original_text FROM reflection_runs WHERE id IN (%s, %s)", (old, new)))
        self.assertIsNone(rows[old])
        self.assertEqual(rows[new], "Texto reciente")
        self.assertIsNotNone(self._sql("SELECT value FROM app_settings WHERE key = %s",
                                       (self.rr.RETENTION_CLEANUP_SETTING,)))

        # The same day: not run again (the recorded time is respected).
        self.rr._cleanup_last_run = None
        self.assertFalse(self.rr.purge_expired_texts_if_due())


if __name__ == "__main__":
    unittest.main()
