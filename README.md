# Reflection Space

Reflection Space is a web application built for **EDE Fundazioa** (a social
services organisation in the Basque Country, Spain). It helps social workers
pause and reflect on their casework — surfacing possible blind spots, asking
whether the client's own voice has been heard, and pointing out information
that might be missing — before decisions are finalised.

It is not a case-management system and it never scores or judges
practitioners. Since November 2026 (EDE project team, approved by the
project leads) the AI gives a **direct, grounded analysis** of the
documentation: it clearly names stereotypes, biases, prejudices and loaded
labels, with reasons and exact quotes, and asks 1–2 questions per lens —
but never gives case decisions, action plans or suggested rewording. It is
a private reflective space that sits alongside their existing work.

Since October 2026 it is also **not a document store**: a professional
writes, pastes or uploads a case and reflects on it on the spot, and only the
reflection is kept — identified by a neutral code, never by the case text.
Since November 2026 the screen asks for nothing else: write or upload, choose
the language of the reflection, press **Reflect**. See `REFLECTIONS.md`.

## Who uses it

Four roles, each with different screens available to them:

- **Social Worker** — reflects on cases on the spot, uses the AI reflection companion
- **Supervisor** and **Programme Manager** — same as Social Worker, plus the
  Manager area: Pattern Review (AI reports on patterns in how cases are
  written). Since 18 November 2026 a
  manager who has downloaded a report can delete it, or all saved reports,
  after an "Are you sure?" step; reports are shared, so a deleted report is
  gone for the whole management team (see `PATTERNS.md`)
