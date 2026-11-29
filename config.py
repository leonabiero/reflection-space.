import os

# Claude API Key (set this in your environment OR paste directly for testing)
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")

# Google Gemini -- REMOVED (18 November 2026). No text had been sent to
# Gemini since 15 November 2026 (Pattern Review uses Claude), so the
# embedding service, its settings (GEMINI_API_KEY, EMBEDDING_MODEL,
# EMBEDDING_DIMENSIONS, MONTHLY_BUDGET_GEMINI_USD) and the google-genai
# package were removed. Any of those left in the hosting secrets are
# simply ignored and can be deleted.

# Qdrant -- REMOVED (November 2026). The Qdrant search service served the
# old document-based design and is no longer used. Any QDRANT_URL /
# QDRANT_API_KEY / QDRANT_COLLECTION_NAME / QDRANT_CAPACITY_VECTORS left
# in the hosting secrets is simply ignored and can be deleted.

APP_NAME = "Reflection Space"
# Optional deployment/version label, shown only inside diagnostic
# packages built by services/diagnostics.py (Phase 1 Diagnostic
# Engine) -- has no effect on anything else. Leave unset unless you
# want a specific build/release label to show up in the AI-ready
# diagnostic prompt.
APP_VERSION = os.getenv("APP_VERSION", "unspecified")
# Password to view the private visit log page (set this as a secret on Streamlit Cloud)
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "")

# Neon PostgreSQL connection string (set as a secret on Streamlit Cloud)
DATABASE_URL = os.getenv("DATABASE_URL", "")

# ---------------------------------------------------------------------
# Centralized operational constants (Change 8 -- Constants/config
# cleanup)
# ---------------------------------------------------------------------
#
# These were previously hard-coded, duplicated module-level constants
# scattered across services/draft_storage.py (DELETION_WINDOW_HOURS)
# and other modules. Moving them here means every deployment-
# tunable "how long/how many" knob for the storage layer lives in one
# place, consistent with how every other environment-configurable
# value in this app (ANTHROPIC_API_KEY, DATABASE_URL,
# etc.) is already defined here.
#
# Values are unchanged from their previous hard-coded defaults, so this
# is a pure relocation -- nothing about actual runtime behavior changes
# unless one of these environment variables is explicitly set.

# GDPR right-to-erasure: how long a soft-deleted case stays restorable
# in services/draft_storage.py before purge_expired_deletions() removes
# it permanently. Previously a hard-coded module constant in
# draft_storage.py.
DELETION_WINDOW_HOURS = int(os.getenv("DELETION_WINDOW_HOURS", "48"))

# ---------------------------------------------------------------------
# PostgreSQL connection pool sizing (services/db_pool.py)
# ---------------------------------------------------------------------
# Previously every services/*.py module called psycopg2.connect()
# directly, opening and tearing down a brand-new TCP/TLS connection to
# Postgres for every single read or write -- expensive on its own, and
# a real problem under concurrent Streamlit users (each connection
# also re-ran full schema DDL, see services/db_schema.py). These two
# knobs size the shared pool that replaces that pattern.
#
# DB_POOL_MIN_CONN: connections opened eagerly when the pool is first
# created (kept warm even when idle).
# DB_POOL_MAX_CONN: hard ceiling on concurrent connections this
# process will ever hold open. Neon's own documented limits are much
# higher than anything this app is likely to need (their pooled
# endpoint accepts up to 10,000 client connections, and even a small
# compute size allows several hundred concurrent connections to
# Postgres itself) -- so this number is chosen based on what this
# app's own real, tested concurrency needs, not a Neon ceiling.
#
# Reliability/performance fix (pre-warming): DB_POOL_MIN_CONN now
# defaults to the SAME value as DB_POOL_MAX_CONN, not a small number.
# Here's why. psycopg2's connection pool opens exactly DB_POOL_MIN_CONN
# connections up front, the moment the pool is first created (see
# services/db_pool.py's _get_pool()) -- and if left to psycopg2's own
# built-in behavior, it opens them ONE AT A TIME, each involving a
# real network round trip to Neon (measured at roughly 400-700ms each
# on real testing). With the old default of 1, that meant only ONE
# connection existed when the app started; every additional
# connection a concurrent user needed had to be opened fresh, one at a
# time, competing with everyone else also waiting for a connection at
# that same moment. Load testing (10 concurrent users) showed this
# producing a visible "staircase": the 2nd person waiting ~1.3s, the
# 3rd ~2.6s, the 4th ~4.1s, and so on -- because the pool was being
# built out DURING real user traffic instead of before it.
#
# With DB_POOL_MIN_CONN raised to match DB_POOL_MAX_CONN, all the
# connections this process will ever use are opened up front, the
# first time anything touches the database (in practice, very early
# in the app's startup) -- not spread out across whichever unlucky
# users happen to arrive while the pool is still growing. And thanks
# to a further fix (see services/db_pool.py's
# _prewarm_pool_in_parallel()), those connections are opened AT THE
# SAME TIME rather than one after another -- real testing brought the
# one-time cost of warming 10 connections down from roughly 16 seconds
# (sequential) to roughly 2 seconds (parallel).
#
# Raised from 10 to 20 (Aug 2026): real load testing at exactly 10
# concurrent users, doing a realistic mix of actions (not just
# logging in), showed genuine queueing for a database connection even
# with all 10 pre-warmed and healthy -- 10 people doing real work at
# once simply need more than 10 connections some of the time. 20
# gives real headroom above the tested 10-user case without opening
# so many that pre-warming or idle-connection overhead become a
# concern. If real testing at higher user counts (25+) shows the same
# pattern again, this may need to go higher still -- always re-test
# after changing it, don't just raise it and assume it's fixed.
DB_POOL_MIN_CONN = int(os.getenv("DB_POOL_MIN_CONN", "20"))
DB_POOL_MAX_CONN = int(os.getenv("DB_POOL_MAX_CONN", "20"))

