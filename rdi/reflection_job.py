"""
Reflection background job (29 November 2026, Batch 2)
=====================================================

Why this exists
---------------
In Streamlit, every click restarts the page, and work done BY THE PAGE can
be stopped half-way. Before Batch 2 the eight lenses, the analysis report
and the save all ran inside the page, behind one spinner, so the 8 cards
had to wait for everything (about 18 s), and a click at the wrong moment
could throw away work that had already been paid for.

Now the page only starts this job (once, from the Reflect click) and then
DISPLAYS whatever the job has finished:

  1. the eight lenses (rdi/orchestrator.py: run_reflection with
     defer_report=True), with a live progress count;
  2. as soon as they are done, at the same time:
       - the save (the page's own save step: double-click guard marked
         done, reflection log, reflection record with the duplicate-text
         check, the once-a-day clean-up), and
       - the analysis report (report_task from the orchestrator, which
         keeps the concurrency slot until the report has finished).

A click restarts the PAGE, never the job: the job runs in its own thread
and keeps its results here until the page picks them up. It is started
once; the report is written once (report_task does nothing on a second
call) and the practitioner's single report retry is started once. So
nothing is lost, stopped half-way or paid twice because of a click.

Rules kept
----------
- The job never draws anything on the screen (Streamlit does not allow
  that from another thread). The page reads snapshot() and draws.
- It holds the case text and the person numbers in MEMORY only, exactly
  like the ReflectionSession did before; nothing new is saved.
- The AI only ever receives the anonymised text: the page anonymises
  before creating the job, and the job is given only that text to send.
- If the lens step crashes unexpectedly, the page's on_crash function
  releases the double-click guard (so the person can try again) and the
  page shows the numbered "Something went wrong" screen.
"""

import threading
import traceback

from rdi.companions import COMPANIONS
from services.db_time import get_logger

logger = get_logger(__name__)

# What the job is doing (for the live progress panel).
STAGE_STARTING = "starting"
STAGE_WAITING_FOR_PLACE = "waiting_for_place"
STAGE_LENSES = "lenses"
STAGE_LENSES_DONE = "lenses_done"

# Report and save states.
WAITING = "waiting"
RUNNING = "running"
DONE = "done"
FAILED = "failed"
NONE = "none"          # not needed (e.g. all lenses failed)


