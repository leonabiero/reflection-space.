"""
Analysis report ("Informe de análisis") -- November 2026
=========================================================

EDE project team (approved by the project leads): after the eight lens
cards, a report brings their results together. It is made by ONE extra
Claude call (services/reflection_service.py:generate_analysis_report),
which receives only ANONYMISED material: the anonymised document and the
eight lenses' results (themselves written from that anonymised text).

This module builds what that call receives, checks what comes back, and
decides what happens if it fails:

  - Only the five evidence types are kept (bias, stereotype, prejudice,
    loaded_label, incoherence); the framework area must be 1 to 5.
  - Every quote is checked word for word against the anonymised text
    (services/evidence.py). A quote that cannot be found is removed and
    counted; the item stays, without a quote.
  - At most MAX_ITEMS items; texts are capped. The AI writes no questions
    (any it still sends are ignored); the questions shown with the report
    are the lenses' own. (Live test of 29 Nov 2026) The report call picks
    the 4-5 strongest of them by number ("question_picks"); without a
    valid choice, the first question of each card is shown, up to 5
    (questions_to_show).
  - Two attempts. If both fail, the reflection is still shown with all its
    lens cards; the page shows a short notice and a Retry button. The
    failure is logged once (no case text in the log).
  - (29 November 2026, Batch 2) Each attempt may take at most 120 s and
    both together at most 150 s; an error that can never succeed is not
    retried (services/ai_retry.py). Since Batch 2 the report is written in
    the background after the cards are shown (rdi/reflection_job.py).

Like the lenses' results, the report is shown and then forgotten: it is
never saved.
"""

import time
import traceback

from services.evidence import verify_quotes, clean_type, EVIDENCE_TYPES
from services.ai_text import as_text, as_text_list

# (December 2026, testers' feedback of 26 Nov 2026) The report is shorter:
# at most 6 detected items, most important first, and no questions of its
# own -- the lenses' questions are gathered under the report instead
# (gather_lens_questions). It was 10 items and 2 questions.
MAX_ITEMS = 6
MAX_ATTEMPTS = 2
FRAMEWORK_AREAS = (1, 2, 3, 4, 5)

_SUMMARY_MAX = 1200
_WHY_MAX = 600
_QUESTION_MAX = 400


def _clean_str(value, limit):
    # Plain text or a small object such as {"question": ..., "type": ...}
    # (the AI sometimes sends those): its text is read, never dropped.
    return as_text(value)[:limit]


def build_lens_results_text(findings, labels=None):
    """The eight lenses' results as plain text for the report call.
    `findings`: the orchestrator's findings list ({"module", "observation",
    "questions", "evidence"}). `labels`: {module key: lens name}.

    (December 2026) The lenses' questions are no longer sent: the report
    writes no questions, and the lens questions are shown with it as they
    are. This also saves a little cost."""
    labels = labels or {}
    parts = []
    for f in findings or []:
        lines = [f"## {labels.get(f.get('module'), f.get('module'))}"]
        observation = as_text(f.get("observation"))
        if observation:
            lines.append(f"Analysis: {observation}")
        for e in f.get("evidence") or []:
            if not isinstance(e, dict):
                continue
            kind = e.get("type") or "unclassified"
            lines.append(f'Quote ({kind}): "{as_text(e.get("quote"))}"')
        parts.append("\n".join(lines))
    return "\n\n".join(parts) if parts else "(No lens found anything notable.)"


def validate_report(obj, safe_text, questions=None):
    """The cleaned report, or None if the answer is not usable.

    Returns {"summary": str, "items": [{"type", "area", "quote", "why"}],
    "unverified_quote_count": int}. (December 2026) No "questions": any the
    AI still sends are ignored.

    (Live test of 29 Nov 2026) `questions`: the numbered lens questions the
    report call was given. If the AI's "question_picks" are valid
    (clean_question_picks), the chosen questions' exact text is added as
    "question_picks". An invalid choice never makes the report unusable:
    the screen then uses the backup rule (questions_to_show).
    """
    if not isinstance(obj, dict) or "error" in obj:
        return None
    raw_items = obj.get("items")
    if not isinstance(raw_items, list):
        raw_items = []
    items = []
    unverified = 0
    for raw in raw_items:
        if not isinstance(raw, dict):
            continue
        kind = clean_type(raw.get("type"))
        try:
            area = int(raw.get("area"))
        except (TypeError, ValueError):
            area = None
        why = _clean_str(raw.get("why"), _WHY_MAX)
        if kind is None or area not in FRAMEWORK_AREAS or not why:
            continue
        quote = ""
        proposed = raw.get("quote")
        if isinstance(proposed, str) and proposed.strip():
            verified, bad = verify_quotes([{"quote": proposed, "type": kind}], safe_text or "")
            if verified:
                quote = verified[0]["quote"]
            else:
                unverified += max(1, bad)
        items.append({"type": kind, "area": area, "quote": quote, "why": why})
        if len(items) >= MAX_ITEMS:
            break

    summary = _clean_str(obj.get("summary"), _SUMMARY_MAX)
    if not summary and not items:
        return None
    report = {"summary": summary, "items": items, "unverified_quote_count": unverified}
    if questions:
        picks = clean_question_picks(obj.get("question_picks"), questions)
        if picks:
            report["question_picks"] = picks
    return report