# DB_POOL_HEALTH_RECHECK_SECONDS: a pooled connection is only re-verified
# with a liveness check (see services/db_pool.py) if it hasn't been
# successfully verified in at least this many seconds. Load testing
# (10 concurrent users) measured this liveness check costing a real,
# consistent ~350ms of network round-trip time on every single checkout
# -- worth paying occasionally to catch a connection Neon or the network
# silently dropped while idle, but not worth paying on every checkout of
# a connection that was just used and returned a moment ago. 30 seconds
# is comfortably shorter than the minutes-long idle windows where a
# connection actually risks going stale (e.g. Neon's autosuspend/
# compute-scale-to-zero behavior), so real staleness is still caught
# quickly -- this only skips redundant back-to-back re-checks during
# active use.
DB_POOL_HEALTH_RECHECK_SECONDS = int(os.getenv("DB_POOL_HEALTH_RECHECK_SECONDS", "30"))

# DB_POOL_MAX_REPLACE_ATTEMPTS: when a pooled connection turns out to be
# dead (see services/db_pool.py's liveness check above), the pool
# discards it and fetches a replacement. Previously that replacement
# was handed to the caller without ever being checked itself -- if it
# also happened to be dead (plausible if several connections went
# stale around the same time, e.g. after a period of inactivity or a
# brief network blip), the caller would get handed a connection
# guaranteed to fail on first real use, surfacing as a confusing
# downstream database error instead of being caught here. This caps
# how many times get_conn() will discard-and-fetch-again before giving
# up and raising a clear, immediate error instead of a silently broken
# connection.
#
# Raised from 3 to match DB_POOL_MAX_CONN (Aug 2026): real-world testing
# surfaced the exact "several connections went stale around the same
# time" scenario the old comment warned about -- Neon puts the database
# to sleep after a period of nobody using the app, which quietly kills
# EVERY one of the pool's saved connections at once. The next person to
# open the app then hits stale connection after stale connection as the
# pool works through its already-open (but now-dead) list before it will
# ever open a genuinely fresh one. With only 3 attempts allowed, that
# first request after any quiet period was reliably failing with "no
# healthy connection" -- 3 tries almost never got past a pool's worth of
# simultaneously-stale connections. Matching this to the pool size gives
# get_conn() enough attempts to work all the way through a fully-stale
# pool and reach a fresh connection. This is still safe: each attempt is
# checked against the same 5-second total checkout deadline as before
# (see DB_POOL_WAIT_TIMEOUT_SECONDS in services/db_pool.py), so a
# genuinely unreachable database still fails fast with a clear error
# instead of hanging -- this change only helps the "stale, but the
# database itself is fine" case succeed instead of giving up too early.
DB_POOL_MAX_REPLACE_ATTEMPTS = int(
    os.getenv("DB_POOL_MAX_REPLACE_ATTEMPTS", str(DB_POOL_MAX_CONN))
)

