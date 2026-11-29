"""
Batch 2 (29 November 2026) -- the reflection background job
(rdi/reflection_job.py) and the cards-first flow.

What these tests protect:
  - the job starts once; page restarts ("clicks") while the report is being
    written never lose it, never stop it and never pay for it twice;
  - the save runs once, alongside the report, and still happens if the
    person leaves before the report is finished;
  - the concurrency slot is kept until the report has finished (the
    capacity limit counts the report as before);
  - an unexpected crash releases the double-click guard;
  - a failed report offers the single retry, which also runs in the
    background and starts only once;
  - a failed reflection log is recorded as a problem, and the reflection
    record is still saved (approved improvement);
  - the hourly limit is still counted once per reflection, at the click.

MOCKED: no AI provider and no database are used.
"""
import ast
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]
REPORT = {"summary": "s", "items": [], "questions": [], "unverified_quote_count": 0}
COMPANIONS = [
    {"key": "client_voice", "label": "Voice", "focus": ""},
    {"key": "possible_bias", "label": "Bias", "focus": ""},
]


def _read(*parts):
    return ROOT.joinpath(*parts).read_text(encoding="utf-8")


def _wait_until(condition, timeout=5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.01)
    return condition()


class _Counters:
    def __init__(self):
        self.lens_calls = 0
        self.report_calls = 0
        self.report_failures_logged = 0
        self.lock = threading.Lock()


class JobTestBase(unittest.TestCase):
    """Runs the REAL orchestrator (rdi/orchestrator.py) inside the job, with
    a fake AI and a report that can be held back with a gate."""

    def setUp(self):
        from rdi import orchestrator
        self.orchestrator = orchestrator
        self.counters = _Counters()
        self.report_gate = threading.Event()
        self.report_outcome = {"report": REPORT}
        self.semaphore = threading.Semaphore(1)
        counters = self.counters

        def generate(companion, safe_text, lang):
            with counters.lock:
                counters.lens_calls += 1
            return {"observation": f"obs-{companion['key']}", "questions": ["q"]}

        def generate_report(*args, **kwargs):
            with counters.lock:
                counters.report_calls += 1
            self.report_gate.wait(5)
            return self.report_outcome

        def log_report_failure(*args, **kwargs):
            with counters.lock:
                counters.report_failures_logged += 1

        self.fake_report_module = SimpleNamespace(generate_report=generate_report,
                                                  log_report_failure=log_report_failure)
        patcher = patch.multiple(
            orchestrator,
            COMPANIONS=COMPANIONS,
            anonymize=lambda text, *a, **k: text,
            analysis_report=self.fake_report_module,
            generate_companion_reflection=generate,
            log_error=lambda **kw: (1, 2),
            _reflection_semaphore=self.semaphore,
        )
        patcher.start()
        self.addCleanup(patcher.stop)
        st_patch = patch("rdi.reflection_session.st")
        fake_st = st_patch.start()
        fake_st.session_state = {"lang": "Español"}
        self.addCleanup(st_patch.stop)
        self.addCleanup(self.report_gate.set)   # never leave a thread waiting

    def _job(self, save_step=None, on_crash=None, lens_step=None):
        from rdi.reflection_job import ReflectionJob
        self.saves = []

        def default_save(result):
            self.saves.append(result)
            return {"saved": {"run_id": 7, "finding_ids": {}}}

        def default_lens(progress):
            return self.orchestrator.run_reflection("SAFE TEXT", "Español", progress=progress,
                                                    defer_report=True)

        return ReflectionJob(
            "RS-TEST01", case_text="original", reflection_lang="Español", people=None,
            lens_step=lens_step or default_lens, save_step=save_step or default_save,
            on_crash=on_crash,
        )

    def _session_from(self, job):
        from rdi.reflection_session import ReflectionSession
        snapshot = job.snapshot()
        session = ReflectionSession(snapshot["result"], [], job.case_ref, case_text=job.case_text,
                                    reflection_lang=job.reflection_lang)
        session.attach_job(job)
        return session


