"""
One clear retry policy for the lens and report calls (29 November 2026,
Batch 2 -- see SERVICE_USAGE_MONITORING.md, "Time limits and retries").

The Anthropic library's own automatic retries are switched OFF for the
lens and report calls (services/reflection_service.py), so every retry is
the app's own, visible and counted. This module decides, after a failed
try:

  - whether trying again can help at all, and
  - how long to wait first,

always inside the total time budget the caller gives it.

Rules
-----
- Worth retrying: "overloaded" (529), "rate limited" (429), server errors
  (500 and above), request timeouts (408), the call running out of time
  and lost connections. If Anthropic says how long to wait ("retry-after"),
  exactly that wait is used. Otherwise a short pause that grows each time
  (about 1 s, then about 2 s, plus a small random spread so many calls do
  not retry at the same moment).
- A reply that could not be read is retried after the same short pause as
  before Batch 2 (0.75 s, then 1.5 s, plus a little spread).
- Never retried: errors that cannot succeed on a second try -- an invalid
  request (400), a wrong or blocked API key (401, 403), something not found
  (404), a conflict (409), a request that is too large (413) or one that
  cannot be processed (422).
- An unknown kind of error is retried (as before Batch 2), with the short
  growing pause.
- The wait always counts inside the total budget: if it would not leave at
  least CLAUDE_RETRY_MIN_TRY_SECONDS for the try itself, there is no retry.

Nothing here ever sees, logs or stores any text.
"""

import random
import time
from email.utils import parsedate_to_datetime

from config import CLAUDE_RETRY_MIN_TRY_SECONDS

MIN_TRY_SECONDS = CLAUDE_RETRY_MIN_TRY_SECONDS

# Short growing pause when Anthropic does not say how long to wait.
ERROR_PAUSE_SECONDS = 1.0
ERROR_PAUSE_JITTER_SECONDS = 0.4

# Pause after a reply that could not be read (unchanged from before
# Batch 2: rdi/orchestrator.py RETRY_BACKOFF_SECONDS / RETRY_JITTER_SECONDS).
BAD_REPLY_PAUSE_SECONDS = 0.75
BAD_REPLY_JITTER_SECONDS = 0.4

# HTTP status codes that can never succeed on a second identical try.
NEVER_RETRY_STATUS = frozenset({400, 401, 403, 404, 409, 413, 422})

# Retry-after values larger than this are treated as "no retry possible
# in time" anyway; the cap only protects against a nonsense header.
_MAX_RETRY_AFTER_SECONDS = 600.0

NEVER = "never"
RETRY = "retry"


def _status_code(exc):
    status = getattr(exc, "status_code", None)
    if status is None:
        response = getattr(exc, "response", None)
        status = getattr(response, "status_code", None)
    try:
        return int(status) if status is not None else None
    except (TypeError, ValueError):
        return None


def retry_after_seconds(exc):
    """The wait Anthropic asked for, in seconds, or None. Reads the
    "retry-after-ms" and "retry-after" headers of the error's response
    (seconds, or an HTTP date). Never raises."""
    try:
        response = getattr(exc, "response", None)
        headers = getattr(response, "headers", None)
        if not headers:
            return None
        ms = headers.get("retry-after-ms")
        if ms is not None:
            value = float(ms) / 1000.0
            if 0 <= value <= _MAX_RETRY_AFTER_SECONDS:
                return value
        raw = headers.get("retry-after")
        if raw is None:
            return None
        try:
            value = float(raw)
        except (TypeError, ValueError):
            when = parsedate_to_datetime(str(raw))
            value = when.timestamp() - time.time()
        if value < 0:
            return 0.0
        return value if value <= _MAX_RETRY_AFTER_SECONDS else None
    except Exception:
        return None


def classify(exc):
    """RETRY or NEVER for an exception raised by a lens or report call."""
    status = _status_code(exc)
    if status is not None:
        if status in NEVER_RETRY_STATUS:
            return NEVER
        return RETRY
    name = type(exc).__name__
    if name in ("BadRequestError", "AuthenticationError", "PermissionDeniedError",
                "NotFoundError", "ConflictError", "RequestTooLargeError",
                "UnprocessableEntityError"):
        return NEVER
    # Timeouts, lost connections, the testing switch's simulated rate
    # limit (a plain Exception mentioning 429) and anything unknown.
    return RETRY


def _fits(wait, remaining_seconds):
    if wait is None:
        return None
    if remaining_seconds is None:
        return wait
    if remaining_seconds - wait < MIN_TRY_SECONDS:
        return None
    return wait


def wait_after_error(exc, attempt, remaining_seconds):
    """Seconds to wait before the next try after `exc`, or None if there
    must be no further try (an error that can never succeed, or not
    enough time left in the budget). `attempt` is the try that just
    failed (1 for the first)."""
    if classify(exc) == NEVER:
        return None
    hinted = retry_after_seconds(exc)
    if hinted is not None:
        wait = hinted
    else:
        wait = ERROR_PAUSE_SECONDS * (2 ** max(0, attempt - 1)) + random.uniform(0, ERROR_PAUSE_JITTER_SECONDS)
    return _fits(wait, remaining_seconds)


def wait_after_bad_reply(attempt, remaining_seconds):
    """Seconds to wait before the next try after a reply that could not
    be read, or None if not enough time is left in the budget."""
    wait = BAD_REPLY_PAUSE_SECONDS * max(1, attempt) + random.uniform(0, BAD_REPLY_JITTER_SECONDS)
    return _fits(wait, remaining_seconds)


def try_time_limit(per_try_seconds, remaining_seconds):
    """The time limit for the next try: the per-try limit, or what is left
    of the budget if that is less (never below MIN_TRY_SECONDS)."""
    if remaining_seconds is None:
        return per_try_seconds
    return max(MIN_TRY_SECONDS, min(per_try_seconds, remaining_seconds))