# ---------------------------------------------------------------------
# Reflection generation rate limiting (services/rate_limiter.py)
# ---------------------------------------------------------------------
# Cost-safety guard for reflection generation (generous, meant to
# catch bugs/runaway use -- not to restrict normal work). Was previously a
# hard-coded constant inside services/rate_limiter.py itself (not
# adjustable without editing code) -- moved here purely for consistency
# with every other environment-configurable limit in this file. The
# default (20) is unchanged, so this is a pure relocation: nothing
# about actual runtime behavior changes unless
# REFLECTION_MAX_PER_HOUR is explicitly set as a secret/environment
# variable.
REFLECTION_MAX_PER_HOUR = int(os.getenv("REFLECTION_MAX_PER_HOUR", "20"))

# ---------------------------------------------------------------------
# Duplicate-request protection (services/request_dedup.py)
# ---------------------------------------------------------------------
# How long an exact-duplicate request (same person, same content) is
# remembered and refused a second run for -- see
# services/request_dedup.py's module docstring for the full design.
# Deliberately short: this exists to catch a double click, a slow-
# connection retry, or two open browser tabs racing each other, NOT to
# stop someone legitimately repeating the same action later. 10
# minutes comfortably covers any realistic accidental-duplicate
# window without ever standing in the way of real work.
REQUEST_DEDUP_TTL_MINUTES = int(os.getenv("REQUEST_DEDUP_TTL_MINUTES", "10"))

# Default page size used ONLY when a caller of one of the newly
# paginated read functions (see Change 4 -- get_audit_log(),
# get_completed_drafts(), get_all_feedback(), get_pending_deletions())
# explicitly opts into pagination without specifying their own limit.
# It is NOT applied automatically -- every one of those functions still
# defaults its own `limit` parameter to None (meaning "return
# everything", exactly as before this pass), so existing call sites
# that don't pass `limit` see zero behavior change. This constant is
# just a convenient, centrally-tunable default for any NEW call site
# that wants pagination but doesn't want to pick its own page size.
DEFAULT_PAGE_LIMIT = int(os.getenv("DEFAULT_PAGE_LIMIT", "100"))

# ---------------------------------------------------------------------
# Phase 3 (scalability): Case History page bounds
# ---------------------------------------------------------------------
# (15 November 2026: the Case History page itself was removed. These
# limits are kept because the listing services they bound still exist.)
# pages/case_history.py's "All dates" view is intentionally org-wide
# (see that page's own comments) -- it is the one screen in the app
# whose data volume grows continuously and without limit for as long
# as the pilot runs, since every completed document across every
# social worker accumulates there forever. Left completely unbounded,
# that view would eventually load thousands of full-text documents (and,
# separately, every feedback comment ever submitted) into memory on a
# single page load.
#
# Nothing is ever deleted or hidden from the database by these caps --
# they only limit what is loaded onto the screen at once. Older
# documents remain fully retrievable via the page's own date filter,
# which already queries one specific day directly in PostgreSQL rather
# than filtering the full unbounded set in Python.
#
# CASE_HISTORY_MAX_RESULTS: how many of the most recently completed
# documents are shown at once in the "All dates" view.
CASE_HISTORY_MAX_RESULTS = int(os.getenv("CASE_HISTORY_MAX_RESULTS", "500"))

# CASE_HISTORY_FEEDBACK_MAX_RESULTS: how many of the most recent
# individual feedback entries (rating + comment) are listed at once.
# The average rating shown above the list is unaffected by this cap --
# see services/feedback_store.get_feedback_summary(), which computes
# the true organisation-wide average directly in PostgreSQL rather than
# from whichever feedback rows happen to be loaded on screen.
CASE_HISTORY_FEEDBACK_MAX_RESULTS = int(os.getenv("CASE_HISTORY_FEEDBACK_MAX_RESULTS", "200"))

