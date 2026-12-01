"""
Reflection Session
=====================

Wraps everything about an in-progress reflection session -- the result
from the orchestrator, which draft(s) it covers, submission progress, and
whether feedback is pending -- in one object.

The workspace keeps all 8 companion dimensions present, including a
short explanation when a dimension has no usable reflection. Technical
failures are retained for diagnostics, not exposed as technical details
to the practitioner.

Manual companion recovery
-------------------------
A companion that exhausted the orchestrator's existing automatic retry
mechanism is marked retryable. The workspace exposes one practitioner
retry for that companion only. That retry makes exactly one additional
API call. If it fails, the companion becomes permanently unavailable for
that session and the failure is logged as an operational issue. No
additional retry button is rendered.
"""

import streamlit as st

from rdi.companions import COMPANIONS
from rdi.reflection_objects import ReflectiveOpportunity
from rdi.companion_retry import retry_companion_once
from services.evidence import verify_quotes
from services.ai_text import as_text, as_text_list
from services.findings_store import add_finding_to_run
from config import SAVE_OBSERVATIONS
from services.db_time import get_logger

logger = get_logger(__name__)


_COVERAGE_REASON_TEXT = {
    "English": {
        "not_applicable": "The documentation did not contain enough relevant information to meaningfully explore this reflection point.",
        "unavailable": "This reflection is temporarily unavailable.",
        "manual_failed": "This reflection is currently unavailable. The issue has been recorded for review.",
        "retry": "Retry",
    },
    "Español": {
        "not_applicable": "La documentación no contenía suficiente información relevante para explorar de forma significativa este punto de reflexión.",
        "unavailable": "Esta reflexión no está disponible temporalmente.",
        "manual_failed": "Esta reflexión no está disponible actualmente. El problema ha quedado registrado para su revisión.",
        "retry": "Reintentar",
    },
    "Euskera": {
        "not_applicable": "Dokumentazioak ez zuen nahikoa informazio garrantzitsurik hausnarketa-puntu hau zentzuz lantzeko.",
        "unavailable": "Hausnarketa hau aldi baterako ez dago erabilgarri.",
        "manual_failed": "Hausnarketa hau ez dago erabilgarri une honetan. Arazoa berrikusteko erregistratu da.",
        "retry": "Berriro saiatu",
    },
}


class _RetryInvitation:
    """Iterable used by the existing tab renderer to place the retry button
    exactly where invitation questions normally appear.

    The page already iterates `opportunity.invitation` inside each horizontal
    companion tab. Keeping the control on the placeholder avoids changing the
    tab layout or creating a second global retry area.
    """

    def __init__(self, session, trigger):
        self.session = session
        self.trigger = trigger

    def __iter__(self):
        if not self.session.can_retry_companion(self.trigger):
            return iter(())

        lang = st.session_state.get("lang", "Español")
        text = _COVERAGE_REASON_TEXT.get(lang, _COVERAGE_REASON_TEXT["Español"])
        button_key = f"retry_companion_{self.trigger}"

        if st.button(text["retry"], key=button_key):
            with st.spinner(text["retry"] + "..."):
                result = retry_companion_once(
                    self.trigger,
                    self.session.safe_text,
                    getattr(self.session, "reflection_lang", None) or lang,
                )

            if result.get("success"):
                generated = result["result"]
                companion = next(c for c in COMPANIONS if c["key"] == self.trigger)
                # Plain text even if the AI sent objects (services/ai_text.py).
                observation = as_text(generated.get("observation"))
                questions = as_text_list(generated.get("questions"))
                if observation or questions:
                    # Saved-findings Stage 1: verify the proposed passages
                    # against the anonymized text, and save this finding to
                    # the run the practitioner already has (best effort --
                    # a failure to save never blocks the reflection).
                    evidence, unverified_count = verify_quotes(
                        generated.get("evidence"), self.session.safe_text,
                    )
                    replacement = ReflectiveOpportunity(
                        trigger=self.trigger,
                        context=self.session.context_summary,
                        focus=observation,
                        invitation=questions,
                        evidence=evidence,
                        unverified_quote_count=unverified_count,
                    )
                    # So a later retry of the analysis report sees it too.
                    if isinstance(getattr(self.session, "findings", None), list):
                        self.session.findings.append({
                            "module": self.trigger, "observation": observation,
                            "questions": questions, "evidence": evidence,
                        })
                    # Since 15 November 2026 the AI's observations and
                    # questions are not saved (config.SAVE_OBSERVATIONS),
                    # so a retried card is only shown, never stored.
                    if self.session.run_id and SAVE_OBSERVATIONS:
                        try:
                            replacement.finding_id = add_finding_to_run(
                                self.session.run_id,
                                {
                                    "module": self.trigger,
                                    "observation": observation,
                                    "questions": questions,
                                    "evidence": evidence,
                                    "unverified_quote_count": unverified_count,
                                },
                                self.session.run_owner,
                            )
                        except Exception:
                            logger.exception(
                                "Saving a retried finding failed (run_id=%r, module=%r)",
                                self.session.run_id, self.trigger,
                            )
                else:
                    replacement = ReflectiveOpportunity(
                        trigger=self.trigger,
                        context=self.session.context_summary,
                        focus=text["not_applicable"],
                        invitation=[],
                    )
                self.session.replace_opportunity(
                    self.trigger, replacement, generated=bool(observation or questions),
                )
            else:
                self.session.mark_manual_retry_failed(self.trigger)

            self.session.save()
            st.rerun()

        return iter(())


