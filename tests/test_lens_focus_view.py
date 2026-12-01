"""
December 2026 (testers' feedback) -- one lens at a time on the results.

The results show EITHER the grid of eight cards (with the analysis report,
its download and Finish underneath) OR one card on its own, with
"← Back to all lenses" (top and bottom) and "← Previous lens" /
"Next lens →". These tests protect:

  - the grid by default, with the report and the download;
  - opening a card shows only that card (no other tiles, no report, no
    download, no Finish);
  - Back returns to the grid and the card's content is gone;
  - Previous / Next follow the grid order 1-8 and are greyed out at the
    ends (no wrap-around);
  - "✓ Viewed" marks and the "Viewed: X of 8" counter always agree; a
    viewed card can be reopened; a new reflection starts with none;
  - grey ("nothing notable") and orange ("not available", with Retry)
    cards in the focused view, Retry working from inside it;
  - switching never runs the AI again, and the report keeps being
    prepared in the background while a card is open;
  - text typed in a card's chat box survives switching;
  - the separate "opened the companion chat" information is kept: a
    sent chat message still marks the card as explored, and Finish still
    records it for My Reflection -- viewing alone does not;
  - the texts in Spanish, Basque and English.

They run the REAL reflection screen in Streamlit's own test runner, with
a pretend AI and no database (harness: tests/test_live_refresh_stops.py).
Only invented texts are used.
"""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_live_refresh_stops import LiveScreenHarness, _wait_until  # noqa: E402

from rdi.conversation_builder import CONVERSATION_ORDER, neighbours  # noqa: E402
from services.locales.es import LANG_ES  # noqa: E402
from services.locales.eu import LANG_EU  # noqa: E402
from services.locales.en import LANG_EN  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
FOCUS_KEY = "workspace_open_card"
VIEWED = LANG_ES["rs_card_viewed"]


