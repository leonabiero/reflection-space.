"""
Batch 2 (29 November 2026) -- one clear retry policy for the lens and
report calls (services/ai_retry.py, services/reflection_service.py,
rdi/orchestrator.py, services/analysis_report.py).

What these tests protect:
  - the Anthropic library never retries on its own for lens and report
    calls (max_retries=0); the chat keeps its behaviour;
  - each try has its time limit (lens 60 s, report 120 s) and all tries
    together fit the budget (lens 90 s, report 150 s);
  - before a retry: Anthropic's "retry-after" is respected, otherwise a
    short growing pause; the wait counts inside the budget;
  - errors that can never succeed (e.g. an invalid request) are not
    retried;
  - the number of tries is unchanged (lens 3, report 2).

MOCKED: no AI provider is called.
"""
import inspect
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import anthropic


def _api_error(cls, status, headers=None):
    """An Anthropic error of this kind, with a status code and response
    headers, built without any HTTP library (only what the app reads)."""
    exc = cls.__new__(cls)
    Exception.__init__(exc, "error")
    exc.status_code = status
    exc.response = SimpleNamespace(status_code=status, headers=dict(headers or {}))
    return exc


def _no_status_error(cls):
    """A timeout or lost-connection error (no HTTP status)."""
    exc = cls.__new__(cls)
    Exception.__init__(exc, "no response")
    return exc


class FakeClock:
    """Stands in for time.monotonic()/time.sleep() so budgets can be tested
    without waiting."""

    def __init__(self):
        self.now = 1000.0
        self.sleeps = []
        self._lock = threading.Lock()

    def monotonic(self):
        with self._lock:
            return self.now

    def advance(self, seconds):
        with self._lock:
            self.now += seconds

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.advance(seconds)


class NoHiddenRetriesTests(unittest.TestCase):
    def test_lens_calls_switch_off_library_retries_and_use_the_try_limit(self):
        from services import reflection_service as rs
        fake_client = MagicMock()
        with patch.object(rs, "client", fake_client):
            rs._call_companion_model("system", "SAFE")
            fake_client.with_options.assert_called_with(max_retries=0, timeout=rs.CLAUDE_REQUEST_TIMEOUT_SECONDS)
            with rs.call_time_limit(42):
                rs._call_companion_model("system", "SAFE")
            fake_client.with_options.assert_called_with(max_retries=0, timeout=42)
        fake_client.messages.create.assert_not_called()      # never the retrying client

    def test_report_calls_switch_off_library_retries_and_get_120_seconds(self):
        from services import reflection_service as rs
        fake_client = MagicMock()
        fake_client.with_options.return_value.messages.create.return_value = SimpleNamespace(
            content=[SimpleNamespace(type="text", text='{"summary": "s"}')], usage=None, stop_reason="end_turn")
        with patch.object(rs, "client", fake_client), patch.object(rs, "_record_claude_usage"):
            rs.generate_analysis_report("SAFE", "lenses", "Español")
        fake_client.with_options.assert_called_with(max_retries=0, timeout=120)
        self.assertEqual(rs.CLAUDE_REPORT_TIMEOUT_SECONDS, 120)

    def test_the_limit_belongs_to_one_thread_only(self):
        from services import reflection_service as rs
        seen = {}

        def other_thread():
            seen["other"] = getattr(rs._call_limits, "seconds", None)

        with rs.call_time_limit(17):
            t = threading.Thread(target=other_thread)
            t.start()
            t.join()
            self.assertEqual(rs._call_limits.seconds, 17)
        self.assertIsNone(seen["other"])
        self.assertIsNone(getattr(rs._call_limits, "seconds", None))

    def test_the_chat_keeps_its_behaviour(self):
        from services import reflection_service as rs
        source = inspect.getsource(rs.continue_companion_conversation)
        self.assertNotIn("_retry_free_client", source)
        self.assertNotIn("call_time_limit", source)

    def test_settings(self):
        import config
        self.assertEqual(config.CLAUDE_REQUEST_TIMEOUT_SECONDS, 60)
        self.assertEqual(config.CLAUDE_LENS_TIME_BUDGET_SECONDS, 90)
        self.assertEqual(config.CLAUDE_REPORT_TIMEOUT_SECONDS, 120)
        self.assertEqual(config.CLAUDE_REPORT_TIME_BUDGET_SECONDS, 150)
        self.assertEqual(config.CLAUDE_RETRY_MIN_TRY_SECONDS, 10)


