"""
Batch 2 (29 November 2026) -- the self-refreshing parts of the reflection
screen (pages/reflection_space.py).

What these tests protect:
  - the automatic checks refresh ONLY the progress panel and the report
    area (Streamlit fragments), never the whole page;
  - those checks never run the sign-in check (and its "still active"
    database mark), the menu, the demo-label lookup or any other database
    call -- they only read the background job's memory;
  - Rate is hidden while the report is pending and shown once the report
    has arrived or failed (product owner's decision).

MOCKED: no database and no AI provider.
"""
import ast
import threading
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]
PAGE = ROOT.joinpath("pages", "reflection_space.py").read_text(encoding="utf-8")
TREE = ast.parse(PAGE)

# Anything that reaches the database (or the sign-in, menu or demo label).
FORBIDDEN_IN_REFRESH = (
    "init_identity", "init_language", "render_nav", "render_identity_footer", "touch_session",
    "validate_session", "label_database", "ensure_schema", "get_conn", "check_and_record",
    "request_dedup", "save_reflection_run", "log_reflection", "get_feedback_for_findings",
    "purge_expired", "new_reflection_code",
)


def _function(name):
    for node in ast.walk(TREE):
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return node
    raise AssertionError(f"{name} not found in the page")


def _source(name):
    return ast.get_source_segment(PAGE, _function(name))


def _called_names(node):
    names = set()
    for sub in ast.walk(node):
        if isinstance(sub, ast.Call):
            func = sub.func
            if isinstance(func, ast.Name):
                names.add(func.id)
            elif isinstance(func, ast.Attribute):
                names.add(func.attr)
    return names