class JobRunsOnceTests(JobTestBase):
    def test_the_job_starts_only_once(self):
        calls = []

        def lens(progress):
            calls.append(1)
            return {"error": "x", "raw": ""}

        job = self._job(lens_step=lens)
        self.assertTrue(job.start())
        self.assertFalse(job.start())
        self.assertFalse(job.start())
        self.assertTrue(_wait_until(lambda: job.snapshot()["save_state"] == "done"))
        self.assertEqual(calls, [1])


class ClicksDuringTheReportTests(JobTestBase):
    def test_clicks_while_the_report_is_written_never_lose_it_or_pay_twice(self):
        job = self._job()
        job.start()
        # The cards are ready while the report is still being written.
        self.assertTrue(_wait_until(lambda: job.snapshot()["result"] is not None))
        session = self._session_from(job)
        self.assertTrue(session.report_pending())
        self.assertEqual(session.generated_triggers, {"client_voice", "possible_bias"})

        # Fifty page restarts (opening cards, rating, changing language...):
        # every one only looks at the job; none can start or stop anything.
        for _ in range(50):
            self.assertFalse(job.start())
            session.sync_with_job()
            job.snapshot()
        self.assertTrue(session.report_pending())

        self.report_gate.set()
        self.assertTrue(_wait_until(lambda: job.snapshot()["report_state"] == "done"))
        for _ in range(5):
            session.sync_with_job()
        self.assertFalse(session.report_pending())
        self.assertEqual(session.analysis_report, REPORT)
        # Paid once: 2 lens calls (one per lens) and ONE report call.
        self.assertEqual(self.counters.lens_calls, 2)
        self.assertEqual(self.counters.report_calls, 1)

    def test_the_report_task_does_nothing_the_second_time(self):
        self.report_gate.set()
        result = self.orchestrator.run_reflection("SAFE TEXT", "Español", defer_report=True)
        task = result.pop("report_task")
        self.assertEqual(task()["analysis_report"], REPORT)
        task()
        self.assertEqual(self.counters.report_calls, 1)

    def test_without_defer_nothing_changes(self):
        self.report_gate.set()
        result = self.orchestrator.run_reflection("SAFE TEXT", "Español")
        self.assertEqual(result["analysis_report"], REPORT)
        self.assertNotIn("report_task", result)
        self.assertNotIn("analysis_report_pending", result)


class CapacityTests(JobTestBase):
    def test_the_capacity_place_is_kept_until_the_report_has_finished(self):
        job = self._job()
        job.start()
        self.assertTrue(_wait_until(lambda: job.snapshot()["result"] is not None))
        # The report is still being written: the one place is taken.
        self.assertFalse(self.semaphore.acquire(blocking=False))
        self.report_gate.set()
        self.assertTrue(_wait_until(lambda: job.snapshot()["report_state"] == "done"))
        self.assertTrue(_wait_until(lambda: self.semaphore.acquire(blocking=False)))
        self.semaphore.release()

    def test_a_failing_report_still_frees_the_place(self):
        def broken(*a, **k):
            raise RuntimeError("report exploded")
        self.fake_report_module.generate_report = broken
        job = self._job()
        job.start()
        self.assertTrue(_wait_until(lambda: job.snapshot()["report_state"] == "failed"))
        self.assertTrue(_wait_until(lambda: self.semaphore.acquire(blocking=False)))
        self.semaphore.release()


