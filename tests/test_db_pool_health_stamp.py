"""
Batch 2 (29 November 2026) -- fewer repeated connection health checks
(services/db_pool.py: _mark_verified_if_clean).

What these tests protect:
  - a connection handed back after cleanly finished work counts as freshly
    checked, so its next use within DB_POOL_HEALTH_RECHECK_SECONDS skips
    the ~350 ms check;
  - protection against stale connections stays: a connection idle for
    longer than that is still checked, and one handed back with an open or
    failed transaction, or closed, is NOT counted as checked.

MOCKED: no database.
"""
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import psycopg2.extensions as ext


def _raw(status=ext.TRANSACTION_STATUS_IDLE, closed=0):
    return SimpleNamespace(closed=closed, info=SimpleNamespace(transaction_status=status))


class HealthStampTests(unittest.TestCase):
    def setUp(self):
        from services import db_pool
        self.pool = db_pool
        db_pool._last_verified_at.clear()
        self.addCleanup(db_pool._last_verified_at.clear)

    def test_cleanly_finished_work_skips_the_next_check(self):
        conn = _raw()
        self.assertTrue(self.pool._mark_verified_if_clean(conn))
        with patch.object(self.pool, "_is_alive") as is_alive:
            healthy, ms, skipped = self.pool._check_health(conn)
        self.assertTrue(healthy)
        self.assertTrue(skipped)
        is_alive.assert_not_called()

    def test_an_idle_connection_is_still_checked(self):
        conn = _raw()
        self.pool._mark_verified_if_clean(conn)
        self.pool._last_verified_at[id(conn)] = time.monotonic() - self.pool.DB_POOL_HEALTH_RECHECK_SECONDS - 1
        with patch.object(self.pool, "_is_alive", return_value=True) as is_alive:
            healthy, ms, skipped = self.pool._check_health(conn)
        self.assertFalse(skipped)
        is_alive.assert_called_once_with(conn)

    def test_open_failed_or_closed_connections_are_not_counted(self):
        for conn in (_raw(ext.TRANSACTION_STATUS_INTRANS), _raw(ext.TRANSACTION_STATUS_INERROR),
                     _raw(ext.TRANSACTION_STATUS_UNKNOWN), _raw(closed=1)):
            self.assertFalse(self.pool._mark_verified_if_clean(conn))
            self.assertNotIn(id(conn), self.pool._last_verified_at)
            with patch.object(self.pool, "_is_alive", return_value=True) as is_alive:
                self.pool._check_health(conn)
            is_alive.assert_called_once_with(conn)

    def test_handing_a_connection_back_marks_it(self):
        conn = _raw()
        proxy = self.pool._PooledConnection(conn, operation="test", conn_id=id(conn))
        with patch.object(self.pool, "_get_pool"), patch.object(self.pool, "_return_to_pool"):
            proxy.close()
        self.assertIn(id(conn), self.pool._last_verified_at)

    def test_a_broken_connection_object_never_raises(self):
        self.assertFalse(self.pool._mark_verified_if_clean(object()))

    def test_the_recheck_interval_is_unchanged(self):
        import config
        self.assertEqual(config.DB_POOL_HEALTH_RECHECK_SECONDS, 30)


if __name__ == "__main__":
    unittest.main()
