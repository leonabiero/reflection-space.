"""
30 November 2026 -- the automatic checks stop as soon as nothing is pending.

The live app showed Streamlit's "running / Stop" sign blinking every 2 s
forever after a reflection had finished: the self-refreshing report area
kept its timer until the next click. These tests protect the fix:

  - the self-refreshing parts (progress panel, report area) are switched on
    ONLY while something is pending: lenses running, report being written,
    report retry running, save not finished;
  - they are switched off once nothing is pending: report arrived, report
    failed, retry finished, Finish pressed, a new reflection started;
  - a refreshing report area that finds nothing pending reloads the page
    once (so its timer goes) and draws nothing itself;
  - the rule hiding the running sign is drawn only while something is
    pending;
  - Rate never appears.

They run the REAL reflection screen in Streamlit's own test runner
(streamlit.testing), with a pretend AI and no database.
"""
import ast
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import streamlit
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]
PAGE_PATH = str(ROOT / "pages" / "reflection_space.py")
TEXT = "Maite dice que quiere vivir cerca de su hermana. El equipo considera que no está motivada."
HIDE_SIGN = "stStatusWidget"


def _wait_until(condition, timeout=10.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.02)
    return condition()


class LiveScreenHarness(unittest.TestCase):
    """The real page, a pretend AI whose report and save can be held back,
    no database, and a record of every self-refreshing part created."""

    def setUp(self):
        import services.identity as identity
        import navigation.router as router
        import services.db_schema as db_schema
        from services import reflection_records, rate_limiter, request_dedup, findings_store, reflection_log
        from rdi import orchestrator

        self.report_gate = threading.Event()
        self.save_gate = threading.Event()
        self.save_gate.set()
        self.report_ok = True
        self.calls = {"lens": 0, "report": 0, "save": 0}
        self.refresh_timers = []      # run_every of every fragment the page creates

        def fake_generate(companion, safe_text, lang):
            self.calls["lens"] += 1
            return {"observation": f"Analisis {companion['key']}", "questions": ["¿Pregunta?"], "evidence": []}

        def fake_report(*args, **kwargs):
            self.calls["report"] += 1
            self.report_gate.wait(10)
            if self.report_ok:
                return {"report": {"summary": "Resumen del informe", "items": [], "questions": ["¿P?"],
                                   "unverified_quote_count": 0}}
            return {"error": "API call failed", "raw": "", "traceback": None}

        def fake_save(**kwargs):
            self.calls["save"] += 1
            self.save_gate.wait(10)
            return {"run_id": 5, "finding_ids": {}}

        real_fragment = streamlit.fragment

        def recording_fragment(func=None, *, run_every=None):
            self.refresh_timers.append(run_every)
            if func is None:
                return real_fragment(run_every=run_every)
            return real_fragment(func, run_every=run_every)

        patches = [
            patch.object(identity, "init_identity", lambda T: ("ana", "Social Worker")),
            patch.object(identity, "require_work_mode", lambda *a, **k: None),
            patch.object(identity, "render_identity_footer", lambda *a, **k: None),
            patch.object(router, "render_nav", lambda *a, **k: None),
            patch.object(db_schema, "ensure_schema", lambda: None),
            patch.object(reflection_records, "new_reflection_code", lambda: "RS-LIVE01"),
            patch.object(reflection_records, "purge_expired_texts_if_due", lambda: False),
            patch.object(rate_limiter, "check_and_record", lambda *a, **k: (True, 1)),
            patch.object(request_dedup, "claim", lambda *a, **k: "claimed"),
            patch.object(request_dedup, "complete", lambda *a, **k: None),
            patch.object(request_dedup, "release", lambda *a, **k: None),
            patch.object(findings_store, "save_reflection_run", fake_save),
            patch.object(findings_store, "get_feedback_for_findings", lambda *a, **k: {}),
            patch.object(reflection_log, "log_reflection", lambda *a, **k: None),
            patch.object(orchestrator, "generate_companion_reflection", fake_generate),
            patch("services.analysis_report.generate_report", fake_report),
            patch("services.reflection_timing.Stopwatch.save", lambda self: True),
            patch("services.error_log.log_error", lambda **k: (1, 2)),
            patch.object(streamlit, "fragment", recording_fragment),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self.report_gate.set)
        self.addCleanup(self.save_gate.set)
        # Generous: the very first page run in a test session loads every
        # module of the app.
        self.at = AppTest.from_file(PAGE_PATH, default_timeout=180)

    # -- helpers ---------------------------------------------------------
    def _run(self):
        self.refresh_timers.clear()
        self.at.run()
        self.assertFalse(self.at.exception, self.at.exception)

    def _sign_hidden(self):
        return any(HIDE_SIGN in (m.value or "") for m in self.at.markdown)

    def _refreshing(self):
        return [t for t in self.refresh_timers if t]

    def _session(self):
        return self.at.session_state["reflection_session"] if "reflection_session" in self.at.session_state else None

    def _press_reflect(self):
        self._run()
        self.at.text_area[0].input(TEXT)
        self.at.button(key="rs_reflect_btn").click()
        self._run()

    def _job(self):
        """The background job: still waiting in the session, or already
        handed to the reflection (the pretend AI is very fast)."""
        if "_rs_reflection_job" in self.at.session_state:
            return self.at.session_state["_rs_reflection_job"]
        session = self._session()
        self.assertIsNotNone(session, "neither a job nor a reflection")
        return session.job

    def _wait_for_cards(self):
        job = self._job()
        self.assertTrue(_wait_until(lambda: job.snapshot()["result"] is not None))
        self._run()
        self.assertIsNotNone(self._session())
        return job

    def _click_finish(self):
        """Press Finish. The click is handled on a page run that first
        draws the old screen and then reloads; what counts is the screen
        after that reload, so look once more."""
        self.at.button(key="rs_finish_btn").click()
        self._run()
        self._run()

    def _assert_switched_off(self):
        self.assertEqual(self._refreshing(), [], "a self-refreshing part is still running")
        self.assertFalse(self._sign_hidden(), "the running sign is still hidden")


