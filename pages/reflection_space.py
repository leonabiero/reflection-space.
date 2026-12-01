import time

import streamlit as st
import streamlit.components.v1 as components

# 27 November 2026 (Batch 1 measurement): when this run of the page
# started, for the Reflect step timings (services/reflection_timing.py).
_PAGE_STARTED = time.monotonic()

from services.reflection_log import log_reflection
from services.findings_store import save_reflection_run, get_feedback_for_findings
from datetime import date
from services.findings_ui import render_evidence, render_notes_form, md_escape
from services.highlight import plain_text_html, quote_html, type_badge_html
from services.analysis_report import area_text, questions_to_show, report_items
from services.reflection_report_html import build_reflection_report_html
from services.ai_text import as_text, as_text_items, as_text_list
from services.reflection_service import continue_companion_conversation
from services.exploration_log import log_exploration
from services.language import init_language, LANGUAGE_ORDER
from navigation.router import render_nav
from services.identity import init_identity, render_identity_footer, require_work_mode
from services.rag_logging import rag_log
from services.rate_limiter import check_and_record, DEFAULT_MAX_PER_HOUR
from services import request_dedup
from services import document_import
from services import reflection_records
from services.text_fingerprint import text_fingerprint
from config import (
    REQUEST_DEDUP_TTL_MINUTES, SAVE_ORIGINAL_TEXT, ORIGINAL_TEXT_RETENTION_MONTHS,
    SAVE_OBSERVATIONS,
)
from rdi.orchestrator import run_reflection
from services.anonymizer import anonymize, PersonNumbers
from services.error_log import error_boundary, render_application_error_screen, log_error
from rdi.conversation_builder import build_conversation, neighbours
from rdi.reflection_context import ReflectionContext
from rdi.reflection_session import ReflectionSession
from rdi.reflection_job import ReflectionJob, progress_line
from rdi.companions import COMPANIONS
from services.reflection_timing import Stopwatch

# =====================================================================
# Reflection Space -- write, choose a language, press Reflect
# =====================================================================
#
# Simplified practitioner screen (November 2026, agreed with the EDE
# team -- see REFLECTIONS.md). Practitioners give NO metadata: no
# reference, no type of text, no case themes, no earlier-reflection code.
#
#   1. Let's reflect   -- write, paste and/or upload the text, choose the
#                         language of the reflection, press Reflect.
#                         (If there is typed text AND a document, the
#                         practitioner is asked which one to use.)
#   2. Automatically   -- the text is anonymised HERE, before anything
#                         else happens. If that fails, nothing is sent to
#                         any AI and the text stays on screen. Only the
#                         anonymised text is passed to the existing
#                         8-companion reflection (rdi/orchestrator.py).
#   3. Professional    -- the eight reflective dimensions, exactly as
#      reflection         before (tabs, conversations, private notes),
#                         plus a collapsed "View anonymised text" preview
#                         showing exactly what the AI received.
#
# What is saved (15 November 2026, product owner's decision -- see
# PATTERNS.md and REFLECTIONS.md):
#   - the reflection record itself (neutral code, date, language, the
#     ORIGINAL text agreed with EDE) -- services/findings_store.py. The
#     original text is also what Pattern Review reads (anonymised again
#     before the AI sees it); no separate copy is saved;
#   - NOT the AI's observations and questions (config.SAVE_OBSERVATIONS):
#     they are shown to the professional and then forgotten.
# The screen's copy of the case text exists only in this browser session
# (ReflectionSession) and is cleared when the professional finishes,
# starts again or logs out.
#
# The earlier-reflections step (rdi/reflection_context.py,
# reflection_records.find_similar_reflections) is no longer shown: it
# matched on case themes / earlier codes, which practitioners no longer
# give. The services are kept intact so it can be brought back.
# =====================================================================

T = init_language()
# 29 November 2026 (Batch 2): how long the sign-in check (including the
# "still active" mark in the database) takes on this run, so the Reflect
# timings show it as its own step ("page_sign_in").
_SIGN_IN_STARTED = time.monotonic()
user_name, user_role = init_identity(T)
_SIGN_IN_MS = (time.monotonic() - _SIGN_IN_STARTED) * 1000
require_work_mode(T, "Practitioner")
render_nav(T, page_name="reflection_space")
render_identity_footer(T)