class ReflectionJob:
    """One reflection's background work. Thread-safe: every change and
    every snapshot happens under one lock."""

    _SESSION_KEY = "_rs_reflection_job"

    def __init__(self, case_ref, case_text, reflection_lang, people, lens_step, save_step,
                 on_crash=None):
        # Memory only (never saved by this module).
        self.case_ref = case_ref
        self.case_text = case_text
        self.reflection_lang = reflection_lang
        self.people = people

        self._lens_step = lens_step
        self._save_step = save_step
        self._on_crash = on_crash

        self._lock = threading.Lock()
        self._started = False
        self._retry_started = False

        self._stage = STAGE_STARTING
        self._lenses_done = 0
        self._lenses_total = len(COMPANIONS)
        self._result = None
        self._crash = None
        self._report_state = WAITING
        self._report = None
        self._save_state = WAITING
        self._save_outcome = None
        self._retry_state = None
        self._retry_report = None

    # ------------------------------------------------------------------
    # Starting (once)
    # ------------------------------------------------------------------
    def start(self):
        """Start the job in its own thread. Only the first call does
        anything; returns True if this call started it."""
        with self._lock:
            if self._started:
                return False
            self._started = True
        thread = threading.Thread(target=self._run, name="reflection-job", daemon=True)
        thread.start()
        return True

    @property
    def started(self):
        with self._lock:
            return self._started

    # ------------------------------------------------------------------
    # Progress (called by the orchestrator, from the job's threads)
    # ------------------------------------------------------------------
    def _progress(self, event, **data):
        with self._lock:
            if event == "waiting_for_place":
                self._stage = STAGE_WAITING_FOR_PLACE
            elif event == "lenses_started":
                self._stage = STAGE_LENSES
                self._lenses_total = int(data.get("total") or self._lenses_total)
            elif event == "lens_done":
                self._stage = STAGE_LENSES
                self._lenses_done = int(data.get("done") or 0)
                self._lenses_total = int(data.get("total") or self._lenses_total)
            elif event == "lenses_done":
                self._stage = STAGE_LENSES_DONE
                self._lenses_done = self._lenses_total
            elif event == "report_started":
                self._report_state = RUNNING

    # ------------------------------------------------------------------
    # The work
    # ------------------------------------------------------------------
    def _run(self):
        try:
            result = self._lens_step(self._progress)
        except BaseException as exc:   # never leave the screen waiting forever
            with self._lock:
                self._crash = {
                    "error_type": type(exc).__name__,
                    "traceback": traceback.format_exc(),
                }
                self._report_state = NONE
                self._save_state = NONE
                self._stage = STAGE_LENSES_DONE
            if self._on_crash is not None:
                try:
                    self._on_crash()
                except Exception:
                    logger.warning("reflection_job: on_crash failed", exc_info=True)
            return

        report_task = None
        if isinstance(result, dict):
            report_task = result.pop("report_task", None)
        with self._lock:
            self._result = result
            self._stage = STAGE_LENSES_DONE
            self._lenses_done = self._lenses_total
            self._report_state = RUNNING if report_task is not None else NONE
            self._save_state = RUNNING

        saver = threading.Thread(target=self._run_save, args=(result,),
                                 name="reflection-job-save", daemon=True)
        saver.start()
        if report_task is not None:
            self._run_report(report_task)

    def _run_save(self, result):
        try:
            outcome = self._save_step(result) or {}
        except Exception:
            logger.warning("reflection_job: the save step failed", exc_info=True)
            outcome = {"save_failed": True}
        with self._lock:
            self._save_outcome = outcome
            self._save_state = DONE

    def _run_report(self, report_task):
        try:
            outcome = report_task() or {}
        except Exception:
            logger.warning("reflection_job: the report step failed", exc_info=True)
            outcome = {"analysis_report": None, "analysis_report_failed": True}
        report = outcome.get("analysis_report")
        with self._lock:
            self._report = report
            self._report_state = DONE if report else FAILED

    # ------------------------------------------------------------------
    # The practitioner's single report retry (also in the background)
    # ------------------------------------------------------------------
    def start_report_retry(self, safe_text, findings, lang):
        """One more attempt at the report (one try), in its own thread.
        Only the first call does anything; returns True if it started."""
        with self._lock:
            if self._retry_started:
                return False
            self._retry_started = True
            self._retry_state = RUNNING
        thread = threading.Thread(target=self._run_retry, args=(safe_text, list(findings or []), lang),
                                  name="reflection-job-report-retry", daemon=True)
        thread.start()
        return True

    def _run_retry(self, safe_text, findings, lang):
        report = None
        try:
            from services import analysis_report
            outcome = analysis_report.generate_report(
                safe_text, findings, lang,
                labels={c["key"]: c["label"] for c in COMPANIONS}, attempts=1,
            )
            report = outcome.get("report")
            if not report:
                analysis_report.log_report_failure(outcome, lang, manual=True)
        except Exception:
            logger.warning("reflection_job: the report retry failed", exc_info=True)
        with self._lock:
            self._retry_report = report
            self._retry_state = DONE if report else FAILED

    # ------------------------------------------------------------------
    # Reading (from the page)
    # ------------------------------------------------------------------
    def snapshot(self):
        """Everything the page needs, read in one go under the lock."""
        with self._lock:
            return {
                "stage": self._stage,
                "lenses_done": self._lenses_done,
                "lenses_total": self._lenses_total,
                "result": self._result,
                "crash": self._crash,
                "report_state": self._report_state,
                "report": self._report,
                "save_state": self._save_state,
                "save_outcome": self._save_outcome,
                "retry_state": self._retry_state,
                "retry_report": self._retry_report,
            }

    # ------------------------------------------------------------------
    # Where the page keeps it (this browser session only)
    # ------------------------------------------------------------------
    def save(self):
        import streamlit as st
        st.session_state[self._SESSION_KEY] = self
        return self

    @classmethod
    def get_active(cls):
        import streamlit as st
        return st.session_state.get(cls._SESSION_KEY)

    @classmethod
    def clear(cls):
        import streamlit as st
        st.session_state.pop(cls._SESSION_KEY, None)


def progress_line(snapshot, T):
    """The live progress line, e.g. "Text anonymised ✓ · Analysing (5 of 8
    lenses) · Analysis report: waiting", in the language of the menus.
    Every word comes from the translation files (services/locales/)."""
    parts = [T["rs_progress_anonymised"]]
    stage = snapshot.get("stage")
    if stage == STAGE_WAITING_FOR_PLACE:
        parts.append(T["rs_progress_waiting_place"])
    elif stage == STAGE_LENSES_DONE or snapshot.get("result") is not None:
        parts.append(T["rs_progress_lenses_done"])
    else:
        parts.append(T["rs_progress_lenses"].format(
            done=snapshot.get("lenses_done", 0), total=snapshot.get("lenses_total", len(COMPANIONS))))
    if stage == STAGE_LENSES_DONE or snapshot.get("result") is not None:
        parts.append(T["rs_progress_report_writing"])
    else:
        parts.append(T["rs_progress_report_waiting"])
    return " · ".join(parts)
