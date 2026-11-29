import anthropic
import json
import re
import threading
import time
import traceback
from contextlib import contextmanager
from config import (
    ANTHROPIC_API_KEY, SIMULATE_RATE_LIMIT_ERROR, CLAUDE_REQUEST_TIMEOUT_SECONDS,
    REQUEST_DEDUP_TTL_MINUTES, CLAUDE_REPORT_TIMEOUT_SECONDS,
)
from services.anonymizer import anonymize, labels_note
from services.error_log import log_error
from services import request_dedup
from services import usage_ledger
from services.cost_pricing import estimate_anthropic_cost
from rdi.companions.prompt_builder import (
    build_companion_prompt, build_companion_conversation_prompt, build_analysis_report_prompt,
)

CLAUDE_MODEL = "claude-sonnet-5-5"


def _record_claude_usage(operation, started_at, message=None, success=True,
                          error_type=None, companion_key=None):
    """
    Service Cost & Usage Monitor instrumentation (see
    services/usage_ledger.py). Records exactly what happened for ONE
    Claude API call attempt, using ACTUAL token usage from the API
    response -- never estimated from max_tokens. Fire-and-forget and
    fully defensive: this can never affect the reflection itself (see
    usage_ledger.record_usage()'s own docstring for the reliability
    guarantees).
    """
    latency_ms = int((time.monotonic() - started_at) * 1000)
    usage = getattr(message, "usage", None) if message is not None else None
    input_tokens = getattr(usage, "input_tokens", None) if usage else None
    output_tokens = getattr(usage, "output_tokens", None) if usage else None
    cache_read = getattr(usage, "cache_read_input_tokens", None) if usage else None
    cache_creation = getattr(usage, "cache_creation_input_tokens", None) if usage else None

    cost, model_recognized = estimate_anthropic_cost(
        CLAUDE_MODEL,
        input_tokens=input_tokens or 0,
        output_tokens=output_tokens or 0,
        cache_read_tokens=cache_read or 0,
        cache_creation_tokens=cache_creation or 0,
    )

    usage_ledger.record_usage(
        "anthropic", operation,
        input_tokens=input_tokens, output_tokens=output_tokens,
        cache_read_tokens=cache_read, cache_creation_tokens=cache_creation,
        estimated_cost_usd=cost if input_tokens or output_tokens else 0.0,
        cost_is_estimate=not model_recognized,
        success=success, latency_ms=latency_ms, model=CLAUDE_MODEL,
        metadata={"companion": companion_key, "error_type": error_type},
    )

# Scalability pass (September pilot hardening): explicit per-call
# timeout instead of the SDK default (several minutes) -- see
# config.py:CLAUDE_REQUEST_TIMEOUT_SECONDS for why. Applies to every
# call made through this client (generate_reflection(),
# generate_companion_reflection(), continue_companion_conversation()).
client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY, timeout=CLAUDE_REQUEST_TIMEOUT_SECONDS)

# ---------------------------------------------------------------------
# Lens and report calls: no hidden retries (29 November 2026, Batch 2)
# ---------------------------------------------------------------------
# The client above keeps the Anthropic library's own automatic retries
# (up to 2 more calls inside every call) for the chat. For the lens and
# analysis-report calls those hidden retries are switched OFF: the app
# retries itself, with one clear policy and a total time budget
# (rdi/orchestrator.py, services/analysis_report.py, services/ai_retry.py).
# Before, one stuck lens could make up to 3 x 3 = 9 calls.
#
# The time limit of one try is set by the caller with call_time_limit()
# (per thread, so the eight lenses running at once each keep their own),
# without changing the functions' arguments.
_call_limits = threading.local()


@contextmanager
def call_time_limit(seconds):
    """Inside this block, a lens or report call made by THIS thread may
    take at most `seconds`. Without it, the default limit is used."""
    previous = getattr(_call_limits, "seconds", None)
    _call_limits.seconds = seconds
    try:
        yield
    finally:
        _call_limits.seconds = previous