# (Live test of 29 Nov 2026) The report showed all 16 lens questions, many
# near-repeats. The report call now picks the 4-5 strongest BY NUMBER; it
# never writes or rewrites a question. If its choice is missing or invalid,
# the backup rule is the first question of each card, up to 5.
MAX_SHOWN_QUESTIONS = 5
MIN_PICKED_QUESTIONS = 4


def lens_questions_in_card_order(findings):
    """The lens questions as the report screen gathers them: in card order
    (rdi/conversation_builder.py), each once. `findings`: the orchestrator's
    findings ({"module", "questions", ...})."""
    from rdi.conversation_builder import CONVERSATION_ORDER
    order = {key: i for i, key in enumerate(CONVERSATION_ORDER)}
    ordered = sorted((f for f in findings or [] if isinstance(f, dict)),
                     key=lambda f: order.get(f.get("module"), len(order)))
    return gather_lens_questions([f.get("questions") for f in ordered])


def build_numbered_questions_text(questions):
    """The lens questions, numbered from 1, for the report call."""
    lines = [f"{n}. {q}" for n, q in enumerate(questions or [], start=1)]
    return "LENS QUESTIONS (numbered, for \"question_picks\"):\n" + "\n".join(lines) if lines else ""


def _pick_number(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, str) and value.strip().isdigit():
        return int(value.strip())
    return None


def clean_question_picks(raw, questions):
    """The chosen questions' exact text, or None if the choice is not
    usable. Only numbers that exist are kept (each once, in the order
    given), at most 5; at least 4 are needed (all of them if there are
    fewer than 4 questions)."""
    questions = list(questions or [])
    if not isinstance(raw, list) or not questions:
        return None
    chosen, seen = [], set()
    for value in raw:
        number = _pick_number(value)
        if number is None or not 1 <= number <= len(questions) or number in seen:
            continue
        seen.add(number)
        chosen.append(questions[number - 1])
        if len(chosen) >= MAX_SHOWN_QUESTIONS:
            break
    if len(chosen) < min(MIN_PICKED_QUESTIONS, len(questions)):
        return None
    return chosen


def fallback_questions(question_lists):
    """Backup rule: the first question of each lens, in card order, without
    repeats (the same check as gather_lens_questions), up to 5."""
    firsts = []
    for questions in question_lists or []:
        texts = [q for q in as_text_list(questions) if q.strip()]
        if texts:
            firsts.append([texts[0]])
    return gather_lens_questions(firsts)[:MAX_SHOWN_QUESTIONS]


def questions_to_show(report, question_lists):
    """The questions shown under the report and in the download.
    `question_lists`: one list per lens that found something, in card order.

    The report's choice ("question_picks") if it is there and still matches
    the lens questions word for word; otherwise -- also for a report made
    before this change -- the backup rule."""
    gathered = gather_lens_questions(question_lists)
    picks = report.get("question_picks") if isinstance(report, dict) else None
    if isinstance(picks, list) and gathered:
        by_key = {_question_key(q): q for q in gathered}
        chosen, seen = [], set()
        for pick in picks:
            key = _question_key(as_text(pick))
            if key in by_key and key not in seen:
                seen.add(key)
                chosen.append(by_key[key])
        if chosen and len(chosen) >= min(MIN_PICKED_QUESTIONS, len(gathered)):
            return chosen[:MAX_SHOWN_QUESTIONS]
    return fallback_questions(question_lists)


def _question_key(question):
    """Two questions are the same if they differ only in capitals, spaces
    or the punctuation around them."""
    return " ".join(question.lower().split()).strip(" ¿?¡!.,;:«»\"'")


def gather_lens_questions(question_lists):
    """(December 2026, testers' feedback of 26 Nov 2026) The lenses'
    questions, gathered for the analysis report: in card order, each one
    once. `question_lists`: one list (or anything as_text_list reads) per
    lens, in card order. No AI is called; nothing is saved."""
    gathered, seen = [], set()
    for questions in question_lists or []:
        for q in as_text_list(questions):
            q = q.strip()[:_QUESTION_MAX]
            key = _question_key(q)
            if not key or key in seen:
                continue
            seen.add(key)
            gathered.append(q)
    return gathered


def area_text(area, area_names, label_format):
    """The framework area as people see it (December 2026, testers'
    feedback): "Área: Sistema de valores implícito" -- the name only, no
    number. `area_names`: T["ar_area_names"] ({"1".."5": name});
    `label_format`: T["ar_area_label"] ("Área: {name}")."""
    key = as_text(area)
    name = (area_names or {}).get(key, key)
    if not name:
        return ""
    try:
        return label_format.format(name=name)
    except Exception:
        return name