with error_boundary(
    "reflection_space", T=T, user_name=user_name, user_role=user_role,
):

    # (Each stage below sets its own heading -- "Let's reflect." on the
    # form, "Reflection Space" on the results -- so there is no shared
    # page title here; it used to appear twice on the results.)

    # trigger -> companion dict, so the workspace can look up label/focus
    # when continuing a conversation, without re-deriving it from the
    # opportunity's stored observation text.
    COMPANIONS_BY_KEY = {c["key"]: c for c in COMPANIONS}

    # Card dots (November 2026): what each companion produced. The same
    # meaning is also given in words (tooltip and key under the cards).
    CARD_DOT_COLOURS = {
        ReflectionSession.STATUS_FINDING: "#639922",      # green
        ReflectionSession.STATUS_NONE: "#B4B2A9",         # grey
        ReflectionSession.STATUS_UNAVAILABLE: "#EF9F27",  # amber
    }
    CARD_DOT_SYMBOLS = {
        ReflectionSession.STATUS_FINDING: "🟢",
        ReflectionSession.STATUS_NONE: "⚪",
        ReflectionSession.STATUS_UNAVAILABLE: "🟠",
    }

    # Small emoji used purely to make each reflective dimension visually
    # distinct on the Reflection Dashboard tabs (UX Priority 2). Cosmetic
    # only -- does not affect which companions run or what they return.
    TRIGGER_ICONS = {
        "client_voice": "🗣️",
        "observation_vs_interpretation": "🔍",
        "labels_and_language": "🏷️",
        "possible_bias": "⚖️",
        "evidence_for_decisions": "📋",
        "missing_information": "❔",
        "strengths_and_deficits": "🌱",
        "continuity": "🔗",
    }

    # Widget keys of the "Your case" form. They carry a nonce so the whole
    # form can be emptied in one go after a reflection is finished.
    FORM_NONCE_KEY = "rs_form_nonce"
    NEW_CODE_KEY = "rs_new_code"
    PREFILL_KEY = "rs_prefill"
    FLASH_KEY = "rs_flash"
    GENERATING_KEY = "_generating_reflection"
    # Batch 1 measurement (27 November 2026): the Stopwatch of the
    # reflection just made, kept until the results have been drawn.
    TIMING_KEY = "_rs_reflection_timing"
    # Batch 2 (29 November 2026): how often the self-refreshing parts of
    # the screen look at the background job again. These refreshes run
    # ONLY those parts (Streamlit "fragments"), never the whole page: no
    # sign-in check, no menu, no database call (see tests/
    # test_live_area_refresh.py).
    PROGRESS_REFRESH_SECONDS = 1
    REPORT_REFRESH_SECONDS = 2
    # 30 November 2026: while something is still pending, the page shows
    # its own "working" message, so Streamlit's running sign (top right,
    # with "Stop") would only blink at every automatic check. This rule
    # hides it ONLY on page runs where something is pending; once
    # everything has finished, the page is reloaded without it and the
    # sign behaves normally again. (If a future Streamlit renames the sign,
    # the rule simply does nothing.)
    HIDE_RUNNING_SIGN_CSS = "<style>div[data-testid='stStatusWidget']{visibility:hidden;}</style>"

    def _hide_running_sign():
        st.markdown(HIDE_RUNNING_SIGN_CSS, unsafe_allow_html=True)

    def _finish_timing():
        """At the end of drawing the results: the first time, record
        "first results visible" (from Reflect being handled until the 8
        cards were drawn) and "drawing the results"; then, once the report
        is no longer pending, the last steps and the save. Times and a
        reflection code only (services/reflection_timing.py). Never
        breaks the page."""
        try:
            timer = st.session_state.get(TIMING_KEY)
            if timer is None:
                return
            if not timer.marks.get("drawn"):
                timer.marks["drawn"] = True
                timer.record_since("results_drawn", _PAGE_STARTED)
                clicked = timer.marks.get("click")
                if clicked is not None:
                    timer.record_since("first_results_visible", clicked)
            _record_report_timing()
        except Exception:
            pass

    def _record_report_timing():
        """Once the report has arrived (or failed), record "report visible"
        and "total" and save the timings, once. Called from the
        self-refreshing report area too. Never breaks the page."""
        try:
            timer = st.session_state.get(TIMING_KEY)
            if timer is None or not timer.marks.get("drawn"):
                return
            session = ReflectionSession.get_active()
            has_error = session is not None and session.has_error()
            if session is not None and not has_error and session.report_pending():
                return
            st.session_state.pop(TIMING_KEY, None)
            clicked = timer.marks.get("click")
            if clicked is not None:
                if session is not None and not has_error:
                    timer.record("report_visible", (time.monotonic() - clicked) * 1000)
                timer.record("total", (time.monotonic() - clicked) * 1000)
            timer.save()
        except Exception:
            pass

    def _save_timing_now():
        """Leaving before the report arrived (Finish, start again): save
        whatever was measured. Never breaks the page."""
        try:
            timer = st.session_state.pop(TIMING_KEY, None)
            if timer is not None:
                timer.save()
        except Exception:
            pass

    def _form_key(name):
        return f"rs_{name}_{st.session_state.get(FORM_NONCE_KEY, 0)}"

    def _language_name(lang_key):
        """Display name of a reflection language (Español / Euskara /
        English). The internal keys are the app's existing language keys
        (services/language.py: LANGUAGE_ORDER)."""
        return T["rs_language_names"].get(lang_key, lang_key)


    # ---------------------------------------------------------------------
    # Session-state hygiene
    # ---------------------------------------------------------------------
    # Several widgets on this page use keys that are scoped only to an
    # earlier reflection's id or a dimension "trigger" (e.g. "ctx_sim_42",
    # "workspace_open_client_voice"). Both can legitimately repeat across
    # DIFFERENT reflection sessions, and Streamlit keeps a widget's value
    # for as long as its key exists -- so without an explicit reset, a
    # checkbox unticked (or a dimension expanded) in one reflection would
    # silently carry into a later, unrelated one. This removes every
    # session_state key starting with one of the given prefixes, so each
    # new reflection starts from a clean slate.
    def _reset_ephemeral_widget_state(prefixes):
        for key in list(st.session_state.keys()):
            if any(key.startswith(prefix) for prefix in prefixes):
                del st.session_state[key]


    # ---------------------------------------------------------------------
    # One lens at a time (December 2026, testers' feedback)
    # ---------------------------------------------------------------------
    # The results show EITHER the grid of eight cards (with the report --
    # its download inside it -- and Finish underneath) OR one card on its own, with
    # "Back to all lenses" and "Previous / Next lens". Which one is shown
    # is only a choice of what to draw: the results, the report (still
    # prepared in the background job) and the chat messages live in the
    # reflection's memory, so switching never runs the AI again.
    #
    # The open card's key starts with "workspace_open_" so it is cleared
    # with the rest of the per-reflection state (a new reflection opens on
    # the grid).
    FOCUS_KEY = "workspace_open_card"
    # Set after Back / opening a card / Previous / Next: on that page run
    # the window is scrolled to the top of the cards (Streamlit otherwise
    # keeps the old scroll position, e.g. the bottom of a long card).
    SCROLL_KEY = "_rs_scroll_to_lenses"
    LENSES_ANCHOR = "rs-lenses"

    def _request_scroll():
        st.session_state[SCROLL_KEY] = st.session_state.get("_rs_scroll_nonce", 0) + 1
        st.session_state["_rs_scroll_nonce"] = st.session_state[SCROLL_KEY]

    def _open_lens(trigger):
        """Show one card on its own and record it as viewed in this
        reflection (from the grid, or via Previous / Next)."""
        st.session_state[FOCUS_KEY] = trigger
        session = ReflectionSession.get_active()
        if session is not None:
            session.mark_viewed(trigger)
            session.save()
        _request_scroll()

    def _back_to_lenses():
        st.session_state[FOCUS_KEY] = None
        _request_scroll()

    def _keep_chat_draft(input_key, draft_key):
        """Copy what is typed in a card's chat box to a draft that survives
        the box being off screen (see the chat box below)."""
        st.session_state[draft_key] = st.session_state.get(input_key, "")

    def _scroll_to_lenses_if_asked():
        """After a switch, scroll the window to the top of the cards. Uses
        Streamlit's own built-in HTML piece (as services/language.py
        does); no outside service. If the browser does not allow it,
        nothing happens and nothing breaks."""
        nonce = st.session_state.pop(SCROLL_KEY, None)
        if nonce is None:
            return
        # The number makes each request a new piece, so it always runs.
        components.html(
            "<script>/* rs-scroll " + str(int(nonce)) + " */"
            "(function(){var tries=0;function go(){try{"
            "var el=window.parent.document.getElementById('" + LENSES_ANCHOR + "');"
            "if(el){el.scrollIntoView({block:'start'});}"
            "else if(tries++<20){setTimeout(go,50);}"
            "}catch(e){}}setTimeout(go,60);})();</script>",
            height=0,
        )

    def _clear_all():
        """Leaving the reflection flow entirely, whatever stage it was at.

        Before the session (and its in-memory conversations AND the case
        text) is discarded, log which themes were actually explored and
        how many turns each ran to (services.exploration_log). No
        conversation text and no case text is persisted -- only the fact
        that this theme was explored, by whom, on which reflection code.
        """
        session = ReflectionSession.get_active()
        if session is not None:
            for opportunity in session.opportunities:
                turn_count = sum(1 for turn in opportunity.conversation if turn.get("role") == "professional")
                if turn_count > 0:
                    log_exploration(
                        session.case_ref, opportunity.trigger, turn_count,
                        user_name, user_role,
                    )

        ReflectionContext.clear()
        ReflectionSession.clear()
        st.session_state.pop("_finding_feedback_cache", None)

        _reset_ephemeral_widget_state([
            "ctx_sim_", "workspace_open_", "convo_input_", "convo_error_",
            "convo_draft_", "rs_info_show_",
        ])


    def _start_fresh(flash=None):
        """Forget everything about the current reflection -- including the
        case text -- and present an empty "Your case" form with a new
        reflection code."""
        _save_timing_now()
        _clear_all()
        # Batch 2: forget the background job too. If it is still writing
        # the report, it finishes once on its own and its result is simply
        # dropped -- it is never started or paid again. The save never
        # depended on the screen.
        ReflectionJob.clear()
        st.session_state.pop(NEW_CODE_KEY, None)
        st.session_state.pop(PREFILL_KEY, None)
        st.session_state[FORM_NONCE_KEY] = st.session_state.get(FORM_NONCE_KEY, 0) + 1
        if flash:
            st.session_state[FLASH_KEY] = flash


    def _render_identity_caption(code):
        """Small line at the top of the results with the neutral
        reflection code (created automatically -- the practitioner never
        has to type or choose it)."""
        st.caption(f"{T['reflection_active_case_prefix']} **{code}**")


    # (30 November 2026: the optional usefulness rating -- the "Rate"
    # pop-up -- was removed at the product owner's decision. Ratings saved
    # earlier stay in the `feedback` table; they are erased with their
    # reflection and by "Erase all data".)


    # ---------------------------------------------------------------------
    # Reflection workspace (content of one opportunity card)
    # ---------------------------------------------------------------------
    # Everything from here to the stage logic renders the eight reflective
    # dimensions, the follow-up conversations and the professional's own
    # notes exactly as before.

    def _feedback_for(session, opportunity):
        """This professional's saved notes for one observation. Loaded
        once per reflection (one query for all eight observations) and
        kept in the session, then updated in place after each save."""
        cache = st.session_state.setdefault("_finding_feedback_cache", {})
        if session.run_id not in cache:
            finding_ids = [o.finding_id for o in session.opportunities if o.finding_id]
            try:
                cache[session.run_id] = get_feedback_for_findings(user_name, finding_ids)
            except Exception:
                cache[session.run_id] = {}
        return cache[session.run_id].get(opportunity.finding_id, {})


    def _render_finding_notes(session, opportunity):
        """The professional's OWN response to one observation. Saved
        separately from the AI's text (services/findings_store.py) and
        private to this person; the form itself is shared with the
        personal journal (services/findings_ui.py)."""
        if not opportunity.finding_id:
            return

        saved = _feedback_for(session, opportunity)
        header = T["findings_notes_header"]
        if saved:
            header = f"{header} ✔"

        with st.expander(header, expanded=False):
            updated = render_notes_form(
                T, opportunity.finding_id, user_name, saved, key_prefix="ws",
            )
            if updated is not None:
                st.session_state.setdefault("_finding_feedback_cache", {}).setdefault(
                    session.run_id, {}
                )[opportunity.finding_id] = updated


    def _render_questions(questions):
        """Questions as a bulleted list. Each may be plain text or a small
        object from the AI ({"question": ..., "type": ...}); its text is
        shown, and a known type gets the app's own coloured badge. Same
        rule as the downloadable report (services/reflection_report_html.py)."""
        types = T["evidence_type_labels"]
        for item in as_text_items(questions):
            label = types.get(item["type"], "") if item["type"] else ""
            if label:
                st.markdown("- " + type_badge_html(item["type"], label) + " " + md_escape(item["text"]),
                            unsafe_allow_html=True)
            else:
                st.markdown(f"- {item['text']}")

    def _render_opportunity_tab_body(session, opportunity):
        """
        UX Priority 2 & 4 -- Reflection Dashboard + Navigator.

        The content of one opportunity (observation, passages, questions,
        notes, Explore toggle, conversation). Since December 2026 it is
        shown on its own, in place of the grid of eight cards, when that
        card is chosen (see the focused view below); from November 2026 it
        was shown below the grid, and earlier it was the body of a tab.

        Simpler screen (November 2026, after the first session with the
        EDE team): only the questions are open. What the AI noticed is in
        one fold above them ("Why these questions?"); the notes stay
        folded as before.
        """
        # Direct, grounded analysis (November 2026, EDE project team): the
        # analysis is shown OPEN, first -- what was detected and why it
        # matters -- then the typed quotes it is based on, then the
        # questions. (Before, the analysis was folded away under "Why these
        # questions?" and only the questions were open.)
        if session.status_of(opportunity.trigger) == ReflectionSession.STATUS_FINDING:
            if opportunity.focus:
                st.markdown(f"**{T['workspace_analysis_header']}**")
                st.write(opportunity.focus)
            # The exact passage(s) the analysis is based on, each with its
            # type in words. Only passages verified word for word against
            # the text the AI was given are ever shown (services/evidence.py).
            # Each passage with its one agreed type (see _agreed).
            render_evidence(T, opportunity.evidence, opportunity.unverified_quote_count,
                            agreed=_agreed(session)[0].get(opportunity.trigger))
            st.caption(T["workspace_reminder"])
        elif opportunity.focus:
            # "Nothing notable" / "not available": the short status text
            # stays visible -- there is nothing to fold.
            st.write(opportunity.focus)

        # `invitation` is a plain list of questions, or -- for a
        # companion that is temporarily unavailable -- the object that
        # draws the Retry button when iterated (rdi/reflection_session.py).
        # It is iterated exactly once either way.
        questions = opportunity.invitation
        if isinstance(questions, (list, tuple)):
            # Plain text even if the AI sent object-style questions
            # (services/ai_text.py) -- never a raw "{...}" on screen.
            questions = as_text_list(questions)
            if questions:
                st.markdown(f"**{T['workspace_questions_header']}**")
        for q in questions:
            st.markdown(f"- {q}")

        _render_finding_notes(session, opportunity)

        open_key = f"workspace_open_{opportunity.trigger}"
        is_open = st.session_state.get(open_key, opportunity.explored)

        if not is_open:
            if st.button(T["workspace_explore_button"], key=f"explore_btn_{opportunity.trigger}"):
                opportunity.mark_explored()
                st.session_state[open_key] = True
                session.save()
                st.rerun()
        else:
            st.divider()
            for turn in opportunity.conversation:
                role_label = "🧑‍💼" if turn["role"] == "professional" else "💬"
                st.markdown(f"**{role_label}** {turn['content']}")

            input_key = f"convo_input_{opportunity.trigger}"
            clear_flag_key = f"clear_convo_input_{opportunity.trigger}"

            # If the previous run flagged this input for clearing (after a
            # message was sent), reset it here -- BEFORE the widget below
            # is instantiated. Streamlit does not allow writing to a
            # widget's session_state key after that widget has already
            # been created in the same script run, so the clear has to
            # happen up front, on the run that follows the st.rerun().
            # December 2026 (one lens at a time): Streamlit forgets a box's
            # contents when it is not on screen (grid view, another card).
            # What is typed is therefore also kept in a draft that is not
            # tied to the box, and put back when the card is shown again.
            draft_key = f"convo_draft_{opportunity.trigger}"
            if st.session_state.pop(clear_flag_key, False):
                st.session_state[input_key] = ""
                st.session_state.pop(draft_key, None)
            elif input_key not in st.session_state and st.session_state.get(draft_key):
                st.session_state[input_key] = st.session_state[draft_key]

            message_text = st.text_area(
                T["workspace_conversation_input_label"],
                placeholder=T["workspace_conversation_placeholder"],
                key=input_key,
                height=80,
                on_change=_keep_chat_draft,
                args=(input_key, draft_key),
            )

            # Reliability-hardening pass (September pilot): same
            # in-flight-lock idea already used for reflection generation
            # (see the "Generate" button further down this page), scoped
            # per opportunity so replying to one dimension's conversation
            # doesn't lock the others. Backend duplicate protection
            # (services.request_dedup, via continue_companion_conversation's
            # requested_by parameter) is the backstop for whatever this
            # lock can't see on its own (e.g. two browser tabs).
            convo_generating_key = f"_convo_generating_{opportunity.trigger}"
            convo_is_generating = st.session_state.get(convo_generating_key, False)

            col1, col2 = st.columns([1, 1])
            with col1:
                if st.button(
                    T["workspace_send_button"],
                    key=f"send_btn_{opportunity.trigger}",
                    disabled=convo_is_generating,
                ):
                    if message_text and message_text.strip():
                        companion = COMPANIONS_BY_KEY.get(opportunity.trigger)
                        history_before = list(opportunity.conversation)
                        sent_message = message_text.strip()

                        st.session_state[convo_generating_key] = True
                        try:
                            with st.spinner(T["workspace_ai_thinking"]):
                                result = continue_companion_conversation(
                                    companion=companion,
                                    safe_text=session.safe_text,
                                    initial_observation=opportunity.focus,
                                    initial_questions=opportunity.invitation,
                                    conversation_history=history_before,
                                    professional_message=sent_message,
                                    lang=getattr(session, "reflection_lang", None) or st.session_state.lang,
                                    requested_by=user_name,
                                    # Same placeholders and person numbers
                                    # as the document (memory only).
                                    people=getattr(session, "people", None),
                                )
                        finally:
                            st.session_state[convo_generating_key] = False

                        if result.get("duplicate"):
                            # This exact message is already being (or was
                            # just) answered elsewhere -- don't add it to
                            # the visible conversation a second time, and
                            # don't make a second Claude call.
                            pass
                        elif "reply" in result:
                            opportunity.add_professional_message(sent_message)
                            opportunity.add_ai_message(result["reply"])
                        else:
                            opportunity.add_professional_message(sent_message)
                            st.session_state[f"convo_error_{opportunity.trigger}"] = True
                            st.session_state[f"convo_error_ref_{opportunity.trigger}"] = (
                                result.get("issue_id"), result.get("error_id"),
                            )
                            # Privacy gate stopped the message (nothing was
                            # sent): say so plainly instead of a generic error.
                            st.session_state[f"convo_error_privacy_{opportunity.trigger}"] = bool(
                                result.get("privacy_blocked")
                            )

                        # Flag the conversation input box to be cleared on
                        # the next run (right before it's re-instantiated
                        # above), so it doesn't sit there holding onto the
                        # just-sent text. This only affects the input
                        # widget's own state -- the conversation history
                        # itself (opportunity.conversation, saved just
                        # above) is completely untouched.
                        st.session_state[clear_flag_key] = True

                        session.save()
                        st.rerun()
            with col2:
                if st.button(
                    T["workspace_close_button"],
                    key=f"close_btn_{opportunity.trigger}",
                    disabled=convo_is_generating,
                ):
                    st.session_state[open_key] = False
                    st.rerun()

            if st.session_state.pop(f"convo_error_{opportunity.trigger}", False):
                convo_issue_id, convo_error_id = st.session_state.pop(
                    f"convo_error_ref_{opportunity.trigger}", (None, None),
                )
                privacy_blocked = st.session_state.pop(
                    f"convo_error_privacy_{opportunity.trigger}", False,
                )
                render_application_error_screen(
                    T, convo_issue_id, convo_error_id,
                    friendly_message=(
                        T["privacy_message_blocked"] if privacy_blocked
                        else T["workspace_conversation_error"]
                    ),
                )



    # ---------------------------------------------------------------------
    # Analysis report and download (November 2026, EDE)
    # ---------------------------------------------------------------------
    def _agreed(session):
        """({trigger: evidence}, report) with one type per passage, so the
        cards, the report and the download always agree (26 November
        2026; the rule is in services/quote_types.py). Works for a
        reflection opened before this version too."""
        try:
            return session.agreed_evidence()
        except Exception:
            return ({o.trigger: getattr(o, "evidence", None) or [] for o in session.opportunities},
                    getattr(session, "analysis_report", None))

    def _report_problem(detail):
        """Log, quietly and once per reflection, that part of the analysis
        report could not be shown. `detail` holds only section names and
        error kinds -- never any case text."""
        try:
            flag = f"_report_problem_logged_{getattr(ReflectionSession.get_active(), 'case_ref', '')}"
            if st.session_state.get(flag):
                return
            st.session_state[flag] = True
            log_error(
                page="reflection_space (analysis report)",
                error_type="ReportPartUnreadable",
                message=("Part of the analysis report could not be shown; the rest "
                         f"was shown. Parts: {detail}"),
                traceback_text=None,
                traceback_unavailable_reason=(
                    "Handled inside the report: the part was skipped and the page "
                    "kept working. No case content is logged."
                ),
                context={"parts": detail},
                severity="warning",
            )
        except Exception:
            pass

    def _safe_part(section, render, *args):
        """Show one part of the on-screen report; if it cannot be read,
        show a short note instead and log it quietly."""
        try:
            render(*args)
        except Exception as exc:
            st.caption(T["rr_part_unreadable"])
            _report_problem(f"{section}: {type(exc).__name__}")

    def _lens_questions(session):
        """The questions shown under the report and in the download: the
        4-5 the report picked from the lenses' questions, word for word,
        or -- without a valid choice, also for an older report -- the first
        question of each card, up to 5 (services/analysis_report.py:
        questions_to_show; live test of 29 Nov 2026). Each card still
        shows all its own questions."""
        try:
            lists = []
            for opportunity in build_conversation(session.opportunities):
                if session.status_of(opportunity.trigger) != ReflectionSession.STATUS_FINDING:
                    continue
                if isinstance(opportunity.invitation, (list, tuple)):
                    lists.append(opportunity.invitation)
            return questions_to_show(getattr(session, "analysis_report", None), lists)
        except Exception as exc:
            _report_problem(f"lens questions: {type(exc).__name__}")
            return []

    def _render_analysis_report(session):
        """The analysis report on screen, with -- separate and optional, at
        its end -- the "Download report" button. Shown, never saved. A
        reflection opened before this version simply has no report.

        1 December 2026 (testers' feedback): a ready report is shown
        inside ONE folded section, closed by default, whose bar says what
        is inside. The download is the last thing inside that fold (product
        owner's decision, same day). While the report is being prepared, or
        if it failed, the "Analysis report" heading and its message stay
        visible (nothing to open yet) and there is no download."""
        # Batch 2 (29 November 2026): the cards are already on screen; the
        # report is still being written in the background.
        if session.report_pending():
            st.subheader(T["ar_header"])
            with st.container(border=True):
                st.markdown(f"⏳ {T['rs_report_preparing']}")
                st.caption(T["rs_report_preparing_help"])
            return
        report = getattr(session, "analysis_report", None)
        agreed_by_trigger, agreed_report = _agreed(session)
        if report:
            # The same types as the cards and the download.
            report = agreed_report or report
        types = T["evidence_type_labels"]
        areas = T["ar_area_names"]
        lens_questions = _lens_questions(session)
        if report:
            # Each part is shown on its own: if one part cannot be read,
            # the rest of the report is still shown, with a short note,
            # and the problem is logged quietly (see _report_problem).
            def _summary():
                if as_text(report.get("summary")):
                    st.markdown(f"**{T['ar_summary_header']}**")
                    st.write(as_text(report["summary"]))

            def _item(item):
                with st.container(border=True):
                    # The type in words, in its colour (services/highlight.py).
                    # "· Área: Sistema de valores implícito" (no number;
                    # testers' feedback of 26 Nov 2026).
                    st.markdown(
                        type_badge_html(item["type"], types.get(item["type"], item["type"])) + " · "
                        + md_escape(area_text(item.get("area"), areas, T["ar_area_label"])),
                        unsafe_allow_html=True,
                    )
                    quote = as_text(item.get("quote"))
                    if quote:
                        # The quote in its type's colour, like the badge above
                        # (services/highlight.py; same as the download).
                        st.markdown(
                            '<div style="margin:0.3rem 0 0.6rem 0.6rem;padding-left:0.6rem;'
                            'border-left:3px solid #999;line-height:1.9;">'
                            + quote_html(quote, item.get("type")) + "</div>",
                            unsafe_allow_html=True,
                        )
                    else:
                        st.caption(T["ar_missing_quote"])
                    st.write(as_text(item.get("why")))

            def _questions():
                # (Testers' feedback of 26 Nov 2026) The lenses' questions,
                # gathered in card order without duplicates. The report no
                # longer writes questions of its own; an older report's
                # questions are not shown.
                if lens_questions:
                    st.markdown(f"**{T['ar_questions_header']}**")
                    _render_questions(lens_questions)

            # Folded, closed by default (1 December 2026). Inside: exactly
            # the same parts, in the same order, as before.
            with st.expander(T["ar_fold_header"], expanded=False):
                _safe_part("summary", _summary)
                # At most 6, most important first (an older report may have
                # up to 10; its first 6 are shown).
                items = report_items(report)
                if items:
                    st.markdown(f"**{T['ar_items_header']}**")
                    for item in items:
                        _safe_part("report item", _item, item)
                if report.get("unverified_quote_count"):
                    st.caption(T["ar_unverified_notice"].format(count=report["unverified_quote_count"]))
                _safe_part("report questions", _questions)
                st.caption(T["workspace_reminder"])
                # 1 December 2026 (product owner's decision): the optional
                # download is the last thing inside the fold, after the
                # questions and the reminder.
                _render_report_download(session, report, lens_questions)
        elif getattr(session, "analysis_report_failed", False):
            st.subheader(T["ar_header"])
            st.info(T["ar_failed_notice"])
            if getattr(session, "can_retry_analysis_report", lambda: False)():
                if st.button(T["ar_retry_button"], key="rs_ar_retry"):
                    # Batch 2: the one retry runs in the background job, so
                    # a click can never interrupt it or start it twice. A
                    # reflection made before this version retries as before.
                    if getattr(session, "job", None) is not None:
                        session.start_report_retry()
                    else:
                        with st.spinner(T["workspace_ai_thinking"]):
                            session.retry_analysis_report()
                    session.save()
                    st.rerun()
            # No report yet, so nothing to download: the download appears
            # (inside the fold) once a report exists.

    def _render_report_download(session, report, lens_questions):
        """Separate and optional: the printable page, at the end of the
        folded report (1 December 2026). Since the testers' feedback of
        26 Nov 2026 it holds only the report (summary, detected items, the
        lenses' questions) -- no cards and no case text."""
        try:
            page = build_reflection_report_html(
                T, getattr(session, "reflection_lang", st.session_state.lang), session.case_ref,
                date.today().strftime("%d/%m/%Y"), report, lens_questions,
                on_problem=_report_problem,
            )
        except Exception as exc:
            # Last safety net: the on-screen report stays; only the
            # download is left out, with a short note.
            _report_problem(f"download page: {type(exc).__name__}")
            st.caption(T["rr_part_unreadable"])
            return
        st.download_button(
            T["rr_download_button"], data=page.encode("utf-8"),
            file_name=f"{session.case_ref}.html", mime="text/html", key="rs_rr_download",
        )
        st.caption(T["rr_download_help"])

    # 1 December 2026 (testers' feedback): the "Text with highlighted
    # signals" section was removed. It repeated the anonymised text (see
    # "View anonymised text") and every quote (see "What was detected").


    # =====================================================================
    # Which stage are we in?
    # =====================================================================
    active_session = ReflectionSession.get_active()

    # -----------------------------------------------------------------
    # Batch 2 (29 November 2026): the background job of a reflection that
    # has just been started (rdi/reflection_job.py).
    #   - lenses still running -> the live progress panel;
    #   - lenses finished      -> build the reflection from them (in this
    #                             page run) and show the cards at once;
    #   - job crashed          -> the numbered "Something went wrong" screen.
    # -----------------------------------------------------------------
    def _session_from_job(job, snapshot):
        crash = snapshot.get("crash")
        if crash is not None:
            error_id, issue_id = log_error(
                page="reflection_space (generate reflection)",
                error_type="ReflectionJobFailed",
                message=(
                    f"The background reflection job raised {crash.get('error_type')}. "
                    "The double-click guard was released so the person can try again."
                ),
                traceback_text=crash.get("traceback"),
                user_name=user_name,
                user_role=user_role,
                context={"case_ref": job.case_ref},
            )
            result = {"error": "Failed to generate reflection", "raw": "",
                      "issue_id": issue_id, "error_id": error_id, "friendly_message": None}
        else:
            result = snapshot["result"]
        session = ReflectionSession(
            result,
            reflected_drafts=[],
            case_ref=job.case_ref,
            context_summary="",
            case_text=job.case_text,
            reflection_lang=job.reflection_lang,
        )
        session.people = job.people
        if crash is None:
            session.attach_job(job)
        session.save()
        ReflectionJob.clear()
        # A brand-new workspace always opens with every card closed and no
        # leftover input or error state.
        _reset_ephemeral_widget_state([
            "workspace_open_", "convo_input_", "convo_error_",
            "convo_draft_", "rs_info_show_",
        ])
        return session

    def _render_progress_panel():
        """The live progress panel. Runs on its own every second (a
        Streamlit fragment): it only reads the job's memory -- no
        database call, no sign-in check, no menu."""
        job = ReflectionJob.get_active()
        if job is None:
            st.rerun()
            return
        snapshot = job.snapshot()
        if snapshot.get("result") is not None or snapshot.get("crash") is not None:
            # The lenses are done: redraw the whole page with the cards.
            st.rerun()
            return
        st.markdown(progress_line(snapshot, T))
        total = max(1, int(snapshot.get("lenses_total") or 1))
        st.progress(min(1.0, (snapshot.get("lenses_done") or 0) / total))
        st.caption(T["rs_progress_help"])

    active_job = ReflectionJob.get_active()
    if active_session is None and active_job is not None:
        job_snapshot = active_job.snapshot()
        if job_snapshot.get("result") is not None or job_snapshot.get("crash") is not None:
            active_session = _session_from_job(active_job, job_snapshot)
        else:
            st.title(T["nav_reflection"])
            _hide_running_sign()
            st.fragment(run_every=PROGRESS_REFRESH_SECONDS)(_render_progress_panel)()
            st.stop()

    # A context left over from the retired "earlier reflections" step
    # (e.g. someone mid-way when this version was deployed): bring the
    # text back into the form so nothing has to be retyped.
    leftover_context = ReflectionContext.get_active()
    if leftover_context is not None:
        if active_session is None:
            st.session_state[PREFILL_KEY] = {"text": leftover_context.case_text}
        ReflectionContext.clear()


    # ---------------------------------------------------------------------
    # Results -- Professional reflection (the workspace)
    # ---------------------------------------------------------------------
    def _apply_save_outcome(session, outcome):
        """What the background save found (Batch 2): saved, already saved
        (same text), or not saved. Applied once, in this page run."""
        if outcome.get("save_failed"):
            session.findings_save_failed = True
            return
        saved = outcome.get("saved")
        if saved is None:
            return
        if saved.get("duplicate"):
            session.duplicate_not_saved = True
        else:
            session.attach_saved_findings(
                saved["run_id"], saved["finding_ids"], user_name,
            )

    def _sync_session(session):
        """Pick up what the background job has finished (memory only)."""
        try:
            outcome = session.sync_with_job()
        except Exception:
            outcome = None
        if outcome is not None:
            _apply_save_outcome(session, outcome)
            session.save()

    if active_session is not None:
        session = active_session
        _sync_session(session)

        st.title(T["nav_reflection"])

        if session.has_error():
            # Complete Failure: the same numbered "Something went wrong"
            # screen as any other unexpected error (already logged once
            # by rdi/orchestrator.py:run_reflection).
            render_application_error_screen(
                T, session.issue_id, session.error_id,
                friendly_message=session.friendly_message,
            )
            col1, col2 = st.columns(2)
            with col1:
                if st.button(T["rs_try_again_button"], type="primary", key="rs_try_again_after_error"):
                    # Put the same text and language back into the form,
                    # so trying again is one click on Reflect.
                    prefill = {
                        "text": session.case_text,
                        "lang": getattr(session, "reflection_lang", None),
                    }
                    _start_fresh()
                    st.session_state[PREFILL_KEY] = prefill
                    st.rerun()
            with col2:
                if st.button(T["rs_start_over_button"], key="rs_start_over_after_error"):
                    _start_fresh()
                    st.rerun()
            _finish_timing()
            st.stop()

        # Warnings stay visible: they change what the practitioner sees.
        if session.failed_count > 0:
            st.warning(T["reflection_partial_failure_notice"].format(count=session.failed_count))

        if session.findings_save_failed:
            st.info(T["findings_not_saved_notice"])

        # 24 November 2026: the same text was already saved, so no second
        # copy was kept. Never says who saved it, or when.
        duplicate_not_saved = getattr(session, "duplicate_not_saved", False)
        if duplicate_not_saved:
            st.caption(T["rs_duplicate_not_saved_note"])

        # Simpler screen (November 2026): the reflection code, the
        # language, the anonymised text and the case text are folded into
        # ONE band. Streamlit cannot put a fold inside a fold, so the two
        # texts inside it open with a switch instead.
        reflection_language = _language_name(getattr(session, "reflection_lang", st.session_state.lang))
        with st.expander(
            f"{T['rs_info_header']} · {session.case_ref} · {reflection_language}",
            expanded=False,
        ):
            _render_identity_caption(session.case_ref)
            st.caption(f"{T['rs_language_label']}: {reflection_language}")

            # Transparency: exactly the protected text the AI received
            # (the orchestrator returns it as "safe_text"). Hidden until
            # switched on; never shows the original text.
            if session.safe_text:
                if st.toggle(T["rs_anonymised_preview_label"], value=False, key="rs_info_show_anonymised"):
                    st.caption(T["rs_anonymised_preview_help"])
                    # 24 Nov 2026: shown as plain text (not Markdown), so
                    # paragraphs, headings and accents stay as written.
                    st.markdown(plain_text_html(session.safe_text), unsafe_allow_html=True)
                    # What the sensitive-detail labels mean (18 November 2026).
                    st.caption(T["anon_sensitive_labels_help"])

            # What this reflection is grounded in. Since November 2026 the
            # original text is also saved (EU database) for later pattern
            # analysis -- see REFLECTIONS.md. It is never sent to the AI.
            if st.toggle(T["workspace_document_header"], value=False, key="rs_info_show_case_text"):
                if SAVE_ORIGINAL_TEXT and session.run_id:
                    st.caption(T["rs_original_saved_note"].format(months=ORIGINAL_TEXT_RETENTION_MONTHS))
                elif duplicate_not_saved:
                    st.caption(T["rs_duplicate_not_saved_note"])
                else:
                    st.caption(T["rs_case_text_not_saved_note"])
                st.markdown(plain_text_html(session.case_text), unsafe_allow_html=True)

            if session.context_summary:
                st.caption(f"{T['workspace_context_header']}: {session.context_summary}")

        # -----------------------------------------------------------------
        # Reflection opportunities -- all eight as cards in one view
        # (November 2026, replaces the tabs). Each card is a button. A dot
        # in the top-right corner shows what that companion produced:
        #   green = something to reflect on, grey = nothing notable,
        #   amber = temporarily unavailable (Retry inside).
        # The order is fixed (rdi/conversation_builder.py) so practitioners
        # learn where each one is. Nothing is open at first.
        #
        # December 2026 (one lens at a time): choosing a card REPLACES the
        # grid with that card alone (see FOCUS_KEY above); the report, its
        # download and Finish are shown only with the grid.
        # -----------------------------------------------------------------
        # Invisible mark at the top of the cards: where the window scrolls
        # to after a switch (see _scroll_to_lenses_if_asked).
        st.markdown(f'<div id="{LENSES_ANCHOR}"></div>', unsafe_allow_html=True)
        _scroll_to_lenses_if_asked()
        st.subheader(T["workspace_opportunities_header"])
        ordered_opportunities = build_conversation(session.opportunities)

        selected = st.session_state.get(FOCUS_KEY)
        if selected not in {o.trigger for o in ordered_opportunities}:
            selected = None

        def _render_lens_nav(position, previous, following):
            """← Back to all lenses (the main button), ← Previous lens,
            Next lens →. Previous / Next are greyed out at the ends (no
            wrap-around)."""
            back_col, previous_col, next_col = st.columns([2, 1, 1])
            with back_col:
                st.button(T["rs_lens_back"], key=f"rs_lens_back_{position}", type="primary",
                          on_click=_back_to_lenses, use_container_width=True)
            with previous_col:
                st.button(T["rs_lens_previous"], key=f"rs_lens_previous_{position}",
                          disabled=previous is None, on_click=_open_lens, args=(previous,),
                          use_container_width=True)
            with next_col:
                st.button(T["rs_lens_next"], key=f"rs_lens_next_{position}",
                          disabled=following is None, on_click=_open_lens, args=(following,),
                          use_container_width=True)

        lens_open = bool(ordered_opportunities) and selected is not None
        if lens_open:
            # ---- Focused view: only this card, exactly as before. ----
            previous, following = neighbours([o.trigger for o in ordered_opportunities], selected)
            _render_lens_nav("top", previous, following)
            opportunity = next(o for o in ordered_opportunities if o.trigger == selected)
            label = T["section_labels"].get(selected, selected.replace("_", " ").title())
            with st.container(border=True):
                st.markdown(f"#### {TRIGGER_ICONS.get(selected, '•')} {label}")
                _render_opportunity_tab_body(session, opportunity)
            _render_lens_nav("bottom", previous, following)
            # Nothing else while a card is open: no report, download or
            # Finish (see `lens_open` below). The report keeps being
            # prepared in the background job and is picked up by
            # _sync_session on every page run.

        elif ordered_opportunities:
            total_opportunities = len(ordered_opportunities)
            # The counter and the "✓ Viewed" marks read the same record.
            st.caption(
                f"{T['rs_cards_hint']} "
                + T["workspace_progress_label"].format(
                    viewed=session.viewed_count(), total=total_opportunities
                )
            )

            css_rules = [
                # Same height for every card; two per row on a phone
                # (Streamlit would otherwise stack them one per row).
                "@media (max-width: 640px) {div[data-testid='stHorizontalBlock']"
                ":has(div[class*='st-key-rs_card_']) {flex-wrap:wrap !important; gap:0.6rem;}"
                " div[data-testid='stHorizontalBlock']:has(div[class*='st-key-rs_card_'])"
                " > div[data-testid='stColumn'] {flex:1 1 calc(50% - 0.6rem) !important;"
                " min-width:calc(50% - 0.6rem) !important; width:calc(50% - 0.6rem) !important;}}",
                "div[class*='st-key-rs_card_'] button {min-height:6.6rem; position:relative;"
                " white-space:normal; text-align:left; justify-content:flex-start;"
                " align-items:flex-start; padding:0.75rem 1.6rem 0.6rem 0.8rem;}",
                "div[class*='st-key-rs_card_'] button::after {content:''; position:absolute;"
                " top:0.55rem; right:0.55rem; width:0.7rem; height:0.7rem; border-radius:50%;}",
            ]
            for opportunity in ordered_opportunities:
                status = session.status_of(opportunity.trigger)
                css_rules.append(
                    f"div.st-key-rs_card_{opportunity.trigger} button::after "
                    f"{{background:{CARD_DOT_COLOURS[status]};}}"
                )
            st.markdown(f"<style>{' '.join(css_rules)}</style>", unsafe_allow_html=True)

            per_row = 4
            for start in range(0, total_opportunities, per_row):
                row = ordered_opportunities[start:start + per_row]
                columns = st.columns(per_row)
                for column, opportunity in zip(columns, row):
                    trigger = opportunity.trigger
                    status = session.status_of(trigger)
                    label = T["section_labels"].get(trigger, trigger.replace("_", " ").title())
                    icon = TRIGGER_ICONS.get(trigger, "•")
                    text = f"{icon} {label}"
                    # December 2026: "✓ Viewed" once the card has been
                    # opened in this reflection. Never locks the card.
                    if session.is_viewed(trigger):
                        text += f"  \n{T['rs_card_viewed']}"
                    with column:
                        st.button(
                            text,
                            key=f"rs_card_{trigger}",
                            # The colour of the dot is also given in words,
                            # so it does not rely on colour alone.
                            help=T["rs_card_status"][status],
                            use_container_width=True,
                            on_click=_open_lens,
                            args=(trigger,),
                        )

            st.caption(
                " · ".join(
                    f"{CARD_DOT_SYMBOLS[status]} {T['rs_card_status'][status]}"
                    for status in (
                        ReflectionSession.STATUS_FINDING,
                        ReflectionSession.STATUS_NONE,
                        ReflectionSession.STATUS_UNAVAILABLE,
                    )
                )
            )

            # (December 2026: the box under the grid that showed the chosen
            # card, and its "Choose a card…" message, were removed: a card
            # now opens on its own, in place of the grid.)

        # November 2026 (EDE): after the eight cards, the analysis report
        # (folded since 1 December 2026), with the optional download at the
        # end of the fold. (December 2026: only with the grid.)
        if not lens_open:
            st.divider()

        def _render_live_area(polling=False):
            """The report, its download and Finish.

            Batch 2 (29 November 2026): while the report (or the save) is
            still being worked on in the background, this part of the
            screen -- and only this part -- refreshes on its own every
            REPORT_REFRESH_SECONDS (a Streamlit fragment). Those refreshes
            only read the background job's memory: no database call, no
            sign-in check, no menu. The cards above, and anything being
            typed there, are not touched.

            30 November 2026: a self-refreshing part keeps its timer for as
            long as it is on screen, so once nothing is pending any more it
            reloads the whole page ONCE. The reloaded page draws this part
            without a timer, so the automatic checks (and the blinking
            "running" sign) stop completely."""
            session = ReflectionSession.get_active()
            if session is None:
                if polling:
                    st.rerun()
                return
            _sync_session(session)
            if polling and not session.needs_live_refresh():
                st.rerun()
                return
            report_pending = session.report_pending()

            _render_analysis_report(session)

            st.divider()

            # Finishing is ONE click (November 2026, product owner's
            # decision). Since 30 November 2026 there is no Rate button
            # (product owner's decision).
            st.subheader(T["rs_finish_header"])
            if session.run_id:
                st.caption(T["rs_finish_caption"].format(code=session.case_ref))
            elif getattr(session, "duplicate_not_saved", False):
                st.caption(T["rs_finish_caption_duplicate"])
            elif getattr(session, "save_pending", False):
                st.caption(T["rs_finish_caption_saving"])
            else:
                st.caption(T["rs_finish_caption_unsaved"])
            if report_pending:
                st.caption(T["rs_finish_report_pending_note"])
            if st.button(T["rs_finish_button"], type="primary", key="rs_finish_btn"):
                _start_fresh(flash=T["rs_finished_success"])
                st.rerun()

            # The report has arrived (or failed): its timing steps.
            _record_report_timing()

        def _render_live_area_polling():
            _render_live_area(polling=True)

        if lens_open:
            # December 2026: a card is open on its own -- no report,
            # download or Finish, and so no automatic checks either. The
            # report is still being prepared by the background job; it is
            # picked up on the next page run (_sync_session) and shown on
            # Back.
            pass
        elif session.needs_live_refresh():
            # Something is still pending: the page already says so, so the
            # blinking "running" sign is hidden meanwhile.
            _hide_running_sign()
            st.fragment(run_every=REPORT_REFRESH_SECONDS)(_render_live_area_polling)()
        else:
            _render_live_area()

        # The results have been drawn: record the timing steps.
        _finish_timing()
        st.stop()


    # ---------------------------------------------------------------------
    # Let's reflect -- write, paste or upload, choose a language, Reflect
    # ---------------------------------------------------------------------
    st.title(T["rs_heading"])
    st.markdown(T["rs_subheading"])

    # After "Finish reflection" the form is already empty and ready; the
    # thank-you is a small pop-up that disappears on its own, so nothing
    # from the previous reflection stays on the screen.
    flash = st.session_state.pop(FLASH_KEY, None)
    if flash:
        st.toast(flash)

    text_key = _form_key("text")
    imported_key = _form_key("imported")
    lang_key = _form_key("lang")
    source_key = _form_key("source")

    # Coming back after a failed reflection ("Try again"): refill the
    # form before its widgets exist (Streamlit does not allow writing a
    # widget's value after it has been created in the same run).
    prefill = st.session_state.pop(PREFILL_KEY, None)
    if prefill:
        st.session_state[text_key] = prefill.get("text", "")
        if prefill.get("lang") in LANGUAGE_ORDER:
            st.session_state[lang_key] = prefill["lang"]

    # The neutral reflection code is created silently -- practitioners
    # never type or choose anything to identify the case.
    if NEW_CODE_KEY not in st.session_state:
        st.session_state[NEW_CODE_KEY] = reflection_records.new_reflection_code()
    reflection_code = st.session_state[NEW_CODE_KEY]

    case_text = st.text_area(
        T["rs_material_label"],
        key=text_key,
        height=320,
        placeholder=T["rs_material_placeholder"],
    )

    # Optional: bring in an existing document instead. Only the TEXT is
    # read (the file itself is never stored -- services/document_import.py).
    # Its text is kept SEPARATE from the box above; nothing is overwritten.
    # Streamlit's uploader shows the file name and a ✕ to remove it;
    # uploading another file replaces it.
    import_limits = dict(
        max_mb=document_import.MAX_FILE_BYTES // (1024 * 1024),
        max_pages=document_import.MAX_PDF_PAGES,
        max_chars=document_import.MAX_CHARS,
    )
    uploaded = st.file_uploader(
        T["doc_import_label"],
        type=list(document_import.ALLOWED_EXTENSIONS),
        key=_form_key("upload"),
        help=T["doc_import_help"].format(**import_limits),
    )
    if uploaded is None:
        st.session_state.pop(imported_key, None)
    elif st.session_state.get(imported_key, {}).get("file_id") != uploaded.file_id:
        try:
            extracted = document_import.extract_text(uploaded.name, uploaded.getvalue())
            st.session_state[imported_key] = {
                "file_id": uploaded.file_id, "name": uploaded.name,
                "text": extracted, "error": None,
            }
        except document_import.DocumentImportError as exc:
            st.session_state[imported_key] = {
                "file_id": uploaded.file_id, "name": uploaded.name,
                "text": "", "error": exc.reason,
            }

    file_text = ""
    outcome = st.session_state.get(imported_key)
    if outcome:
        if outcome["error"]:
            st.error(T["doc_import_errors"].get(outcome["error"], T["doc_import_errors"]["unreadable"]).format(**import_limits))
        else:
            file_text = outcome["text"]
            st.success(T["rs_file_loaded"].format(name=outcome["name"]))

    # Typed text AND a document: ask, never combine or overwrite silently.
    source_choice = None
    if document_import.has_both(case_text, file_text):
        st.info(T["rs_both_inputs_notice"])
        source_choice = st.radio(
            T["rs_source_label"],
            list(document_import.SOURCE_CHOICES),
            format_func=lambda key: T["rs_source_options"].get(key, key),
            index=None,
            key=source_key,
        )

    # Language of the REFLECTION (not of the menus). Starts on the app's
    # current language.
    # (The starting value is put in session state rather than passed as
    # `index`, so "Try again" can restore the earlier choice without
    # Streamlit warning about two competing defaults.)
    if st.session_state.get(lang_key) not in LANGUAGE_ORDER:
        current_lang = st.session_state.get("lang", "Español")
        st.session_state[lang_key] = current_lang if current_lang in LANGUAGE_ORDER else LANGUAGE_ORDER[0]
    reflect_lang = st.radio(
        T["rs_language_label"],
        LANGUAGE_ORDER,
        format_func=_language_name,
        horizontal=True,
        key=lang_key,
    )

    # The three notices that used to sit here (personal details removed
    # before the AI; the original text kept for its author; an anonymised
    # copy kept for Pattern Review) were removed from this screen on
    # 15 November 2026 at the product owner's request. The same
    # information stays in Help (pages/help.py), in all three languages.

    # -------------------------------------------------------------------
    # Cost-safety guard (unchanged)
    # -------------------------------------------------------------------
    # Generating a reflection triggers 8 parallel Claude API calls
    # (rdi/orchestrator.py) plus automatic retries. Protections:
    # 1. GENERATING_KEY disables the button while a generation is
    #    running, so a double click can't start a second.
    # 2. services.rate_limiter.check_and_record() enforces a generous
    #    per-person hourly cap (fails open if the database is down).
    # 3. services.request_dedup blocks the exact same request arriving
    #    twice (e.g. from two browser tabs).
    is_generating = st.session_state.get(GENERATING_KEY, False)

    reflect_clicked = st.button(
        T["rs_reflect_button"],
        type="primary",
        disabled=is_generating,
        use_container_width=True,
        key="rs_reflect_btn",
    )

    if reflect_clicked:
        material, problem = document_import.pick_material(case_text, file_text, source_choice)
        if problem == document_import.MATERIAL_CHOOSE:
            st.warning(T["rs_choose_source_warning"])
        elif problem:
            st.warning(T["rs_need_material"])
        else:
            with error_boundary(
                "reflection_space (generate reflection)",
                T=T,
                user_name=user_name,
                user_role=user_role,
                context={"case_ref": reflection_code},
                reset_flags=[GENERATING_KEY],
            ):
                # ---------------------------------------------------------
                # PRIVACY BOUNDARY: anonymise first, before ANYTHING else.
                # From here on only `safe_text` is used for the AI. If this
                # fails, stop: nothing is sent anywhere and there is no
                # fallback to the original text. The error record carries
                # no text at all -- only the kind of failure.
                # ---------------------------------------------------------
                safe_text = None
                # Batch 1 measurement (27 November 2026): step times for
                # this reflection -- the code and milliseconds only, never
                # any text (services/reflection_timing.py). Makes no
                # database call until the results have been drawn.
                timer = Stopwatch(reflection_code)
                timer.record_since("page_start", _PAGE_STARTED)
                timer.marks["click"] = time.monotonic()
                # Which number each person has in this text (real names:
                # kept in this browser session only, never saved or sent),
                # so the chat later uses the same numbers.
                people = PersonNumbers()
                try:
                    # Placeholders in the language of the reflection.
                    with timer.step("anonymise"):
                        safe_text = anonymize(material, reflect_lang, people)
                except Exception as exc:
                    safe_text = None
                    log_error(
                        page="reflection_space (anonymise)",
                        error_type="AnonymisationFailed",
                        message=(
                            f"Anonymisation raised {type(exc).__name__}. The reflection "
                            "was stopped and nothing was sent to any AI provider."
                        ),
                        traceback_text=None,
                        traceback_unavailable_reason=(
                            "Deliberately not recorded: a traceback could contain "
                            "parts of the practitioner's original text."
                        ),
                        user_name=user_name,
                        user_role=user_role,
                        context={"case_ref": reflection_code, "chars": len(material)},
                    )

                if not (safe_text or "").strip():
                    st.error(T["rs_anonymise_failed"])
                else:
                    with timer.step("limit_check"):
                        allowed, _count = check_and_record(user_name, max_per_hour=DEFAULT_MAX_PER_HOUR)
                    if not allowed:
                        st.session_state["_rate_limit_hit"] = True
                        st.rerun()

                    st.success(T["rs_anonymised_status"])
                    st.session_state[GENERATING_KEY] = True

                    # Backend duplicate protection: this person, this
                    # reflection code, this exact (anonymised) text and
                    # language. Only a one-way fingerprint is stored.
                    with timer.step("request_guard"):
                        reflection_request_id = request_dedup.fingerprint(
                            "reflection", user_name, reflection_code, safe_text, reflect_lang,
                        )
                        claim_status = request_dedup.claim(
                            reflection_request_id, "reflection", ttl_minutes=REQUEST_DEDUP_TTL_MINUTES,
                        )
                    if claim_status != "claimed":
                        st.session_state[GENERATING_KEY] = False
                        st.session_state["_reflection_duplicate_hit"] = True
                        st.rerun()

                    # Codes and counts only -- never any text.
                    rag_log(
                        f"[RAG] Reflection started for code={reflection_code!r} "
                        f"| lang={reflect_lang!r} | chars={len(safe_text)}"
                    )

                    # -----------------------------------------------------
                    # Batch 2 (29 November 2026): the eight lenses, the
                    # save and the analysis report now run in a BACKGROUND
                    # JOB (rdi/reflection_job.py), started once, here. The
                    # page then only displays what the job has finished:
                    # the cards as soon as the lenses are done, the report
                    # when it arrives. A click restarts the page, never the
                    # job, so nothing can be lost, stopped half-way or paid
                    # twice because of a click.
                    #
                    # _save_after_lenses runs IN THE JOB'S THREAD, right
                    # after the lenses (at the same time as the report). It
                    # saves exactly what was saved before Batch 2 -- the
                    # report has never been saved -- and must never touch
                    # the screen (no st.* calls).
                    # -----------------------------------------------------
                    def _run_lenses(progress):
                        # Only the ANONYMISED text goes in. (The
                        # orchestrator anonymises again; that is harmless
                        # because anonymize() is idempotent.) The report is
                        # written afterwards by the job (defer_report).
                        result = run_reflection(safe_text, reflect_lang, context_description="",
                                                people=people, timer=timer,
                                                progress=progress, defer_report=True)
                        return result

                    def _save_after_lenses(result):
                        outcome = {}
                        save_started = time.monotonic()
                        # The lenses returned normally: mark the
                        # double-click guard done (as before Batch 2).
                        with timer.step("save_guard_release"):
                            request_dedup.complete(reflection_request_id)
                        if "error" in result:
                            return outcome

                        # Approved improvement (29 November 2026): if the
                        # reflection log cannot be written, the problem is
                        # recorded for the administrator (no case text),
                        # and the reflection is still saved and shown.
                        try:
                            with timer.step("save_reflection_log"):
                                log_reflection(reflection_code, result["raw"], user_name, user_role)
                        except Exception as exc:
                            outcome["log_failed"] = True
                            log_error(
                                page="reflection_space (reflection log)",
                                error_type="ReflectionLogFailed",
                                message=(
                                    f"Writing the reflection log raised {type(exc).__name__}. "
                                    "The reflection record was still saved and the cards "
                                    "stayed on screen."
                                ),
                                traceback_text=None,
                                traceback_unavailable_reason=(
                                    "Not recorded: the log entry is written from the "
                                    "reflection's results, so no traceback is kept."
                                ),
                                user_name=user_name,
                                user_role=user_role,
                                context={"case_ref": reflection_code},
                                severity="warning",
                            )

                        # Save the reflection record, identified by the
                        # neutral code, together with the ORIGINAL text (EU
                        # database, agreed with EDE; used by Pattern Review,
                        # which anonymises it again before any AI reads it
                        # -- see PATTERNS.md). Since 15 November 2026 the
                        # AI's observations and questions are NOT saved
                        # (config.SAVE_OBSERVATIONS): an empty list is
                        # passed. Best-effort: if saving fails the
                        # reflection still works and the practitioner is
                        # told (_apply_save_outcome).
                        save_reflection_started = time.monotonic()
                        try:
                            saved = save_reflection_run(
                                case_ref=reflection_code,
                                source_draft_ids=[],
                                language=reflect_lang,
                                prompt_version=result.get("prompt_version", ""),
                                model=result.get("model", ""),
                                module_status=result.get("module_status", {}),
                                findings=(
                                    result.get("findings", []) if SAVE_OBSERVATIONS else []
                                ),
                                created_by=user_name,
                                created_by_role=user_role,
                                reflection_code=reflection_code,
                                case_tags=[],
                                note_type="",
                                previous_code="",
                                # The ORIGINAL text, as written, pasted or
                                # uploaded (agreed with EDE, November 2026).
                                # Stored only; Claude received the anonymised
                                # version above. See REFLECTIONS.md.
                                original_text=(
                                    material if SAVE_ORIGINAL_TEXT else None
                                ),
                                # 24 November 2026: a coded fingerprint of
                                # the text (no copy). If an identical text
                                # is already saved -- by anyone, in any
                                # language -- nothing is saved again.
                                text_fingerprint=(
                                    text_fingerprint(material) if SAVE_ORIGINAL_TEXT else None
                                ),
                            )
                            outcome["saved"] = saved
                        except Exception:
                            outcome["save_failed"] = True
                        timer.record_since("save_reflection", save_reflection_started)

                        # Retention: clear saved texts that have passed
                        # their time limit -- since Batch 2 at most once a
                        # day (services/reflection_records.py). Best effort
                        # -- never blocks the reflection.
                        cleanup_started = time.monotonic()
                        try:
                            if reflection_records.purge_expired_texts_if_due():
                                timer.record_since("save_cleanup", cleanup_started)
                        except Exception:
                            pass

                        timer.record_since("save_steps", save_started)
                        return outcome

                    job = ReflectionJob(
                        reflection_code,
                        case_text=material,
                        reflection_lang=reflect_lang,
                        people=people,
                        lens_step=_run_lenses,
                        save_step=_save_after_lenses,
                        # An unexpected crash must not block a retry.
                        on_crash=lambda: request_dedup.release(reflection_request_id),
                    )
                    job.save()
                    # Kept until the results have been drawn (_finish_timing).
                    timer.record("page_sign_in", _SIGN_IN_MS)
                    st.session_state[TIMING_KEY] = timer
                    try:
                        job.start()
                    except Exception:
                        ReflectionJob.clear()
                        request_dedup.release(reflection_request_id)
                        raise
                    st.session_state[GENERATING_KEY] = False
                    st.rerun()

    if st.session_state.pop("_rate_limit_hit", False):
        st.error(T["rate_limit_exceeded_message"].format(max=DEFAULT_MAX_PER_HOUR))

    if st.session_state.pop("_reflection_duplicate_hit", False):
        st.info(T["reflection_duplicate_message"])
