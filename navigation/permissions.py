from typing import Dict

# ---------------------------------------------------------------------
# Role / Work-Mode separation
# ---------------------------------------------------------------------
# AUTHENTICATED ROLE  = the role the person actually logged in with
#                       (services.identity, st.session_state.user_role).
#                       This never changes for the duration of a session
#                       (it only changes on logout/new login).
#
# ACTIVE WORK MODE    = the workspace the authenticated user is CURRENTLY
#                       operating in (st.session_state.active_work_mode).
#                       A Supervisor, Programme Manager or System
#                       Administrator can switch into "Practitioner" work
#                       mode without ever losing their authenticated role
#                       or their permission to switch back.
#
# Work-mode values are intentionally kept identical to the workspace
# names already used throughout the app ("Practitioner", "Manager",
# "System Administration") so nothing else has to be renamed.
# ---------------------------------------------------------------------

# Reflection-only redesign (REFLECTIONS.md): the separate Documentation
# screen was merged into Reflection Space, so Practitioner mode now has
# two pages and lands on Reflection Space.
PRACTITIONER_PAGES = {"Reflection Space", "My Reflection"}
# November 2026: Learning, Research Metrics and Text Analysis were removed.
# 15 November 2026: Case History (Reflection History) was removed too --
# the AI's observations and questions are no longer saved, so it had no
# job left. Manager mode is now Pattern Review only, and lands there.
MANAGER_PAGES = {"Pattern Review"}

WORKSPACE_ORDER = ["Practitioner", "Manager", "System Administration"]

# Where switching INTO a work mode should land the user.
WORKSPACE_LANDING_PAGE = {
    "Practitioner": "pages/reflection_space.py",
    "Manager": "pages/pattern_explorer.py",
    "System Administration": "pages/system_administration.py",
}

# The work mode a role starts in immediately after login.
ROLE_DEFAULT_WORK_MODE = {
    "Social Worker": "Practitioner",
    "Supervisor": "Manager",
    "Programme Manager": "Manager",
    "System Administrator": "System Administration",
}


def can_access_workspace(role, workspace):
    """True if `role` (the AUTHENTICATED role) is permitted to operate in
    `workspace` (a work mode). This is the single source of truth for
    authorization -- it must be checked both for showing navigation AND
    for guarding direct page access, never just for hiding a sidebar
    link."""
    if role == "Social Worker":
        return workspace == "Practitioner"
    if role in {"Supervisor", "Programme Manager"}:
        return workspace in {"Manager", "Practitioner"}
    # December 2026 (product owner's decision, reversing 15 November
    # 2026): the System Administrator may also use Pattern Review
    # (services/pattern_access.py), so gets Manager mode back, while
    # keeping System Administration and Practitioner. Their start mode
    # after login is still System Administration (ROLE_DEFAULT_WORK_MODE).
    if role == "System Administrator":
        return workspace in {"System Administration", "Manager", "Practitioner"}
    return False


def available_workspaces(role):
    """All work modes this authenticated role is allowed to switch into,
    in a stable display order."""
    return [w for w in WORKSPACE_ORDER if can_access_workspace(role, w)]


def default_workspace_for_role(role):
    """The work mode a role should land in immediately after login."""
    return ROLE_DEFAULT_WORK_MODE.get(role, "Practitioner")


def landing_page_for_workspace(workspace):
    return WORKSPACE_LANDING_PAGE.get(workspace, "pages/reflection_space.py")


def can_switch_work_mode(role):
    """True if this authenticated role has more than one work mode
    available to it at all (i.e. the switcher should ever be shown for
    this person, in whichever work mode allows showing it)."""
    return len(available_workspaces(role)) > 1