# ---------------------------------------------------------------------
# Production error email alerts (services/email_alert.py)
# ---------------------------------------------------------------------
# Lets Leon get notified by email the moment a real error is logged
# (an automatic crash, or someone using the "Report a problem" button)
# -- even when he isn't actively looking at the app.
#
# Disabled by default. To enable, add these as secrets on Streamlit
# Cloud (Settings -> Secrets, same place ANTHROPIC_API_KEY/DATABASE_URL
# already live):
#
#   SMTP_HOST      e.g. smtp.gmail.com
#   SMTP_PORT      e.g. 587 (STARTTLS) or 465 (SSL) -- 587 is the
#                  common default for most providers
#   SMTP_USER      the mailbox username/address that sends the alert
#   SMTP_PASSWORD  an APP PASSWORD, not your normal account password
#                  -- for Gmail: Google Account -> Security -> 2-Step
#                  Verification -> App passwords. Most providers have
#                  an equivalent; using your real login password here
#                  either won't work or is a bad idea.
#   ALERT_EMAIL_TO      the address that should receive alerts (yours)
#   ALERT_EMAIL_FROM     optional, defaults to SMTP_USER if not set
#
# If SMTP_HOST or ALERT_EMAIL_TO is missing, email alerting is simply
# skipped (logged to stdout only) -- nothing else in the app depends
# on it, so leaving it unconfigured never breaks anything.
SMTP_HOST = os.getenv("SMTP_HOST", "")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER = os.getenv("SMTP_USER", "")
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
ALERT_EMAIL_TO = os.getenv("ALERT_EMAIL_TO", "")
ALERT_EMAIL_FROM = os.getenv("ALERT_EMAIL_FROM", "") or SMTP_USER

# ---------------------------------------------------------------------
# Login lockout / brute-force guard (services/login_rate_limiter.py)
# ---------------------------------------------------------------------
# After LOGIN_MAX_ATTEMPTS failed logins for the same username within
# LOGIN_LOCKOUT_WINDOW_MINUTES, that username is locked out for
# LOGIN_LOCKOUT_DURATION_MINUTES. See services/login_rate_limiter.py
# for the full design notes. Defaults below are sensible out of the
# box -- override via Streamlit Cloud secrets only if you want
# different thresholds.
LOGIN_MAX_ATTEMPTS = int(os.getenv("LOGIN_MAX_ATTEMPTS", "5"))
LOGIN_LOCKOUT_WINDOW_MINUTES = int(os.getenv("LOGIN_LOCKOUT_WINDOW_MINUTES", "15"))
LOGIN_LOCKOUT_DURATION_MINUTES = int(os.getenv("LOGIN_LOCKOUT_DURATION_MINUTES", "15"))

# ---------------------------------------------------------------------
# Persistent login sessions (services/session_store.py,
# services/session_cookie.py) -- survive a browser refresh (F5)
# ---------------------------------------------------------------------
# Previously, authentication lived ONLY in st.session_state, which
# Streamlit clears on every browser refresh/reconnect -- pressing F5
# silently logged everyone out and sent them back to the login form.
#
# A successful login now ALSO opens a persistent, server-side session
# (a row in the auth_sessions table -- see services/db_schema.py) and
# writes its opaque, unguessable session_id into a browser cookie (see
# services/session_cookie.py). Every authenticated page load re-reads
# that cookie and revalidates the session against the database --
# the cookie's contents are never trusted on their own -- and, as long
# as the person keeps using the app, extends the session's expiry (a
# "sliding" session: it only expires after this many hours of no
# activity at all, never on a fixed clock).
#
# SESSION_LIFETIME_HOURS: how long an inactive session stays valid
# before requiring login again. Also used as the browser cookie's
# Max-Age, so the browser discards the cookie at the same moment the
# server would have expired it anyway.
SESSION_LIFETIME_HOURS = int(os.getenv("SESSION_LIFETIME_HOURS", "12"))

# SESSION_COOKIE_NAME: the browser cookie holding the session_id
# (meaningless on its own without the matching database row -- see
# services/session_store.py). Change only if it collides with another
# cookie name in your deployment.
SESSION_COOKIE_NAME = os.getenv("SESSION_COOKIE_NAME", "rs_session")

# SESSION_COOKIE_SECURE: whether the cookie is marked `Secure` (the
# browser then refuses to store or send it over a plain http://
# connection). Streamlit Cloud -- and any real deployment -- always
# serves over https://, so leave this "true" in production. Set it to
# "false" ONLY for local development over http://localhost, where a
# `Secure` cookie would otherwise silently never get set at all.
SESSION_COOKIE_SECURE = os.getenv("SESSION_COOKIE_SECURE", "true").strip().lower() == "true"

