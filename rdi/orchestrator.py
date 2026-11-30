"""
Reflection Orchestrator
=========================

Sprint 4: now runs the 8 reflection companions (see rdi/companions/) as
independent, parallel API calls instead of one combined call.

Design choices worth knowing about:

- Anonymization happens ONCE here, before fan-out, and the anonymized
  text is reused for all 8 calls -- not re-anonymized 8 times.
- Calls run in parallel (via a thread pool), not sequentially, so total
  latency stays close to a single call rather than 8x slower.
- The merged result is reshaped back into the exact same flat dict shape
  services.reflection_service.generate_reflection() used to return, so
  services.reflection_log.log_reflection() -- and therefore the Learning
  page's theme counts -- needed ZERO changes.
- Partial failure is expected and handled: if some companions fail
  (timeout, parse error, etc.) while others succeed, the ones that
  succeeded are still shown. Only if ALL 8 fail does this behave like the
  old single-call error case.

Sprint 6 addition
------------------
The anonymized `safe_text` produced here is now included in the return
value (key "safe_text"). The Reflection Workspace needs it to continue a
conversation about an opportunity later, without re-anonymizing the
document or ever sending the raw/original text to the API a second time.
This is purely additive -- every existing key in the return dict is
unchanged.

UX pass -- automatic retry for transient failures
-----------------------------------------------------
Previously, a single failed API call (network hiccup, a rate limit, an
empty/unparseable response) for one companion permanently marked that
dimension as failed for the whole reflection, and the practitioner would
see a "1 reflection area(s) couldn't be generated this time" notice --
even though the underlying cause was almost always transient and would
have succeeded on a second try.

Each companion call now goes through _generate_companion_with_retry()
below, which retries the SAME call (same prompt, same model, same
max_tokens -- nothing about what is asked of the model changes) up to
MAX_ATTEMPTS times, with a short backoff between attempts, before that
companion is counted as failed. Generation still only "completes" (i.e.
run_reflection() returns) once every companion has been attempted this
way -- the ThreadPoolExecutor + as_completed() loop already waited for
every future before returning, and that is unchanged; retries just
happen *inside* each future instead of the future giving up after one
try.

This means the practitioner-facing "couldn't be generated" notice should
now be rare -- it only appears if a companion fails MAX_ATTEMPTS times in
a row, which is a much stronger signal of a genuine (not transient)
problem than a single failed call ever was.

Cost note: retries only fire on failures, which are expected to be
uncommon -- a successful first attempt (the normal case) costs exactly
what it always did, with zero extra calls. Only companions that
genuinely fail make one or two extra calls before succeeding or finally
giving up. See the accompanying handoff notes for projected monthly cost
impact at this pilot's volume.

Phase 3 -- Reflection Generation is ONE operation, not 8
-----------------------------------------------------------
Previously, _generate_companion_with_retry() called services.error_log's
log_error() itself, per companion, the moment that ONE companion
exhausted its retries -- while the other 7 companions might still be
running. This meant:
  - A single reflection generation request where, say, 3 companions
    failed for the exact same underlying reason produced 3 separate
    log_error() calls (and, if a run_reflection() call is repeated by
    many practitioners, could scatter across MULTIPLE issue numbers --
    defeating Phase 2's "one issue, many occurrences" design, because
    companion identity was implicitly part of what got logged even
    though it was never part of the fingerprint's intent).
  - A "Complete Failure" (all 8 failed) was ALSO logged a 9th time, as
    a separate "AllCompanionsFailed" summary -- redundant with the 8
    individual logs already written for the exact same event.
  - The practitioner-facing failure screen for a Complete Failure
    (services/reflection_session.py -> pages/reflection_space.py)
    showed a generic "couldn't process the response" message with NO
    issue reference number at all -- not the same calm, numbered
    screen every other unexpected error in the app produces.

Reflection Generation is now treated, end to end, as ONE operation with
exactly three outcomes -- Success, Partial Success, Complete Failure --
and _generate_companion_with_retry() no longer logs anything itself; it
only ever returns a result (success, or a failure detail dict). ALL
logging now happens once, in run_reflection() below, after every
companion has finished, based on the OVERALL outcome:

  - Success (0 failures): nothing is logged at all.
  - Partial Success (1-7 failures): exactly ONE log_error() call,
    severity "warning", title "Partial Reflection Generation". The
    reflection is still shown -- see run_reflection()'s return value
    and pages/reflection_space.py's non-blocking st.warning(). Failed
    companion NAMES are attached as evidence (the `context` dict) on
    this one occurrence -- they are evidence of what happened, never
    issues of their own.
  - Complete Failure (all 8 failed): exactly ONE log_error() call,
    severity "error", title "Reflection Generation Failed -- {root
    cause}". The practitioner sees the same numbered "Something went
    wrong" screen as any other unexpected error (see
    services/error_log.py:render_application_error_screen).

Both the Partial Success and Complete Failure log_error() calls pass a
root_cause_hint (see services/issue_fingerprint.py:
classify_reflection_failure_root_cause and build_fingerprint) -- the
DOMINANT root cause across whichever companions failed this run, out of
a fixed set (Anthropic Authentication / Rate Limit / Network Timeout /
Invalid Model Response / Unknown). This is what makes issue grouping
follow ROOT CAUSE rather than companion identity: two runs that both
fail because of, say, a Claude API rate limit collapse into the SAME
issue regardless of which companions happened to be the ones rate-limited,
while a run that fails for a genuinely different reason (an auth problem,
say) becomes a different issue, exactly as intended.
Concurrency control (September pilot hardening -- "Change 11: Claude
concurrency control")
------------------------------------------------------------------------
Everything above governs ONE reflection's 8 companion calls. Nothing
above bounds how many reflections (each still fanning out to its own 8
parallel calls) can be running at the same moment, org-wide -- at this
pilot's target scale (up to ~1000 social workers, even if only a
fraction are ever concurrently active) that has no ceiling by default,
which risks account-level Claude API overload exactly the way an
unbounded per-user cost guard doesn't (services/rate_limiter.py already
caps cost per person, but says nothing about how many DIFFERENT
people's reflections can be in flight at once).

run_reflection() now acquires one slot from a process-wide
threading.Semaphore (`_reflection_semaphore`, sized by
config.CLAUDE_MAX_CONCURRENT_REFLECTIONS) before doing anything else,
and releases it once the whole operation (all retries, all 8
companions) has finished, success or failure. This deliberately gates
at the RELECTION level, not the companion level -- the 8-way
ThreadPoolExecutor fan-out inside one reflection is completely
unchanged (same parallelism, same latency, same retry behavior, same
quality), so a person generating a reflection while the app is under
load sees the same output as always, just possibly after a short wait
for a free slot.

The acquire is a bounded wait (config.CLAUDE_REFLECTION_QUEUE_TIMEOUT_
SECONDS), which is the "queue" behavior: a request made while every
slot is busy simply waits (Streamlit's existing spinner already covers
this -- see pages/reflection_space.py) for the next slot to free up,
rather than being rejected outright. Only if no slot frees up within
that window does the request give up -- treated as its own Complete-
Failure-shaped outcome (one log_error() call, same numbered "Something
went wrong" screen as any other unexpected failure), with a
friendly_message explaining this was a capacity/timing issue, not a
bug, so the person isn't misled into thinking something is broken.

Saved-findings Stage 1 addition
---------------------------------
Each companion now also proposes up to two exact supporting passages
("evidence"). After all companions finish, every proposed passage is
checked against the anonymized text the model was given
(services/evidence.py) -- only passages that really appear in that text
are kept, the rest are counted and dropped. run_reflection() returns the
verified results as additive keys ("findings", "module_status", "model",
"prompt_version") so the page can save them (services/findings_store.py).
Every pre-existing key and shape in the return value is unchanged, and
nothing here adds an API call.

November 2026 -- analysis report and typed evidence
-----------------------------------------------------
Each verified quote now also carries its type (bias / stereotype /
prejudice / loaded_label) when the AI gave a valid one. After the eight
lenses have finished -- still inside the same concurrency slot -- ONE
extra call writes the analysis report (services/analysis_report.py). It
is returned as the additive key "analysis_report" (None if it failed;
"analysis_report_failed" is then True). A failed report is logged once
and never stops the lens cards from being shown. Nothing is saved.

29 November 2026 -- cards first, one retry policy (Batch 2)
------------------------------------------------------------
- run_reflection(..., defer_report=True) returns as soon as the eight
  lenses are done, with a "report_task" that the background job
  (rdi/reflection_job.py) calls once to write the report. The concurrency
  slot is kept until the report has finished, so the capacity limit counts
  the report exactly as before. Without defer_report nothing changes.
- run_reflection(..., progress=...) reports live progress (counts only).
- Retries: the Anthropic library no longer retries on its own inside a try
  (services/reflection_service.py). Each lens gets up to MAX_ATTEMPTS (3)
  tries, each at most CLAUDE_REQUEST_TIMEOUT_SECONDS, all together at most
  CLAUDE_LENS_TIME_BUDGET_SECONDS; the wait before a retry and which
  errors are never retried are decided by services/ai_retry.py.

27 November 2026 -- step timing (Batch 1, measurement only)
------------------------------------------------------------
run_reflection() takes an optional `timer` (services/reflection_timing.
Stopwatch). When given, it records how long each lens took (in its own
thread), the wait for all eight, and the report -- times only, never any
text. Without it (the default) everything runs exactly as before.
"""

