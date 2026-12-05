# Reflection-only design (October 2026, simplified November 2026)

## 4 December 2026 update — Help rewritten for first-time users

New EDE staff now start without training and rely on the Help page, so
Help was brought up to date and made into a step-by-step guide (Help text
only; no screen or feature changed):

- **"Cómo funciona" is a 9-step walkthrough, open by default.** The steps
  follow the screen: remove unneeded names, write, paste or upload, choose
  the language and press Reflexionar, **check the names in "Ver texto
  anonimizado"** (inside "Información de la reflexión") and report any
  that show through, open the lenses (under "Oportunidades de reflexión")
  with Anterior / Siguiente / Volver and the "Vistas: X de 8" counter, use
  "Explorar con el asistente", open the folded report and its download,
  then Terminar reflexión (results cannot be reopened). Every other Help
  section stays folded.
- **Supervisors and Programme Managers** see a note on how to switch
  "Modo de trabajo" to "Práctica" to reflect, and Pattern Review as 7
  numbered steps (months box, at least 5 texts, "can take a few minutes",
  download, delete one report or all of them, then a new review is
  possible). Help does not mention cost.
- **One word, "lentes", everywhere in Help.** The list of the eight
  lenses now takes its names straight from the cards
  (`section_labels`), in the order shown on screen, so it can never
  differ. "Continuidad" is described as contradictions within the text.
- Section headings use the "Modo de trabajo" names; the button and menu
  names are quoted exactly as on screen in each language. The Privacy
  section is shorter, drops technical wording, and repeats the "check
  the anonymised text" advice. Basque keeps "AA" (the word most Basque
  screens use) and one name for "Nire Hausnarketa".
- Where: `pages/help.py` and the `help` texts in `services/locales/es.py`,
  `eu.py`, `en.py` (new keys `journey_manager_note` and
  `pattern_review_steps`; each lens in `dimensions` now has a `key`
  instead of its own label).

## 2 December 2026 update — "lentes" and "asistente" (wording only)

EDE's project lead asked for the app to use the same words as the
presentation video:

- The eight reflection cards are now called **lentes** (Spanish),
  **lenteak** (Basque, the word the app already used for "lens") and
  **lenses** (English) everywhere on screen: the hint above the grid, the
  progress and report messages, the Help page and the admin timing label.
- The chat button is now **"Explorar con el asistente"** / **"Explore this
  with the assistant"**. The Basque button already read "Aztertu
  laguntzailearekin" ("laguntzaile" is the usual Basque word for
  "assistant"), so it is unchanged.
- Only displayed text changed (`services/locales/es.py`, `eu.py`,
  `en.py`). Internal names (code, database fields, session keys,
  translation keys such as `rs_cards_hint` and `cards_note`) still say
  "card"/"companion". The AI prompts did not use these words, so they,
  the prompt version and costs are unchanged. Older entries below keep
  their original wording.

## 1 December 2026 update — names at the start of a sentence

**The privacy gap.** A capitalised word at the start of a sentence or line
was only hidden when it was on the built-in first-names list or was written
as a name somewhere else in the text. So "Yerai tiene problemas en el
colegio." (Yerai is not on the list) reached the AI. So did "Mikel's mother
called." (even though Mikel is on the list), and Basque names with a case
ending ("Mikelek esan du", "Aneren ama"), in any position. In the middle
of a sentence, "Mikel", "Mikelekin" and "Mikelen" were counted as three
different people, and "spoke to Mikel's mother" became "[LOCATION] mother".