# ---------------------------------------------------------------------
# QA testing hook: simulate a Reflection Generation "Rate Limit" failure
# (Test B) -- services/reflection_service.py
# ---------------------------------------------------------------------
# Off by default -- leaving this secret unset or set to "false" means
# ZERO change to normal behavior; no real API call is ever skipped.
#
# To run Test B: add a secret named SIMULATE_RATE_LIMIT_ERROR on
# Streamlit Cloud (Settings -> Secrets, same place ANTHROPIC_API_KEY
# lives), set it to "true", and reboot the app. Every reflection
# companion call will then immediately fail with a fake 429/rate-limit
# error -- no real Anthropic API call is made, so this costs nothing
# and is 100% reproducible on demand. Set it back to "false" (or
# delete the secret) and reboot to return to normal behavior.
SIMULATE_RATE_LIMIT_ERROR = os.getenv("SIMULATE_RATE_LIMIT_ERROR", "false").strip().lower() == "true"

# ---------------------------------------------------------------------
# Claude API concurrency control (September pilot hardening --
# "Change 11: Claude concurrency control")
# ---------------------------------------------------------------------
# Each reflection generation fans out to 8 parallel Claude calls (one
# per companion, see rdi/orchestrator.py) -- this keeps ONE reflection
# fast, but has no ceiling on how many reflections can be generating,
# org-wide, at the same moment. Before this change, N practitioners
# clicking "Generate" at the same moment meant N x 8 simultaneous
# Anthropic API requests with no upper bound -- e.g. 50 practitioners
# at once is 400 simultaneous calls, all competing for the same
# account-level rate limit.
#
# CLAUDE_MAX_CONCURRENT_REFLECTIONS caps how many *reflections*
# (each still fanning out to its own 8 parallel companion calls) may
# be actively generating at once, across the whole process -- not how
# many individual companion calls. This deliberately leaves the
# per-reflection 8-way parallelism (and therefore latency, and
# therefore reflection quality) completely unchanged; it only bounds
# how many of those 8-way fan-outs can be in flight simultaneously.
# See rdi/orchestrator.py:run_reflection() for the semaphore this
# gates.
#
# CLAUDE_REFLECTION_QUEUE_TIMEOUT_SECONDS: how long a reflection
# request will wait for a free "slot" before giving up -- this is the
# "queue" behavior (a practitioner who clicks Generate while the app
# is at capacity simply waits a little longer, spinner still showing,
# for the next slot) rather than an immediate hard rejection. Only if
# the queue doesn't clear within this window does the request give up
# and show the practitioner the same calm, numbered "Something went
# wrong" screen every other unexpected failure uses (see
# rdi/orchestrator.py) -- this should be rare at the 1000-worker pilot's
# real usage volume (~70-100 reflections/month ORG-WIDE, per
# services/rate_limiter.py's docstring); it exists as a backstop for a
# genuine traffic spike, not something expected to fire in normal use.
CLAUDE_MAX_CONCURRENT_REFLECTIONS = int(os.getenv("CLAUDE_MAX_CONCURRENT_REFLECTIONS", "20"))
CLAUDE_REFLECTION_QUEUE_TIMEOUT_SECONDS = int(os.getenv("CLAUDE_REFLECTION_QUEUE_TIMEOUT_SECONDS", "90"))

# CLAUDE_REQUEST_TIMEOUT_SECONDS: explicit per-call timeout passed to
# the Anthropic client (services/reflection_service.py), instead of
# relying on the SDK's own default (several minutes). Under load, a
# handful of calls hanging near the default timeout would each hold a
# concurrency "slot" (see CLAUDE_MAX_CONCURRENT_REFLECTIONS above) far
# longer than a normal call ever takes, making a slow patch worse
# instead of letting rdi/orchestrator.py's existing retry logic recover
# quickly. This does not change retry COUNT or backoff -- only how
# long one attempt is allowed to hang before being treated as failed
# (and retried, or counted as a companion failure) the same way a
# network error already is.
CLAUDE_REQUEST_TIMEOUT_SECONDS = int(os.getenv("CLAUDE_REQUEST_TIMEOUT_SECONDS", "60"))