def _retry_free_client(default_seconds):
    """The shared client with the library's automatic retries switched
    off and this try's time limit (call_time_limit(), or the default)."""
    seconds = getattr(_call_limits, "seconds", None) or default_seconds
    return client.with_options(max_retries=0, timeout=seconds)

LANG_INSTRUCTIONS = {
    "Español": "Responde completamente en español.",
    "Euskera": "Erantzun osorik euskaraz.",
    "English": "Respond entirely in English.",
}


def generate_reflection(text: str, lang: str = "Español"):
    # NOTE: kept exactly as-is. This is the original single-call path
    # (all 8 dimensions in one prompt, reflection_prompt.txt). It is no
    # longer called by rdi/orchestrator.py, which now uses
    # generate_companion_reflection() below instead, but this function is
    # left in place as a simple rollback if the companion split ever
    # needs to be reverted.

    # Anonymize before any text leaves the system and reaches the API.
    # This is the single point where all callers are protected, per
    # NFR-019 / NFR-020 (controlled AI data sharing, anonymisation
    # support) in the Technical Operations Documentation.
    safe_text = anonymize(text, lang)

    system_prompt = open("reflection_prompt.txt", "r", encoding="utf-8").read()
    lang_instruction = LANG_INSTRUCTIONS.get(lang, LANG_INSTRUCTIONS["Español"])
    full_system_prompt = system_prompt + "\n\n" + lang_instruction

    _started = time.monotonic()
    try:
        message = client.messages.create(
            model="claude-sonnet-5-5",
            max_tokens=3000,
            system=full_system_prompt,
            messages=[
                {
                    "role": "user",
                    "content": f"""
DOCUMENT:
{safe_text}
Return structured reflection JSON only.
""",
                }
            ],
        )
    except Exception as e:
        _record_claude_usage("legacy_single_call_reflection", _started, success=False,
                              error_type=type(e).__name__)
        raise
    _record_claude_usage("legacy_single_call_reflection", _started, message=message)

    # Safely extracts the text block, ignoring ThinkingBlocks
    raw = next((block.text for block in message.content if getattr(block, "type", None) == "text"), "")

    # Clean markdown backticks if the model wrapped the JSON output
    cleaned_raw = raw.strip()
    if cleaned_raw.startswith("```"):
        lines = cleaned_raw.splitlines()
        if lines[0].startswith("```"):
            lines.pop(0)
        if lines and lines[-1].startswith("```"):
            lines.pop()
        cleaned_raw = "\n".join(lines).strip()

    try:
        return json.loads(cleaned_raw)
    except Exception:
        return {
            "error": "Failed to parse JSON",
            "raw": raw
        }