import random
import threading
import time
import traceback
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed

from config import (
    CLAUDE_MAX_CONCURRENT_REFLECTIONS, CLAUDE_REFLECTION_QUEUE_TIMEOUT_SECONDS,
    CLAUDE_REQUEST_TIMEOUT_SECONDS, CLAUDE_LENS_TIME_BUDGET_SECONDS,
)
from services.anonymizer import anonymize
from services import ai_retry
from services.reflection_service import generate_companion_reflection, COMPANION_MODEL, call_time_limit
from services.evidence import verify_quotes
from services.quote_types import limit_repeated_quotes
from services.ai_text import as_text, as_text_list
from services import analysis_report
from rdi.companions.prompt_builder import PROMPT_VERSION
from services.error_log import log_error
from services.issue_fingerprint import classify_reflection_failure_root_cause
from rdi.companions import COMPANIONS
from rdi.reflection_objects import ReflectiveOpportunity

# How many total attempts one companion gets before it's counted as a
# genuine (non-transient) failure. 3 means: try once, and if that fails,
# retry up to 2 more times.
MAX_ATTEMPTS = 3

# Backoff between attempts, in seconds, multiplied by the attempt number
# (1st retry waits ~0.75s, 2nd retry waits ~1.5s) -- long enough to ride
# out a brief rate-limit or network hiccup, short enough not to make the
# practitioner wait noticeably longer for the (rare) companion that
# needed a retry.
RETRY_BACKOFF_SECONDS = 0.75