class OnlyThePanelsRefreshTests(unittest.TestCase):
    def test_the_refreshing_parts_are_fragments(self):
        self.assertIn("st.fragment(run_every=PROGRESS_REFRESH_SECONDS)(_render_progress_panel)()", PAGE)
        self.assertIn("st.fragment(run_every=REPORT_REFRESH_SECONDS)(_render_live_area)()", PAGE)
        self.assertIn("PROGRESS_REFRESH_SECONDS = 1", PAGE)
        self.assertIn("REPORT_REFRESH_SECONDS = 2", PAGE)

    def test_sign_in_menu_and_language_run_only_at_page_level(self):
        # They are called at the top of the page, outside every function,
        # so a fragment refresh (which runs only the fragment's function)
        # never runs them.
        top_level_calls = set()
        for node in TREE.body:
            if not isinstance(node, (ast.FunctionDef, ast.With)):
                top_level_calls |= _called_names(node)
        for name in ("init_language", "init_identity", "render_nav", "render_identity_footer"):
            self.assertIn(name, top_level_calls, name)

    def test_refresh_functions_make_no_database_call(self):
        # The functions a refresh runs, and the helpers they call to pick up
        # the job's results.
        for name in ("_render_progress_panel", "_render_live_area", "_sync_session",
                     "_apply_save_outcome", "_record_report_timing"):
            called = _called_names(_function(name))
            for forbidden in FORBIDDEN_IN_REFRESH:
                self.assertNotIn(forbidden, called, f"{name} calls {forbidden}")

    def test_picking_up_results_only_reads_memory(self):
        """Run the real progress line and the session's pick-up with the
        database switched off: no connection may ever be requested."""
        from rdi.reflection_job import ReflectionJob, progress_line
        from rdi.reflection_session import ReflectionSession
        from services.locales.en import LANG_EN
        gate = threading.Event()

        def lens(progress):
            progress("lenses_started", total=8)
            progress("lens_done", done=3, total=8)
            gate.wait(5)
            return {"opportunities": [], "raw": {}, "failed_count": 0, "failed_labels": [],
                    "safe_text": "SAFE", "findings": [], "analysis_report_pending": True,
                    "report_task": lambda: {"analysis_report": {"summary": "s", "items": [],
                                                                "questions": []}}}

        job = ReflectionJob("RS-T", case_text="x", reflection_lang="English", people=None,
                            lens_step=lens, save_step=lambda r: {})
        with patch("services.db_pool.get_conn", side_effect=AssertionError("database used")) as get_conn, \
                patch("services.session_store.touch_session", side_effect=AssertionError("sign-in used")) as touch, \
                patch("rdi.reflection_session.st") as fake_st:
            fake_st.session_state = {"lang": "English"}
            job.start()
            for _ in range(100):           # a hundred refreshes while waiting
                line = progress_line(job.snapshot(), LANG_EN)
            gate.set()
            deadline = threading.Event()
            for _ in range(500):
                if job.snapshot()["report_state"] == "done":
                    break
                deadline.wait(0.01)
            session = ReflectionSession(job.snapshot()["result"], [], "RS-T")
            session.attach_job(job)
            for _ in range(100):
                session.sync_with_job()
        get_conn.assert_not_called()
        touch.assert_not_called()
        self.assertIn("Analysing (3 of 8 lenses)", line)
        self.assertFalse(session.report_pending())

    def test_the_progress_panel_runs_with_the_database_switched_off(self):
        """Execute the page's real progress-panel function with a stand-in
        for Streamlit and the database switched off."""
        from rdi import reflection_job
        from services.locales.es import LANG_ES
        module = ast.Module(body=[_function("_render_progress_panel")], type_ignores=[])
        fake_st = MagicMock()
        job = reflection_job.ReflectionJob("RS-T", case_text="x", reflection_lang="Español",
                                           people=None, lens_step=lambda p: {}, save_step=lambda r: {})
        job._progress("lens_done", done=5, total=8)
        fake_job_class = MagicMock()
        fake_job_class.get_active.return_value = job
        namespace = {"st": fake_st, "ReflectionJob": fake_job_class, "T": LANG_ES,
                     "progress_line": reflection_job.progress_line}
        exec(compile(module, "reflection_space.py", "exec"), namespace)
        with patch("services.db_pool.get_conn", side_effect=AssertionError("database used")) as get_conn:
            namespace["_render_progress_panel"]()
        get_conn.assert_not_called()
        fake_st.rerun.assert_not_called()                 # lenses not done yet
        shown = fake_st.markdown.call_args.args[0]
        self.assertIn("Analizando (5 de 8 lentes)", shown)
        fake_st.progress.assert_called_once_with(5 / 8)


class RateTests(unittest.TestCase):
    def test_rate_is_shown_only_once_the_report_has_arrived_or_failed(self):
        live = _source("_render_live_area")
        self.assertIn("if report_pending:", live)
        pending_branch = live[live.index("if report_pending:"):live.index("else:", live.index("if report_pending:"))]
        self.assertIn('T["rs_finish_report_pending_note"]', pending_branch)
        self.assertNotIn("_render_feedback_popover", pending_branch)
        after_else = live[live.index("else:", live.index("if report_pending:")):]
        self.assertIn("_render_feedback_popover(session)", after_else.split("\n")[1])

    def test_rate_is_no_longer_in_the_top_corner(self):
        # Called in one place only: the report area, above Finish.
        calls = PAGE.count("_render_feedback_popover(session)") - PAGE.count("def _render_feedback_popover(session)")
        self.assertEqual(calls, 1)
        live = _source("_render_live_area")
        self.assertLess(live.index("_render_feedback_popover(session)"), live.index('T["rs_finish_button"]'))
        self.assertIn('st.popover(T["rs_feedback_popover_button"]', PAGE)

    def test_report_pending_means_preparing_message_and_no_download(self):
        body = _source("_render_analysis_report")
        pending = body[body.index("if session.report_pending():"):body.index("report = getattr(session")]
        self.assertIn('T[\'rs_report_preparing\']', pending)
        self.assertIn("return", pending)
        self.assertNotIn("download_button", pending)


if __name__ == "__main__":
    unittest.main()