class SwitchedOnWhilePendingTests(LiveScreenHarness):
    def test_on_while_lenses_run_and_while_the_report_is_written(self):
        self._press_reflect()
        # Lenses running (or just finished, cards on the next run): the
        # progress panel refreshes every second and the sign is hidden.
        if "_rs_reflection_job" in self.at.session_state:
            self.assertIn(1, self._refreshing())
            self.assertTrue(self._sign_hidden())
        job = self._wait_for_cards()
        # Cards on screen, report pending: the report area refreshes.
        self.assertEqual(self._refreshing(), [2])
        self.assertTrue(self._sign_hidden())
        self.assertTrue(any("Preparando el informe" in (m.value or "") for m in self.at.markdown))
        del job


class SwitchedOffTests(LiveScreenHarness):
    def test_off_once_the_report_has_arrived(self):
        self._press_reflect()
        job = self._wait_for_cards()
        self.report_gate.set()
        self.assertTrue(_wait_until(lambda: job.snapshot()["report_state"] == "done"))
        self._run()
        self._assert_switched_off()
        self._run()                                  # and it stays off
        self._assert_switched_off()
        self.assertEqual(self.calls, {"lens": 8, "report": 1, "save": 1})

    def test_off_once_the_report_has_failed_and_on_again_during_the_retry(self):
        self.report_ok = False
        self.report_gate.set()
        self._press_reflect()
        job = self._wait_for_cards()
        self.assertTrue(_wait_until(lambda: job.snapshot()["report_state"] == "failed"))
        self._run()
        self._assert_switched_off()
        # The single retry: on while it runs ...
        self.report_ok = True
        self.report_gate.clear()
        self.at.button(key="rs_ar_retry").click()
        self._run()
        self.assertEqual(self._refreshing(), [2])
        self.assertTrue(self._sign_hidden())
        # ... and off as soon as it has finished.
        self.report_gate.set()
        self.assertTrue(_wait_until(lambda: job.snapshot()["retry_state"] == "done"))
        self._run()
        self._assert_switched_off()
        self.assertEqual(self._session().analysis_report["summary"], "Resumen del informe")

    def test_on_while_only_the_save_is_pending_then_off(self):
        self.save_gate.clear()
        self.report_gate.set()
        self._press_reflect()
        job = self._wait_for_cards()
        self.assertTrue(_wait_until(lambda: job.snapshot()["report_state"] == "done"))
        self._run()
        self.assertEqual(self._refreshing(), [2])            # the save is still running
        self.save_gate.set()
        self.assertTrue(_wait_until(lambda: job.snapshot()["save_state"] == "done"))
        self._run()
        self._assert_switched_off()

    def test_off_after_finish_even_while_the_report_is_pending(self):
        self._press_reflect()
        self._wait_for_cards()
        self._click_finish()
        self._assert_switched_off()
        self.assertIsNone(self._session())
        self.assertNotIn("_rs_reflection_job", self.at.session_state)
        self.report_gate.set()
        time.sleep(0.2)
        self._run()                                  # the late report changes nothing
        self._assert_switched_off()
        self.assertEqual(self.calls["report"], 1)

    def test_a_new_reflection_switches_on_and_off_again(self):
        self.report_gate.set()
        self._press_reflect()
        job = self._wait_for_cards()
        self.assertTrue(_wait_until(lambda: job.snapshot()["report_state"] == "done"))
        self._run()
        self._click_finish()
        self._assert_switched_off()
        # A new reflection.
        self.at.text_area[0].input(TEXT + " Segunda nota.")
        self.at.button(key="rs_reflect_btn").click()
        self._run()
        job2 = self._wait_for_cards()
        self.assertTrue(_wait_until(lambda: job2.snapshot()["report_state"] == "done"))
        self._run()
        self._assert_switched_off()