def generate_companion_reflection(companion: dict, safe_text: str, lang: str = "Español"):
    """
    Generate a reflection for ONE companion (one dimension) only.

    Unlike generate_reflection(), this expects `safe_text` to already be
    anonymized -- the orchestrator anonymizes once and reuses the result
    across all 8 companion calls, rather than repeating that work 8
    times for the same document.

    `companion` is one entry from rdi.companions.COMPANIONS.

    Returns either:
      - {"observation": "...", "questions": [...]}
      - {"error": "...", "raw": "..."}  -- same error shape as
        generate_reflection(), so callers can handle both the same way.

    QA testing hook (Test B -- Rate Limit): if config.SIMULATE_RATE_LIMIT_ERROR
    is on, this raises a fake rate-limit error immediately, before any
    real API call is made -- see config.py for how to enable/disable it.
    """
    if SIMULATE_RATE_LIMIT_ERROR:
        raise Exception(
            "Simulated for testing (Test B): 429 rate_limit_error - "
            "Number of request tokens has exceeded your per-minute rate limit"
        )

    system_prompt = build_companion_prompt(companion)
    lang_instruction = LANG_INSTRUCTIONS.get(lang, LANG_INSTRUCTIONS["Español"])
    # Explains the anonymiser's placeholders, in the language of the
    # reflection ([PERSONA 1], [DIRECCIÓN], ...), so the AI never
    # speculates about them.
    full_system_prompt = system_prompt + "\n\n" + labels_note(lang) + "\n\n" + lang_instruction

    _companion_key = companion.get("key") if isinstance(companion, dict) else None
    _started = time.monotonic()
    try:
        message = _call_companion_model(full_system_prompt, safe_text)
    except Exception as e:
        _record_claude_usage("companion_reflection", _started, success=False,
                              error_type=type(e).__name__, companion_key=_companion_key)
        raise
    _record_claude_usage("companion_reflection", _started, message=message,
                          companion_key=_companion_key)

    raw = next((block.text for block in message.content if getattr(block, "type", None) == "text"), "")
    stop_reason = getattr(message, "stop_reason", None)

    cleaned_raw = raw.strip()
    if cleaned_raw.startswith("```"):
        lines = cleaned_raw.splitlines()
        if lines[0].startswith("```"):
            lines.pop(0)
        if lines and lines[-1].startswith("```"):
            lines.pop()
        cleaned_raw = "\n".join(lines).strip()

    try:
        return json.loads(cleaned_raw)
    except Exception:
        # PI-003 observability: record WHY parsing failed whenever we can
        # tell, so a still-truncated response (should now be rare at 1024
        # tokens, but not impossible for an unusually long observation) is
        # immediately distinguishable in logs/admin tooling from a
        # genuinely malformed response, instead of both looking identical
        # as a bare "Failed to parse JSON". See
        # services/issue_fingerprint.py's new "Response Truncated
        # (max_tokens)" rule, which reads this exact message text.
        error_label = "Failed to parse JSON"
        if stop_reason == "max_tokens":
            error_label = "Failed to parse JSON (response truncated: max_tokens reached)"
        return {
            "error": error_label,
            "raw": raw,
            "stop_reason": stop_reason,
        }


# The model used for the one-shot companion reflections. Defined once so
# the saved-findings feature can record exactly which model produced each
# finding (services/findings_store.py) without repeating the string.
COMPANION_MODEL = "claude-sonnet-5-5"


def _call_companion_model(full_system_prompt, safe_text):
    # 29 November 2026 (Batch 2): no hidden library retries; the time limit
    # of this try comes from call_time_limit() (default: 60 s).
    return _retry_free_client(CLAUDE_REQUEST_TIMEOUT_SECONDS).messages.create(
        model=COMPANION_MODEL,
        # PI-003 root-cause fix (production incident, see rdi/orchestrator.py
        # and services/issue_fingerprint.py's "Invalid Model Response" rule):
        # this was 600. A single dimension's JSON (observation + 1-3
        # reflective questions, phrased as full, warm sentences per
        # rdi/companions/prompt_builder.py's SHARED_FRAME/SELF_CHECK, and
        # in Spanish by default -- which typically runs ~15-20% more
        # tokens than the equivalent English for the same content) could
        # legitimately need more than 600 tokens to complete. When it did,
        # the Anthropic API truncated the response mid-JSON (stop_reason
        # "max_tokens"), json.loads() below failed on the incomplete
        # object, and that companion silently disappeared as a "couldn't
        # be parsed" failure -- exactly the "Invalid Model Response"
        # pattern services/issue_fingerprint.py already documents as "the
        # single most common failure mode in practice". This was the
        # dominant, reproducible cause of the ~6-7/8 companion counts seen
        # in production baseline testing (PI-003), not a network/API
        # reliability problem -- retrying the same 600-token call three
        # times (rdi/orchestrator.py's MAX_ATTEMPTS) mostly just repeated
        # the same truncation.
        #
        # 1024 gives roughly 70% more headroom -- comfortably above what
        # this companion's JSON shape needs even for a longer Spanish
        # observation plus 3 full questions -- while staying well short
        # of the old single-call budget (3000 tokens for all 8 sections
        # combined; see generate_reflection() above). Anthropic only
        # bills for tokens actually generated, so this raises the CEILING,
        # not automatic per-call cost: a companion whose reply already
        # fit in 600 tokens costs exactly the same as before. Only the
        # companions that were previously being truncated now generate
        # their remaining ~unused tokens (up to ~424 additional output
        # tokens each) -- see the accompanying implementation report for
        # the estimated cost impact at this pilot's volume.
        # Saved-findings Stage 1: raised from 1024 to 1280 because each
        # companion's JSON now also carries up to two short exact
        # passages ("evidence", ~60-100 tokens), and this budget must
        # never again be tight enough to truncate a reply mid-JSON (the
        # PI-003 failure described above). Like the earlier raise, this
        # is a CEILING, not a cost: Anthropic bills only for tokens
        # actually generated. The real added cost is the evidence text
        # itself -- see FINDINGS_STORAGE.md for the estimate.
        # November 2026 (direct, grounded analysis): raised from 1280 to
        # 2000. Each lens now writes a 2-4 sentence analysis and tags every
        # quote with its type, in Spanish by default; the room must never
        # be tight enough to cut a reply mid-JSON. Still a ceiling, not a
        # cost.
        max_tokens=2000,
        system=full_system_prompt,
        messages=[
            {
                "role": "user",
                "content": f"""
DOCUMENT:
{safe_text}
Return structured reflection JSON only.
""",
            }
        ],
    )


