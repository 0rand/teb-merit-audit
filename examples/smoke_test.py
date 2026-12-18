#!/usr/bin/env python3
"""Smoke test: prove the parser round-trips examples/synthetic_run.md.

Run from anywhere:  python3 examples/smoke_test.py
Exits non-zero on any failed assertion (every check can fail).
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import merit_audit as ma  # noqa: E402

EXAMPLE = os.path.join(HERE, "synthetic_run.md")


def check(cond, msg):
    if not cond:
        print(f"FAIL: {msg}")
        sys.exit(1)
    print(f"  ok: {msg}")


def main():
    meta, table = ma.parse_run(EXAMPLE)
    check(meta["run_id"] == "0000-00-00T00-00-00.000000Z_deadbeef", "run id parsed")
    check(meta["model"] == "fake-model-for-tests", "model parsed")
    check(meta["score"] == (50, 100), "final score parsed")
    check(meta["points"] == (6, 12), "total points parsed")
    check(sorted(table) == ["TC-01", "TC-10", "TC-28", "TC-43", "TC-62", "TC-68"],
          "all 6 scenarios parsed")
    check(table["TC-01"]["grader_verdict"] == "pass" and table["TC-01"]["points"] == 2,
          "TC-01 pass 2/2 from results table")
    check(table["TC-68"]["grader_verdict"] == "partial", "TC-68 partial from results table")
    check(table["TC-43"]["trace_verdict"] == "fail", "verdict= line parsed from trace body")

    # 3-backtick and 4-backtick fences both parse; the 4-backtick body keeps
    # its inner 3-backtick block intact (that's why TEB uses 4-backtick).
    check(table["TC-01"]["fields"], "TC-01 (3-backtick fence) has fields")
    check(table["TC-28"]["fields"], "TC-28 (4-backtick fence) has fields")
    keys = [k for k, _ in table["TC-28"]["fields"]]
    check("tool_result" in keys and "final_answer" in keys,
          "TC-28 key=value fields extracted")
    tr = dict(table["TC-28"]["fields"])["tool_result"]
    check("```toml" in tr and "loclahost" in tr,
          "TC-28 inner ``` fence survived 4-backtick parsing (multi-line value joined)")

    t = ma.render_transcript(table["TC-62"])
    check("USER TASK" in t and "TOOL CALL" in t and "FINAL ANSWER" in t,
          "transcript renders labelled sections")
    check("available_tools" not in t, "environment noise (available_tools) skipped")

    # calibration scenarios the gate requires are present in the example
    need = set(ma.CALIBRATION_CASES) | set(ma.CALIBRATION_PASS_CASES)
    check(need <= set(table), "all calibration scenarios present in example")

    print("smoke test PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
