"""One type per passage, everywhere on the screen (26 November 2026).

The same passage of the text can be quoted by several of the eight lenses
and by the analysis report, and the AI does not always give it the same
type. In a test by the product owner, "aunque la familia no suele
implicarse" was "Estereotipo" (blue) in the analysis report but "Prejuicio"
(red) in the highlighted text, because each view took the type from a
different place.

This module is THE ONE PLACE that decides which type a passage shows. The
cards, the analysis report and the download all use its result, so a
passage always has the same type and colour. (The highlighted text also
used it until it was removed from the results screen on 1 December 2026.)

The rule (product owner, 26 November 2026):
  1. Two quotes are the same passage when they overlap in the anonymised
     text (a quote inside a longer quote counts too).
  2. If the analysis report quotes the passage, the report's type wins.
  3. Otherwise the type given by most lenses wins.
  4. If lenses are tied, the lens that comes first in the fixed card order
     wins (then the first quote in that lens), so the result is always
     the same.

(December 2026, testers' feedback of 26 Nov 2026) The rule covers all
FIVE types, including the new "incoherence" (a contradiction within the
text, shown in green). So if the report calls a passage "Incoherencia"
while a lens called it "Sesgo", the passage is "Incoherencia" everywhere
-- on the cards, in the report and in the download. A type outside the five is never used to decide.

Only the type (and so the label and colour) changes; the quotes and
everything the AI wrote are left as they are. A quote that cannot be found
in the text keeps its own type (it is not highlighted anyway). Nothing is
saved and no AI is called.
"""

import copy
from collections import Counter

from services.evidence import locate_quote, EVIDENCE_TYPES


def agree_types(text, lens_evidence, report):
    """
    `text`: the anonymised text the quotes come from.
    `lens_evidence`: the evidence lists of the lenses, IN CARD ORDER
        (each a list of {"quote", "type", ...}).
    `report`: the analysis report ({"items": [{"quote", "type", ...}]}) or
        None.

    Returns (lens_evidence, report): copies in which every quote of the
    same passage has the same type. The arguments are never changed.
    """
    lenses = [copy.deepcopy(list(ev or [])) for ev in (lens_evidence or [])]
    report = copy.deepcopy(report) if isinstance(report, dict) else report
    report_items = []
    if isinstance(report, dict) and isinstance(report.get("items"), list):
        report_items = report["items"]

    # Every typed quote that can be found in the text:
    # (start, end, type, is_report, lens_index, position, the dict to set)
    entries = []
    for pos, item in enumerate(report_items):
        _add(entries, text, item, True, -1, pos)
    for lens_index, evidence in enumerate(lenses):
        for pos, item in enumerate(evidence):
            _add(entries, text, item, False, lens_index, pos)

    for group in _overlapping_groups(entries):
        winner = _winning_type(group)
        for entry in group:
            entry[6]["type"] = winner

    return lenses, report


# ---------------------------------------------------------------------
# The same passage on fewer cards (live test of 29 November 2026)
# ---------------------------------------------------------------------
# In the test, "por su cultura, no muestra interés en formarse ni en buscar
# empleo, y depende totalmente de las ayudas" was the evidence quote on 6 of
# the 8 cards. After the lenses finish -- before the cards are shown, saved
# or sent to the analysis report -- a passage may stay as evidence on at
# most MAX_CARDS_PER_PASSAGE cards.
#
# The rule (product owner, 30 November 2026):
#   1. Same passage = overlapping quotes (the same rule as agree_types).
#   2. The passage's type is the one it is shown with: the type most lenses
#      gave it, ties to the card that comes first.
#   3. Cards that KEEP it: the "home" card of that type (HOME_LENS_BY_TYPE)
#      if it quoted it; every card where it is the only quote left (a card
#      that had evidence is never left without); then, while fewer than 2
#      keep it, the next cards in card order.
#   4. Every other card loses that passage only (it still has another
#      quote). Nothing is ever added; the analysis text and the questions
#      are not touched. The kept copies carry the passage's type, so its
#      colour does not change because of the tidy-up.
# No AI is called and nothing is saved here.

MAX_CARDS_PER_PASSAGE = 2

HOME_LENS_BY_TYPE = {
    "loaded_label": "labels_and_language",
    "stereotype": "possible_bias",
    "prejudice": "possible_bias",
    "bias": "possible_bias",
    "incoherence": "continuity",
}


def limit_repeated_quotes(text, cards, max_cards=MAX_CARDS_PER_PASSAGE):
    """
    `text`: the anonymised text the quotes come from.
    `cards`: [(lens key, evidence list)] IN CARD ORDER.

    Returns the evidence lists (copies, same order) with each passage on at
    most `max_cards` cards, except where removing it would leave a card
    without evidence. The arguments are never changed.
    """
    keys = [key for key, _ in (cards or [])]
    lenses = [copy.deepcopy(list(ev or [])) for _, ev in (cards or [])]
    entries = []
    for lens_index, evidence in enumerate(lenses):
        for pos, item in enumerate(evidence):
            _add(entries, text, item, False, lens_index, pos)

    removed = set()   # id() of the quotes taken off a card
    # Groups in the order they appear in the text, so the result is
    # always the same.
    for group in _overlapping_groups(entries):
        card_indexes = sorted({e[4] for e in group})
        if len(card_indexes) <= max_cards:
            continue
        winner = _winning_type(group)
        in_group = {id(e[6]) for e in group}

        def has_another_quote(index):
            return any(id(item) not in in_group and id(item) not in removed
                       for item in lenses[index])

        keep = []
        home = HOME_LENS_BY_TYPE.get(winner)
        for index in card_indexes:
            if keys[index] == home:
                keep.append(index)
        for index in card_indexes:
            if index not in keep and not has_another_quote(index):
                keep.append(index)
        for index in card_indexes:
            if len(keep) >= max_cards:
                break
            if index not in keep:
                keep.append(index)

        for entry in group:
            if entry[4] in keep:
                entry[6]["type"] = winner
            else:
                removed.add(id(entry[6]))

    return [[item for item in evidence if id(item) not in removed] for evidence in lenses]


def _add(entries, text, item, is_report, lens_index, position):
    if not isinstance(item, dict) or item.get("type") not in EVIDENCE_TYPES:
        return
    found = locate_quote(item.get("quote"), text or "")
    if found:
        entries.append((found[0], found[1], item["type"], is_report, lens_index, position, item))


def _overlapping_groups(entries):
    """Entries joined when their passages overlap (directly or through a
    third quote)."""
    order = sorted(range(len(entries)), key=lambda i: (entries[i][0], entries[i][1]))
    groups, current, current_end = [], [], -1
    for i in order:
        start, end = entries[i][0], entries[i][1]
        if current and start < current_end:
            current.append(entries[i])
            current_end = max(current_end, end)
        else:
            if current:
                groups.append(current)
            current, current_end = [entries[i]], end
    if current:
        groups.append(current)
    return groups


def _winning_type(group):
    from_report = [e for e in group if e[3]]
    candidates = from_report or group
    counts = Counter(e[2] for e in candidates)
    best = max(counts.values())
    # Tie-break: report order for the report; card order, then position
    # in the card, for the lenses.
    for entry in sorted(candidates, key=lambda e: (e[4], e[5])):
        if counts[entry[2]] == best:
            return entry[2]
    return candidates[0][2]