def continue_companion_conversation(companion: dict, safe_text: str, initial_observation: str,
                                     initial_questions, conversation_history, professional_message: str,
                                     lang: str = "Español", requested_by: str = "", people=None):
    """
    Sprint 6/7: continue a free-text reflective conversation for ONE
    companion's opportunity, inside the Reflection Workspace.

    Reliability-hardening pass (September pilot) -- `requested_by`
    (the practitioner's name, optional/backward-compatible) enables
    duplicate-request protection via services.request_dedup: the exact
    same person sending the exact same message, in the exact same
    conversation, at the exact same point (same companion + same
    number of turns so far) within a short window is recognized as a
    duplicate (a double click, a slow-connection resend) and answered
    with {"duplicate": True} instead of making a second Claude call.
    Callers that don't pass requested_by simply get no duplicate
    protection (the original behavior) -- this is purely additive.

    Unlike generate_companion_reflection(), this does NOT ask for JSON.
    It returns plain text -- one short conversational reply -- or an
    error dict on failure, in the same {"error": ..., "raw": ...} shape
    used elsewhere so callers can handle both paths identically. When
    the failure is an unexpected exception (the Anthropic API call
    itself failing), the dict also carries "issue_id"/"error_id" --
    the failure is logged via services/error_log.py:log_error() first,
    the same way rdi/orchestrator.py logs a Complete Failure, so the
    page can show the SAME standard "Something went wrong" screen with
    a real reference number instead of a generic, unlogged message.

    Parameters
    ----------
    companion : one entry from rdi.companions.COMPANIONS
    safe_text : the already-anonymized document text (reused from the
        original orchestrator run -- never re-anonymized here, and the
        raw/original document is never seen by this function or the API)
    initial_observation, initial_questions : what this companion raised
        originally, so the model has the full context of what's being
        explored
    conversation_history : list of {"role": "professional"|"ai",
        "content": str} for turns that already happened in this
        opportunity's conversation (NOT including professional_message)
    professional_message : the practitioner's newest message, to be
        answered now

    Sprint 7 -- prompt caching
    --------------------------
    Every turn of a given opportunity's conversation resends the exact
    same system prompt and the exact same "DOCUMENT + original
    observation" context block -- only the conversation history and the
    newest message actually change turn to turn. Those two repeating
    pieces are marked with `cache_control: {"type": "ephemeral"}`, so
    from the 2nd turn onward Anthropic reuses the cached prefix instead
    of reprocessing it, at a fraction of normal input-token cost.

    This changes nothing the professional sees or how the model
    responds -- caching only affects what Anthropic charges to reprocess
    already-seen content, never the content or quality of the reply.

    Two things worth knowing:
    - Cached blocks need to be at least ~1,024 tokens to actually cache
      (Anthropic's minimum for Sonnet-class models). Below that, the
      marker is simply ignored and billing is unaffected -- a short
      case note plus system prompt may not always clear this bar, and
      that's fine, it just means this particular conversation doesn't
      benefit.
    - The cache entry expires after a short idle window (currently ~5
      minutes). A conversation the practitioner returns to after a long
      pause will simply re-cache on its next turn rather than error.

    November 2026 -- privacy gate for what the practitioner TYPES
    -------------------------------------------------------------
    The document (`safe_text`) was already anonymized, but the
    practitioner's own messages in this conversation were sent to Claude
    exactly as typed -- so a client's name or age written in the chat box
    left the system. Every professional message (the new one and the
    earlier ones in `conversation_history`) now goes through the same
    anonymize() as the document before anything is sent. If anonymizing
    fails for any reason, NOTHING is sent: the function returns an error
    dict with "privacy_blocked": True (and a logged reference number) --
    there is no fallback to the text as typed. The practitioner still sees
    their own words on screen; only the AI receives the protected version.

    November 2026: messages are anonymised in the language of the
    reflection (`lang`) and, when `people` (the document's
    anonymizer.PersonNumbers, kept only in the browser session) is given,
    with the same person numbers as the document -- "Ane" is [PERSONA 1]
    in the chat if she is [PERSONA 1] in the text.
    """
    try:
        safe_message = anonymize(professional_message or "", lang, people)
        safe_history = [
            {
                "role": turn.get("role"),
                "content": (
                    turn.get("content", "") if turn.get("role") == "ai"
                    else anonymize(turn.get("content", "") or "", lang, people)
                ),
            }
            for turn in (conversation_history or [])
        ]
    except Exception as exc:
        error_id, issue_id = log_error(
            page="reflection_space (workspace conversation, anonymise)",
            error_type="AnonymisationFailed",
            message=(
                f"Anonymisation raised {type(exc).__name__}. The message was "
                "not sent to any AI provider."
            ),
            traceback_text=None,
            traceback_unavailable_reason=(
                "Deliberately not recorded: a traceback could contain parts "
                "of the practitioner's message."
            ),
            context={"companion": companion.get("key")},
            severity="error",
        )
        return {"error": "Anonymisation failed", "raw": "", "privacy_blocked": True,
                "issue_id": issue_id, "error_id": error_id}
    if not safe_message.strip():
        return {"error": "Anonymisation failed", "raw": "", "privacy_blocked": True,
                "issue_id": None, "error_id": None}

    system_prompt = build_companion_conversation_prompt(companion)
    lang_instruction = LANG_INSTRUCTIONS.get(lang, LANG_INSTRUCTIONS["Español"])
    # Explains the anonymiser's placeholders -- see above.
    full_system_prompt = system_prompt + "\n\n" + labels_note(lang) + "\n\n" + lang_instruction

    context_block = f"""
DOCUMENT:
{safe_text}

Your original observation was:
{initial_observation}

Your original reflective question(s) were:
{chr(10).join(f"- {q}" for q in (initial_questions or []))}
"""

    # Cache breakpoint 1: the system prompt. Identical for every turn of
    # every conversation about this companion+language combination.
    system_param = [
        {
            "type": "text",
            "text": full_system_prompt,
            "cache_control": {"type": "ephemeral"},
        }
    ]

    # Cache breakpoint 2: the document + original observation. Identical
    # for every turn of THIS opportunity's conversation. Anthropic caches
    # everything up to and including this block (system + this message),
    # so this is the point where the big, reusable prefix ends.
    messages = [
        {
            "role": "user",
            "content": [
                {
                    "type": "text",
                    "text": context_block,
                    "cache_control": {"type": "ephemeral"},
                }
            ],
        },
        {"role": "assistant", "content": "Understood -- I'll keep exploring this with them."},
    ]

    # Everything after the cache breakpoint is genuinely new each turn,
    # so it's sent as plain (uncached) messages -- caching it wouldn't
    # help, since it never repeats identically.
    for turn in safe_history:
        role = "assistant" if turn.get("role") == "ai" else "user"
        messages.append({"role": role, "content": turn.get("content", "")})

    # Only the ANONYMISED message is ever sent (see the docstring).
    messages.append({"role": "user", "content": safe_message})

    # Duplicate-request protection (see this function's docstring and
    # services/request_dedup.py). Only active when a caller identifies
    # who's asking (requested_by) -- without it, this is a no-op and
    # behavior is exactly as before this pass.
    request_id = None
    if requested_by:
        request_id = request_dedup.fingerprint(
            "companion_conversation", requested_by, companion.get("key"),
            len(safe_history), safe_message,
        )
        claim_status = request_dedup.claim(
            request_id, "companion_conversation", ttl_minutes=REQUEST_DEDUP_TTL_MINUTES,
        )
        if claim_status != "claimed":
            # This exact message, from this exact person, in this exact
            # conversation, is already being answered (or was just
            # answered) -- do not make a second Claude call.
            return {"duplicate": True}

    try:
        _started = time.monotonic()
        message = client.messages.create(
            model="claude-sonnet-5-5",
            max_tokens=CHAT_REPLY_MAX_TOKENS,
            system=system_param,
            messages=messages,
        )
    except Exception as e:
        _record_claude_usage("companion_conversation", _started, success=False,
                              error_type=type(e).__name__, companion_key=companion.get("key"))
        if request_id:
            request_dedup.release(request_id)
        error_id, issue_id = log_error(
            page="reflection_space (workspace conversation)",
            error_type=type(e).__name__,
            message=str(e),
            traceback_text=traceback.format_exc(),
            context={"companion": companion.get("key")},
            severity="error",
        )
        return {"error": "API call failed", "raw": str(e), "issue_id": issue_id, "error_id": error_id}

    _record_claude_usage("companion_conversation", _started, message=message,
                          companion_key=companion.get("key"))

    raw = next((block.text for block in message.content if getattr(block, "type", None) == "text"), "")

    if not raw.strip():
        if request_id:
            request_dedup.release(request_id)
        return {"error": "Empty response", "raw": ""}

    # Surface cache stats for visibility (Sprint 10 research metrics can
    # persist these later; for now this is just an observability hook
    # and never affects behavior or the returned reply). The Service
    # Cost & Usage Monitor above already recorded these same numbers
    # into the ledger via _record_claude_usage(), so this print is now
    # a redundant but harmless secondary trace.
    usage = getattr(message, "usage", None)
    cache_read = getattr(usage, "cache_read_input_tokens", 0) if usage else 0
    cache_created = getattr(usage, "cache_creation_input_tokens", 0) if usage else 0
    if cache_read or cache_created:
        print(f"[prompt cache] companion={companion.get('key')} "
              f"cache_read_input_tokens={cache_read} cache_creation_input_tokens={cache_created}")

    if request_id:
        request_dedup.complete(request_id)

    # Safety net (24 November 2026): if a reply ever still reaches the
    # ceiling, show it only up to its last complete sentence instead of
    # stopping mid-word. No extra AI call.
    if getattr(message, "stop_reason", None) == "max_tokens":
        raw = trim_to_complete_sentence(raw)

    return {"reply": raw.strip()}