# ---------------------------------------------------------------------
# One clear retry policy for the lens and report calls (29 November
# 2026, Batch 2 -- see SERVICE_USAGE_MONITORING.md, "Time limits and
# retries")
# ---------------------------------------------------------------------
# Before: the app tried each lens up to 3 times AND the Anthropic library
# silently retried up to 2 more times inside every try, so one stuck lens
# could make up to 9 calls of 60 s each (worst case about 16-17 minutes
# for a whole reflection). Now the library never retries on its own for
# lens and report calls (services/reflection_service.py); every retry is
# the app's own (rdi/orchestrator.py, services/analysis_report.py,
# services/ai_retry.py), and all tries together must fit in a total time
# budget:
#
#   - a lens: up to 3 tries, each at most CLAUDE_REQUEST_TIMEOUT_SECONDS
#     (60 s), all together at most CLAUDE_LENS_TIME_BUDGET_SECONDS (90 s);
#   - the analysis report: up to 2 tries, each at most
#     CLAUDE_REPORT_TIMEOUT_SECONDS (120 s -- room for its 6,000-token
#     reply even at a slow writing speed), all together at most
#     CLAUDE_REPORT_TIME_BUDGET_SECONDS (150 s);
#   - a try only starts if at least CLAUDE_RETRY_MIN_TRY_SECONDS are left.
#
# The chat ("Explore with the companion") and Pattern Review keep their
# current behaviour.
CLAUDE_LENS_TIME_BUDGET_SECONDS = int(os.getenv("CLAUDE_LENS_TIME_BUDGET_SECONDS", "90"))
CLAUDE_REPORT_TIMEOUT_SECONDS = int(os.getenv("CLAUDE_REPORT_TIMEOUT_SECONDS", "120"))
CLAUDE_REPORT_TIME_BUDGET_SECONDS = int(os.getenv("CLAUDE_REPORT_TIME_BUDGET_SECONDS", "150"))
CLAUDE_RETRY_MIN_TRY_SECONDS = int(os.getenv("CLAUDE_RETRY_MIN_TRY_SECONDS", "10"))

# ---------------------------------------------------------------------
# Service Cost & Usage Monitor (September pilot hardening)
# ---------------------------------------------------------------------
# Monthly budget ceilings used ONLY to compute "% of budget used" and
# the GREEN/YELLOW/ORANGE/RED status shown on the System Administration
# "Service Usage & Costs" panel (services/cost_dashboard_service.py).
# These are Leon's own planning numbers, not a provider-enforced limit
# -- changing them changes nothing about what any provider actually
# bills, only what the dashboard warns about. Unset (0) means "no
# budget configured for this service", which the dashboard shows as
# "Limit unavailable" rather than a fabricated percentage.
MONTHLY_BUDGET_ANTHROPIC_USD = float(os.getenv("MONTHLY_BUDGET_ANTHROPIC_USD", "50"))


# ---------------------------------------------------------------------
# Historical Context Prefetch -- REMOVED
# ---------------------------------------------------------------------
# This feature (services/context_prefetch.py, now deleted) used to
# precompute a draft's historical context on a background thread right
# after it was saved, so "Begin Reflection" could serve it instantly.
# It was removed after load testing showed its background workers had
# no limit on how many could run at once, which competed with normal
# user traffic for the shared database connection pool (services/
# db_pool.py) and contributed to connection-pool exhaustion under
# concurrent use. "Begin Reflection" now always uses the original live
# retrieval path (rdi/context_engine.py -> get_historical_context()),
# which measured at roughly 1 second -- an acceptable, and much safer,
# trade-off. If prefetching is ever revisited, it must run with a
# bounded number of concurrent workers, not an unlimited one.
# ---------------------------------------------------------------------
# Saved original text (November 2026 -- see REFLECTIONS.md)
# ---------------------------------------------------------------------
# Each reflection keeps the ORIGINAL text it was made from (as the
# professional wrote, pasted or uploaded it), in the PostgreSQL database
# (Neon, Frankfurt, EU), so that patterns in how cases are written can be
# studied later. EDE agreed to this because the database is in the EU.
#
#   - The AI still only ever receives the ANONYMISED version: saving the
#     original changes nothing about what is sent to Claude.
#   - Only the author can read their own text (My Reflection). Since
#     15 November 2026 managers no longer read the texts at all: Pattern
#     Review works from a separate ANONYMISED copy and shows managers
#     only the AI's report (see "Pattern Review" below).
#   - Each text is deleted automatically after
#     ORIGINAL_TEXT_RETENTION_MONTHS (the reflection itself stays).
#
# Set SAVE_ORIGINAL_TEXT to "false" to stop saving new texts (already
# saved ones then simply age out).
SAVE_ORIGINAL_TEXT = os.getenv("SAVE_ORIGINAL_TEXT", "true").strip().lower() not in (
    "0", "false", "no", "off",
)
ORIGINAL_TEXT_RETENTION_MONTHS = max(1, int(os.getenv("ORIGINAL_TEXT_RETENTION_MONTHS", "15")))