def report_items(report):
    """The detected items to show: at most MAX_ITEMS, so a report made
    before the change (up to 10 items) also shows the 6 most important."""
    items = (report or {}).get("items") if isinstance(report, dict) else None
    return list(items)[:MAX_ITEMS] if isinstance(items, list) else []


def generate_report(safe_text, findings, lang="Español", labels=None, attempts=MAX_ATTEMPTS):
    """Make the report. Returns {"report": dict} or {"error": str,
    "root_cause_detail": dict}. Never raises; never logs (the caller logs
    once).

    29 November 2026 (Batch 2) -- one clear retry policy
    (services/ai_retry.py): each try may take at most
    config.CLAUDE_REPORT_TIMEOUT_SECONDS (120 s) and all tries together at
    most config.CLAUDE_REPORT_TIME_BUDGET_SECONDS (150 s). Before a retry
    the app waits as Anthropic asks ("retry-after") or for a short growing
    pause; an error that can never succeed (for example an invalid request)
    is not retried. The number of tries is unchanged (MAX_ATTEMPTS, or 1
    for the practitioner's Retry button)."""
    from services.reflection_service import generate_analysis_report, call_time_limit
    from services import ai_retry
    from config import CLAUDE_REPORT_TIMEOUT_SECONDS, CLAUDE_REPORT_TIME_BUDGET_SECONDS
    lens_text = build_lens_results_text(findings, labels)
    # (Live test of 29 Nov 2026) The lens questions, numbered, so the report
    # can pick the strongest by number.
    questions = lens_questions_in_card_order(findings)
    if questions:
        lens_text += "\n\n" + build_numbered_questions_text(questions)
    last ={"error": "Analysis report could not be generated", "raw": "", "traceback": None}
    total = max(1, attempts)
    deadline = time.monotonic() + CLAUDE_REPORT_TIME_BUDGET_SECONDS
    for attempt in range(1, total + 1):
        remaining = deadline - time.monotonic()
        if attempt > 1 and remaining < ai_retry.MIN_TRY_SECONDS:
            break
        try:
            with call_time_limit(ai_retry.try_time_limit(CLAUDE_REPORT_TIMEOUT_SECONDS, remaining)):
                answer = generate_analysis_report(safe_text, lens_text, lang)
        except Exception as exc:
            last = {"error": "API call failed", "raw": str(exc), "traceback": traceback.format_exc()}
            if attempt >= total:
                break
            wait = ai_retry.wait_after_error(exc, attempt, deadline - time.monotonic())
            if wait is None:
                break
            time.sleep(wait)
            continue
        report = validate_report(answer, safe_text, questions)
        if report is not None:
            return {"report": report}
        last = {"error": (answer or {}).get("error", "Report reply was not usable"),
                "raw": "", "traceback": None}
        if attempt >= total:
            break
        wait = ai_retry.wait_after_bad_reply(attempt, deadline - time.monotonic())
        if wait is None:
            break
        time.sleep(wait)
    return last


def log_report_failure(failure, lang, manual=False):
    """One log entry for a failed report (never any case text)."""
    from services.error_log import log_error
    from services.issue_fingerprint import classify_reflection_failure_root_cause
    root = classify_reflection_failure_root_cause(
        failure.get("error", ""), failure.get("raw", ""), failure.get("traceback"),
    )
    try:
        return log_error(
            page="reflection_space (analysis report)",
            error_type="AnalysisReportFailed",
            message=(f"The analysis report could not be generated"
                     f"{' (practitioner retry)' if manual else ''}. Root cause: {root}. "
                     "The lens cards were still shown."),
            traceback_text=failure.get("traceback"),
            traceback_unavailable_reason=None if failure.get("traceback") else (
                "No Python exception: the reply could not be used. The reply itself "
                "is not stored because logs must not contain case content."
            ),
            context={"lang": lang, "manual_retry": manual},
            severity="warning",
            title_override=f"Analysis Report Failed – {root}",
            root_cause_hint=root,
        )
    except Exception:
        return None, None


def all_quotes(findings, report, text=None):
    """Every typed, verified quote from the lenses and the report, as
    [{"quote", "type"}] -- what the highlighted text showed (removed from
    the results screen on 1 December 2026; still used by the tests that
    check one type per passage).

    (26 November 2026) With `text` (the anonymised text), every quote of
    the same passage gets the one agreed type (services/quote_types.py),
    so the highlighted text shows the same type as the report and the
    cards. `findings` must then be in card order."""
    if text is not None:
        from services.quote_types import agree_types
        lenses, report = agree_types(text, [(f or {}).get("evidence") or [] for f in findings or []], report)
        findings = [{"evidence": ev} for ev in lenses]
    quotes = []
    for f in findings or []:
        for e in f.get("evidence") or []:
            if isinstance(e, dict) and e.get("quote") and e.get("type") in EVIDENCE_TYPES:
                quotes.append({"quote": e["quote"], "type": e["type"]})
    for item in (report or {}).get("items") or []:
        if item.get("quote") and item.get("type") in EVIDENCE_TYPES:
            quotes.append({"quote": item["quote"], "type": item["type"]})
    return quotes