class SaveTests(JobTestBase):
    def test_the_save_runs_once_while_the_report_is_still_being_written(self):
        job = self._job()
        job.start()
        self.assertTrue(_wait_until(lambda: job.snapshot()["save_state"] == "done"))
        self.assertEqual(job.snapshot()["report_state"], "running")
        self.assertEqual(len(self.saves), 1)
        self.assertNotIn("report_task", self.saves[0])
        session = self._session_from(job)
        outcome = session.sync_with_job()
        self.assertEqual(outcome, {"saved": {"run_id": 7, "finding_ids": {}}})
        self.assertIsNone(session.sync_with_job())     # applied once only
        self.assertFalse(session.save_pending)

    def test_leaving_before_the_report_still_saves_and_finishes_once(self):
        job = self._job()
        job.start()
        self.assertTrue(_wait_until(lambda: job.snapshot()["result"] is not None))
        # "Finish reflection": the page forgets the job and the session.
        del job
        self.report_gate.set()
        self.assertTrue(_wait_until(lambda: self.counters.report_calls == 1 and len(self.saves) == 1))
        time.sleep(0.05)
        self.assertEqual(self.counters.report_calls, 1)
        self.assertEqual(len(self.saves), 1)

    def test_nothing_is_saved_when_all_lenses_fail(self):
        from rdi import orchestrator
        with patch.object(orchestrator, "generate_companion_reflection",
                          lambda c, t, l: {"error": "bad", "raw": ""}), \
                patch.object(orchestrator.time, "sleep"):
            saved_results = []

            def save(result):
                saved_results.append(result)
                return {}
            job = self._job(save_step=save)
            job.start()
            self.assertTrue(_wait_until(lambda: job.snapshot()["save_state"] == "done"))
        self.assertIn("error", saved_results[0])
        self.assertEqual(job.snapshot()["report_state"], "none")
        self.assertEqual(self.counters.report_calls, 0)


class CrashTests(JobTestBase):
    def test_a_crash_releases_the_double_click_guard(self):
        released = []

        def lens(progress):
            raise RuntimeError("unexpected")

        job = self._job(lens_step=lens, on_crash=lambda: released.append(1))
        job.start()
        self.assertTrue(_wait_until(lambda: job.snapshot()["crash"] is not None))
        snapshot = job.snapshot()
        self.assertEqual(snapshot["crash"]["error_type"], "RuntimeError")
        self.assertEqual(snapshot["report_state"], "none")
        self.assertEqual(released, [1])
        self.assertEqual(self.saves, [])


class ReportRetryTests(JobTestBase):
    def test_a_failed_report_offers_one_retry_that_runs_in_the_background_once(self):
        self.report_outcome = {"error": "API call failed", "raw": "", "traceback": None}
        self.report_gate.set()
        job = self._job()
        job.start()
        self.assertTrue(_wait_until(lambda: job.snapshot()["report_state"] == "failed"))
        session = self._session_from(job)
        session.sync_with_job()
        self.assertTrue(session.analysis_report_failed)
        self.assertTrue(session.can_retry_analysis_report())
        self.assertEqual(self.counters.report_failures_logged, 1)

        retry_calls = []

        def retry_report(safe_text, findings, lang, labels=None, attempts=2):
            retry_calls.append(attempts)
            return {"report": REPORT}

        with patch("services.analysis_report.generate_report", retry_report):
            self.assertTrue(session.start_report_retry())
            self.assertFalse(session.start_report_retry())      # a second click
            self.assertFalse(job.start_report_retry("x", [], "Español"))
            self.assertTrue(session.report_pending())
            self.assertTrue(_wait_until(lambda: job.snapshot()["retry_state"] == "done"))
        session.sync_with_job()
        self.assertEqual(session.analysis_report, REPORT)
        self.assertFalse(session.report_pending())
        self.assertEqual(retry_calls, [1])                       # one try, once
        self.assertFalse(session.can_retry_analysis_report())


def _save_function_from_page():
    """The page's own save step (_save_after_lenses), taken from
    pages/reflection_space.py so the REAL code is tested."""
    tree = ast.parse(_read("pages", "reflection_space.py"))
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == "_save_after_lenses":
            module = ast.Module(body=[node], type_ignores=[])
            return compile(module, "reflection_space.py", "exec")
    raise AssertionError("_save_after_lenses not found in the page")


