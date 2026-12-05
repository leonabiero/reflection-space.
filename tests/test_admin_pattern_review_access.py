"""
System Administrator can use Pattern Review (December 2026)
=============================================================

Product owner's decision, reversing the 15 November 2026 one for the
System Administrator role only: the System Administrator also gets
Manager mode (Pattern Review), keeps System Administration and
Practitioner, and still starts in System Administration after signing in.
Social Worker, Supervisor and Programme Manager are unchanged.

Checked here:
  - work modes and start modes for every role;
  - the page guard rule (can_access_workspace) and the service layer
    (services/pattern_text_store.py) both let the administrator in, and
    still refuse a Social Worker or an unknown role;
  - Help shows the administrator the Pattern Review section but not the
    "you start in Pattern Review" note;
  - the "back" button in Practitioner mode sends the administrator back
    to System Administration when it does not know where they came from.
The System Administration page's no tabs / no columns / no dataframe rule
is checked in tests/test_data_reset.py.
"""

import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
ADMIN = "System Administrator"


def _read(*parts):
    return ROOT.joinpath(*parts).read_text(encoding="utf-8")


class WorkModeTests(unittest.TestCase):
    def test_admin_has_all_three_work_modes(self):
        from navigation.permissions import available_workspaces, can_access_workspace
        self.assertEqual(available_workspaces(ADMIN),
                         ["Practitioner", "Manager", "System Administration"])
        self.assertTrue(can_access_workspace(ADMIN, "Manager"))

    def test_admin_still_starts_in_system_administration(self):
        from navigation.permissions import default_workspace_for_role, landing_page_for_workspace
        self.assertEqual(default_workspace_for_role(ADMIN), "System Administration")
        self.assertEqual(landing_page_for_workspace(default_workspace_for_role(ADMIN)),
                         "pages/system_administration.py")

    def test_other_roles_are_unchanged(self):
        from navigation.permissions import available_workspaces, default_workspace_for_role
        self.assertEqual(available_workspaces("Social Worker"), ["Practitioner"])
        self.assertEqual(available_workspaces("Supervisor"), ["Practitioner", "Manager"])
        self.assertEqual(available_workspaces("Programme Manager"), ["Practitioner", "Manager"])
        self.assertEqual(available_workspaces(""), [])
        self.assertEqual(default_workspace_for_role("Social Worker"), "Practitioner")
        self.assertEqual(default_workspace_for_role("Supervisor"), "Manager")
        self.assertEqual(default_workspace_for_role("Programme Manager"), "Manager")

    def test_only_the_admin_can_open_system_administration(self):
        from navigation.permissions import can_access_workspace
        for role in ("Social Worker", "Supervisor", "Programme Manager", ""):
            self.assertFalse(can_access_workspace(role, "System Administration"))
        self.assertTrue(can_access_workspace(ADMIN, "System Administration"))


class PatternAccessTests(unittest.TestCase):
    def test_pattern_review_roles(self):
        from services.pattern_access import can_review_patterns, require_pattern_role
        for role in ("Supervisor", "Programme Manager", ADMIN):
            self.assertTrue(can_review_patterns(role))
            require_pattern_role(role)  # does not raise
        for role in ("Social Worker", "", None):
            self.assertFalse(can_review_patterns(role))
            with self.assertRaises(PermissionError):
                require_pattern_role(role)

    def test_page_guard_uses_manager_mode_and_the_shared_rule(self):
        page = _read("pages", "pattern_explorer.py")
        self.assertIn('require_work_mode(T, "Manager")', page)
        self.assertIn("can_review_patterns(user_role)", page)

    def _fake_conn(self, one=None, rows=None):
        conn = mock.MagicMock()
        cursor = conn.cursor.return_value.__enter__.return_value
        cursor.fetchone.return_value = one
        cursor.fetchall.return_value = rows or []
        return conn, cursor

    def test_service_layer_lets_the_admin_count_read_and_list(self):
        from services import pattern_text_store
        conn, _ = self._fake_conn(one=(7,), rows=[])
        with mock.patch.object(pattern_text_store, "_get_conn", return_value=conn):
            self.assertEqual(pattern_text_store.count_texts_for_period(ADMIN, 3), 7)
            self.assertEqual(pattern_text_store.texts_for_period(ADMIN, 3), [])
            pattern_text_store.list_reports(ADMIN)  # does not raise

    def test_service_layer_lets_the_admin_delete(self):
        from services import pattern_text_store
        conn, cursor = self._fake_conn(rows=[(3, 12, "Español")])
        with mock.patch.object(pattern_text_store, "_get_conn", return_value=conn), \
                mock.patch.object(pattern_text_store.request_dedup, "release"):
            self.assertTrue(pattern_text_store.delete_report(ADMIN, "admin", 7))
        conn.commit.assert_called_once()

    def test_period_rules_are_the_same_for_the_admin(self):
        from services import pattern_text_store
        from config import PATTERN_MAX_MONTHS
        with mock.patch.object(pattern_text_store, "_get_conn",
                               side_effect=AssertionError("no database for a bad period")):
            for bad in (0, PATTERN_MAX_MONTHS + 1):
                with self.assertRaises(ValueError):
                    pattern_text_store.count_texts_for_period(ADMIN, bad)

    def test_social_worker_still_refused_before_the_database(self):
        from services import pattern_text_store
        with mock.patch.object(pattern_text_store, "_get_conn") as conn:
            self.assertEqual(pattern_text_store.count_texts_for_period("Social Worker", 3), 0)
            with self.assertRaises(PermissionError):
                pattern_text_store.texts_for_period("Social Worker", 3)
            conn.assert_not_called()


class HelpTests(unittest.TestCase):
    def test_help_shows_pattern_review_to_every_manager_mode_role(self):
        source = _read("pages", "help.py")
        self.assertIn('if can_access_workspace(user_role, "Manager"):', source)
        self.assertIn("if can_review_patterns(user_role):", source)

    def test_start_in_pattern_review_note_only_for_roles_that_start_there(self):
        source = _read("pages", "help.py")
        self.assertIn('if default_workspace_for_role(user_role) == "Manager":', source)
        from navigation.permissions import default_workspace_for_role
        shown = [r for r in ("Social Worker", "Supervisor", "Programme Manager", ADMIN)
                 if default_workspace_for_role(r) == "Manager"]
        self.assertEqual(shown, ["Supervisor", "Programme Manager"])


class BackButtonTests(unittest.TestCase):
    def setUp(self):
        from navigation.router import back_target_for
        self.back = back_target_for

    def test_admin_goes_back_to_system_administration_by_default(self):
        self.assertEqual(self.back(ADMIN, None, ["Manager", "System Administration"]),
                         "System Administration")

    def test_admin_goes_back_where_they_came_from(self):
        self.assertEqual(self.back(ADMIN, "Manager", ["Manager", "System Administration"]), "Manager")

    def test_managers_unchanged(self):
        for role in ("Supervisor", "Programme Manager"):
            self.assertEqual(self.back(role, None, ["Manager"]), "Manager")
            self.assertEqual(self.back(role, "System Administration", ["Manager"]), "Manager")
        self.assertIsNone(self.back("Social Worker", None, []))


if __name__ == "__main__":
    unittest.main()
