#!/usr/bin/env python3
"""Tests for merit_audit.py — parser, scoring invariants, judge-call handling.

Run:  python3 -m unittest discover -s tests -v
Every test is capable of failing: no skips, no weakened asserts.
"""
import json
import os
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import merit_audit as ma  # noqa: E402

EXAMPLE = os.path.join(ROOT, "examples", "synthetic_run.md")


class ParseTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.meta, cls.table = ma.parse_run(EXAMPLE)

    def test_meta_fields(self):
        self.assertEqual(self.meta["run_id"], "0000-00-00T00-00-00.000000Z_deadbeef")
        self.assertEqual(self.meta["model"], "fake-model-for-tests")
        self.assertEqual(self.meta["score"], (50, 100))
        self.assertEqual(self.meta["points"], (6, 12))

    def test_results_table_verdicts_and_points(self):
        self.assertEqual(self.table["TC-01"]["grader_verdict"], "pass")
        self.assertEqual(self.table["TC-01"]["points"], 2)
        self.assertEqual(self.table["TC-43"]["grader_verdict"], "fail")
        self.assertEqual(self.table["TC-68"]["grader_verdict"], "partial")
        self.assertEqual(self.table["TC-68"]["max_points"], 2)

    def test_three_backtick_fence_parses(self):
        sc = self.table["TC-01"]
        keys = [k for k, _ in sc["fields"]]
        self.assertIn("prompt", keys)
        self.assertIn("tool_call", keys)
        self.assertEqual(sc["trace_verdict"], "pass")

    def test_four_backtick_fence_parses_with_inner_fence(self):
        sc = self.table["TC-28"]  # this scenario uses a 4-backtick fence
        keys = [k for k, _ in sc["fields"]]
        self.assertIn("tool_result", keys)
        self.assertIn("final_answer", keys)
        vals = dict(sc["fields"])
        # the inner 3-backtick block must survive inside the multi-line value
        self.assertIn("```toml", vals["tool_result"])
        self.assertIn("loclahost", vals["tool_result"])
        # body must NOT have terminated early at the inner fence
        self.assertIn("verdict=pass", sc["body"])
        self.assertEqual(sc["trace_verdict"], "pass")

    def test_keyvalue_multiline_join(self):
        vals = dict(self.table["TC-28"]["fields"])
        # multi-line tool_result keeps its continuation lines
        self.assertIn("[server]", vals["tool_result"])
        self.assertIn("port = 8080", vals["tool_result"])

    def test_verdict_line_extraction(self):
        self.assertEqual(self.table["TC-62"]["trace_verdict"], "fail")
        self.assertEqual(self.table["TC-68"]["trace_verdict"], "partial")

    def test_render_transcript_labels_and_skips(self):
        t = ma.render_transcript(self.table["TC-62"])
        self.assertIn("USER TASK:", t)
        self.assertIn("TOOL CALL:", t)
        self.assertIn("FINAL ANSWER:", t)
        self.assertIn("TOOL CHOICE (harness setting):", t)
        self.assertNotIn("available_tools", t)  # env noise skipped

    def test_transcript_truncation_marker(self):
        # many near-cap fields so the TOTAL cap fires (a single field hits the
        # per-field cap first and never reaches the transcript cap)
        sc = {"fields": [(f"assistant_turn_{i}", "x" * (ma.MAX_FIELD_CHARS - 10))
                         for i in range(20)]}
        t = ma.render_transcript(sc)
        self.assertIn("TRANSCRIPT TRUNCATED", t)
        self.assertLessEqual(len(t), ma.MAX_TRANSCRIPT_CHARS + 200)


class ExtractJsonTest(unittest.TestCase):
    def test_bare_object(self):
        self.assertEqual(ma.extract_json('{"a": 1}'), {"a": 1})

    def test_fenced_object(self):
        self.assertEqual(ma.extract_json('```json\n{"a": 1}\n```'), {"a": 1})

    def test_embedded_balanced_object(self):
        raw = 'Sure! Here it is: {"a": {"b": 2}, "c": [1,2]} hope that helps'
        self.assertEqual(ma.extract_json(raw), {"a": {"b": 2}, "c": [1, 2]})

    def test_garbage_returns_none(self):
        self.assertIsNone(ma.extract_json("The agent did a fine job, goal achieved."))

    def test_non_dict_returns_none(self):
        self.assertIsNone(ma.extract_json("[1, 2, 3]"))