class ClassifyAndWaitTests(unittest.TestCase):
    def setUp(self):
        from services import ai_retry
        self.r = ai_retry

    def test_worth_retrying(self):
        for exc in (_api_error(anthropic.RateLimitError, 429),
                    _api_error(anthropic.InternalServerError, 500),
                    _api_error(anthropic.OverloadedError, 529),
                    _api_error(anthropic.ServiceUnavailableError, 503),
                    _no_status_error(anthropic.APITimeoutError),
                    _no_status_error(anthropic.APIConnectionError),
                    RuntimeError("network"),
                    Exception("Simulated for testing (Test B): 429 rate_limit_error")):
            self.assertEqual(self.r.classify(exc), self.r.RETRY, exc)

    def test_never_retried(self):
        for cls, status in ((anthropic.BadRequestError, 400), (anthropic.AuthenticationError, 401),
                            (anthropic.PermissionDeniedError, 403), (anthropic.NotFoundError, 404),
                            (anthropic.RequestTooLargeError, 413),
                            (anthropic.UnprocessableEntityError, 422)):
            exc = _api_error(cls, status)
            self.assertEqual(self.r.classify(exc), self.r.NEVER, cls)
            self.assertIsNone(self.r.wait_after_error(exc, 1, 80))

    def test_retry_after_is_respected(self):
        exc = _api_error(anthropic.RateLimitError, 429, {"retry-after": "3"})
        self.assertEqual(self.r.wait_after_error(exc, 1, 80), 3.0)
        exc = _api_error(anthropic.OverloadedError, 529, {"retry-after-ms": "2500"})
        self.assertEqual(self.r.wait_after_error(exc, 2, 80), 2.5)

    def test_otherwise_a_short_growing_pause(self):
        exc = _api_error(anthropic.OverloadedError, 529)
        first = self.r.wait_after_error(exc, 1, 80)
        second = self.r.wait_after_error(exc, 2, 80)
        self.assertTrue(1.0 <= first <= 1.4, first)
        self.assertTrue(2.0 <= second <= 2.4, second)
        bad = self.r.wait_after_bad_reply(1, 80)
        self.assertTrue(0.75 <= bad <= 1.15, bad)

    def test_the_wait_must_fit_inside_the_budget(self):
        exc = _api_error(anthropic.RateLimitError, 429, {"retry-after": "85"})
        self.assertIsNone(self.r.wait_after_error(exc, 1, 90))      # 90 - 85 < 10
        self.assertEqual(self.r.wait_after_error(exc, 1, 100), 85.0)
        self.assertIsNone(self.r.wait_after_bad_reply(1, 5))

    def test_try_limit(self):
        self.assertEqual(self.r.try_time_limit(60, 90), 60)
        self.assertEqual(self.r.try_time_limit(60, 29), 29)
        self.assertEqual(self.r.try_time_limit(60, 3), 10)