class SaveStepTests(unittest.TestCase):
    def _run_save(self, log_reflection, save_reflection_run, result=None):
        from services.reflection_timing import Stopwatch
        logged = []
        namespace = {
            "time": time,
            "timer": Stopwatch("RS-TEST01", enabled=True),
            "request_dedup": MagicMock(),
            "reflection_request_id": "abc",
            "log_reflection": log_reflection,
            "log_error": lambda **kw: logged.append(kw) or (1, 2),
            "reflection_code": "RS-TEST01",
            "user_name": "ana",
            "user_role": "Social Worker",
            "save_reflection_run": save_reflection_run,
            "reflect_lang": "Español",
            "SAVE_OBSERVATIONS": False,
            "SAVE_ORIGINAL_TEXT": True,
            "material": "Texto original",
            "text_fingerprint": lambda text: "fp",
            "reflection_records": SimpleNamespace(purge_expired_texts_if_due=lambda: False),
        }
        exec(_save_function_from_page(), namespace)
        outcome = namespace["_save_after_lenses"](result or {"raw": {}, "module_status": {}})
        return outcome, logged, namespace

    def test_a_failed_reflection_log_is_recorded_and_the_reflection_is_still_saved(self):
        def broken_log(*a, **k):
            raise RuntimeError("log table unavailable")
        saved = []

        def save(**kwargs):
            saved.append(kwargs)
            return {"run_id": 9, "finding_ids": {}}

        outcome, logged, ns = self._run_save(broken_log, save)
        self.assertEqual(len(saved), 1)                        # still saved
        self.assertEqual(outcome["saved"]["run_id"], 9)
        self.assertTrue(outcome["log_failed"])
        self.assertEqual(len(logged), 1)
        self.assertEqual(logged[0]["error_type"], "ReflectionLogFailed")
        self.assertIsNone(logged[0]["traceback_text"])
        self.assertNotIn("Texto original", str(logged[0]))      # never case text
        ns["request_dedup"].complete.assert_called_once_with("abc")

    def test_the_save_passes_exactly_what_was_saved_before(self):
        saved = []

        def save(**kwargs):
            saved.append(kwargs)
            return {"duplicate": True}

        outcome, logged, _ = self._run_save(lambda *a, **k: None, save)
        self.assertEqual(logged, [])
        self.assertTrue(outcome["saved"]["duplicate"])
        kwargs = saved[0]
        self.assertEqual(kwargs["original_text"], "Texto original")
        self.assertEqual(kwargs["text_fingerprint"], "fp")
        self.assertEqual(kwargs["findings"], [])
        self.assertEqual(kwargs["language"], "Español")
        self.assertEqual(kwargs["reflection_code"], "RS-TEST01")

    def test_a_failed_save_is_reported_not_raised(self):
        def save(**kwargs):
            raise RuntimeError("database down")
        outcome, _, _ = self._run_save(lambda *a, **k: None, save)
        self.assertTrue(outcome["save_failed"])

    def test_all_lenses_failed_saves_nothing_but_marks_the_guard_done(self):
        save = MagicMock()
        outcome, _, ns = self._run_save(lambda *a, **k: None, save, result={"error": "x", "raw": ""})
        save.assert_not_called()
        self.assertEqual(outcome, {})
        ns["request_dedup"].complete.assert_called_once_with("abc")


class LimitsAreCountedAsBeforeTests(unittest.TestCase):
    def test_the_hourly_limit_is_counted_once_at_the_click(self):
        page = _read("pages", "reflection_space.py")
        calls = [line for line in page.splitlines()
                 if "check_and_record(" in line and not line.strip().startswith("#")]
        self.assertEqual(len(calls), 1, calls)
        self.assertLess(page.index("allowed, _count = check_and_record("), page.index("job = ReflectionJob("))
        self.assertNotIn("check_and_record", _read("rdi", "reflection_job.py"))

    def test_the_page_starts_the_job_from_the_reflect_click_only(self):
        page = _read("pages", "reflection_space.py")
        self.assertEqual(page.count("job.start()"), 1)
        self.assertLess(page.index("if reflect_clicked:"), page.index("job.start()"))


if __name__ == "__main__":
    unittest.main()