**How the new rule decides.** A capitalised word at the start of a sentence
or line is hidden as a person when a **clue** follows it and it is **not an
ordinary word**.
- *Clues:* a verb of something people do right after it ("Yerai tiene /
  dice / vive", "Kerman says / lives / attends", Basque "Kerman gaur etorri
  da", "Kermanek esan du"); "and his / y su / eta bere" + a family word; a
  possessive ("Yerai's"); a Basque genitive + a family word ("Zaloaren
  ama"); two names joined by and / y / e / eta + a plural verb ("Yerai y
  Zaloa tienen…", "Kerman eta Ane etorri dira").
- *Weak verbs need a second sign.* "is", "was", "es", "está", "ha", and a
  Basque "… -a da" also follow ordinary nouns ("Breakfast is often skipped",
  "Transporte es una dificultad", "Garraioa zailtasuna da"). After them the
  word is only hidden with an age ("is twelve", "hamabi urtekoa da"), a
  person word ("is her brother", "está en casa"), a person verb further on
  ("has been living") or the same word written as a name again. "has" +
  something owned counts as a strong clue ("Yerai has behavioural
  problems").
- *Basque grammar:* before "du / dio / ditu" the one who acts carries -k
  ("Yeraik dio"); a bare first word there is not the subject ("Ikastolan
  arazoak ditu" = "at school he has problems") and is left alone.
- *Ordinary words stay visible:* the existing safe-word, function-word,
  origin and place lists; a new list of sentence openers and common nouns
  in the three languages (Today, Housing, Mum / Hoy, Vivienda, Mamá / Gaur,
  Etxebizitza, Gurasoak…); a word also written in small letters in the same
  text; abstract nouns (-tion, -ment, -ción, -idad, -tasun, -zioa…, except
  real names such as Soledad, Concepción, Purificación, Visitación,
  Natividad, Caridad, Florence); verbs used as the first word ("Tiene…",
  "Etorri da…"); Basque place words with a place ending ("Ikastolan",
  "Ospitalera", "Etxean").
- *Headings and PDF lines:* a heading or label is never hidden for its
  shape ("Situación familiar", "Objetivos:", "Family situation", "Egoera
  familiarra" stay). A clue wins even on a short line or a line ending with
  a colon ("Yerai refiere:", "Kerman says:", a sentence broken by a PDF).
  The words after a line break are only read when the next line goes on in
  small letters.
- *Privacy first:* names on the list stay hidden everywhere, as before;
  nothing hidden before is shown now.

**One number per person; Basque endings.** "Mikel", "Mikel's", "Mikelek",
"Mikelekin", "Mikelen" are one person. The ending stays straight after the
placeholder, as Basque writes endings on acronyms ("EHUko"), so the
sentence still reads: "[PERTSONA 1]ek esan du", "[PERTSONA 2]ren ama",
"[PERTSONA 1]rekin", "[PERSON 1]'s mother". The ending only shows whether
the name ends in a vowel or a consonant. Endings recognised: -k/-ek,
-(r)en, -(r)i, -(r)ekin, -(r)entzat, -(r)engana, -(r)engan, -(r)engatik
(with the doubled r of Iker → Ikerrek). The ending is only split off when
the name is known (on the list, written alone elsewhere, or seen with two
different endings); otherwise the whole word is hidden ("Yeraik dio" →
"[PERTSONA 1] dio"), so "Karen" is never read as "Kar" + "en". The Basque
-z / -ez is not used, because "Martínez" would read as "Martín" + "ez".
Names in capitals with an ending ("MIKELEK ESAN DU") are caught too, and the
text keeps its capitals.

**Measured on invented notes** (kept outside the repository; written for
this purpose, never from real cases):

| Set | Names caught before | after | Ordinary words newly hidden by mistake |
|---|---|---|---|
| Tuning set (36 notes) | 13 / 92 | 92 / 92 | 0 of 101 ordinary sentence starts |
| Harder tuning notes (9, full of ordinary openers) | 3 / 9 | 9 / 9 | 0 of 68 |
| Fresh set (18 notes, written after tuning, not used to tune) | 20 / 59 | 59 / 59 | 0 of 56 |

The few words hidden by mistake in these notes ("Improve school",
"Balorazioa", "June", "Health", "Osasuna", "Papeleo", "domicilio es
adecuado") were already hidden by older rules, before this change. Before
the second-sign rule for weak verbs, the harder notes showed 25 mistakes
in 68; that is why it was added.

**Known limits.** A name with no clue after it is still visible if it is
not on the list and appears nowhere else ("Kerman, este año, repite curso.",
"Kerman was referred by the GP." with no other mention). A bare Basque name
before "du / ditu" ("Kerman arazoak ditu", without the -k) is not caught.
A name that is not on the list and is also an everyday word written in
small letters in the same text stays visible, even with a clue ("Luz tiene
tres hijos. Les cortaron la luz."): the small-letters protection wins.
Names on the list ("Rosa … una camiseta rosa") are not affected. The notes were written by the same person who wrote the
rule, so real-world results will be somewhat lower; EDE's own test texts
are the real check.

Tests: `test_anonymizer_sentence_start_names.py`.

## 1 December 2026 update — tidier results page

Testers found the results page too long and repetitive. Nothing new is
saved; what is saved is unchanged; the download is unchanged.

- **"Texto con señales destacadas" removed** (EU "Testua, seinaleak
  nabarmenduta", EN "Text with highlighted signals"). It showed the whole
  anonymised text again with every quoted passage highlighted, plus a
  legend. A tester asked for the report not to show the whole text with
  all the biases marked, and it repeated two other parts: the text is in
  "Ver texto anonimizado" and every quote is in "Lo que se ha detectado".
  Its four texts were removed in all three languages, and the Help page
  no longer mentions it.
- **Kept unchanged:** the "Ver texto anonimizado" switch with its privacy
  explanation; "Lo que se ha detectado" with its coloured quotes, type
  labels, area and explanation; the colours themselves
  (`services/highlight.py`); the one-type-per-passage rule.
- **Analysis report folded.** On screen the whole report (Resumen, Lo que
  se ha detectado, Preguntas para reflexionar, and the reminder sentence)
  is now inside one folded section, closed by default, titled "Informe de
  análisis: resumen, lo que se ha detectado y preguntas para reflexionar"
  (EU "Analisi-txostena: laburpena, detektatu dena eta hausnartzeko
  galderak", EN "Analysis report: summary, what was detected and questions
  to reflect on"). Its content, colours, labels and order are unchanged.
  The **Download report** button and its explanation are the last thing
  inside the fold, after the questions and the reminder sentence (moved
  inside the same day, product owner's decision). "Terminar reflexión"
  stays below, outside the fold. The downloaded file is unchanged.
  While the report is being prepared, or if it failed (with Retry), the
  "Informe de análisis" heading and message stay visible, not folded, and
  there is no download (there is no report to download yet).

Tests: `test_results_page_tidy.py` (and small updates to
`test_analysis_report.py`, `test_testers_feedback_26nov.py`,
`test_testers_feedback_29nov.py`, `test_live_refresh_stops.py`).

## 1 December 2026 update — English "school" anonymiser fix; English heading

**Anonymiser (English).** In a live English test, "Yassin has behavioural
problems at school and poor academic results" became "[ORGANISATION] and
poor academic results". The English rule for names that end in a type word
(school, hospital, clinic, company, university, foundation, organisation)
ignored capital letters, so any ordinary words before the type word were
taken for a name.
- Only Capitalised words now count as the name. "at school", "to school",
  "the children's school", "primary school", "after school", "the local
  hospital", "a cleaning company" stay visible.
- Named places stay hidden: "St. Mary's School", "Txurdinaga Primary
  School", "Deusto High School", "Basurto hospital", "City Eye Hospital".
- college, centre / center, institute, academy and association work the
  same way. Named ones were already hidden; now they are labelled
  [ORGANISATION] instead of [PERSON].
- A known first name right after "school" ("after school Yassin plays") is
  a person, not an organisation.
- About 170 common first names were added (Basque / Spanish, Latin
  American, Maghrebi / Arabic, West / Central African, Eastern European,
  South Asian, Chinese), so a name at the start of a sentence is hidden
  evenly across groups. Names that are also everyday words ("said", "luz",
  "paz", "amets"...) were left out on purpose; the full list is in
  `services/anonymizer.py`.
- Spanish and Basque had no equivalent problem ("en el colegio",
  "ikastolan" were already left visible). Nothing changed there.
- (Closed on 1 December 2026, see the entry above: names written only at
  the start of a sentence, and possessives such as "Mikel's mother ...".)

**English heading.** The report's questions heading now says "Questions to
reflect on" (as on the cards), on screen and in the download. Spanish and
Basque unchanged (they already matched).

Tests: `test_anonymizer_generic_organisations.py`.

## Update after the live test of 29 November 2026

Two problems remained after the testers' feedback of 26 November. Nothing
new is saved, and no new AI call is made.

**1. Fewer questions under the report.** "Preguntas para reflexionar" used
to list every lens question (16 in the test, many near-repeats).
- The existing analysis-report call now also receives the lens questions,
  numbered in card order.
- It sends back only the numbers of the 4–5 strongest ("question_picks"):
  different topics, no near-repeats, most important first. It never
  writes or rewrites a question.
- The app keeps only numbers that exist, at most 5, and needs at least 4
  (all of them if there are fewer than 4 lens questions).
- Without a valid choice (also for an older report), the first question
  of each card is shown, in card order, without repeats, up to 5.
- The screen and the download show the same questions, word for word as
  the lens wrote them. Each card still shows all its own questions.

**2. The same quote on fewer cards.** In the test, "por su cultura, no
muestra interés en formarse…" was the evidence on 6 of 8 cards.
- **Lens rule:** each lens prefers another relevant passage that genuinely
  fits its own angle over the text's most-cited sentence. It still uses
  the obvious sentence when that is truly the best evidence, never picks a
  weaker passage just to be different, and stays empty when nothing fits.
  The "stay empty" and exact-quote rules are unchanged.
- **Automatic tidy-up** (`services/quote_types.py: limit_repeated_quotes`),
  run once as soon as the lenses finish:
  - A passage (overlapping quotes count as one) stays as evidence on at
    most **2 cards**.
  - It is kept on the "home" card for its type: Etiqueta cargada → Labels
    & Language; Estereotipo, Prejuicio or Sesgo → Possible Bias;
    Incoherencia → Continuity.
  - It is also kept on any card where it is the only quote, so a card that
    had evidence is never left empty.
  - The remaining places go to the next cards in card order.
  - Nothing is added; the analysis and the questions are untouched. The
    passage keeps its type and colour, and stays highlighted.
  - Saved findings hold what was shown. Older reflections are not changed.

Instruction version `2026-11-frank-analysis-4`. Tests:
`test_testers_feedback_29nov.py`.

## Update after the testers' feedback of 26 November 2026 (December 2026)

EDE's testers (Alexander, Markel, Anne); direction approved by the project
lead. Nothing new is saved; what is saved is unchanged.

**What the professional sees:**
- **Lenses:** each lens is told what the other seven cover and keeps to
  its own angle, so the eight cards no longer analyse the same sentence
  eight times. A lens with nothing of its own stays empty.
- **Analysis report:** a short summary; "Lo que se ha detectado" with at
  most **6** items, most important first; then the **lenses' questions**
  gathered under one heading, in card order, each once. The report no
  longer writes questions of its own.
- **Download:** only the report (summary, detected items, lens questions).
  The eight cards and the highlighted text are no longer in it.
- **"Texto con señales destacadas"** stays, but is folded by default
  (removed completely on 1 December 2026, see above).
- **New type "Incoherencia"** (EU "Inkoherentzia", EN "Inconsistency"):
  contradictions within the text, shown in green with a wavy underline
  and its own legend entry. They used to be labelled "Sesgo".
- **Area:** shown by name, "· Área: Sistema de valores implícito" (no
  number), on screen and in the download.
- **Berriz loaded labels** ("cumplidor/a", "dócil", "vulnerable"…) are
  always flagged when they appear, in any gender or number form.
- **Reminder sentence:** "Este análisis apoya tu reflexión; decidir si
  cambias algo en la documentación depende de tu criterio profesional."

**Anonymiser** (everything else unchanged):
- The house number goes with the street: "C/ Mayor, 5", "Calle Mayor,
  nº 5", "Calle Mayor, 5B", "vive en Calle Mayor 5" → only the address
  placeholder (floor and door as before). A number that is not a house
  number stays ("Calle Mayor, 5 personas viven allí").
- Day and month without a year are hidden as a date: "12 de noviembre",
  "azaroaren 12an", "12 November", "November 12th".
- A street named after a date ("Plaza 2 de Mayo") is hidden as an address.
- Checked old against new over all 70 demo texts in the three placeholder
  languages: no differences (the demo texts have neither case).
- Still not detected (unchanged): English addresses written number first
  ("5 Main Street") without "address" or "lives at" before them.

Results that were open on screen when the new version went live still
display: an older report shows its first 6 items and the lenses' questions
instead of its own. Tests: `test_testers_feedback_26nov.py`,
`test_anonymizer_house_numbers_and_dates.py`.

## 30 November 2026 update — Rate removed; ratings kept and erased with their reflection

Product owner's decision: there is no Rate button any more.

**What happens to the ratings already saved:**
- They stay in the `feedback` table. Nothing was dropped: no table and no
  column.
- They are erased by **Erase all data**, as before.
- **New:** they are also erased with their reflection
  (`reflection_records._erase_runs`), in the same database step. This
  covers an author deleting their own reflection and the System
  Administrator deleting one. Before this change a deleted reflection's
  rating stayed in the database.
- Very old ratings from the earlier document design are linked to old
  document numbers, not to a reflection. They stay until **Erase all
  data**.

**Also changed the same day:** after **Reflect**, the self-refreshing parts
of the screen now stop as soon as nothing is pending, so Streamlit's
running sign no longer blinks forever.

## 29 November 2026 update — cards first, report after (Batch 2)

After **Reflect**, the 8 cards now appear as soon as the lenses finish
(about 7 s instead of 18 s). The analysis report follows underneath with
its own "Preparing the analysis report…" message. The work runs in a
background job (`rdi/reflection_job.py`), so a click can never lose, stop
or double-pay it.

**What is saved does not change:**
- the same reflection log;
- the same reflection record, with the original text and its fingerprint
  (the duplicate-text check works as before);
- the same double-click guard;
- the analysis report is still never saved;
- Pattern Review data does not change.

**What does change:**
- **When the save happens.** It now runs right after the lenses, at the
  same time as the report (before, it ran after the report). If the person
  leaves before the report is finished, the reflection is still saved.
- **If the reflection log cannot be written** (approved improvement), the
  problem is recorded for the administrator and the reflection record is
  still saved.
- **The 15-month clean-up of saved texts** runs at most once a day instead
  of after every reflection. The rule itself is unchanged: an expired text
  is never shown or read, and it is cleared within a day.

The only text sent to the AI is still the anonymised text. See
`SERVICE_USAGE_MONITORING.md`, "Faster first results (Batch 2)".

## 27 November 2026 update — Reflect step timings

To find out why Reflect feels slow, each reflection now also saves **how
long each step took** (table `reflection_timings`). That means the
reflection code, a step name and milliseconds only, never any text, quote
or name. These rows are:
- erased together with their reflection;
- erased by **Erase all data**;
- deleted automatically after 30 days.

They can be switched off with the `REFLECTION_TIMING_LOG` setting, and
only the System Administrator can see them. See
`SERVICE_USAGE_MONITORING.md`, "Reflection timing".

## 24 November 2026 update — one saved copy per text

Product owner's decision. During testing the same practice text was
reflected several times and every copy was saved, so Pattern Review counted
it several times. Duplicates can also happen in the pilot (a worker re-running
a text, two workers pasting the same shared report).

- **A text identical to one already saved is not saved again.** "Identical"
  means the same words in the same order; only extra spaces, line breaks,
  capital letters (and the way an accented letter is encoded) are ignored.
  One different word, or a changed comma, makes it a new text, saved as
  normal. The check is across **all users** and the **language of the
  reflection does not matter**.
- **The person still gets their full reflection and analysis report.** Only
  the saving is skipped: no reflection record is kept for the duplicate (so it
  does not appear in "Your saved reflections" either). A small note says
  *"This text was already saved, so no second copy was kept."*
  (`rs_duplicate_not_saved_note`, `rs_finish_caption_duplicate`, all three
  languages). It never says who saved it first, or when.
- **Still recorded for a duplicate:** the AI cost and usage records (the AI
  calls still happen), the activity count of reflections generated
  (`reflections` table, Service Costs) and the optional usefulness rating
  (removed on 30 November 2026).
  The Anthropic cost of a reflection is unchanged.
- **How it is detected:** a coded one-way fingerprint (SHA-256) of the tidied
  text (`services/text_fingerprint.py`), stored in
  `reflection_runs.text_fingerprint` — never an extra copy of the text. The
  save step (`findings_store.save_reflection_run`) briefly locks on the
  fingerprint so two people saving the same text at the same moment keep only
  one copy. Texts in the 48-hour deletion bin and texts past the 15-month limit
  do not block a new save.
- **The fingerprint goes with its text:** the 15-month clean-up
  (`purge_expired_original_text`) clears both; deleting a reflection (after the
  48-hour bin) and **Erase all data** remove the whole row. After that the same
  text can be saved again.
- **Pattern Review counts each fingerprint once** (`pattern_text_store`), which
  also covers copies saved before this change. Nothing already saved was
  deleted. Fingerprints for texts saved earlier are filled in when the app
  starts (`backfill_fingerprints`, called from `services/db_schema.py`).
- Help → Privacy explains this in one line, in all three languages.
- Tests: `tests/test_duplicate_texts.py`,
  `tests/test_duplicate_texts_postgres.py` (real database, skipped unless
  `TEST_DATABASE_URL` is set).

## 15 November 2026 update — what is kept, and Pattern Review

Product owner's decision (see `PATTERNS.md` for the full detail):

- **Pattern Review reads the saved original texts**, each anonymised again
  before the AI sees it (`services/pattern_text_store.py`,
  `services/pattern_text_analysis.py`). No separate copy is saved.
- **The AI's observations and questions are no longer saved**
  (`config.SAVE_OBSERVATIONS`, off). They are shown to the social worker and
  then forgotten. As a consequence:
  - Reflection History shows one line per reflection (code, date in Bilbao
    time, who did it); the AI summary (`services/reflection_summary.py`) and
    the folded observations were removed;
  - the notes boxes under each card and My Reflection's "Saved observations
    and your notes" no longer appear (they need saved observations);
    "Show the saved text" moved to "Your saved reflections".
- **Reflection History (`pages/case_history.py`) was removed** later the same
  day: with observations no longer saved it had no job left. The average
  usefulness rating moved to Pattern Review, and the System Administrator no
  longer has Manager mode *(given back in December 2026, with Pattern
  Review — see `PATTERNS.md`)*. Everything below about Reflection History is
  history.
- **The original text** (agreed with EDE) is still saved for 15 months, and
  is readable **only by its author**. Managers no longer read any texts; the
  "Saved original texts" section of Pattern Review was removed, and managers
  see only the AI's report.
- The rest of this document is kept as a record. Where it says observations
  are saved, shown in Reflection History or read by managers, the update
  above replaces it.

## November 2026 update — "Let's reflect." (one simple screen)

After a further meeting with the EDE team, the practitioner screen was cut
down to one activity:

**Write, paste or upload → choose the language → press Reflect → read the
reflection.**

- The practitioner gives **no metadata**: no reflection code to note, no type
  of text, no case themes, no earlier-reflection code. The neutral reflection
  code is still created **automatically** and saved with the reflection; it is
  shown small at the top of the results.
- **Typed text and an uploaded document are kept separate.** If both are
  present, the practitioner is asked which to use: *my written text*, *the
  uploaded document* or *both together* (`services/document_import.py:
  pick_material`). Nothing is combined or overwritten silently.
- **Language of the reflection** (Español / Euskara / English) is chosen on
  the screen. It starts on the app's current language and only changes the
  language of the reflection — not the menus. Follow-up conversations and the
  manual "Retry" for a dimension use the same language.
- **Anonymisation happens first, on the page**, before anything else. If it
  fails, the practitioner sees a plain message, their text stays on screen and
  **nothing is sent to any AI** — there is no fallback to the original text.
  The error record contains no text and no traceback. Only the anonymised text
  is passed to the orchestrator (which anonymises again; that is harmless
  because `anonymize()` is idempotent).
- The practitioner sees *"Your text has been anonymised."* then *"Preparing
  your reflection..."*, and goes straight to the results.
- On the results, a collapsed **"View anonymised text"** section shows exactly
  what the AI received. It never shows the original text.
- **Simpler results screen (November 2026, after the first session with the
  EDE team, who asked for a very simple tool).** After Reflect, only what is
  needed to start reflecting is open:
  - One folded band, **"Reflection info · <code> · <language>"**, holds the
    reflection code, the language, "View anonymised text" and "Case text (not
    saved)". Streamlit cannot put a fold inside a fold, so those two texts open
    with a switch (off by default). Warnings (a lens that failed, findings not
    saved) stay visible above it.
  - Opening a card shows **only the questions**. What the AI noticed — the
    whole observation, the quoted passage(s) and the "this is your professional
    decision" reminder — is in one fold just above them, **"Why these
    questions? See what the AI noticed"**, which the practitioner opens when
    they want. "My notes and sharing with the team" stays folded. (A first
    version showed the observation's first sentence open; the product owner
    asked for it to be folded too.)
  - The button is now **"Explore this with the companion"** ("Explorar con el
    acompañante", "Aztertu laguntzailearekin").
- If the whole reflection fails, **"Try again with the same text"** puts the
  text and the chosen language back into the form.
- After **Finish reflection** the screen is immediately empty and ready for
  the next reflection; the thank-you is a small pop-up that disappears.
- **Text written in CAPITAL LETTERS** is now anonymised too
  (`services/anonymizer.py`, second pass). The rules recognise names by their
  shape ("John"), so "HELLO, JOHN IS A HAPPY CLIENT" used to reach the AI
  unchanged. The extra pass can only add protection; normal text is handled
  exactly as before. Known limits: in capitals, a word straight after a name
  may be hidden as if it were a surname ("UNAI ESTABAN"), place names without
  a cue ("…, BILBAO.") are kept, and names written all in lower case
  ("john") are still not recognised.
- **Exact ages are protected (November 2026).** "her actual age is 30 not 29",
  "tiene 30 años, no 29", "17 urte ditu", "a 24-year-old woman", ages written
  in words ("treinta y cinco", "hogeita hamar") and years of birth ("born in
  1996", "nació en 1996", "1996an jaio zen") used to reach the AI unchanged.
  Each age is now replaced by a life-stage tag — `[AGE_INFANT]`,
  `[AGE_CHILD]`, `[AGE_ADOLESCENT]`, `[AGE_YOUNG_ADULT]`, `[AGE_ADULT]`,
  `[AGE_OLDER_ADULT]` — and a year of birth by `[DATE]`. The groups are set in
  `config.AGE_BAND_LIMITS` (default 0-2, 3-12, 13-17, 18-25, 26-64, 65+); the
  adolescent group always ends at 17, so minor versus adult — which matters for
  safeguarding — is always exact. A number only counts as an age when the words
  around it say so; durations and quantities ("hace 3 años", "lleva 2 años en
  el piso", "duela 3 urte", "2 hijos", "30 euros") are kept. Known limits: a
  bare number with no age wording ("she was 30 then") may be kept, and the
  sentence is not rewritten ("age is [AGE_ADULT] not [AGE_ADULT]").
- **Places and addresses (November 2026, from a synthetic Spanish case).**
  Bizkaia municipalities, the other Basque capitals and nearby / large cities
  (Spanish and Basque spellings, with Basque endings such as "Bilboko",
  "Barakaldon") are tagged `[LOCATION]` instead of `[PERSON]`; "una tienda de
  Barakaldo" is a place. Floor and door after an address ("2º izquierda",
  "3ºB", "bajo", "2. ezkerra") are removed with it. In text written in
  capitals, "VIVE EN BILBAO CON SU MADRE" no longer loses "CON SU MADRE".
- **Home-visit note fixes (24 November 2026).** Three mistakes seen in a
  synthetic Spanish home-visit note. None of them makes a person's name
  visible; each only changes a label or keeps a generic service name.
  - *Service names:* "Servicio de Atención Familiar" was turned into
    "Servicio de [PERSONA 1]". A service name made only of generic words
    (Atención, Familiar, Comunitaria, Día, Inserción…) now stays visible: it
    identifies nobody and is useful context. A service name that also
    contains a name ("Centro de Día Arrupe") becomes `[ORGANISATION]`.
  - *Bilbao neighbourhoods* (Santutxu, Deusto, Uribarri, Txurdinaga,
    Otxarkoaga, Rekalde, Indautxu, Zorrotza, Miribilla…) are `[LOCATION]`,
    and so is the word after "colegio / escuela / ikastola / instituto de".
    A known first name there ("el colegio de Ane") stays a person, and so
    does a word recognised as a person's name elsewhere in the text.
    "Begoña" is left treated as a person (it is also a first name).
  - *Floor and door* in the official spelling with a dot ("3.º izquierda",
    "3.ª", "3.º B", "3.º dcha.") are removed with the address.
  - Known remaining limit (unchanged): an ordinary capitalised word at the
    start of the line right after a heading written in capitals
    ("VISITA DOMICILIARIA" / "Derivada desde…") is still hidden as a
    person. That hides too much, never too little.
- **Sensitive personal details — GDPR "special categories" (18 November
  2026).** EDE's test showed that words such as "gay" reached the AI. Words
  that state a sensitive detail are now replaced by a neutral label, in
  Spanish, Basque and English, so the AI knows such a detail was mentioned
  but never what it was: `[SEXUAL_ORIENTATION]`, `[GENDER_IDENTITY]`,
  `[HEALTH]`, `[RELIGION_BELIEF]`, `[ETHNIC_ORIGIN]`, `[POLITICAL_OPINION]`,
  `[TRADE_UNION]`. Every AI instruction that receives anonymised text also
  says what the labels mean and that the AI must never guess what was hidden
  (`anonymizer.SENSITIVE_LABELS_NOTE`). People are told what each label
  means (including `[NATIONALITY]`, "only if switched on") in plain words, in
  all three languages, in three places: the System Administration
  anonymiser test, under "View anonymised text" on the reflection screen,
  and the Help page's Privacy section (`anon_sensitive_labels_help` and
  `help.privacy_points` in `services/locales/`). The saved text shown in My
  Reflection does not get this explanation: the only anonymised texts it
  can show are from 4–10 November 2026, before these labels existed.
  - *Product owner's decisions:* health — only **specific** diagnoses,
    treatments and medicine names are hidden ("esquizofrenia", "VIH",
    "sertralina"); general words ("enfermedad", "problema de salud", "salud
    mental") are kept. Nationality is **not** hidden for now. Both can be
    switched on, and any category off, with `ANONYMISER_SPECIAL_CATEGORIES`
    in `config.py` (an invalid value falls back to the defaults).
  - *Named mental health centres:* "Centro de Salud Mental de Uribarri" keeps
    "Centro de Salud Mental" and the place becomes `[LOCATION]` (it used to be
    "[PERSON] de Salud Mental de [PERSON]").
  - *What it will not catch (be honest about this):* indirect hints ("vive con
    su novia", "va a la mezquita los viernes", "fue a la manifestación",
    "lleva velo"), misspellings and slang, medicines and conditions that are
    not on the lists, "Podemos" and "Sumar" (left out because they are also
    everyday verbs), and the Spanish feminine "atea" (left out because in
    Basque it means "the door"). "ELA" is always labelled as a trade union,
    even when it means the disease — still hidden, but with the wrong label.
    Some words may be hidden when they did not mean a sensitive detail (for
    example "adicto al trabajo"); the anonymiser leans towards hiding.
  - *Pattern Review* re-anonymises every saved text each time it runs, so the
    new protection applies to texts written before this change too.
- **What the practitioner types in a follow-up conversation is protected too
  (November 2026).** Previously only the document was anonymised; the
  messages typed into a companion conversation went to Claude as written. Each
  message now goes through the same `anonymize()` first
  (`services/reflection_service.continue_companion_conversation`). If that
  fails, nothing is sent and the practitioner sees a plain message. They still
  see their own words on screen; only the AI receives the protected version.
  (The Knowledge Assistant and Text analysis, which had the same protection,
  were removed later in November 2026.)
- **My Reflection is grouped by reflection (November 2026).** "Saved
  observations and your notes" used to list every observation on its own line
  (up to eight per reflection). It now shows one line per reflection — code,
  date, number of observations and how many have notes — and inside it the
  person picks one observation at a time, in the same order as the cards
  (`services/findings_store.get_my_findings_by_reflection`, five reflections
  per page). Every observation is still kept, so nothing is lost.
- **A professional's own notes are protected too (November 2026).** The two
  free-text boxes under "My notes and sharing with the team" (another possible
  explanation, my reflection or note) never go to the AI, but they are stored.
  They now go through the same `anonymize()` before saving
  (`services/findings_store.protect_note_text`, used by `upsert_feedback`), and
  after saving the boxes show the protected version that was stored. If
  anonymising fails, nothing is saved and the usual "couldn't be saved" message
  appears. Notes saved before this change are not rewritten.

**What stopped as a consequence (agreed with the product owner):**

- The **Earlier reflections** step is no longer shown. It matched on case
  themes and earlier codes, which practitioners no longer give. The code that
  powers it (`rdi/reflection_context.py`,
  `services/reflection_records.find_similar_reflections`) is kept unchanged so
  it can be brought back.
- New reflections are saved **without case themes or type of text**, so the
  theme filter in managers' Reflection History only finds older reflections.
  Nothing breaks.

### Reflection opportunities as cards (November 2026)

The eight dimensions are shown as **cards in one view** (4 per row on a
laptop, 2 on a phone) instead of tabs, in the fixed order of
`rdi/conversation_builder.py`. Nothing is open at first; choosing a card
opens its content (observation, passages, questions, Explore, notes) below
the grid. A **dot** in each card's top-right corner shows what that companion
produced — green: something to reflect on; grey: nothing notable; amber:
temporarily unavailable (Retry inside). The same meaning is given in words
(tooltip and a key under the cards), so it never relies on colour alone.
Status comes from `ReflectionSession.status_of()`.

*December 2026 — one lens at a time (testers' feedback):* choosing a card
no longer opens it below the grid. The card **replaces** the grid: its
heading, then its full content exactly as before (analysis, typed quotes,
questions, Explore this with the assistant, Retry for an unavailable lens).
**← Back to all lenses** (highlighted) and **← Previous lens / Next lens →**
sit at the top and the bottom; Previous / Next follow the grid order and
are greyed out on the first and last card (no wrap-around). While a card
is open, the grid, the colour key, the analysis report, **Download report**
and **Finish reflection** are hidden; Back shows them again. After every
switch the window scrolls to the top of the cards (a small piece of
Streamlit's own built-in HTML; if a browser blocks it, nothing breaks).
The browser's own Back arrow is not changed.

- **"✓ Viewed".** A card opened in this reflection (from the grid or via
  Previous / Next) shows "✓ Viewed" on its tile, and the counter reads
  "Viewed: X of 8"; both read the same record
  (`ReflectionSession.mark_viewed / is_viewed / viewed_count`), kept in
  memory only, never saved. A new reflection starts with none viewed. A
  viewed card can always be opened again.
- **"Explored" is kept separately.** "Explored" still means "the companion
  chat was opened" (`ReflectiveOpportunity.explored`): it decides that the
  chat is open when the card is shown again, and Finish still records the
  lenses where a chat message was sent (`services/exploration_log.py`,
  shown in My Reflection) exactly as before. It is just no longer shown
  on the tiles or in the counter.
- **Nothing is lost.** Switching only changes what is drawn: the results,
  the chat messages and the report live in the reflection's memory, and
  the AI is never called again. The report keeps being prepared by the
  background job while a card is open and is picked up on the next page
  update. Text typed in a card's chat box but not yet sent is kept in a
  draft and put back when the card is shown again (before, it was lost
  when switching cards).
- The box under the grid and its "Choose a card to see its reflection"
  message were removed (texts `rs_cards_choose`, `rs_card_explored`).
  Tests: `tests/test_lens_focus_view.py`.

### Practitioners can delete their own reflections (November 2026)

On **My Reflection → Your saved reflections**, each reflection has a
**Delete** button (with an "are you sure?" step). Deleting hides it
**everywhere at once** — the author's journal and timeline, managers'
Reflection History, pattern analysis and the counts
— through the shared rule `findings_store.NOT_IN_DELETION_WINDOW`
(`reflection_runs.deleted_at`). For `DELETION_WINDOW_HOURS` (48) it is listed
under **Recently deleted** with **Restore**; after that
`reflection_records.purge_expired_reflection_deletions()` erases it for good:
the run, its observations, the author's notes, its anonymised text and its
journey entries (run when My Reflection or Reflection History is opened).
Only the author can delete or restore their own reflection; every step is
written to the audit log. Usefulness ratings (1–5 stars) were kept at the
time; since 30 November 2026 a rating saved with the reflection's code is
erased together with it (see the update at the top).

The privacy wording on My Reflection and in Help was corrected: notes and
explorations are private, but saved observations (and their anonymised text)
are also visible to managers in Reflection History.

### Saved ORIGINAL text (10 November 2026, agreed with EDE) — replaces the section below

EDE agreed that the **original** text can be stored, because the database
(Neon, Frankfurt) is in the EU. It is needed later to study patterns in how
cases are written (patterns in the text *before* reflection). From this date
each new reflection keeps the **original** text instead of the anonymised copy.

- **What the AI receives is unchanged:** Claude still only ever receives the
  anonymised text (`run_reflection(safe_text, …)`). The original is stored,
  never sent.
- Column `reflection_runs.original_text` (`services/db_schema.py`), written by
  `services/findings_store.save_reflection_run(original_text=...)` from the
  text the professional wrote, pasted or uploaded. The anonymised copy is no
  longer saved for new reflections.
- **Who can read it** (enforced in SQL in `services/reflection_records.py`):
  - the **author** only: My Reflection → "Show the saved text"
    (`get_original_text`, author only);
  - since 15 November 2026 managers no longer read it (Pattern Review shows
    an AI report; the AI reads the texts anonymised again; see `PATTERNS.md`).
- **How long:** `config.ORIGINAL_TEXT_RETENTION_MONTHS` (default **15**).
  Expired text is never shown, and `purge_expired_original_text()` clears it
  (after each new reflection and when the Pattern Review texts are opened).
  The reflection itself is kept. A reflection its author deletes is hidden at
  once and erased for good, text included, after the deletion window.
- **On/off:** `SAVE_ORIGINAL_TEXT` (default on). Turning it off stops saving;
  text already saved ages out.
- Practitioners are told in Help (the notice on the reflection screen was
  removed on 15 November 2026 at the product owner's request) that the text is
  saved and may be read by supervisors and programme managers without their
  name.
- Never logged.
- Reflections made between 4 and 10 November 2026 keep their anonymised copy
  until it expires (12 months); it stays readable as before.

**Points for EDE:** written confirmation (ideally from whoever handles data
protection); the text passes through the app's hosting (Streamlit Community
Cloud, outside the EU) while it is being written — that was already the case
and storing does not change it; the database is currently under a personal
account and should move to an EDE-owned account.

**Gemini:** removed on 18 November 2026. No text had been sent to Google Gemini
since 15 November 2026, so the earlier concern about its free tier no longer
applies. Claude is the only AI service the app uses.

### Saved anonymised text (4–10 November 2026, product owner decision) — superseded

To make it possible to study patterns across reflections later, each new
reflection also keeps the **anonymised** text the AI received — exactly what
"View anonymised text" shows. **The original text is still never saved.**

- Column `reflection_runs.anonymised_text` (`services/db_schema.py`), written
  by `services/findings_store.save_reflection_run(anonymised_text=...)` from
  `session.safe_text` only.
- **Who can read it:** the author (My Reflection → "Show the saved anonymised
  text") and management roles (Reflection History, same switch). Enforced in
  `services/reflection_records.get_anonymised_text` — the database query
  itself only returns the text to the author or a management role.
- **How long:** `config.ANONYMISED_TEXT_RETENTION_MONTHS` (default **12**).
  Expired text is never shown, and `purge_expired_anonymised_text()` clears it
  (after each new reflection and when Reflection History is opened). The
  reflection itself is kept. Deleting a reflection deletes its text.
- **On/off:** `SAVE_ANONYMISED_TEXT` (default on). Turning it off stops saving;
  text already saved ages out.
- Practitioners are told on the screen and in Help.
- Never logged.

**To confirm with EDE (data protection):** that keeping the anonymised text is
acceptable, the 12-month period, and who may read it. Anonymisation reduces
risk but is not a guarantee: a unique combination of details can still point
to a person, so the saved text must be treated as sensitive.

The rest of this document describes the October 2026 design; where it
mentions case themes, the type of text or the earlier-reflections step, those
now only apply to reflections made before November 2026.

Agreed with the EDE Fundazioa team in October 2026. This replaces the earlier
"save a document first, reflect later" design.

## The decision in plain words

- Reflection Space is **not a place to store documents**. It is a place to
  reflect.
- A professional writes, pastes or uploads a case and **reflects on it on the
  spot**. There is no separate Documentation screen any more.
- **What is kept is the reflection**, not the case text.
- Each reflection carries **identifiers that are not personal identity**, so
  that later reflections on similar situations can be connected to it.

## What a professional sees (one screen: Reflection Space)

1. **Your case** — the app shows a neutral reflection code (e.g. `RS-7F3K2Q`).
   The professional chooses the type of text, ticks up to six case themes
   (e.g. *Housing / homelessness*, *Mental health*), can optionally type the
   code of an earlier reflection on the same situation, and writes, pastes or
   uploads the case (Word, PDF or text — only the text is read; the file is
   never kept).
2. **Earlier reflections** — the professional's **own** earlier reflections
   that are linked (by code) or share themes are offered as context. Each can
   be left out. Only the AI's observations are used — never quotes or notes.
3. **Professional reflection** — unchanged: the eight reflective dimensions,
   optional short conversations, private notes. "Finish reflection" ends it
   in one click. *(Since 15 November 2026 there is no feedback step: rating
   the reflection is optional, through the small "Rate" button in the
   top-right corner of the results, and nothing depends on it. Since
   30 November 2026 there is no Rate button at all.)*

When the professional finishes (or starts again, or logs out) the case text
is cleared from the screen. *(Since 10 November 2026 the original text is also
saved with the reflection — see "Saved ORIGINAL text" above.)*

## What is stored

| Stored | Not stored |
|---|---|
| Reflection code, case themes, type of text, optional link to an earlier code | Uploaded files |
| | **Since 15 November 2026:** the AI's observations and questions |
| *(Until 15 November 2026 only)* short verified passages the AI quoted, and the professional's private notes on observations | Conversation text with the assistant |
| | Names or real file numbers (codes are random) |
| **Since 10 November 2026:** the **original** text, for up to 15 months (see "Saved ORIGINAL text" above) | The anonymised copy (4–10 November 2026 only) |

Tables: `reflection_runs` (new columns `reflection_code`, `case_tags`,
`note_type`, `previous_code`), `reflection_findings`, `finding_feedback`
— see `services/db_schema.py`.

## Where the code lives

- `pages/reflection_space.py` — the single screen (three stages).
- `services/reflection_records.py` — codes, case themes, similar-reflection
  matching, the management listing, counts.
- `rdi/reflection_context.py` — holds the case text (session only) and the
  chosen earlier reflections before generating.
- `services/findings_store.py` — saves the reflection with its identifiers.
- `pages/case_history.py` — managers' **Reflection History** (codes, themes,
  observations; never case text or private notes; System Administrator can
  delete a reflection). Since 15 November 2026 each reflection shows a short
  AI summary first, readable in one go, with the full observations,
  passages and questions folded underneath.
- `services/reflection_summary.py` — writes that summary with one Claude
  call, from the saved **observations only** (never the case text, quoted
  passages, code, dates or author). Written straight after a reflection is
  saved; older reflections get a "Create summary" button. Stored in
  `reflection_runs.summary_text`, so it is erased with the reflection.
- `services/data_reset.py` and `pages/admin_sections/data_reset.py` — System
  Administration → **Erase all data** (November 2026).

## Privacy rules

- Similar-reflection matching only looks at the professional's **own**
  reflections (filtered by name in the database query).
- A previous code can only be linked if it is the professional's own.
- Management views require a management role (checked in the page **and** in
  `services/reflection_records.py`) and never show private notes.
- Nothing logs case text, observations, quotes, notes or themes — only codes,
  ids and counts.

## Old stored documents

Documents saved before this change stay in the database until a System
Administrator uses **System Administration → Erase all data** (type the
confirmation word, then press the button). Since November 2026 this single
action replaces the earlier "Erase old stored documents" panel: because
everything saved up to then was synthetic test data, it erases *all* saved
data — old documents, reflections, observations, notes, feedback, patterns,
recorded problems and cost records — so the pilot starts from zero. User
accounts, sign-in sessions and settings are kept. Nothing is ever erased
automatically on start-up.

A full copy of the project as it was before this change is kept on GitHub in
the branch **`master-version`**.

## Tests

- `tests/test_reflection_records_static.py` — codes, themes, translations,
  "case text is never stored", navigation.
- `tests/test_reflection_records_postgres.py` — real-database checks (skipped
  unless `TEST_DATABASE_URL` is set).
- `tests/test_simple_reflection_screen.py` — the November 2026 simplified
  screen: input rules, privacy (the AI only receives anonymised text, failure
  stops everything), reflection language, translations.

## November 2026 update — direct analysis and lighter anonymisation (EDE)

Approved by the EDE project team and project leads; this section replaces
what is said above about sensitive-detail labels and life-stage ages.

**What the anonymiser hides** (`services/anonymizer.py`): names and
surnames (each different person gets a number: `[PERSONA 1]`,
`[PERSONA 2]`…, the same person always the same number), addresses, ID
numbers, phones, emails, dates and years of birth, towns of residence,
named organisations, political opinion and trade union membership.

**What it deliberately leaves visible:** sex and gender, ethnicity, origin
and nationality (country names after "procedente de / natural de / from"
are kept), migration status, religion, exact age, mental health, substance
use, disability, sexual orientation. This is the context where bias tends
to appear, so the AI has to see it to name it. Both switches still exist in
`config.py` (`ANONYMISER_SPECIAL_CATEGORIES`, `ANONYMISER_HIDE_EXACT_AGES`).

**Placeholders follow the language of the reflection:** Spanish
`[PERSONA 1] [DIRECCIÓN] [LUGAR] [ORGANIZACIÓN] [IDENTIFICADOR] [TELÉFONO]
[CORREO] [FECHA]`, Basque `[PERTSONA 1] [HELBIDEA] [TOKIA] [ERAKUNDEA]
[IDENTIFIKATZAILEA] [TELEFONOA] [POSTA] [DATA]`, English `[PERSON 1]
[ADDRESS] [LOCATION] [ORGANISATION] [ID] [PHONE] [EMAIL] [DATE]`. The words
are in `services/locales/*.py` (`anon_placeholders`). Placeholders in any of
the three languages, and the older English ones (`[PERSON]`, `[HEALTH]`…),
are recognised and left untouched, so anonymising twice changes nothing and
older saved texts read the same. The note sent to the AI lists the
placeholders of the chosen language.

**Chat:** messages typed in "Explore this with the assistant" use the same
language and the same person numbers as the document. The name→number list
lives only in the browser session (never saved, never sent).

**Two live false positives fixed:** an ordinary capitalised word after a
dash in a heading ("Informe de seguimiento – Alojamiento social") is no
longer hidden, and "referencia" is no longer taken for an ID label unless a
real number follows ("Profesional de referencia: Ane Etxeberria" →
"Profesional de referencia: [PERSONA 1]").

**26 November 2026 — fixes after the EDE testers' reports:**

- *ID numbers:* NIE, DNI/NIF and passport numbers are hidden however they
  are written (spaces, dots, dashes, slashes, small letters, glued to the
  next word as in PDFs) and after Spanish, Basque and English labels ("Nº
  de Identificación", "Número de documento", "NAN zenbakia", "ID
  number"…); for the new labels the label stays readable and only the
  number becomes `[IDENTIFICADOR]`. Dates written year first
  ("1989/11/19") become `[FECHA]`. Phone numbers, postcodes, ages, years
  and amounts are not mistaken for IDs.
- *Two people with the same surname* are never merged: people are told
  apart by first name and surname. A word that could belong to two people
  (a surname they share written alone, or a first name two people have)
  is still hidden, as `[PERSONA]` with no number — the app does not guess.
- *One person, one number:* the same person keeps her number whether
  written in full, by first name, as "Sra." + surname, without accents, in
  capitals, as "Mª", or split over a line break (one placeholder, line
  break kept). Headings and labels of forms ("Datos Personales",
  "Apellidos", "Doc.", "Fdo.", Basque/Spanish bilingual labels) are no
  longer counted as people; names typed in small letters after a "Nombre
  y apellidos:" label are now hidden.
- *One type per passage:* when the lenses and the analysis report give the
  same passage different types, the screen and the download show one type
  everywhere: the report's type; if the report does not quote it, the type
  most lenses gave; on a tie, the first lens in card order. The rule is in
  one place, `services/quote_types.py`.

**Results screen:** each card shows the analysis open, then the typed
quotes, then 1–2 questions; under the cards, the analysis report (folded,
closed by default, since 1 December 2026) and an optional "Download report"
button (anonymised text only). The text with the quotes highlighted by type
was removed on 1 December 2026. None of it is saved.

**AI texts as plain text or "objects" (24 November 2026):** the AI
sometimes sends a question or an analysis as a small object (for example
the question plus the kind of bias) instead of a plain sentence. One such
question crashed the analysis report. Now every AI text is read with
`services/ai_text.py`, which accepts both shapes: the lens answers are
turned into plain text as soon as they arrive (`rdi/orchestrator.py`, the
card Retry in `rdi/reflection_session.py`), and the report checker
(`services/analysis_report.py`) reads object-style questions instead of
dropping them. If a question carries one of the four known types, it is
shown with the app's own coloured badge; colours suggested by the AI are
ignored. The on-screen report and the download build each part on its own:
a part that still cannot be read is left out with a short note
(`rr_part_unreadable`), the rest is shown, and a warning is logged once
(section names only, never case text). The AI instructions did not change.