class ReflectionSession:
    """A single reflection session for one case: what came back from the
    orchestrator, what it was about, and whether the practitioner has
    reached the optional feedback step.

    Reflection-only redesign (see REFLECTIONS.md): `case_text` is the
    text written, pasted or uploaded on the spot. It is kept ONLY here,
    in the browser session, so the practitioner can look back at it while
    reflecting -- it is never stored and disappears when the session is
    cleared. `reflected_drafts` remains for backward compatibility (an
    empty list in the new flow); `case_ref` holds the reflection code."""

    _SESSION_KEY = "reflection_session"

    def __init__(self, result, reflected_drafts, case_ref, context_summary="",
                 case_text="", case_tags=None, note_type="", previous_code="",
                 reflection_lang=None):
        self.error = result.get("error")
        self.error_raw = result.get("raw") if self.error else None
        self.issue_id = result.get("issue_id") if self.error else None
        self.error_id = result.get("error_id") if self.error else None
        self.friendly_message = result.get("friendly_message") if self.error else None
        self.opportunities = result.get("opportunities", [])
        self.raw = result.get("raw")

        # Keep true technical failure information for diagnostics, while the
        # practitioner-facing UI remains neutral and dimension-specific.
        self.generation_failed_count = result.get("failed_count", 0)
        self.failed_count = 0
        self.failed_labels = result.get("failed_labels", [])
        self.safe_text = result.get("safe_text", "")

        # November 2026: the analysis report (None if it failed or was not
        # made), and the lens results it was built from, so it can be
        # retried once. Shown, never saved.
        self.analysis_report = result.get("analysis_report")
        self.analysis_report_failed = bool(result.get("analysis_report_failed"))
        self.analysis_report_retried = False
        # 29 November 2026 (Batch 2): the cards are shown first and the
        # report follows from the background job (rdi/reflection_job.py).
        # While it is being written, analysis_report_pending is True.
        self.analysis_report_pending = bool(result.get("analysis_report_pending"))
        # The background job this reflection came from (None for a
        # reflection made the old way), and whether its save has finished.
        self.job = None
        self.save_pending = False
        self._save_outcome_taken = False
        self._retry_outcome_taken = False
        self.findings = list(result.get("findings") or [])
        # Which number each person has in this text (anonymizer.
        # PersonNumbers): holds real names, so it lives only here, in the
        # browser session, and is never saved or sent. The chat uses it so
        # the same person keeps the same number.
        self.people = None

        # These sets define the manual-retry state machine for this session:
        # retryable -> one manual attempt -> either success or permanent
        # unavailable. A failed manual attempt is never retryable again.
        self.retryable_triggers = set()
        self.manual_retry_failed = set()

        generated_by_trigger = {o.trigger: o for o in self.opportunities}
        # November 2026 card view: which dimensions actually produced a
        # reflection (green dot). The others are either "nothing notable"
        # (grey) or "temporarily unavailable" (amber, retryable).
        self.generated_triggers = set(generated_by_trigger)
        failed_label_set = set(self.failed_labels)
        ordered_opportunities = []
        lang = st.session_state.get("lang", "Español")
        reason_text = _COVERAGE_REASON_TEXT.get(lang, _COVERAGE_REASON_TEXT["Español"])

        for companion in COMPANIONS:
            key = companion["key"]
            opportunity = generated_by_trigger.get(key)
            if opportunity is not None:
                ordered_opportunities.append(opportunity)
                continue

            if companion["label"] in failed_label_set:
                reason = reason_text["unavailable"]
                invitation = _RetryInvitation(self, key)
                self.retryable_triggers.add(key)
            else:
                reason = reason_text["not_applicable"]
                invitation = []

            placeholder = ReflectiveOpportunity(
                trigger=key,
                context=companion.get("focus", ""),
                focus=reason,
                invitation=invitation,
            )
            ordered_opportunities.append(placeholder)

        self.opportunities = ordered_opportunities
        self.reflected_drafts = reflected_drafts or []
        self.case_ref = case_ref
        self.case_text = case_text or ""
        self.case_tags = list(case_tags or [])
        self.note_type = note_type or ""
        self.previous_code = previous_code or ""
        # November 2026 simplified screen: the practitioner chooses the
        # language of the REFLECTION on the screen itself, independently
        # of the menus' language. Follow-up conversations and the manual
        # companion retry use this same language. Falls back to the app
        # language for sessions created without one.
        self.reflection_lang = reflection_lang or st.session_state.get("lang", "Español")
        self.context_summary = context_summary
        self.submitted_ids = set()
        self.awaiting_feedback = False

        # Saved-findings Stage 1: set by attach_saved_findings() once the
        # reflection has been written to the database. run_id stays None
        # if saving failed, in which case the workspace works exactly as
        # before but offers no saved notes.
        self.run_id = None
        self.run_owner = ""
        self.findings_save_failed = False
        # 24 November 2026: True when the same text (ignoring spacing and
        # capitals) was already saved, by anyone, so no second copy was
        # kept (services/text_fingerprint.py). The reflection itself is
        # complete as usual; only the saving was skipped.
        self.duplicate_not_saved = False
        # December 2026: the cards opened in this reflection (see
        # mark_viewed). A new reflection starts with none.
        self.viewed_triggers = set()

    def has_error(self):
        return self.error is not None

    def attach_saved_findings(self, run_id, finding_ids, owner):
        """Record that this reflection was saved as run `run_id`, and
        link each observation to its saved record (`finding_ids` is
        {trigger: finding_id}) so the professional's notes have
        somewhere to attach. `owner` is who ran it."""
        self.run_id = run_id
        self.run_owner = owner
        for opportunity in self.opportunities:
            opportunity.finding_id = finding_ids.get(opportunity.trigger)

    def can_retry_companion(self, trigger):
        return trigger in self.retryable_triggers and trigger not in self.manual_retry_failed

    def replace_opportunity(self, trigger, replacement, generated=False):
        """Swap in the result of a manual retry. `generated` is True when
        the retry produced a real reflection (observation or questions)."""
        if generated:
            self.generated_triggers.add(trigger)
        else:
            self.generated_triggers.discard(trigger)
        self.opportunities = [
            replacement if opportunity.trigger == trigger else opportunity
            for opportunity in self.opportunities
        ]
        self.retryable_triggers.discard(trigger)
        self.manual_retry_failed.discard(trigger)

    def mark_manual_retry_failed(self, trigger):
        self.retryable_triggers.discard(trigger)
        self.manual_retry_failed.add(trigger)
        lang = st.session_state.get("lang", "Español")
        text = _COVERAGE_REASON_TEXT.get(lang, _COVERAGE_REASON_TEXT["Español"])
        opportunity = self.get_opportunity(trigger)
        if opportunity is not None:
            opportunity.focus = text["manual_failed"]
            opportunity.invitation = []

    def mark_submitted(self, draft_id):
        self.submitted_ids.add(draft_id)

    def is_submitted(self, draft_id):
        return draft_id in self.submitted_ids

    def all_batch_submitted(self):
        batch_ids = {d[0] for d in self.reflected_drafts}
        return self.submitted_ids >= batch_ids

    def draft_ids(self):
        return [d[0] for d in self.reflected_drafts]

    def get_opportunity(self, trigger):
        for opportunity in self.opportunities:
            if opportunity.trigger == trigger:
                return opportunity
        return None

    # Card status (November 2026): "finding" (green), "none" (grey) or
    # "unavailable" (amber). See pages/reflection_space.py.
    STATUS_FINDING = "finding"
    STATUS_NONE = "none"
    STATUS_UNAVAILABLE = "unavailable"

    def status_of(self, trigger):
        if trigger in self.retryable_triggers or trigger in self.manual_retry_failed:
            return self.STATUS_UNAVAILABLE
        generated = getattr(self, "generated_triggers", None)
        if generated is None:
            # A session created before this version: fall back to whether
            # there is anything to show.
            opportunity = self.get_opportunity(trigger)
            known_placeholders = {t["not_applicable"] for t in _COVERAGE_REASON_TEXT.values()}
            return (
                self.STATUS_FINDING
                if opportunity is not None and opportunity.focus not in known_placeholders
                else self.STATUS_NONE
            )
        return self.STATUS_FINDING if trigger in generated else self.STATUS_NONE

    def can_retry_analysis_report(self):
        return (getattr(self, "analysis_report", None) is None
                and getattr(self, "analysis_report_failed", False)
                and not getattr(self, "analysis_report_retried", False)
                and not self.report_pending())

    # -----------------------------------------------------------------
    # Background job (29 November 2026, Batch 2 -- rdi/reflection_job.py)
    # -----------------------------------------------------------------
    def report_pending(self):
        """True while the analysis report (or its one retry) is still
        being written in the background."""
        return bool(getattr(self, "analysis_report_pending", False))

    def needs_live_refresh(self):
        """True only while something is still being worked on in the
        background: the report (or its one retry) or the save. The screen
        refreshes itself only while this is True; as soon as everything has
        finished or failed, the automatic checks stop completely
        (30 November 2026)."""
        return self.report_pending() or bool(getattr(self, "save_pending", False))

    def attach_job(self, job):
        """Follow the background job this reflection came from: its report
        and its save arrive later."""
        self.job = job
        self.save_pending = True
        self._save_outcome_taken = False

    def sync_with_job(self):
        """Pick up whatever the background job has finished since the last
        look. Only reads the job's memory -- no database call, no AI call.
        Returns the save outcome the FIRST time it is available (the page
        applies it), otherwise None."""
        job = getattr(self, "job", None)
        if job is None:
            return None
        from rdi.reflection_job import DONE, FAILED, NONE
        snapshot = job.snapshot()

        if self.report_pending():
            if getattr(self, "analysis_report_retried", False):
                if snapshot["retry_state"] == DONE and snapshot["retry_report"]:
                    self.analysis_report = snapshot["retry_report"]
                    self.analysis_report_failed = False
                    self.analysis_report_pending = False
                elif snapshot["retry_state"] == FAILED:
                    self.analysis_report_failed = True
                    self.analysis_report_pending = False
            elif snapshot["report_state"] == DONE and snapshot["report"]:
                self.analysis_report = snapshot["report"]
                self.analysis_report_failed = False
                self.analysis_report_pending = False
            elif snapshot["report_state"] in (FAILED, NONE):
                self.analysis_report_failed = snapshot["report_state"] == FAILED
                self.analysis_report_pending = False

        if snapshot["save_state"] in (DONE, NONE) and not getattr(self, "_save_outcome_taken", False):
            self._save_outcome_taken = True
            self.save_pending = False
            return snapshot["save_outcome"] or {}
        return None

    def start_report_retry(self):
        """The practitioner's single report retry, run in the background so
        a click can never interrupt it or start it twice. Returns True if
        it was started."""
        job = getattr(self, "job", None)
        if job is None or not self.can_retry_analysis_report():
            return False
        lang = getattr(self, "reflection_lang", None) or st.session_state.get("lang", "Español")
        self.analysis_report_retried = True
        if job.start_report_retry(self.safe_text, getattr(self, "findings", []), lang):
            self.analysis_report_pending = True
            return True
        return False

    def retry_analysis_report(self):
        """One practitioner retry of the analysis report (one call, up to
        one attempt). Returns True if it worked."""
        from services import analysis_report
        self.analysis_report_retried = True
        lang = getattr(self, "reflection_lang", None) or st.session_state.get("lang", "Español")
        outcome = analysis_report.generate_report(
            self.safe_text, getattr(self, "findings", []), lang,
            labels={c["key"]: c["label"] for c in COMPANIONS}, attempts=1,
        )
        if outcome.get("report"):
            self.analysis_report = outcome["report"]
            self.analysis_report_failed = False
            return True
        analysis_report.log_report_failure(outcome, lang, manual=True)
        return False

    def all_typed_quotes(self):
        """Every typed, verified quote shown in this reflection (lens cards
        and report), each passage with its one agreed type
        (services/quote_types.py). Made for the highlighted text, which was
        removed from the results screen on 1 December 2026."""
        from services.analysis_report import all_quotes
        from rdi.conversation_builder import build_conversation
        lens = [{"evidence": getattr(o, "evidence", None) or []}
                for o in build_conversation(self.opportunities)]
        return all_quotes(lens, getattr(self, "analysis_report", None),
                          text=getattr(self, "safe_text", "") or "")

    def agreed_evidence(self):
        """({trigger: evidence}, analysis report) in which every quote of
        the same passage has the same type -- what the cards, the report
        and the download show (26 November 2026,
        services/quote_types.py). Works for a reflection opened before
        this version too."""
        from services.quote_types import agree_types
        from rdi.conversation_builder import build_conversation
        ordered = build_conversation(self.opportunities)
        lenses, report = agree_types(
            getattr(self, "safe_text", "") or "",
            [getattr(o, "evidence", None) or [] for o in ordered],
            getattr(self, "analysis_report", None),
        )
        return {o.trigger: ev for o, ev in zip(ordered, lenses)}, report

    def explored_count(self):
        """Cards whose companion chat was opened ("explored"). Kept as it
        was; since December 2026 the screen counts VIEWED cards instead."""
        return sum(1 for o in self.opportunities if o.explored)

    # -----------------------------------------------------------------
    # Viewed cards (December 2026, one lens at a time). Separate from
    # "explored" (= the companion chat was opened), which is kept as it
    # was. Belongs to this reflection only, so a new reflection starts
    # with none viewed; kept here rather than on the card so a retried
    # card keeps its mark. Memory only -- never saved.
    # -----------------------------------------------------------------
    def _viewed(self):
        viewed = getattr(self, "viewed_triggers", None)
        if viewed is None:
            # A reflection opened before this version.
            viewed = set()
            self.viewed_triggers = viewed
        return viewed

    def mark_viewed(self, trigger):
        self._viewed().add(trigger)

    def is_viewed(self, trigger):
        return trigger in self._viewed()

    def viewed_count(self):
        triggers = {o.trigger for o in self.opportunities}
        return len(self._viewed() & triggers)

    def save(self):
        st.session_state[self._SESSION_KEY] = self
        return self

    @classmethod
    def get_active(cls):
        return st.session_state.get(cls._SESSION_KEY)

    @classmethod
    def clear(cls):
        st.session_state.pop(cls._SESSION_KEY, None)