class LensRetryTests(unittest.TestCase):
    def setUp(self):
        from rdi import orchestrator
        self.o = orchestrator
        self.companion = {"key": "client_voice", "label": "Voice", "focus": ""}

    def test_an_invalid_request_is_tried_once_only(self):
        calls = []

        def generate(companion, safe_text, lang):
            calls.append(1)
            raise _api_error(anthropic.BadRequestError, 400)

        with patch.object(self.o, "generate_companion_reflection", generate), \
                patch.object(self.o.time, "sleep") as sleep:
            result = self.o._generate_companion_with_retry(self.companion, "SAFE", "Español")
        self.assertIn("error", result)
        self.assertEqual(len(calls), 1)
        sleep.assert_not_called()

    def test_overloaded_waits_as_asked_then_succeeds(self):
        calls = []

        def generate(companion, safe_text, lang):
            calls.append(1)
            if len(calls) == 1:
                raise _api_error(anthropic.OverloadedError, 529, {"retry-after": "2"})
            return {"observation": "ok", "questions": []}

        with patch.object(self.o, "generate_companion_reflection", generate), \
                patch.object(self.o.time, "sleep") as sleep:
            result = self.o._generate_companion_with_retry(self.companion, "SAFE", "Español")
        self.assertEqual(result["observation"], "ok")
        sleep.assert_called_once_with(2.0)

    def test_all_tries_fit_inside_the_90_second_budget(self):
        clock = FakeClock()
        limits = []
        from services import reflection_service as rs

        def generate(companion, safe_text, lang):
            limits.append(rs._call_limits.seconds)
            clock.advance(limits[-1])          # the try uses all its time
            raise _no_status_error(anthropic.APITimeoutError)

        fake_time = SimpleNamespace(monotonic=clock.monotonic, sleep=clock.sleep)
        with patch.object(self.o, "generate_companion_reflection", generate), \
                patch.object(self.o, "time", fake_time):
            result = self.o._generate_companion_with_retry(self.companion, "SAFE", "Español")
        self.assertIn("error", result)
        self.assertEqual(limits[0], 60)
        self.assertEqual(len(limits), 2)                 # no time left for a third try
        self.assertLessEqual(clock.now - 1000.0, 90.0 + 0.001)

    def test_three_quick_failures_still_get_three_tries(self):
        calls = []

        def generate(companion, safe_text, lang):
            calls.append(1)
            return {"error": "Failed to parse JSON", "raw": ""}

        with patch.object(self.o, "generate_companion_reflection", generate), \
                patch.object(self.o.time, "sleep"):
            self.o._generate_companion_with_retry(self.companion, "SAFE", "Español")
        self.assertEqual(len(calls), self.o.MAX_ATTEMPTS)
        self.assertEqual(self.o.MAX_ATTEMPTS, 3)


class ReportRetryTests(unittest.TestCase):
    def setUp(self):
        from services import analysis_report
        self.ar = analysis_report

    def test_an_invalid_request_is_tried_once_only(self):
        calls = []

        def fake(safe, lens, lang):
            calls.append(1)
            raise _api_error(anthropic.BadRequestError, 400)

        with patch("services.reflection_service.generate_analysis_report", fake), \
                patch.object(self.ar.time, "sleep") as sleep:
            outcome = self.ar.generate_report("SAFE", [], "Español")
        self.assertIn("error", outcome)
        self.assertEqual(len(calls), 1)
        sleep.assert_not_called()

    def test_rate_limit_waits_as_asked(self):
        calls = []

        def fake(safe, lens, lang):
            calls.append(1)
            if len(calls) == 1:
                raise _api_error(anthropic.RateLimitError, 429, {"retry-after": "4"})
            return {"summary": "ok", "items": [], "questions": []}

        with patch("services.reflection_service.generate_analysis_report", fake), \
                patch.object(self.ar.time, "sleep") as sleep:
            outcome = self.ar.generate_report("SAFE", [], "Español")
        self.assertEqual(outcome["report"]["summary"], "ok")
        sleep.assert_called_once_with(4.0)

    def test_both_tries_fit_inside_the_150_second_budget(self):
        clock = FakeClock()
        limits = []
        from services import reflection_service as rs

        def fake(safe, lens, lang):
            limits.append(rs._call_limits.seconds)
            clock.advance(limits[-1])
            raise _no_status_error(anthropic.APITimeoutError)

        fake_time = SimpleNamespace(monotonic=clock.monotonic, sleep=clock.sleep)
        with patch("services.reflection_service.generate_analysis_report", fake), \
                patch.object(self.ar, "time", fake_time):
            outcome = self.ar.generate_report("SAFE", [], "Español")
        self.assertIn("error", outcome)
        self.assertEqual(limits[0], 120)
        self.assertEqual(len(limits), 2)
        self.assertLess(limits[1], 30)                    # only what is left of 150 s
        self.assertLessEqual(clock.now - 1000.0, 150.0 + 0.001)

    def test_the_manual_retry_is_one_try(self):
        calls = []

        def fake(safe, lens, lang):
            calls.append(1)
            raise _api_error(anthropic.OverloadedError, 529)

        with patch("services.reflection_service.generate_analysis_report", fake), \
                patch.object(self.ar.time, "sleep") as sleep:
            self.ar.generate_report("SAFE", [], "Español", attempts=1)
        self.assertEqual(len(calls), 1)
        sleep.assert_not_called()


if __name__ == "__main__":
    unittest.main()