class FocusHarness(LiveScreenHarness):
    """The live harness, plus: lenses that can come back empty (grey) or
    fail (orange), a pretend single retry, a pretend chat and a record of
    what Finish writes for My Reflection."""

    EMPTY = ()      # lenses with nothing notable (grey)
    FAILING = ()    # lenses that fail (orange, Retry inside)

    def setUp(self):
        super().setUp()
        from rdi import orchestrator
        self.calls["retry"] = 0
        self.calls["chat"] = 0
        self.explorations = []

        def fake_generate(companion, safe_text, lang):
            self.calls["lens"] += 1
            key = companion["key"]
            if key in self.FAILING:
                return {"error": "API call failed", "raw": ""}
            if key in self.EMPTY:
                return {"observation": "", "questions": [], "evidence": []}
            return {"observation": f"Analisis {key}", "questions": [f"¿Pregunta {key}?"], "evidence": []}

        def fake_retry(companion, safe_text, lang):
            self.calls["retry"] += 1
            return {"observation": f"Reintento {companion['key']}", "questions": ["¿Otra pregunta?"],
                    "evidence": []}

        def fake_chat(**kwargs):
            self.calls["chat"] += 1
            return {"reply": "Respuesta inventada"}

        def fake_log_exploration(case_ref, trigger, turn_count, *args, **kwargs):
            self.explorations.append((trigger, turn_count))

        patches = [
            patch.object(orchestrator, "generate_companion_reflection", fake_generate),
            patch.object(orchestrator, "MAX_ATTEMPTS", 1),
            patch("rdi.orchestrator.log_error", lambda *a, **k: (1, 2)),
            patch("rdi.companion_retry.generate_companion_reflection", fake_retry),
            patch("rdi.companion_retry.log_error", lambda *a, **k: (1, 2)),
            patch("services.reflection_service.continue_companion_conversation", fake_chat),
            patch("services.exploration_log.log_exploration", fake_log_exploration),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    # -- helpers ---------------------------------------------------------
    def _ready(self):
        """Reflect, and wait until the cards AND the report are there."""
        self.report_gate.set()
        self._press_reflect()
        job = self._wait_for_cards()
        self.assertTrue(_wait_until(lambda: job.snapshot()["report_state"] in ("done", "failed")))
        self._run()
        return job

    def _keys(self):
        return [b.key for b in self.at.button]

    def _tiles(self):
        return [k for k in self._keys() if k and k.startswith("rs_card_")]

    def _click(self, key):
        self.at.button(key=key).click()
        self._run()

    def _open(self, trigger):
        self._click(f"rs_card_{trigger}")

    def _focus(self):
        return self.at.session_state[FOCUS_KEY] if FOCUS_KEY in self.at.session_state else None

    def _text(self):
        parts = []
        for kind in ("markdown", "caption", "info", "warning"):
            parts.extend(str(getattr(e, "value", "") or "") for e in self.at.get(kind))
        return "\n".join(parts)

    def _report_fold_shown(self):
        return any(e.label == LANG_ES["ar_fold_header"] for e in self.at.expander)

    def _download_shown(self):
        return len(self.at.get("download_button")) > 0

    def _counter(self, viewed):
        return LANG_ES["workspace_progress_label"].format(viewed=viewed, total=8)

    def _assert_grid(self):
        self.assertIsNone(self._focus())
        self.assertEqual(self._tiles(), [f"rs_card_{t}" for t in CONVERSATION_ORDER])
        for key in ("rs_lens_back_top", "rs_lens_back_bottom"):
            self.assertNotIn(key, self._keys())

    def _assert_focused(self, trigger):
        self.assertEqual(self._focus(), trigger)
        self.assertEqual(self._tiles(), [], "other tiles are still on screen")
        for key in ("rs_lens_back_top", "rs_lens_back_bottom", "rs_lens_previous_top",
                    "rs_lens_previous_bottom", "rs_lens_next_top", "rs_lens_next_bottom"):
            self.assertIn(key, self._keys())
        label = LANG_ES["section_labels"][trigger]
        self.assertIn(label, self._text())
        # No report, download or Finish while a card is open.
        self.assertFalse(self._report_fold_shown())
        self.assertFalse(self._download_shown())
        self.assertNotIn("rs_finish_btn", self._keys())


class GridAndFocusedViewTests(FocusHarness):
    def test_grid_by_default_with_report_and_download(self):
        self._ready()
        self._assert_grid()
        self.assertIn(self._counter(0), self._text())
        self.assertTrue(self._report_fold_shown())
        self.assertTrue(self._download_shown())
        self.assertIn("rs_finish_btn", self._keys())
        # The old box under the grid is gone.
        self.assertNotIn("Elige una tarjeta para ver su reflexión", self._text())

    def test_opening_a_card_shows_only_that_card(self):
        self._ready()
        self._open("possible_bias")
        self._assert_focused("possible_bias")
        text = self._text()
        self.assertIn("Analisis possible_bias", text)
        self.assertIn("¿Pregunta possible_bias?", text)
        self.assertNotIn("Analisis client_voice", text)

    def test_back_returns_to_the_grid_from_the_top_and_the_bottom(self):
        self._ready()
        for position in ("top", "bottom"):
            self._open("missing_information")
            self._assert_focused("missing_information")
            self._click(f"rs_lens_back_{position}")
            self._assert_grid()
            self.assertNotIn("Analisis missing_information", self._text())
            self.assertTrue(self._report_fold_shown())
            self.assertTrue(self._download_shown())

    def test_every_switch_asks_for_the_view_to_start_at_the_top(self):
        self._ready()
        nonce = lambda: self.at.session_state["_rs_scroll_nonce"] if "_rs_scroll_nonce" in self.at.session_state else 0  # noqa: E731
        before = nonce()
        self._open("client_voice")
        self.assertEqual(nonce(), before + 1)
        self._click("rs_lens_next_top")
        self.assertEqual(nonce(), before + 2)
        self._click("rs_lens_back_bottom")
        self.assertEqual(nonce(), before + 3)
        page = (ROOT / "pages" / "reflection_space.py").read_text(encoding="utf-8")
        self.assertIn("scrollIntoView", page)

    def test_previous_and_next_follow_the_grid_order_with_no_wrap_around(self):
        self._ready()
        self._open(CONVERSATION_ORDER[0])
        for position in ("top", "bottom"):
            self.assertTrue(self.at.button(key=f"rs_lens_previous_{position}").disabled)
            self.assertFalse(self.at.button(key=f"rs_lens_next_{position}").disabled)
        for i in range(1, len(CONVERSATION_ORDER)):
            self._click("rs_lens_next_bottom" if i % 2 else "rs_lens_next_top")
            self._assert_focused(CONVERSATION_ORDER[i])
        for position in ("top", "bottom"):
            self.assertTrue(self.at.button(key=f"rs_lens_next_{position}").disabled)
            self.assertFalse(self.at.button(key=f"rs_lens_previous_{position}").disabled)
        self._click("rs_lens_previous_top")
        self._assert_focused(CONVERSATION_ORDER[-2])


class ViewedMarkTests(FocusHarness):
    def _tile_label(self, trigger):
        return self.at.button(key=f"rs_card_{trigger}").label

    def test_viewed_marks_and_counter_agree_and_a_viewed_card_can_be_reopened(self):
        self._ready()
        for trigger in CONVERSATION_ORDER:
            self.assertNotIn(VIEWED, self._tile_label(trigger))
        self._open("client_voice")
        self._click("rs_lens_back_top")
        self._open("labels_and_language")
        self._click("rs_lens_next_top")             # via Next: possible_bias
        self._click("rs_lens_back_bottom")
        viewed = {"client_voice", "labels_and_language", "possible_bias"}
        for trigger in CONVERSATION_ORDER:
            self.assertEqual(VIEWED in self._tile_label(trigger), trigger in viewed, trigger)
        self.assertIn(self._counter(3), self._text())
        self.assertEqual(self._session().viewed_count(), 3)
        # Never locked: a viewed card opens again, and is not counted twice.
        self._open("client_voice")
        self._assert_focused("client_voice")
        self.assertIn("Analisis client_voice", self._text())
        self._click("rs_lens_back_top")
        self.assertIn(self._counter(3), self._text())

    def test_a_new_reflection_starts_with_none_viewed(self):
        self._ready()
        self._open("client_voice")
        self._click("rs_lens_back_top")
        self.assertIn(self._counter(1), self._text())
        self._click_finish()
        self.assertIsNone(self._session())
        self.at.text_area[0].input("Texto inventado número dos. Iker dice que quiere volver a estudiar.")
        self.at.button(key="rs_reflect_btn").click()
        self._run()
        job = self._wait_for_cards()
        self.assertTrue(_wait_until(lambda: job.snapshot()["report_state"] == "done"))
        self._run()
        self._assert_grid()
        self.assertIn(self._counter(0), self._text())
        for trigger in CONVERSATION_ORDER:
            self.assertNotIn(VIEWED, self._tile_label(trigger))


class NothingIsLostTests(FocusHarness):
    def test_switching_never_runs_the_ai_again(self):
        self._ready()
        self._open("client_voice")
        for _ in range(7):
            self._click("rs_lens_next_top")
        for _ in range(3):
            self._click("rs_lens_previous_bottom")
        self._click("rs_lens_back_top")
        self._open("continuity")
        self._click("rs_lens_back_bottom")
        self.assertEqual(self.calls["lens"], 8)
        self.assertEqual(self.calls["report"], 1)
        self.assertEqual(self.calls["save"], 1)
        self.assertEqual(self.calls["chat"], 0)
        self.assertEqual(self._session().analysis_report["summary"], "Resumen del informe")

    def test_the_report_keeps_being_prepared_while_a_card_is_open(self):
        self._press_reflect()                       # the report is held back
        job = self._wait_for_cards()
        self._open("client_voice")
        self._assert_focused("client_voice")
        # No self-refreshing part while a card is open...
        self.assertEqual(self._refreshing(), [])
        # ... but the background job finishes the report on its own, with
        # no page run at all.
        self.report_gate.set()
        self.assertTrue(_wait_until(lambda: job.snapshot()["report_state"] == "done"))
        # The next page run in the focused view picks it up ...
        self._click("rs_lens_next_top")
        self._assert_focused("observation_vs_interpretation")
        self.assertFalse(self._session().report_pending())
        self.assertEqual(self._session().analysis_report["summary"], "Resumen del informe")
        # ... and Back shows it at once.
        self._click("rs_lens_back_top")
        self.assertTrue(self._report_fold_shown())
        self.assertTrue(self._download_shown())
        self.assertEqual(self.calls["report"], 1)

    def test_text_typed_in_a_chat_box_survives_switching(self):
        self._ready()
        self._open("client_voice")
        self._click("explore_btn_client_voice")
        draft = "Borrador inventado, todavía sin enviar."
        self.at.text_area(key="convo_input_client_voice").input(draft)
        self._click("rs_lens_next_top")             # another card
        self._click("rs_lens_previous_top")         # back to it
        self.assertEqual(self.at.text_area(key="convo_input_client_voice").value, draft)
        self._click("rs_lens_back_bottom")          # the grid
        self._open("client_voice")                  # and the card again
        self.assertEqual(self.at.text_area(key="convo_input_client_voice").value, draft)
        self.assertEqual(self.calls["chat"], 0)     # nothing was sent

    def test_the_chat_box_is_empty_after_sending(self):
        self._ready()
        self._open("client_voice")
        self._click("explore_btn_client_voice")
        self.at.text_area(key="convo_input_client_voice").input("Mensaje inventado")
        self._click("send_btn_client_voice")
        self._run()
        self.assertEqual(self.calls["chat"], 1)
        self._click("rs_lens_back_top")
        self._open("client_voice")
        self.assertEqual(self.at.text_area(key="convo_input_client_voice").value, "")


class ExploredIsKeptSeparatelyTests(FocusHarness):
    def test_a_sent_chat_message_is_still_recorded_and_viewing_alone_is_not(self):
        self._ready()
        self._open("client_voice")
        self._click("explore_btn_client_voice")
        self.at.text_area(key="convo_input_client_voice").input("Mensaje inventado")
        self._click("send_btn_client_voice")
        self._click("rs_lens_next_top")             # viewed only, no chat
        session = self._session()
        self.assertTrue(session.get_opportunity("client_voice").explored)
        self.assertFalse(session.get_opportunity("observation_vs_interpretation").explored)
        self.assertEqual(session.viewed_count(), 2)
        self.assertEqual(session.explored_count(), 1)
        self._click("rs_lens_back_top")
        self._click_finish()
        # Exactly what My Reflection has always received.
        self.assertEqual(self.explorations, [("client_voice", 1)])

    def test_the_chat_stays_open_when_the_card_is_shown_again(self):
        self._ready()
        self._open("client_voice")
        self._click("explore_btn_client_voice")
        self._click("rs_lens_back_top")
        self._open("client_voice")
        self.assertIn("send_btn_client_voice", self._keys())


class OtherCardStatesTests(FocusHarness):
    EMPTY = ("continuity",)
    FAILING = ("possible_bias",)

    def test_a_grey_card_shows_its_message(self):
        from rdi.reflection_session import _COVERAGE_REASON_TEXT
        self._ready()
        self.assertEqual(self._session().status_of("continuity"), "none")
        self._open("continuity")
        self._assert_focused("continuity")
        self.assertIn(_COVERAGE_REASON_TEXT["Español"]["not_applicable"], self._text())

    def test_an_orange_card_shows_its_message_and_retry_works_inside_the_focused_view(self):
        from rdi.reflection_session import _COVERAGE_REASON_TEXT
        self._ready()
        self.assertEqual(self._session().status_of("possible_bias"), "unavailable")
        self._open("possible_bias")
        self._assert_focused("possible_bias")
        self.assertIn(_COVERAGE_REASON_TEXT["Español"]["unavailable"], self._text())
        self.assertIn("retry_companion_possible_bias", self._keys())
        self._click("retry_companion_possible_bias")
        self._run()
        # Still the same card, now with the retried reflection.
        self._assert_focused("possible_bias")
        self.assertIn("Reintento possible_bias", self._text())
        self.assertEqual(self._session().status_of("possible_bias"), "finding")
        self.assertEqual(self.calls["retry"], 1)
        # The retried card keeps its viewed mark.
        self._click("rs_lens_back_top")
        self.assertIn(VIEWED, self.at.button(key="rs_card_possible_bias").label)


# ---------------------------------------------------------------------------
# Without the page
# ---------------------------------------------------------------------------
class NeighboursTests(unittest.TestCase):
    def test_previous_and_next_in_grid_order(self):
        self.assertEqual(neighbours(CONVERSATION_ORDER, "client_voice"),
                         (None, "observation_vs_interpretation"))
        self.assertEqual(neighbours(CONVERSATION_ORDER, "possible_bias"),
                         ("labels_and_language", "missing_information"))
        self.assertEqual(neighbours(CONVERSATION_ORDER, "strengths_and_deficits"),
                         ("continuity", None))
        self.assertEqual(neighbours(CONVERSATION_ORDER, "unknown"), (None, None))


class ViewedRecordTests(unittest.TestCase):
    def _session(self):
        from rdi.reflection_session import ReflectionSession
        from rdi.reflection_objects import ReflectiveOpportunity
        result = {
            "opportunities": [ReflectiveOpportunity(trigger=k, context="", focus="obs", invitation=["q"])
                              for k in CONVERSATION_ORDER],
            "safe_text": "texto",
        }
        with patch("rdi.reflection_session.st") as fake_st:
            fake_st.session_state = {"lang": "Español"}
            return ReflectionSession(result, [], "RS-TEST02")

    def test_starts_empty_and_counts_each_card_once(self):
        s = self._session()
        self.assertEqual(s.viewed_count(), 0)
        s.mark_viewed("client_voice")
        s.mark_viewed("client_voice")
        s.mark_viewed("continuity")
        self.assertTrue(s.is_viewed("client_voice"))
        self.assertFalse(s.is_viewed("possible_bias"))
        self.assertEqual(s.viewed_count(), 2)

    def test_viewed_is_separate_from_explored(self):
        s = self._session()
        s.mark_viewed("client_voice")
        self.assertEqual(s.explored_count(), 0)
        s.get_opportunity("continuity").mark_explored()
        self.assertEqual(s.explored_count(), 1)
        self.assertFalse(s.is_viewed("continuity"))

    def test_a_reflection_opened_before_this_version_works(self):
        s = self._session()
        del s.viewed_triggers
        self.assertEqual(s.viewed_count(), 0)
        s.mark_viewed("client_voice")
        self.assertEqual(s.viewed_count(), 1)


class TextsTests(unittest.TestCase):
    NEW = ("rs_card_viewed", "rs_lens_back", "rs_lens_previous", "rs_lens_next")
    REMOVED = ("rs_cards_choose", "rs_card_explored")

    def test_new_texts_in_three_languages(self):
        for lang in (LANG_ES, LANG_EU, LANG_EN):
            for key in self.NEW:
                self.assertTrue(lang[key], key)
            self.assertIn("{viewed}", lang["workspace_progress_label"])
            self.assertIn("{total}", lang["workspace_progress_label"])
            self.assertTrue(lang["rs_lens_back"].startswith("←"))
            self.assertTrue(lang["rs_lens_previous"].startswith("←"))
            self.assertTrue(lang["rs_lens_next"].endswith("→"))
            # Help describes how cards open now.
            self.assertIn(lang["rs_lens_back"], lang["help"]["cards_note"])
            self.assertIn(lang["rs_card_viewed"], lang["help"]["cards_note"])
        self.assertEqual(LANG_EN["rs_lens_back"], "← Back to all lenses")
        self.assertEqual(LANG_EN["rs_card_viewed"], "✓ Viewed")

    def test_removed_texts_are_gone_everywhere(self):
        for lang in (LANG_ES, LANG_EU, LANG_EN):
            for key in self.REMOVED:
                self.assertNotIn(key, lang)
        for folder in ("pages", "services", "rdi", "navigation"):
            for path in (ROOT / folder).rglob("*.py"):
                source = path.read_text(encoding="utf-8")
                for key in self.REMOVED:
                    self.assertNotIn(f'"{key}"', source, f"{key} in {path}")
                    self.assertNotIn(f"'{key}'", source, f"{key} in {path}")


if __name__ == "__main__":
    unittest.main()