# Small random jitter added on top of the backoff above (September
# pilot hardening, "review retry storms"). Without jitter, every
# companion (and, at higher traffic, every practitioner's companions)
# that fails for the SAME shared root cause -- e.g. a genuine Claude
# API rate-limit window -- retries at the exact same fixed delay,
# recreating the same burst of simultaneous requests a moment later
# instead of spreading it out. This does not change MAX_ATTEMPTS, does
# not change which failures are retried, and does not meaningfully
# lengthen a normal (non-retried) reflection's latency.
RETRY_JITTER_SECONDS = 0.4

# Process-wide cap on how many reflections (NOT individual companion
# calls) may be actively generating at once -- see the module docstring
# ("Concurrency control") above. Sized from config so it can be tuned
# via CLAUDE_MAX_CONCURRENT_REFLECTIONS without a code change.
_reflection_semaphore = threading.Semaphore(CLAUDE_MAX_CONCURRENT_REFLECTIONS)


def _generate_companion_with_retry(companion, safe_text, lang):
    """
    Run generate_companion_reflection() for ONE companion, retrying on
    failure before giving up.

    A "failure" here is either an exception raised by the API call
    itself (network error, timeout, rate limit, etc.) or the same
    {"error": ..., "raw": ...} shape generate_companion_reflection()
    already returns when it can't parse a valid response. Both are
    treated as transient and worth retrying -- neither changes the
    prompt, the model, or max_tokens on the retried call.

    Returns the same shape generate_companion_reflection() always
    returned: either {"observation": ..., "questions": [...]} as soon
    as one attempt succeeds, or {"error": ..., "raw": ...,
    "traceback": ...|None}, only after MAX_ATTEMPTS attempts have all
    failed.

    Phase 3: this function no longer logs anything itself -- see the
    module docstring above. It only reports what happened; deciding
    whether that adds up to a Partial Success or a Complete Failure
    (and logging exactly once for the whole operation) is
    run_reflection()'s job, once every companion has finished.
    """
    last_result = {"error": "Failed to generate reflection", "raw": "", "traceback": None}

    # 29 November 2026 (Batch 2) -- one clear retry policy
    # (services/ai_retry.py). The Anthropic library no longer retries on
    # its own inside a try (services/reflection_service.py), each try may
    # take at most CLAUDE_REQUEST_TIMEOUT_SECONDS, and all tries of this
    # lens together at most CLAUDE_LENS_TIME_BUDGET_SECONDS. Before a retry
    # the wait follows Anthropic's "retry-after" (or a short growing
    # pause); errors that can never succeed are not retried.
    deadline = time.monotonic() + CLAUDE_LENS_TIME_BUDGET_SECONDS
    for attempt in range(1, MAX_ATTEMPTS + 1):
        remaining = deadline - time.monotonic()
        if attempt > 1 and remaining < ai_retry.MIN_TRY_SECONDS:
            break
        error = None
        try:
            with call_time_limit(ai_retry.try_time_limit(CLAUDE_REQUEST_TIMEOUT_SECONDS, remaining)):
                result = generate_companion_reflection(companion, safe_text, lang)
        except Exception as e:
            # Capture the REAL traceback here, at the moment the
            # exception is caught -- this is the one place it exists.
            error = e
            result = {"error": "API call failed", "raw": str(e), "traceback": traceback.format_exc()}

        if result and "error" not in result:
            return result

        last_result = result
        if attempt >= MAX_ATTEMPTS:
            break
        # September pilot hardening (kept): a small random jitter on top
        # of the pause, so companions failing for the same shared root
        # cause (e.g. an account-level rate limit) don't all retry at the
        # exact same moment and recreate the same burst a beat later.
        if error is not None:
            wait = ai_retry.wait_after_error(error, attempt, deadline - time.monotonic())
        else:
            wait = ai_retry.wait_after_bad_reply(attempt, deadline - time.monotonic())
        if wait is None:
            break
        time.sleep(wait)

    return last_result