# Before the change above (4-10 November 2026) reflections kept the
# ANONYMISED text instead. New reflections no longer save it; the copies
# already saved stay readable and are deleted on their original schedule.
ANONYMISED_TEXT_RETENTION_MONTHS = max(1, int(os.getenv("ANONYMISED_TEXT_RETENTION_MONTHS", "12")))

# (29 November 2026, Batch 2) Clearing the expired texts above used to run
# after EVERY reflection (about 0.9 s each time). It now runs at most once
# every RETENTION_CLEANUP_INTERVAL_HOURS, in the background after a
# reflection (services/reflection_records.py: purge_expired_texts_if_due).
# The retention rule itself is unchanged: every screen and Pattern Review
# already refuse to read an expired text, and expired texts are cleared
# within a day.
RETENTION_CLEANUP_INTERVAL_HOURS = max(1, int(os.getenv("RETENTION_CLEANUP_INTERVAL_HOURS", "24")))

# ---------------------------------------------------------------------
# Age protection in the anonymizer (November 2026)
# ---------------------------------------------------------------------
# Exact ages ("30 años", "17 urte ditu", "a 24-year-old woman", "her age
# is 30, not 29") are never sent to an AI provider. services/anonymizer.py
# replaces each one with a life-stage tag:
#
#   [AGE_INFANT]       0 .. first limit          (default 0-2)
#   [AGE_CHILD]        .. second limit           (default 3-12)
#   [AGE_ADOLESCENT]   .. third limit, always 17 (13-17, a minor)
#   [AGE_YOUNG_ADULT]  .. fourth limit           (default 18-25)
#   [AGE_ADULT]        .. fifth limit            (default 26-64)
#   [AGE_OLDER_ADULT]  above the fifth limit     (default 65+)
#
# AGE_BAND_LIMITS is the highest age (in whole years) of each of the first
# five groups, separated by commas. The third value MUST stay 17, so the
# difference between a minor and an adult -- which matters for
# safeguarding -- is always exact. If the value is missing or invalid the
# defaults below are used, so a typo can never switch age protection off.
AGE_BAND_LIMITS = os.getenv("AGE_BAND_LIMITS", "2,12,17,25,64")

# ---------------------------------------------------------------------
# Sensitive personal details in the anonymizer (18 November 2026)
# ---------------------------------------------------------------------
# Words that state a GDPR "special category" detail are replaced by a
# neutral label before any text reaches the AI (services/anonymizer.py):
# [SEXUAL_ORIENTATION], [GENDER_IDENTITY], [HEALTH], [RELIGION_BELIEF],
# [ETHNIC_ORIGIN], [POLITICAL_OPINION], [TRADE_UNION].
#
# This setting lists the categories that are switched on, separated by
# commas. Available names:
#   sexual_orientation, gender_identity, health_specific, religion_belief,
#   ethnic_origin, political_opinion, trade_union   (on by default)
#   health_general  -- general words such as "enfermedad", "problema de
#                      salud", "salud mental" (OFF: product owner's
#                      decision, only specific diagnoses, treatments and
#                      medicines are hidden)
#   nationality     -- "marroquí", "rumana", ... (OFF for now: product
#                      owner's decision)
# To switch one on, add its name (for example add ",nationality"). If the
# value is missing or contains an unknown name, the default list is used,
# so a typo can never switch the protection off.
#
# (November 2026, approved by EDE) Context that may reveal bias is now LEFT
# VISIBLE by default: sexual orientation, gender identity, health,
# religion, ethnic origin and nationality. Only political opinion and
# trade union membership stay hidden by default. Names, addresses, IDs,
# phones, emails, dates, towns and organisations are always hidden.
ANONYMISER_SPECIAL_CATEGORIES = os.getenv(
    "ANONYMISER_SPECIAL_CATEGORIES",
    "political_opinion,trade_union",
)

# (November 2026, approved by EDE) Exact ages are LEFT VISIBLE by default,
# so the AI can name age-related bias. Set to "true" to replace them with
# life stages again (AGE_BAND_LIMITS above). Years of birth are always
# hidden (they are part of a date of birth).
ANONYMISER_HIDE_EXACT_AGES = os.getenv("ANONYMISER_HIDE_EXACT_AGES", "false").strip().lower() in (
    "1", "true", "yes", "on",
)