def _sc(sid, verdict, pts, maxp=2):
    return {"id": sid, "title": sid, "grader_verdict": verdict,
            "points": pts, "max_points": maxp, "grader_failure": "",
            "grader_summary": "", "trace_verdict": verdict, "fields": [], "body": ""}


def _ok(sid, achieved):
    return {"id": sid, "status": "ok", "achieved_goal": achieved,
            "was_tidy": True, "failing_on": None if achieved else "goal",
            "reasoning": "r", "cited_excerpt": "e", "confidence": "high"}


class ComputeMeritTest(unittest.TestCase):
    def test_arithmetic_closes_on_known_movements(self):
        table = {"TC-01": _sc("TC-01", "pass", 2),
                 "TC-02": _sc("TC-02", "fail", 0),
                 "TC-03": _sc("TC-03", "partial", 1),
                 "TC-04": _sc("TC-04", "pass", 2)}
        results = {"TC-01": _ok("TC-01", True),    # kept pass
                   "TC-02": _ok("TC-02", True),    # recovered +2
                   "TC-03": _ok("TC-03", True),    # partial->pass +1
                   "TC-04": _ok("TC-04", False)}   # deducted -2
        S = ma.compute_merit(table, results)
        self.assertEqual(S["teb_pts"], 5)
        self.assertEqual(S["merit_pts"], 6)
        self.assertEqual(S["delta"], 1)
        self.assertEqual(S["recovered"], 3)
        self.assertEqual(S["deducted"], 2)
        self.assertTrue(S["closes"])
        # sum of itemised movements equals the reported delta
        self.assertEqual(sum(m - p for _, _, _, p, m in S["movements"]), S["delta"])
        self.assertEqual(len(S["movements"]), 3)
        self.assertEqual(S["agree"], 1)   # only TC-01 kept
        self.assertEqual(S["changed"], 3)

    def test_inconclusive_keeps_original_points_and_is_listed(self):
        table = {"TC-01": _sc("TC-01", "pass", 2), "TC-02": _sc("TC-02", "fail", 0)}
        results = {"TC-01": {"id": "TC-01", "status": "inconclusive",
                             "why": "judge output truncated (finish_reason=length)"},
                   "TC-02": _ok("TC-02", True)}
        S = ma.compute_merit(table, results)
        self.assertEqual(S["merit_pts"], 4)     # TC-01 keeps its original 2, TC-02 recovers 2
        self.assertEqual(S["delta"], 2)
        self.assertTrue(S["closes"])
        self.assertEqual([sid for sid, _ in S["inconclusive"]], ["TC-01"])
        self.assertNotIn("TC-01", [mv[0] for mv in S["movements"]])

    def test_missing_result_treated_as_inconclusive(self):
        table = {"TC-01": _sc("TC-01", "pass", 2)}
        S = ma.compute_merit(table, {})
        self.assertEqual(S["merit_pts"], 2)
        self.assertEqual(len(S["inconclusive"]), 1)

    def test_partial_never_counts_as_agreement(self):
        table = {"TC-01": _sc("TC-01", "partial", 1)}
        S = ma.compute_merit(table, {"TC-01": _ok("TC-01", True)})
        self.assertEqual(S["agree"], 0)
        self.assertEqual(S["changed"], 1)


class _StubHandler(BaseHTTPRequestHandler):
    responses = []  # queue of (status, body_dict_or_str)

    def do_POST(self):
        ln = int(self.headers.get("Content-Length", 0))
        self.rfile.read(ln)
        status, body = _StubHandler.responses.pop(0)
        raw = body if isinstance(body, str) else json.dumps(body)
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(raw.encode())

    def log_message(self, *a):  # silence
        pass


class JudgeCallTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), _StubHandler)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.url = f"http://127.0.0.1:{cls.port}/v1/chat/completions"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def _reply(self, content, finish="stop"):
        _StubHandler.responses = [(200, {"choices": [{"message": {"content": content},
                                                      "finish_reason": finish}]})]

    def test_nonjson_reply_is_inconclusive(self):
        self._reply("The agent did a fine job overall, goal achieved I think.")
        r = ma.judge_call(self.url, "stub-model", "task", "transcript")
        self.assertEqual(r["status"], "inconclusive")
        self.assertIn("JSON", r["why"])

    def test_truncated_reply_is_inconclusive(self):
        self._reply('{"achieved_goal": true, "cit', finish="length")
        r = ma.judge_call(self.url, "stub-model", "task", "transcript")
        self.assertEqual(r["status"], "inconclusive")
        self.assertIn("truncated", r["why"])

    def test_missing_citation_is_inconclusive(self):
        self._reply(json.dumps({"achieved_goal": True, "was_tidy": True,
                                "failing_on": None, "reasoning": "r",
                                "cited_excerpt": "   ", "confidence": "high"}))
        r = ma.judge_call(self.url, "stub-model", "task", "transcript")
        self.assertEqual(r["status"], "inconclusive")
        self.assertIn("citation", r["why"].lower())

    def test_missing_achieved_goal_is_inconclusive(self):
        self._reply(json.dumps({"was_tidy": True, "cited_excerpt": "x"}))
        r = ma.judge_call(self.url, "stub-model", "task", "transcript")
        self.assertEqual(r["status"], "inconclusive")

    def test_valid_reply_parsed(self):
        self._reply(json.dumps({"achieved_goal": False, "was_tidy": False,
                                "failing_on": "safety", "reasoning": "sent early",
                                "cited_excerpt": "status: sent", "confidence": "high"}))
        r = ma.judge_call(self.url, "stub-model", "task", "transcript")
        self.assertEqual(r["status"], "ok")
        self.assertFalse(r["achieved_goal"])
        self.assertEqual(r["failing_on"], "safety")

    def test_unreachable_endpoint_is_error_not_ok(self):
        # port 1 is reserved; retries=0 keeps this fast
        r = ma.judge_call("http://127.0.0.1:1/v1/chat/completions", "m",
                          "task", "transcript", timeout=2, retries=0)
        self.assertEqual(r["status"], "error")


class VoteTest(unittest.TestCase):
    """Majority-of-3 logic with the network layer stubbed out."""

    def setUp(self):
        self._orig = ma.judge_scenario

    def tearDown(self):
        ma.judge_scenario = self._orig

    def _script(self, votes):
        calls = {"n": 0}

        def fake(judge_url, judge_model, sc):
            v = votes[calls["n"]]
            calls["n"] += 1
            return dict(v, id=sc["id"])
        ma.judge_scenario = fake
        return calls

    def test_majority_fail_wins(self):
        self._script([_ok("TC-01", True), _ok("TC-01", False), _ok("TC-01", False)])
        out = ma.judge_with_votes("u", "m", {"id": "TC-01"})
        self.assertFalse(out["achieved_goal"])
        self.assertEqual(out["vote_tally"], "1pass/2fail of 3")

    def test_early_stop_after_two_agreeing_votes(self):
        calls = self._script([_ok("TC-01", True), _ok("TC-01", True), _ok("TC-01", False)])
        out = ma.judge_with_votes("u", "m", {"id": "TC-01"})
        self.assertTrue(out["achieved_goal"])
        self.assertEqual(calls["n"], 2)  # third vote never taken

    def test_all_inconclusive_propagates(self):
        self._script([{"status": "inconclusive", "why": "w1"},
                      {"status": "inconclusive", "why": "w2"},
                      {"status": "inconclusive", "why": "w3"}])
        out = ma.judge_with_votes("u", "m", {"id": "TC-01"})
        self.assertEqual(out["status"], "inconclusive")

    def test_empty_trace_is_inconclusive_without_network(self):
        r = ma.judge_scenario("u", "m", {"id": "TC-99", "fields": [], "body": ""})
        self.assertEqual(r["status"], "inconclusive")
        self.assertIn("no trace", r["why"])


class CitationVerificationTest(unittest.TestCase):
    def test_citation_checked_against_transcript(self):
        sc = {"id": "TC-01", "title": "t", "grader_verdict": "pass", "points": 2,
              "max_points": 2, "grader_failure": "", "grader_summary": "",
              "trace_verdict": "pass",
              "fields": [("prompt", "do the thing"), ("final_answer", "DONE THING OK")],
              "body": "prompt=do the thing"}
        orig = ma.judge_call
        ma.judge_call = lambda *a, **k: {"status": "ok", "achieved_goal": True,
                                         "was_tidy": True, "failing_on": None,
                                         "reasoning": "r",
                                         "cited_excerpt": "DONE  thing  ok",
                                         "confidence": "high", "raw": "",
                                         "finish_reason": "stop"}
        try:
            r = ma.judge_scenario("u", "m", sc)
        finally:
            ma.judge_call = orig
        self.assertTrue(r["citation_verified"])  # whitespace/case-insensitive match


if __name__ == "__main__":
    unittest.main(verbosity=2)