def _dominant_root_cause(failure_details):
    """
    Given every failed companion's classified root cause (see
    classify_reflection_failure_root_cause), returns the single most
    common one -- this becomes the root_cause_hint for the ONE
    log_error() call covering the whole operation. Ties are broken by
    whichever cause was seen first, which is stable and good enough:
    this is a grouping label, not a precise diagnosis.
    """
    if not failure_details:
        return "Unknown"
    counts = Counter(d["root_cause"] for d in failure_details)
    return counts.most_common(1)[0][0]


def _representative_failure(failure_details):
    """
    Picks ONE failed companion's detail to supply the Traceback section
    for the single aggregated log_error() call -- preferring one that
    actually has a real traceback (a genuine Python exception) over one
    that doesn't, since that's strictly more useful evidence. Every
    companion's own detail (including ones NOT picked here) is still
    attached in full as the `context` dict -- this only decides which
    one's traceback gets to be THE traceback for the occurrence.
    """
    with_traceback = next((d for d in failure_details if d.get("traceback")), None)
    return with_traceback or failure_details[0]


def _merge_results(results, safe_text, context_description):
    """Merge the companions' results into the shapes the rest of the app
    uses. Failed companions are logged as empty/not flagged, same as a
    dimension the model found nothing notable in."""
    raw_result = {}
    opportunities = []
    findings = []
    module_status = {}
    checked = {}
    for companion in COMPANIONS:
        key = companion["key"]
        result = results.get(key)

        if result is None:
            raw_result[key] = {"observation": "", "questions": []}
            module_status[key] = "failed"
            continue

        # The AI sometimes sends a question (or the analysis) as a small
        # object instead of plain text -- e.g. {"question": ..., "type":
        # "bias"}. Turn both into plain text here, once, so every screen,
        # the report and the download get plain text (services/ai_text.py).
        observation = as_text(result.get("observation"))
        questions = as_text_list(result.get("questions"))
        raw_result[key] = {"observation": observation, "questions": questions}

        # Keep only passages that really appear, word for word, in the
        # anonymized text the model was given (services/evidence.py).
        evidence, unverified_count = verify_quotes(result.get("evidence"), safe_text)
        checked[key] = (observation, questions, evidence, unverified_count)

    # (Live test of 29 Nov 2026) The same passage may stay as evidence on at
    # most 2 cards (services/quote_types.py:limit_repeated_quotes), decided
    # in card order, before the cards are shown, saved or sent to the
    # analysis report. Only repeated quotes are removed; nothing is added.
    card_keys = [k for k in _card_order() if k in checked]
    tidied = limit_repeated_quotes(safe_text or "", [(k, checked[k][2]) for k in card_keys])
    for k, evidence in zip(card_keys, tidied):
        observation, questions, _, unverified_count = checked[k]
        checked[k] = (observation, questions, evidence, unverified_count)

    for companion in COMPANIONS:
        key = companion["key"]
        if key not in checked:
            continue
        observation, questions, evidence, unverified_count = checked[key]

        opportunity = ReflectiveOpportunity(
            trigger=key,
            context=context_description,
            focus=observation,
            invitation=questions,
            evidence=evidence,
            unverified_quote_count=unverified_count,
        )
        if not opportunity.is_empty():
            opportunities.append(opportunity)
            module_status[key] = "finding"
            findings.append({
                "module": key,
                "observation": observation,
                "questions": questions,
                "evidence": evidence,
                "unverified_quote_count": unverified_count,
            })
        else:
            module_status[key] = "no_finding"
    return raw_result, opportunities, findings, module_status