# 24 November 2026 (product owner): chat replies stopped mid-word ("Ahí se
# ve cóm") because the ceiling was 400 tokens. The instructions still ask
# for 1-4 sentences; the ceiling is now comfortably above that, so a reply
# always ends complete. A ceiling is not a cost: only the words Claude
# actually writes are billed (see SERVICE_USAGE_MONITORING.md).
CHAT_REPLY_MAX_TOKENS = 1000

_SENTENCE_END = re.compile(r"[.!?…](?:[\"'”’»)\]]*)(?=\s|$)")


def trim_to_complete_sentence(text):
    """The text up to and including its last complete sentence. If it has
    no complete sentence at all, cut at the last whole word and add "…"
    so a word is never shown half-written."""
    text = (text or "").rstrip()
    ends = list(_SENTENCE_END.finditer(text))
    if ends:
        return text[:ends[-1].end()]
    if " " in text:
        return text[:text.rindex(" ")].rstrip(" ,;:") + "…"
    return text


# ---------------------------------------------------------------------
# Analysis report ("Informe de análisis", November 2026)
# ---------------------------------------------------------------------
# One extra call per reflection, after the eight lenses: it brings their
# results together (see services/analysis_report.py for the checks made
# on its answer). Room for the reply: a ceiling, not a cost.
ANALYSIS_REPORT_MAX_TOKENS = 6000
ANALYSIS_REPORT_OPERATION = "analysis_report"


