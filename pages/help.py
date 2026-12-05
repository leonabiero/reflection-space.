import streamlit as st
from services.language import init_language
from navigation.router import render_nav
from navigation.permissions import can_access_workspace, default_workspace_for_role
from services.identity import init_identity, render_identity_footer
from services.error_log import error_boundary
from services.pattern_access import can_review_patterns
from config import (
    SAVE_ORIGINAL_TEXT, ORIGINAL_TEXT_RETENTION_MONTHS, DELETION_WINDOW_HOURS,
    PATTERN_MIN_TEXTS, PATTERN_MAX_MONTHS,
)

# In-app Help / Quick Guide
# ============================
#
# A read-only, trilingual mini user guide, native to the app -- built as
# a condensed, role-aware version of the full "Reflection Space User
# Guide" (Word document) EDE staff also receive. This page changes no
# data and calls no storage function beyond what init_identity/render_nav
# already do, so it carries no privacy or RBAC risk of its own; the only
# access control that matters here is CONTENT visibility, not page
# access -- every authenticated role may open this page.
#
# Deliberately NOT gated with services.identity.require_work_mode(): that
# call forces active_work_mode to one fixed workspace, which would yank
# a Supervisor/Programme Manager/System Administrator out of whatever
# workspace they were actually in just to read the help page. Skipping
# it means this page is reachable from -- and returns the person to --
# whichever workspace they were already using (navigation/menus.py adds
# this page's link to every workspace's sidebar for exactly that reason).
#
# Content sections are shown based on the AUTHENTICATED role (never the
# active work mode alone), via navigation.permissions.can_access_workspace
# -- the same single source of truth already used everywhere else in the
# app for authorization. A Social Worker sees only the Practitioner
# section; a Supervisor/Programme Manager sees Practitioner + Manager
# (since they can work in both); a System Administrator sees everything
# (Practitioner, Manager -- since December 2026 -- and System
# Administration).
# This mirrors, not duplicates, the real page-access rules -- it never
# grants access to a page a role can't actually open.

T = init_language()
user_name, user_role = init_identity(T)
render_nav(T, page_name="help")
render_identity_footer(T)

with error_boundary("help", T=T, user_name=user_name, user_role=user_role):
    H = T["help"]

    st.title(H["page_title"])

    st.subheader(H["intro_title"])
    st.write(H["intro_body"])
    st.info(H["guardrail_note"])

    # December 2026 (product owner's decision): the first-time walkthrough
    # is OPEN by default, so a new user sees it without clicking. Every
    # other section below stays folded. Each step starts with its number
    # in bold (not a Markdown list, so the numbers always show as written).
    with st.expander(H["journey_title"], expanded=True):
        for step in H["journey_steps"]:
            st.markdown(step)
        # Supervisors and Programme Managers start in Manager mode after
        # signing in, so they are told how to reach the reflection screen.
        # December 2026: shown only to roles that START in Manager mode --
        # the System Administrator can now open Manager mode too, but
        # starts in System Administration, so this note would be wrong.
        if default_workspace_for_role(user_role) == "Manager":
            st.info(H["journey_manager_note"])

    st.divider()

    # --- Practitioner workspace: Social Worker, Supervisor, Programme
    # Manager, System Administrator can all open Practitioner mode. ---
    if can_access_workspace(user_role, "Practitioner"):
        st.header(H["practitioner_title"])

        with st.expander(H["doc_section_title"], expanded=False):
            st.write(H["doc_section_body"])
            if SAVE_ORIGINAL_TEXT:
                st.write(H["original_saved_note"].format(months=ORIGINAL_TEXT_RETENTION_MONTHS))

        with st.expander(H["reflection_section_title"], expanded=False):
            st.write(H["reflection_section_body"])
            st.write(H["cards_note"])
            # The eight lenses, in the order and with the exact names shown
            # on the cards (the names come from the cards' own texts, so
            # Help can never drift from the screen).
            st.markdown(f"**{H['dimensions_title']}**")
            for dim in H["dimensions"]:
                label = T["section_labels"].get(dim["key"], dim["key"])
                st.markdown(f"- **{label}** \u2014 {dim['desc']}")

        with st.expander(H["growth_section_title"], expanded=False):
            st.write(H["growth_section_body"])
            st.write(H["delete_note"].format(hours=DELETION_WINDOW_HOURS))

        st.divider()

    # --- Manager workspace: Supervisor, Programme Manager and (since
    # December 2026) System Administrator. ---
    if can_access_workspace(user_role, "Manager"):
        st.header(H["manager_title"])

        # Since 15 November 2026 Manager mode holds Pattern Review only
        # (Reflection History was removed). It is for Supervisors,
        # Programme Managers and, since December 2026, the System
        # Administrator (services/pattern_access.py).
        if can_review_patterns(user_role):
            with st.expander(H["pattern_review_section_title"], expanded=False):
                st.write(H["pattern_review_section_body"].format(
                    minimum=PATTERN_MIN_TEXTS, maximum=PATTERN_MAX_MONTHS))
                # December 2026: the same journey as numbered steps.
                for step in H["pattern_review_steps"]:
                    st.markdown(step.format(
                        minimum=PATTERN_MIN_TEXTS, maximum=PATTERN_MAX_MONTHS))

        st.divider()

    # --- System Administration: System Administrator only. ---
    if can_access_workspace(user_role, "System Administration"):
        st.header(H["admin_title"])
        st.write(H["admin_section_body"])
        st.divider()

    # --- Shown to everyone, regardless of role. ---
    st.header(H["report_problem_title"])
    st.write(H["report_problem_body"])

    st.header(H["privacy_title"])
    for point in H["privacy_points"]:
        st.markdown(f"- {point}")