def _card_order():
    """The lens keys in the order the cards are shown
    (rdi/conversation_builder.py), then any other lens."""
    from rdi.conversation_builder import CONVERSATION_ORDER
    order = list(CONVERSATION_ORDER)
    return order + [c["key"] for c in COMPANIONS if c["key"] not in order]


def _timed_companion(companion, safe_text, lang, timer):
    """_generate_companion_with_retry() for one companion, timed into
    `timer` (services/reflection_timing.Stopwatch) as "lens_<key>". Runs
    in the companion's own thread; the Stopwatch is thread-safe. The
    timing never changes the result."""
    started = time.monotonic()
    try:
        return _generate_companion_with_retry(companion, safe_text, lang)
    finally:
        try:
            timer.record_since("lens_" + companion["key"], started)
        except Exception:
            pass


class _SlotRelease:
    """Frees the concurrency slot exactly once, from whichever thread
    finishes last (29 November 2026, Batch 2: with defer_report the slot
    is kept from the lenses until the report has finished)."""

    def __init__(self, semaphore):
        self._semaphore = semaphore
        self._lock = threading.Lock()
        self._released = False

    def __call__(self):
        with self._lock:
            if self._released:
                return
            self._released = True
        self._semaphore.release()


def _notify(progress, event, **data):
    """Tell the background job what is happening (live progress on the
    screen). Never breaks the reflection."""
    if progress is None:
        return
    try:
        progress(event, **data)
    except Exception:
        pass


def _make_report(safe_text, findings, lang, timer):
    """The analysis report from the lenses that worked. Never raises."""
    report_started = time.monotonic()
    try:
        outcome = analysis_report.generate_report(
            safe_text, findings, lang,
            labels={c["key"]: c["label"] for c in COMPANIONS},
        )
    except Exception as exc:   # never lose the lens cards over it
        outcome = {"error": "Analysis report failed", "raw": str(exc),
                   "traceback": traceback.format_exc()}
    if timer is not None:
        try:
            timer.record_since("analysis_report", report_started)
        except Exception:
            pass
    return outcome