- **System Administrator** — same as Social Worker, plus user list, system
  health, the list of recorded problems, service costs, Reflection timing
  (since 27 November 2026: how long each step after pressing Reflect takes,
  and the measured cost per reflection; since 29 November 2026 also "first
  results visible"; see `SERVICE_USAGE_MONITORING.md`),
  and the "Erase all data" action. Since December 2026 (product owner's
  decision) also the Manager area: Pattern Review, exactly as for a
  Supervisor (between 15 November 2026 and then the System Administrator
  had no Manager area). Still starts in System Administration after
  signing in (see `PATTERNS.md`)

Access to each screen and each action is checked in two places: once in the
screens themselves, and again inside the service layer underneath, so a
mistake in one place doesn't expose data it shouldn't.

## How it's built

| Piece | What it does | Where |
|---|---|---|
| Streamlit | The web app itself (all the screens) | `app.py` (start file), `pages/`; `demo_app.py` is the demo app's start file and only hands over to `app.py` (see `DEMO.md`) |
| PostgreSQL (hosted on Neon) | Stores accounts, reflections, logs | `services/db_*.py` |
| Claude (Anthropic) | Powers the reflection companion and writes the Pattern Review reports | `rdi/`, `services/reflection_service.py`, `services/pattern_text_analysis.py` |

**Data flow, in short:** a social worker writes, pastes or uploads a case on
the Reflection Space screen and presses **Reflect** → the text is anonymised
first (if that fails, nothing is sent anywhere) → only the anonymised text
goes to the RDI ("Reflective Decision Intelligence") layer in `rdi/`, which
uses Claude to analyse the text through eight lenses (never directive
advice) in the language the worker chose, and then writes one **analysis
report** that brings them together (one extra AI call; see "November 2026:
direct, grounded analysis" below). What is saved to Postgres: the reflection record
with a neutral, automatically created code and the **original** text (since
10 November 2026, agreed with EDE — stored in the EU database, readable only
by its author). Since 15 November 2026 Pattern Review has the AI read these
original texts, each anonymised again first, and shows managers only the
report (see `PATTERNS.md`). Since 24 November 2026 a text identical to
one already saved (ignoring only spaces, line breaks and capitals; any
user, any language) is not saved again, so Pattern Review never counts the
same text twice; the person still gets their full reflection (see
`REFLECTIONS.md`, "One saved copy per text"). The AI's observations and questions are **not** saved. Messages typed into follow-up conversations
go through the same anonymisation before they
reach Claude, with the same "if it fails, nothing is sent" rule. Since
November 2026 (approved by EDE) the anonymiser hides direct identifiers
only — names (numbered: `[PERSONA 1]`, `[PERSONA 2]`…), addresses, IDs,
phones, emails, dates, towns and organisations, plus political opinion and
trade union membership — and deliberately leaves visible the context where
bias tends to appear (sex, origin, nationality, migration status, religion,
exact age, health, substance use, disability, sexual orientation). The
placeholders are written in the language of the reflection (Spanish
`[DIRECCIÓN]`, Basque `[HELBIDEA]`, English `[ADDRESS]`); the words live in
`services/locales/*.py` (`anon_placeholders`). Since December 2026 a name
written only at the start of a sentence is hidden too when the words after
it show it is a person ("Yerai tiene…", "Mikel's mother…", "Kerman eta Ane
etorri dira"), and Basque case endings stay after the placeholder with the
person's number ("[PERTSONA 1]ek esan du"). See `REFLECTIONS.md`. What
each placeholder means is explained in plain words, in all three languages,
on the System Administration anonymiser test, under "View anonymised text"
and in Help. The Qdrant search service,
which served the old document-based design, was removed in November 2026,
and Google Gemini (which no longer received any text) on 18 November 2026:
Claude is now the only AI service.

## November 2026 clean-up

At the product owner's request the app was trimmed to what the pilot needs:

- **Removed screens:** Learning (Team Presence, Knowledge Assistant, Learning
  Insights, Team Learning), Text analysis, Research Metrics, and the retired
  Documentation redirect page.
- **Reflection History** shows only the *average* usefulness rating — never
  individual ratings, comments or who gave them.
- **15 November 2026:** Rating a reflection is optional, through a small
  "Rate" button in the corner of the results; "Finish reflection" no longer
  leads to a feedback step. *(30 November 2026: the Rate feature was
  removed completely — see "Rate removed" below.)*
- **15 November 2026 (later the same day): Pattern Review redesigned.**
  Patterns are looked for in what social workers write, not in the AI's
  output: the saved original texts, anonymised again before the AI reads
  them. Managers pick a period and get an AI report (never the
  texts) — since 17 November 2026 they type any number of months from 1
  to 15 (it was 3, 6, 9 or 12). The AI's
  observations and questions are no longer saved, so Reflection History is
  one line per reflection and the per-reflection AI summary was removed.
  See `PATTERNS.md`.
- **15 November 2026 (evening): Reflection History removed.** With nothing
  saved to show, the page had no job left. The average usefulness rating
  moved to the top of Pattern Review; Manager mode opens on Pattern Review;
  the System Administrator no longer has Manager mode (deleting a single
  reflection is now done by its author; "Erase all data" still clears
  everything). *(December 2026: the System Administrator has Manager mode
  and Pattern Review again — see `PATTERNS.md`.)*
- **System Administration** lost "Erase old stored documents", "Configuration"
  and "Case Knowledge Search". The Diagnostic Centre is now a plain list of
  recorded problems (what happened, when, status); the AI diagnosis still
  arrives in the alert email. Problems are recorded exactly as before.
  Since 18 November 2026 each problem also shows the ready-to-paste Claude
  Code prompt from its alert email (most recent occurrence), with a copy
  button. It is the exact text saved with the record when the email was
  made, read through one shared helper (`services/error_log.py`), so the
  email and the screen can never differ; no extra AI call is made. Older
  records without a saved prompt show a short "no prompt" message.
- **Erase all data** (System Administration, typed confirmation, System
  Administrator only) empties every data table so the real pilot starts from
  zero. User accounts, sign-in sessions and settings are kept. See
  `services/data_reset.py`. Nothing is ever erased automatically.

## November 2026: direct, grounded analysis

Requested by the EDE project team and approved by the project leads:

- **AI instructions** (`rdi/companions/prompt_builder.py`): "Your role is NOT
  to judge or criticise, but it IS to assess and analyse." Direct and frank,
  no softening, no suggested question openings; the EDE framework for
  reflective practice analysis (5 areas, from the team's Berriz meeting) is
  the AI's checklist. Since 24 November 2026 each area has its Berriz
  guiding question as a question the AI asks itself while analysing; it is
  told never to copy them as the questions it gives, which must come from
  the text itself. Each lens
  gives a 2–4 sentence analysis, 1–2 questions and exact quotes tagged as
  bias, stereotype, prejudice or loaded label. The chat ("Explore with the
  companion") follows the same tone.
- **Cards** show the analysis open, then the typed quotes, then the questions.
- **Analysis report** (`services/analysis_report.py`): one extra call after
  the lenses; shown under the cards. Since 1 December 2026 it sits inside
  one folded section, closed by default ("Informe de análisis: resumen, lo
  que se ha detectado y preguntas para reflexionar"), with an optional
  **Download report** button and its explanation as the last thing inside
  the fold, after the questions and the reminder sentence
  (`services/reflection_report_html.py`, printable page with anonymised
  text only). "Finish reflection" stays below, outside the fold. While the
  report is being prepared, or if it fails, there is no download; the
  cards still show and there is one Retry button. Nothing is saved.
- **Type colours** (`services/highlight.py`): one colour and underline
  style per type, the type also in words. Since 24 November 2026 the colours
  are solid with dark text (Sesgo yellow, Prejuicio red, Estereotipo blue,
  Etiqueta cargada purple; since December 2026 also Incoherencia green), so they look the same on the dark screen, a
  light screen and paper, and both downloadable reports keep their colours
  when printed. The "View anonymised text" preview shows the text as
  written (paragraphs and accents kept). The quote under each finding of
  the analysis report ("Lo que se ha detectado") is shown in its type's
  colour, on screen and in the download. The separate "Texto con señales
  destacadas" section (the whole text with every quote highlighted) was
  removed on 1 December 2026 at the testers' request: it repeated "View
  anonymised text" and "Lo que se ha detectado". Since 26 November 2026 a
  passage shows the same type everywhere (report first, then the most
  common lens type, then card order; `services/quote_types.py`).
- **Chat replies** ("Explore this with the assistant") can be up to 1,000 tokens
  (was 400, which cut replies mid-word); see `SERVICE_USAGE_MONITORING.md`.
- **Pattern Review** names repeated biases frankly ("When the same bias is
  repeated, it creates a pattern."), never the writers, and always keeps
  its limitations section.
- **Cost:** about $0.07 per reflection instead of about $0.038 (see
  `SERVICE_USAGE_MONITORING.md`).

## Faster first results (29 November 2026, Batch 2)

**What the person sees:**
- After **Reflect**, a live progress line appears (for example *"Text
  anonymised ✓ · Analysing (5 of 8 lenses) · Analysis report: waiting"*).
- The 8 cards appear as soon as the lenses finish, about 7 s after the
  click instead of about 18 s.
- The analysis report follows underneath with *"Preparing the analysis
  report…"*, and its quotes are then added to the highlighting.
- *(Rate sat just above "Finish reflection" until it was removed on
  30 November 2026.)*

**How it works:**
- The lenses, the save and the report run in a background job
  (`rdi/reflection_job.py`), so a click can never lose, stop or double-pay
  them. Only the progress panel and the report area refresh on their own,
  and those refreshes make no database call.
- A stuck AI call can no longer make someone wait for many minutes. There
  is one retry policy with firm time limits (`services/ai_retry.py`): the
  worst case is about 5.5 minutes instead of about 16–17 minutes.

**Other changes:**
- The clean-up of expired texts runs at most once a day.
- The database pool skips repeated health checks on connections that have
  just worked cleanly.

Content, cost, prompts and what is saved are unchanged. See
`SERVICE_USAGE_MONITORING.md` and `REFLECTIONS.md`.

## 30 November 2026: the running sign stops, and Rate removed

**The automatic checks stop when nothing is pending.**

The progress panel and the report area refresh on their own only while
something is still pending: the lenses, the report, its retry or the save.

As soon as everything has finished or failed, the page reloads once. After
that, nothing refreshes, there is no server work, and Streamlit's
"running / Stop" sign no longer blinks. While something is pending, that
sign is hidden, because the page already shows its own "working" message;
it comes back afterwards.

**Rate removed (product owner's decision).**

There is no Rate button any more, and Pattern Review no longer shows the
average rating.

Ratings saved earlier are **kept** in the `feedback` table, and no table or
column was removed. They are still erased by "Erase all data", and since
this change also when their reflection is erased. The demo app no longer
loads fictional ratings.

See `REFLECTIONS.md` and `SERVICE_USAGE_MONITORING.md`. Tests:
`test_live_refresh_stops.py`, `test_rate_removed.py`.

## Live test of 29 November 2026

- **4–5 questions under the report.** The analysis-report call receives
  the lens questions numbered and picks the strongest by number
  ("question_picks"); it never writes a question. Without a valid choice,
  the first question of each card is shown, up to 5
  (`services/analysis_report.py: questions_to_show`). Screen and download
  show the same list; each card keeps all its own questions.
- **The same quote on at most 2 cards.** Each lens prefers a passage that
  fits its own angle (never a weaker one), and an automatic tidy-up
  removes repeats beyond 2 cards. It keeps the passage on the card for
  its type, and never leaves a card without evidence
  (`services/quote_types.py: limit_repeated_quotes`, called from
  `rdi/orchestrator.py`). See `REFLECTIONS.md`.

## Testers' feedback of 26 November 2026 (December 2026)

From EDE's testers (Alexander, Markel, Anne), approved by the project lead:

- **Lenses keep to their own angle.** Each lens is told what the other
  seven cover; it leaves an issue to the lens it clearly belongs to,
  unless the issue is also central to its own angle
  (`rdi/companions/prompt_builder.py`; a one-line "covers" per lens in
  `rdi/companions/__init__.py`, used only in the AI instructions).
- **Shorter analysis report.** Summary, at most **6** detected items (most
  important first), then the lenses' questions gathered in card order
  without duplicates; the report writes no questions of its own
  (`services/analysis_report.py`). The **download** contains only that
  report — no cards, no highlighted text. On screen the 8 cards stay and
  the highlighted text was folded by default (removed completely on
  1 December 2026).
- **New type "Incoherencia"** for contradictions within the text: green
  (`#4ADE80`, wavy underline), its own legend entry, in all three
  languages; the one-type-per-passage rule covers it
  (`services/quote_types.py`).
- **Area by name:** "· Área: Sistema de valores implícito" (key
  `ar_area_label`; the area names no longer carry a number).
- **Berriz loaded labels always flagged** in any gender or number form.
- **Anonymiser:** house number hidden with the street ("C/ Mayor, 5"), and
  day-and-month dates without a year ("12 de noviembre").
- **New reminder sentence** under the cards and the report.
- **Cost:** about $0.005 more per reflection (see
  `SERVICE_USAGE_MONITORING.md`). Details in `REFLECTIONS.md`.

## One lens at a time (December 2026)

At the testers' request the results page shows one thing at a time:

- **Grid view (default):** the 8 lens cards in the usual order, with
  their dots, "✓ Viewed" on cards already opened and the counter
  "Viewed: X of 8" (both read the same record, which belongs to the
  current reflection), then the folded analysis report, **Download
  report** and **Finish reflection**.
- **Focused view:** clicking a card replaces the grid with that card
  alone, exactly as before, with **← Back to all lenses** (highlighted)
  and **← Previous lens / Next lens →** at the top and bottom (greyed out
  on the first and last card). Report, download and Finish are hidden
  until Back. Each switch scrolls to the top of the cards.
- Nothing is lost when switching: no AI call is repeated, the report
  keeps being prepared in the background, and unsent text in a card's
  chat box is kept. "Explored" (the companion chat was opened) is still
  recorded separately for My Reflection. The browser's own Back arrow is
  unchanged. See `REFLECTIONS.md`.

## Wording: "lentes" and "asistente" (2 December 2026)

At the request of EDE's project lead, the screens now say **lente**
(Spanish and Basque) / **lens** (English) where they used to say tarjeta /
txartel / card, and the
chat button says **"Explorar con el asistente"** / "Explore this with the
assistant" (Basque already said "Aztertu laguntzailearekin"). Only the
displayed text in `services/locales/` changed; code, database fields,
session keys and translation key names still say "card" and "companion",
and the AI prompts did not change. Older notes in this file may still say
"card". See `REFLECTIONS.md`.

## Help for first-time users (4 December 2026)

New EDE staff start without training, so the Help page (`pages/help.py`,
texts under `help` in `services/locales/`) was rewritten in plain words.
It opens with a 9-step walkthrough, unfolded by default: write, paste or
upload, press Reflexionar, **check "Ver texto anonimizado" for names**,
open the lenses one at a time, use the assistant, open the folded report
and its download, then Finish. Supervisors and Programme Managers also
see how to switch "Modo de trabajo" and Pattern Review as numbered steps.
Help says "lentes" throughout and takes the eight lens names straight
from the cards, and every button and menu is named exactly as on
screen in each language. Only Help changed. See `REFLECTIONS.md`.

## Demonstrations (17 November 2026)

Demonstrations use a **separate demo app with its own empty database**,
filled with about 70 fictional texts, so demo data can never mix with the
real pilot's data. The demo app shows a red "DEMO" banner on every page.
See `DEMO.md` for how it is set up, how demo data is loaded and removed,
and the locks that stop demo texts reaching the real database.

## Where things live

- `pages/` — one file per screen the user sees
- `services/` — the actual logic: database access, authentication,
  translations, rate limiting, error logging, etc. Pages call into services
  for this. A handful of services (session tracking, pagination controls,
  language selection) are screen-glue by nature and do use Streamlit
  directly — that's a deliberate, reviewed choice, not business logic
  leaking into the wrong layer.
- `rdi/` — the reflection companion's "thinking": builds context, calls
  Claude, assembles the conversation
- `navigation/` — decides which menu items and pages a given role can see
- `load_test/` — a toolkit for simulating many users at once, used to test
  the database connection pool under load
- `tests/` — automated tests, grouped by what they protect: security,
  reliability, scalability
- Service Cost & Usage Monitor — tracks what Claude, the
  database, and SMTP are actually costing/being used, shown on System
  Administration → "Service Usage & Costs". See `SERVICE_USAGE_MONITORING.md`.

## Translations

All user-visible text goes through `services/language.py` (the texts
themselves live in `services/locales/es.py`, `eu.py` and `en.py`). Spanish is the
default and master language; Basque and English are also supported. If a
translation is missing for a given key, the app falls back to Spanish so it
never shows a broken or empty label. New screens or messages must add their
text to this file in all three languages — nothing should be hardcoded in a
page file.

## Configuration

`config.py` centralises settings that vary by environment (database
connection details, AI provider settings, timeouts). Actual secrets
(passwords, API keys, user accounts) live in Streamlit's secrets system, not
in this repository.

## Running the tests

```
pip install -r requirements.txt
pip install pytest
python -m pytest tests/ -v
```

Tests are organised by what they guard:

- `test_security_*.py` — access control, authentication, data anonymisation
  (including sensitive personal details and where their labels are
  explained, `test_security_anonymizer_special_categories.py`),
  deletion behaviour (Phase 1)
- `test_reliability_*.py` — retries, rate limiting, error recovery
  (Phase 2)
- `test_scalability_*.py` — pagination, caching, load behaviour under many
  concurrent users (Phase 3)
- `test_reflection_records_*.py` — the reflection-only design: neutral codes,
  case themes, who may read the saved original text, similar-reflection matching
- `test_demo_data.py` — the demo app: the fictional texts, the locks that
  keep demo texts out of the real database, loading and removing, the
  banner and translations, and no password in the code
- `test_frank_analysis_prompts.py`, `test_analysis_report.py`,
  `test_highlight.py`, `test_anonymizer_context_and_numbering.py` — the
  November 2026 changes: the AI's wording, the analysis report and typed
  quotes, the highlighted text, and the anonymiser's numbered,
  language-specific placeholders and visible context
- `test_anonymizer_home_visit_fixes.py`, `test_accents_preserved.py` — the
  24 November 2026 fixes: service names, Bilbao neighbourhoods and floor/door
  in addresses (with checks that real names stay hidden), and accents and
  paragraph breaks surviving from a Word document to the preview
- `test_anonymizer_ids_and_people.py`, `test_quote_type_consistency.py` —
  the 26 November 2026 fixes: ID numbers in every written form (and
  lookalikes that must stay visible), two people sharing a surname never
  merged, one person keeping one number however written (including PDF
  line breaks and form headings), and one type and colour per passage on
  the whole screen and in the download (see `REFLECTIONS.md`)
- `test_duplicate_texts.py` (and `test_duplicate_texts_postgres.py`) — one
  saved copy per text: the fingerprint rules, the note in three languages,
  the fingerprint going with its text, and Pattern Review counting each
  text once
- `test_reflection_timing.py` (and `test_reflection_timing_postgres.py`) —
  Reflect step timing: only code, step and milliseconds are saved, the
  stopwatch is thread-safe, timing never breaks a reflection and can be
  switched off, System Administrator only, erased with the reflection,
  the measured cost per reflection, and the texts in three languages
- `test_reflection_job.py`, `test_retry_policy.py`,
  `test_live_area_refresh.py`, `test_daily_cleanup.py` (and
  `test_daily_cleanup_postgres.py`), `test_db_pool_health_stamp.py`,
  `test_live_progress_texts.py` — the 29 November 2026 speed changes
  (Batch 2):
  - a click during the report never loses it or pays twice;
  - the one retry policy and its time limits;
  - the self-refreshing parts make no database call;
  - (until 30 November 2026) Rate appeared only after the report;
  - the once-a-day clean-up still clears expired texts;
  - fewer repeated connection checks;
  - the new texts exist in three languages.
- `test_testers_feedback_26nov.py`,
  `test_anonymizer_house_numbers_and_dates.py` — the testers' feedback of
  26 November 2026: each lens lists the other seven and keeps to its own
  angle, the 6-item report without its own questions, lens questions
  gathered without duplicates, the report-only download, the folded
  highlighted text, the "Incoherencia" type and colour, the area by name,
  the loaded-label rule, the reminder sentence, house numbers and dates
  without a year
- `test_results_page_tidy.py` — 1 December 2026: the "Texto con señales
  destacadas" section and its texts are gone in three languages (also from
  the Help page); "View anonymised text" and "Lo que se ha detectado" still
  work; the analysis report is one folded section, closed by default, with
  all three parts inside and the download (with its explanation) last
  inside it; no download while the report is being prepared or has failed
- `test_lens_focus_view.py` — December 2026, one lens at a time: the grid
  by default with report and download; one card on its own with Back,
  Previous and Next (greyed at the ends); "✓ Viewed" marks and the counter
  agreeing and starting empty for a new reflection; grey and orange cards
  (Retry) in the focused view; no repeated AI calls; the report still
  prepared while a card is open; unsent chat text kept; "explored" still
  recorded separately; the texts in three languages
- `test_anonymizer_sentence_start_names.py` — December 2026: names at the
  start of a sentence or line (including names not on the first-names
  list), possessives ("Mikel's"), Basque case endings with one number per
  person ("[PERTSONA 1]ek"), two names joined by and / y / eta, ordinary
  sentence openers and headings staying visible, and PDF line breaks
- `test_simple_reflection_screen.py` — the simplified screen: typed text vs
  uploaded document, the AI only ever receiving anonymised text, no fallback
  when anonymisation fails, the chosen language reaching every AI call

Tests named `*_postgres.py` need a throwaway PostgreSQL database and are
skipped unless `TEST_DATABASE_URL` is set.

All tests must stay green. If a change breaks one of these, the change is
wrong, not the test.

## Continuous Integration

Two GitHub Actions workflows run automatically on every push, in
`.github/workflows/`: `security-tests.yml` and `reliability-tests.yml`. Both
must pass before a change is considered safe to keep.

## Contributing safely

- Never hardcode user-facing text — add it to the translation files in
  `services/locales/` in all three languages.
- Never send the original case text to an AI provider: only the anonymised
  text goes to Claude. Since 10 November 2026 (agreed with EDE) the original
  text is stored, time-limited, in the EU database and read only under the
  rules in `REFLECTIONS.md` ("Saved ORIGINAL text").
- Never bypass the database connection pool (`services/db_pool.py`) for
  application queries — it exists to keep the app stable under load.
- Keep business logic out of `pages/` files where possible — pages should
  mostly call into `services/` and `rdi/`.
- Run the full test suite before considering any change finished.
