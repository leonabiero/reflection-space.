"""
Pattern Explorer access rules
===============================

Who may open the pattern explorer. It is for EDE's management team:
Supervisors and Programme Managers (October 2026) and, since December
2026, the System Administrator as well (product owner's decision: EDE's
System Administrator is part of the management team reviewing the app).
This reverses the 15 November 2026 decision that left the System
Administrator out. Pattern Review only ever shows the report -- never a
text, a quotation or who wrote anything -- so no privacy rule changes.
To change access later, change PATTERN_REVIEW_ROLES here; every check in
the app reads this one set.

The check is enforced in the DATA layer (services/pattern_text_store.py
checks the role in every function that reads texts or reports), not just
by hiding the page link, so a direct URL or a manipulated request cannot
bypass it.
"""

PATTERN_REVIEW_ROLES = frozenset({"Supervisor", "Programme Manager", "System Administrator"})


def can_review_patterns(role):
    """True if this authenticated role may use the pattern explorer."""
    return role in PATTERN_REVIEW_ROLES


def require_pattern_role(role):
    """Raise PermissionError unless `role` may use the pattern explorer."""
    if not can_review_patterns(role):
        raise PermissionError("Not permitted to use the pattern explorer")