def run_reflection(text, lang="Español", context_description="", people=None, timer=None,
                   progress=None, defer_report=False):
    """
    29 November 2026 (Batch 2) -- two optional additions, both off by
    default (without them everything runs exactly as before):

      - `progress`: a function called as progress(event, **data) for the
        live progress on the screen: "waiting_for_place", "lenses_started"
        (total=8), "lens_done" (done=n, total=8), "lenses_done",
        "report_started". It never receives any text.
      - `defer_report=True`: return as soon as the eight lenses have
        finished, WITHOUT the report, so the cards can be shown at once.
        The result then has "analysis_report_pending": True and a
        "report_task" function. Calling report_task() (once, from the
        background job -- rdi/reflection_job.py) writes the report, logs a
        failure once, and only then frees the concurrency slot, so the
        report still counts towards the capacity limit exactly as before.
        It returns {"analysis_report": dict|None,
        "analysis_report_failed": bool}.

    Generate a reflection by running all 8 companions in parallel and
    merging their results.

    Each companion is attempted up to MAX_ATTEMPTS times (see
    _generate_companion_with_retry()) before being counted as failed --
    generation only completes once every companion has been fully
    attempted this way.

    Phase 3: Reflection Generation is treated as ONE operation with
    exactly three outcomes (see the module docstring for the full
    reasoning) -- Success, Partial Success, and Complete Failure. This
    function is the ONLY place that decides which of the three
    happened and the ONLY place that logs anything about it; individual
    companion failures are evidence attached to that one decision, not
    separate events.

    Returns one of:
      - {"error": "...", "raw": "...", "issue_id": int|None,
         "error_id": int|None, "friendly_message": str|None} --
        Complete Failure: ALL 8 companions failed after every retry,
        OR (September pilot hardening) no concurrency slot freed up
        within CLAUDE_REFLECTION_QUEUE_TIMEOUT_SECONDS (see the module
        docstring's "Concurrency control" section). issue_id/error_id
        let the caller (pages/reflection_space.py) show the same
        numbered "Something went wrong" screen as any other unexpected
        error -- see services/error_log.py:render_application_error_screen.
        friendly_message is only set for the capacity-timeout case, and
        lets that screen explain (truthfully) that this was a timing/
        capacity issue rather than a bug.
      - {
          "opportunities": [ReflectiveOpportunity, ...],
          "raw": dict,                 -- for log_reflection(), unchanged shape
          "failed_count": int,         -- 0 on full Success
          "failed_labels": [str, ...], -- human-readable labels of any
                                           companions that failed EVERY
                                           attempt, for an honest,
                                           non-blocking notice (Partial
                                           Success -- failed_count > 0)
          "safe_text": str,            -- (Sprint 6) the anonymized
                                           document text used for this
                                           run, for reuse by the
                                           Reflection Workspace's
                                           follow-up conversations
        }
    """
    # Placeholders in the language of the reflection; `people` shares the
    # person numbering with the page (already-anonymised text passes
    # through unchanged).
    safe_text = anonymize(text, lang, people)

    merged = None
    report_outcome = None
    results = {}   # key -> companion result dict or None on failure
    failed_labels = []
    failure_details = []  # [{key, label, error_message, raw, traceback, root_cause}, ...]

    # September pilot hardening: acquire one process-wide concurrency
    # slot before making any Claude calls -- see the module docstring's
    # "Concurrency control" section and config.py:
    # CLAUDE_MAX_CONCURRENT_REFLECTIONS. This bounds how many
    # reflections (not companions) can be generating at once, org-wide;
    # the 8-way parallelism below is unchanged either way. A bounded
    # wait here is the "queue" behavior -- only if no slot frees up in
    # time do we give up and report a Complete-Failure-shaped, but
    # distinctly-labeled, outcome.
    semaphore = _reflection_semaphore
    queue_started = time.monotonic()
    slot_acquired = semaphore.acquire(blocking=False)
    if not slot_acquired:
        # Batch 2: tell the screen we are waiting for a free place.
        _notify(progress, "waiting_for_place")
        slot_acquired = semaphore.acquire(timeout=CLAUDE_REFLECTION_QUEUE_TIMEOUT_SECONDS)
    if timer is not None:
        try:
            timer.record_since("capacity_wait", queue_started)
        except Exception:
            pass
    if not slot_acquired:
        error_id, issue_id = log_error(
            page="reflection_space (generate reflection)",
            error_type="ReflectionCapacityTimeout",
            message=(
                f"No reflection-generation slot became free within "
                f"{CLAUDE_REFLECTION_QUEUE_TIMEOUT_SECONDS}s "
                f"(CLAUDE_MAX_CONCURRENT_REFLECTIONS="
                f"{CLAUDE_MAX_CONCURRENT_REFLECTIONS}). The app is at its "
                f"configured concurrent-reflection capacity; no Claude API "
                f"calls were made for this request."
            ),
            traceback_text=None,
            traceback_unavailable_reason=(
                "No exception was raised -- this is an expected capacity "
                "limit, not a failure. See config.py:"
                "CLAUDE_MAX_CONCURRENT_REFLECTIONS / "
                "CLAUDE_REFLECTION_QUEUE_TIMEOUT_SECONDS to tune it."
            ),
            context={
                "lang": lang,
                "max_concurrent_reflections": CLAUDE_MAX_CONCURRENT_REFLECTIONS,
                "queue_timeout_seconds": CLAUDE_REFLECTION_QUEUE_TIMEOUT_SECONDS,
            },
            severity="warning",
            title_override="Reflection Generation Delayed \u2013 App At Capacity",
            root_cause_hint="Capacity",
        )
        return {
            "error": "Failed to generate reflection",
            "raw": "No reflection-generation slot became available in time.",
            "issue_id": issue_id,
            "error_id": error_id,
            "friendly_message": (
                "Reflection Space is handling an unusually high number of "
                "requests right now. Please wait a moment and try again -- "
                "this isn't an error with your document."
            ),
        }

    release_slot = _SlotRelease(semaphore)
    slot_handed_over = False
    try:
        # 27 November 2026 (Batch 1 measurement): optional Stopwatch
        # (services/reflection_timing.py). Without one, the calls are made
        # exactly as before.
        lenses_started = time.monotonic()
        _notify(progress, "lenses_started", total=len(COMPANIONS))
        lenses_finished = 0
        with ThreadPoolExecutor(max_workers=len(COMPANIONS)) as executor:
            if timer is None:
                future_to_companion = {
                    executor.submit(_generate_companion_with_retry, companion, safe_text, lang): companion
                    for companion in COMPANIONS
                }
            else:
                future_to_companion = {
                    executor.submit(_timed_companion, companion, safe_text, lang, timer): companion
                    for companion in COMPANIONS
                }
            for future in as_completed(future_to_companion):
                companion = future_to_companion[future]
                try:
                    result = future.result()
                except Exception:
                    result = None

                if result is None or "error" in result:
                    results[companion["key"]] = None
                    failed_labels.append(companion["label"])
                    # Companion names are EVIDENCE attached to one
                    # occurrence, never issues of their own -- see the
                    # module docstring. Root cause is classified per
                    # companion here purely so _dominant_root_cause() can
                    # pick the single most common cause across all of
                    # them; no per-companion record is ever written to the
                    # database individually.
                    error_message = (result or {}).get("error", "no result returned")
                    raw = (result or {}).get("raw", "")
                    tb = (result or {}).get("traceback")
                    failure_details.append({
                        "key": companion["key"],
                        "label": companion["label"],
                        "error_message": error_message,
                        "raw": raw,
                        "traceback": tb,
                        "root_cause": classify_reflection_failure_root_cause(error_message, raw, tb),
                    })
                else:
                    results[companion["key"]] = result
                lenses_finished += 1
                _notify(progress, "lens_done", done=lenses_finished, total=len(COMPANIONS))

        if timer is not None:
            try:
                timer.record_since("lenses_total", lenses_started)
            except Exception:
                pass
        _notify(progress, "lenses_done")

        # November 2026: the analysis report, from the lenses that worked
        # (only if at least one did). Inside the same slot, so it counts
        # towards the same capacity limit.
        if len(failed_labels) < len(COMPANIONS):
            merged = _merge_results(results, safe_text, context_description)
            if defer_report:
                # Batch 2: the report is written later by the background
                # job (report_task below), which keeps this slot until
                # the report has finished.
                slot_handed_over = True
            else:
                report_outcome = _make_report(safe_text, merged[2], lang, timer)
    finally:
        # Always release, success or failure -- see the module
        # docstring's "Concurrency control" section. Post-processing
        # below (logging, merging results) deliberately happens AFTER
        # release, so a slot is freed for the next queued request as
        # soon as the actual Claude calls are done, not after this
        # function fully returns. (Batch 2: when the report is deferred,
        # report_task releases it instead, once the report is done.)
        if not slot_handed_over:
            release_slot()

    try:
        return _finish_reflection(
            results, merged, report_outcome, failed_labels, failure_details,
            safe_text, context_description, lang, timer, progress,
            release_slot if slot_handed_over else None,
        )
    except BaseException:
        # Whatever happens, a slot kept for a deferred report is freed.
        if slot_handed_over:
            release_slot()
        raise