def _strip_fence(raw):
    cleaned = (raw or "").strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if lines and lines[0].startswith("```"):
            lines.pop(0)
        if lines and lines[-1].startswith("```"):
            lines.pop()
        cleaned = "\n".join(lines).strip()
    return cleaned


def generate_analysis_report(safe_text: str, lens_results_text: str, lang: str = "Español"):
    """
    Ask Claude for the analysis report. `safe_text` is the ANONYMISED
    document; `lens_results_text` the eight lenses' results as plain text
    (built by services/analysis_report.py from anonymised material only).

    Returns the parsed JSON dict, or {"error": ..., "raw": ...}. Raises
    if the API call itself fails (the caller retries and logs).
    """
    if SIMULATE_RATE_LIMIT_ERROR:
        raise Exception(
            "Simulated for testing (Test B): 429 rate_limit_error - "
            "Number of request tokens has exceeded your per-minute rate limit"
        )
    lang_instruction = LANG_INSTRUCTIONS.get(lang, LANG_INSTRUCTIONS["Español"])
    system = build_analysis_report_prompt() + "\n\n" + labels_note(lang) + "\n\n" + lang_instruction
    started = time.monotonic()
    try:
        # 29 November 2026 (Batch 2): no hidden library retries, and a time
        # limit that fits the 6,000-token reply room (default 120 s; see
        # config.CLAUDE_REPORT_TIMEOUT_SECONDS).
        message = _retry_free_client(CLAUDE_REPORT_TIMEOUT_SECONDS).messages.create(
            model=COMPANION_MODEL,
            max_tokens=ANALYSIS_REPORT_MAX_TOKENS,
            system=system,
            messages=[{
                "role": "user",
                "content": (
                    f"DOCUMENT:\n{safe_text}\n\nRESULTS OF THE EIGHT LENSES:\n"
                    f"{lens_results_text}\n\nReturn the analysis report JSON only."
                ),
            }],
        )
    except Exception as e:
        _record_claude_usage(ANALYSIS_REPORT_OPERATION, started, success=False,
                              error_type=type(e).__name__)
        raise
    _record_claude_usage(ANALYSIS_REPORT_OPERATION, started, message=message)

    raw = next((b.text for b in message.content if getattr(b, "type", None) == "text"), "")
    cleaned = _strip_fence(raw)
    try:
        return json.loads(cleaned)
    except Exception:
        start, end = cleaned.find("{"), cleaned.rfind("}")
        if start != -1 and end > start:
            try:
                return json.loads(cleaned[start:end + 1])
            except Exception:
                pass
    label = "Failed to parse JSON"
    if getattr(message, "stop_reason", None) == "max_tokens":
        label = "Failed to parse JSON (response truncated: max_tokens reached)"
    return {"error": label, "raw": raw}