class RateNeverAppearsTests(LiveScreenHarness):
    def test_no_rate_control_before_or_after_the_report(self):
        self._press_reflect()
        job = self._wait_for_cards()
        self.assertEqual(len(self.at.get("popover")), 0)
        self.report_gate.set()
        self.assertTrue(_wait_until(lambda: job.snapshot()["report_state"] == "done"))
        self._run()
        self.assertEqual(len(self.at.get("popover")), 0)
        self.assertFalse(any("Valorar" in str(getattr(b, "label", "")) for b in self.at.button))
        # Finish stays and works.
        self._click_finish()
        self.assertIsNone(self._session())


def _live_area_function():
    page = Path(PAGE_PATH).read_text(encoding="utf-8")
    for node in ast.walk(ast.parse(page)):
        if isinstance(node, ast.FunctionDef) and node.name == "_render_live_area":
            return compile(ast.Module(body=[node], type_ignores=[]), "reflection_space.py", "exec")
    raise AssertionError("_render_live_area not found")


class RefreshingAreaSwitchesItselfOffTests(unittest.TestCase):
    """The refreshing report area, when it finds nothing pending, reloads
    the page once (so its timer is dropped) instead of drawing again."""

    def _run_area(self, pending, polling):
        fake_st = MagicMock()
        fake_st.button.return_value = False          # nobody presses Finish
        drawn = []
        session = MagicMock()
        session.needs_live_refresh.return_value = pending
        session.report_pending.return_value = pending
        session.run_id = 5
        session.case_ref = "RS-1"
        namespace = {
            "st": fake_st,
            "ReflectionSession": SimpleNamespace(get_active=lambda: session),
            "_sync_session": lambda s: None,
            "_render_analysis_report": lambda s: drawn.append("report"),
            "_render_highlighted_text": lambda s: drawn.append("text"),
            "_record_report_timing": lambda: None,
            "_start_fresh": lambda **k: None,
            "T": MagicMock(),
        }
        exec(_live_area_function(), namespace)
        namespace["_render_live_area"](polling=polling)
        return fake_st, drawn

    def test_nothing_pending_while_refreshing_reloads_the_page_once(self):
        fake_st, drawn = self._run_area(pending=False, polling=True)
        fake_st.rerun.assert_called_once()
        self.assertEqual(drawn, [])

    def test_still_pending_while_refreshing_just_draws(self):
        fake_st, drawn = self._run_area(pending=True, polling=True)
        fake_st.rerun.assert_not_called()
        self.assertEqual(drawn, ["report", "text"])

    def test_a_normal_page_run_draws_without_reloading(self):
        fake_st, drawn = self._run_area(pending=False, polling=False)
        fake_st.rerun.assert_not_called()
        self.assertEqual(drawn, ["report", "text"])


class NeedsLiveRefreshTests(unittest.TestCase):
    def _session(self, **attrs):
        from rdi.reflection_session import ReflectionSession
        s = ReflectionSession.__new__(ReflectionSession)
        s.analysis_report_pending = False
        s.save_pending = False
        for k, v in attrs.items():
            setattr(s, k, v)
        return s

    def test_the_rule(self):
        self.assertTrue(self._session(analysis_report_pending=True).needs_live_refresh())
        self.assertTrue(self._session(save_pending=True).needs_live_refresh())
        self.assertFalse(self._session().needs_live_refresh())


if __name__ == "__main__":
    unittest.main()