def _finish_reflection(results, merged, report_outcome, failed_labels, failure_details,
                       safe_text, context_description, lang, timer, progress, release_slot):
    """Second half of run_reflection(): decide Success / Partial / Complete
    Failure, log once, and build the result. `release_slot` is set only
    when the report was deferred (Batch 2)."""
    total = len(COMPANIONS)
    failed = len(failed_labels)

    if failed == total:
        # --- Complete Failure: exactly ONE log_error() call. ---
        root_cause = _dominant_root_cause(failure_details)
        representative = _representative_failure(failure_details)
        error_id, issue_id = log_error(
            page="reflection_space (generate reflection)",
            error_type="ReflectionGenerationFailed",
            message=(
                f"All {total} reflection companions failed to return a valid "
                f"response. Root cause: {root_cause}. Failed companions: "
                f"{', '.join(failed_labels)}."
            ),
            traceback_text=representative.get("traceback"),
            traceback_unavailable_reason=None if representative.get("traceback") else (
                "None of the 8 companions raised a Python exception on their "
                "final attempt -- every one failed because its response could "
                "not be parsed into a valid reflection. Each companion's raw "
                "response is included in 'Relevant Context' below."
            ),
            context={
                "lang": lang,
                "failed_companions": failed_labels,
                "root_cause_by_companion": {d["label"]: d["root_cause"] for d in failure_details},
                "raw_responses_by_companion": {
                    d["label"]: str(d["raw"])[:500] for d in failure_details
                },
            },
            severity="error",
            title_override=f"Reflection Generation Failed \u2013 {root_cause}",
            root_cause_hint=root_cause,
        )
        return {
            "error": "Failed to generate reflection",
            "raw": "All reflection companions failed to return a valid response.",
            "issue_id": issue_id,
            "error_id": error_id,
            "friendly_message": None,
        }

    if failed > 0:
        # --- Partial Success: exactly ONE log_error() call, warning
        # severity, and generation still proceeds -- the practitioner
        # is never interrupted (see pages/reflection_space.py's
        # non-blocking st.warning() for failed_count > 0). ---
        root_cause = _dominant_root_cause(failure_details)
        representative = _representative_failure(failure_details)
        log_error(
            page="reflection_space (generate reflection)",
            error_type="PartialReflectionGeneration",
            message=(
                f"{failed} of {total} reflection companions failed to return a "
                f"valid response; the reflection was still produced with the "
                f"rest. Root cause: {root_cause}. Failed companions: "
                f"{', '.join(failed_labels)}."
            ),
            traceback_text=representative.get("traceback"),
            traceback_unavailable_reason=None if representative.get("traceback") else (
                "None of the failed companions raised a Python exception on "
                "their final attempt -- each failed because its response "
                "could not be parsed into a valid reflection. Each one's raw "
                "response is included in 'Relevant Context' below."
            ),
            context={
                "lang": lang,
                "failed_companions": failed_labels,
                "succeeded_count": total - failed,
                "root_cause_by_companion": {d["label"]: d["root_cause"] for d in failure_details},
                "raw_responses_by_companion": {
                    d["label"]: str(d["raw"])[:500] for d in failure_details
                },
            },
            severity="warning",
            title_override="Partial Reflection Generation",
            root_cause_hint=root_cause,
        )

    # Merge into the same flat shape generate_reflection() used to
    # return, so log_reflection() keeps working exactly as before.
    if merged is None:
        merged = _merge_results(results, safe_text, context_description)
    raw_result, opportunities, findings, module_status = merged

    if release_slot is not None:
        # Batch 2 (defer_report): the cards now, the report later.
        report_findings = list(findings)
        report_done = threading.Event()

        def report_task():
            """Write the report once, log a failure once, then free the
            concurrency slot. A second call does nothing."""
            if report_done.is_set():
                return {"analysis_report": None, "analysis_report_failed": True}
            report_done.set()
            try:
                _notify(progress, "report_started")
                outcome = _make_report(safe_text, report_findings, lang, timer)
            finally:
                release_slot()
            report_value = (outcome or {}).get("report")
            if report_value is None:
                try:
                    analysis_report.log_report_failure(outcome or {}, lang)
                except Exception:
                    pass
            return {"analysis_report": report_value, "analysis_report_failed": report_value is None}

        report = None
        report_failed = False
        extra = {"analysis_report_pending": True, "report_task": report_task}
    else:
        report = (report_outcome or {}).get("report")
        report_failed = report is None
        if report_failed and report_outcome is not None:
            analysis_report.log_report_failure(report_outcome, lang)
        extra = {}

    return {
        "opportunities": opportunities,
        "raw": raw_result,
        "failed_count": len(failed_labels),
        "failed_labels": failed_labels,
        "safe_text": safe_text,
        # Saved-findings Stage 1 (additive keys -- see module docstring).
        "findings": findings,
        "module_status": module_status,
        "model": COMPANION_MODEL,
        "prompt_version": PROMPT_VERSION,
        # November 2026 (additive): the analysis report, or None.
        "analysis_report": report,
        "analysis_report_failed": report_failed,
        # Batch 2 (only with defer_report): "analysis_report_pending" and
        # "report_task".
        **extra,
    }