# ---------------------------------------------------------------------
# Pattern Review from the social workers' own texts (15 November 2026,
# product owner's decision -- see PATTERNS.md)
# ---------------------------------------------------------------------
# Patterns are looked for in what social workers WRITE, not in what the
# AI says back to them. So:
#
#   - Pattern Review reads the ORIGINAL texts the app already keeps
#     (SAVE_ORIGINAL_TEXT / ORIGINAL_TEXT_RETENTION_MONTHS above). No
#     separate copy is saved. Each text is ANONYMISED again just before the
#     AI reads it, so the AI still only ever receives anonymised text.
#   - The AI's observations and questions are NOT saved
#     (SAVE_OBSERVATIONS below). They are shown to the social worker and
#     then forgotten.
#   - Supervisors and Programme Managers type a period, in whole months,
#     from PATTERN_MIN_MONTHS to PATTERN_MAX_MONTHS (17 November 2026,
#     product owner's decision at EDE's request -- this replaced the fixed
#     choice of 3, 6, 9 or 12 months), and the AI reads that period's texts
#     and writes a report. Managers see the report only, never the texts,
#     and the AI never receives a name, role, code or date with a text.
#     Reports are saved with their date and period.
#   - Nothing is looked for with fewer than PATTERN_MIN_TEXTS texts, and a
#     pattern is only reported when it appears in at least
#     PATTERN_MIN_TEXTS_PER_PATTERN texts, so a "pattern" can never point
#     at one person's single text.
#   - Every period fits inside the 15 months the original texts are kept:
#     the longest period is always exactly ORIGINAL_TEXT_RETENTION_MONTHS,
#     so the two can never drift apart.
PATTERN_MIN_MONTHS = 1
PATTERN_MAX_MONTHS = ORIGINAL_TEXT_RETENTION_MONTHS
PATTERN_DEFAULT_MONTHS = min(3, PATTERN_MAX_MONTHS)
PATTERN_MIN_TEXTS = max(2, int(os.getenv("PATTERN_MIN_TEXTS", "5")))
PATTERN_MIN_TEXTS_PER_PATTERN = max(2, int(os.getenv("PATTERN_MIN_TEXTS_PER_PATTERN", "3")))

# ---------------------------------------------------------------------
# Demo mode (17 November 2026 -- see DEMO.md)
# ---------------------------------------------------------------------
# Demonstrations use a SEPARATE app (a second Streamlit app) connected to
# a SEPARATE, empty database (a second Neon project), so fictional demo
# texts can never mix with the real pilot's texts or appear in real
# Pattern Review reports. Set DEMO_MODE = "true" ONLY in the secrets of
# that demo app. It shows a "DEMO -- fictional data" banner on every page
# and the "Demo data" section in System Administration (load / remove the
# fictional texts). The real app never sets it.
#
# Extra lock (services/demo_data.py): each database is labelled "live" or
# "demo" the first time an app connects to it, and demo texts can only be
# loaded into a database labelled "demo". A demo app pointed at the real
# database refuses to load anything; a real app pointed at the demo
# database shows a warning.
DEMO_MODE = os.getenv("DEMO_MODE", "false").strip().lower() in (
    "1", "true", "yes", "on",
)

# ---------------------------------------------------------------------
# Reflect step timing (27 November 2026, Batch 1 -- see
# SERVICE_USAGE_MONITORING.md, "Reflection timing")
# ---------------------------------------------------------------------
# Records how long each step after pressing Reflect takes: ONLY the
# neutral reflection code, a fixed step name and milliseconds, never any
# text (services/reflection_timing.py). Shown to the System Administrator
# in System Administration -> "Reflection timing". Temporary diagnostics:
# set REFLECTION_TIMING_LOG to "false" to stop recording (nothing is then
# timed or saved, and no database call is made). Rows are deleted
# automatically after REFLECTION_TIMING_RETENTION_DAYS.
REFLECTION_TIMING_LOG = os.getenv("REFLECTION_TIMING_LOG", "true").strip().lower() in (
    "1", "true", "yes", "on",
)
try:
    REFLECTION_TIMING_RETENTION_DAYS = max(1, int(os.getenv("REFLECTION_TIMING_RETENTION_DAYS", "30")))
except ValueError:
    REFLECTION_TIMING_RETENTION_DAYS = 30

# The AI's observations and questions are not kept (decision above).
# Switching this on brings back the earlier behaviour -- saved
# observations, the professional's notes on them and the "Saved
# observations" section of My Reflection -- without any other change.
SAVE_OBSERVATIONS = os.getenv("SAVE_OBSERVATIONS", "false").strip().lower() in (
    "1", "true", "yes", "on",
)
