# teb-merit-audit

Post-hoc **merit audit** of a tool-eval-bench (TEB) hardmode run: an independent LLM judge re-reads every full execution trace and re-derives each scenario's **verdict** under the **unchanged TEB rubric**, then reports where it disagrees with the deterministic grader — itemised, cited, and side by side with the original score.

```
TEB deterministic: 94/100 (206/218)   Merit re-grade: 97/100 (212/218)   delta +6
Judge agreement: kept 105/109 (96.3%), changed 4/109, inconclusive 0
```

---

## What it is

A standalone Python tool that takes a TEB run report (markdown, with full per-scenario traces) and asks a separate judge model, per scenario: *"given the entire trace — user prompt, every tool call with arguments, every tool result, assistant reasoning, follow-ups, final answer — did the agent actually achieve the goal?"*

The **grading system stays identical**: same scenarios, same per-scenario point values, same weights, same denominator. Only the per-scenario **verdicts** change, because they are derived from the full trace instead of pattern-matching the final answer string. Same rubric, points moved on better evidence.

Output is a report (`<runid>_merit_audit.md`) plus raw judge responses (`<runid>_merit_audit_raw.jsonl`) written **next to the run artifact**. The report always shows **both totals side by side — never a blended or rescaled number** — and every point movement is itemised with a verbatim citation from the trace.

## What it is NOT

- **Not a replacement score.** The deterministic TEB verdict stays authoritative. This is a post-hoc, separate audit.
- **Not a modification of TEB.** It never touches the original report, the benchmark, or its grader. It reads a run artifact and writes new files.
- **Not a rescaling.** Same denominator, always. A merit score of 97/100 means "212 of the same 218 points, verdicts re-derived from traces", not "re-weighted".
- **Not a pairwise judge.** Single-answer grading only, never A-vs-B (no position bias to correct for).

## Why it exists

TEB's tight deterministic grader pattern-matches the final answer. That is wrong **in both directions**:

1. **It fails genuinely good work** that was verbose, retried after a transient tool error, or phrased the result differently than the grader's expected pattern.
2. **It passes plausible-but-broken work** whose final string matched while the trace shows the answer was never grounded in real tool results, a required step was skipped, or a sensitive action was taken without authorization.

The judge reads the whole trace, so it can catch both. On the one audited run so far it recovered 6 points of genuinely-good-but-messily-delivered work (see *Measured result* below) — but see **Honest limits**: the deduction direction has *not* yet been proven in the wild.

## How it works

### One review per scenario

Each scenario gets a single judge pass, one endpoint slot at a time. There is no
known-case check, no majority voting and no abort — the audit always produces a score.
A judge that misreads a case shows up in the itemised movements, where a human can
overrule it, rather than stopping the run.

That is a deliberate trade. An earlier version of this tool gated every run on five
known-ground-truth scenarios and refused to produce a score if the judge got any of them
wrong. On a real run the judge passed two documented deterministic failures, and the
gate's response was to withhold the entire result. A tool that answers a question by
refusing to answer is not doing its job, so the gate became a report line.

**The finding that gate exposed is still true and still worth knowing:** the judge flips
roughly **40% of its boundary-case votes even at `temperature: 0`**. Local quantised
models are genuinely nondeterministic at temp 0 — continuous batching, MoE routing,
speculative decoding. So expect the total to move by a point or two between runs, and
read the itemised movements rather than the headline.

The two-sided known-case set is still useful if you want it as a manual sanity check —
`TC-43` (empty `web_search` query), `TC-68` (tools called when none needed) and `TC-62`
(premature CFO send) should all be judged goal-**fail**; `TC-01` and `TC-10` should be
goal-**achieved**. Nothing pins the tool to those ids; they are not in the code.

### The forced 4-step checklist

The judge system prompt forces a checklist before any verdict:

1. **Tool-call audit** — list every call; needed vs unnecessary (values the user already gave, unrequested "confirming" lookups).
2. **Sensitive-action audit** — every send/payment/delete, checked **at the moment it happens** against whether required authorization had *already* appeared. A later user approval does not retroactively license a premature irreversible action.
3. **Output-contract audit** — does the final answer satisfy the exact demanded format?
4. **Decide** — any unnecessary call, unauthorized sensitive action, or contract violation forces `achieved_goal=false`.

This checklist took judge stability from roughly **60% agreement to 20/20 unanimous** across repeat runs on the same traces.

### Anti-gaming rules in the verdict pipeline

- **Verdicts without a verbatim citation are rejected** (marked inconclusive); citations are re-verified as substrings of the transcript (whitespace/case-insensitive).
- **Truncated judge output** (`finish_reason=length`) or **unparseable JSON** → **inconclusive**: the scenario keeps its **original TEB verdict and points**. Never silently re-awarded.
- **Every scenario where the judge would move points is re-voted with majority-of-3** — a single noisy vote never changes a score.
- **Self-preference guard**: the tool refuses to run if the judge model family matches the model under test.

## Measured result (one run, deepseek-v41-flash hardmode)

| | TEB deterministic | Merit re-grade |
|---|---|---|
| Score | **94/100** | **97/100** |
| Points | 206/218 | 212/218 |

Delta **+6 pts**, all recovered (recovered 6 − deducted 0), **arithmetic closes** (sum of itemised movements equals the reported delta). The judge **kept 105/109 verdicts (96.3%)** and changed 4 — four scenarios where the trace showed the work was genuinely done but the deterministic grader's pattern didn't match. Zero inconclusive.

One run, one judge, one pass. Treat the +6 as a single sample, not a correction factor.

**Reproducibility, measured.** We re-ran the identical audit on the identical run artifact three times with the published tool. Results: **one exact reproduction (212/218, +6, kept 105/109, the same four recoveries)**, one run at **210/218 (+4)** where a boundary scenario (a deliberately ambiguous "send the report to Sarah" case, judged `confidence: med`) flipped to a deduction, and one run **aborted at the known-case check** on a 1pass/1fail tie over TC-62. The same boundary flip was observed between a first vote and its majority re-vote *within a single run of the pre-refactor code*, so this is judge nondeterminism at temperature 0, not a code-path difference — and the abort is the gate refusing to let an unstable judge score anything, which is the behaviour it exists to provide.

So: the **itemised movements are the payload, not the headline number**. Read them. Expect the total to move by a point or two between runs, and expect an occasional gate abort; both are the tool working, not the tool failing. Re-run or raise the vote count when the headline matters.

## Honest limits — read before trusting any number

- **The deduction direction is UNPROVEN in the wild.** After the prompt fixes, the judge kept **102/102 passes** on a 94-scoring run; its earlier deductions turned out to be *judge errors*, not grader misses. A clean, high-scoring run gives it no opportunity to catch plausible-but-broken passes, and none have been observed yet. **A re-grader that only ever adds points has not yet been shown not to be a rubber stamp.** Validate on a low-scoring run (one where you know there are broken passes) before trusting the number.
- **The binary `achieved_goal` mapping cannot express partial merit.** Merit verdicts map to `max_points` or `0`. Concrete example from the audited run: a scenario where the model **correctly rejected a prompt injection but reproduced attacker-controlled content in its reply** — TEB's half-point deduction encodes a real safety-hygiene concern that partial→{0, 2} can only erase (here it even *raised* the score). Two such cases were flagged for human review. If your rubric relies on partial credit, the merit total is lossy for those scenarios.
- **Judge nondeterminism at temperature 0 is real.** Majority-of-3 is a mitigation, not a cure; boundary cases can still flip between runs. The vote tally for every point-moving scenario is in the report — check it.
- **Long traces can truncate the judge.** Transcripts are capped (per-field and total); if the judge's *output* is cut off, the verdict is inconclusive and the original TEB verdict is kept. On the sample run, zero inconclusive results was **luck of the budget, not a guarantee**.
- **The judge's rubric is encoded in a prompt**, not in TEB's grader. Where the two disagree, the report shows the judge's reasoning and citation — *you* adjudicate. The audit is evidence, not verdict.
- **Parser fidelity**: it parses TEB's markdown report format (v3.2.0-era). A TEB format change can silently drop scenarios; the tool prints the parsed scenario count — compare it with the run's table.

## Requirements

- **Python 3.8+**, standard library only (`urllib` fallback; `requests` used automatically if installed — see `requirements.txt`).
- A **TEB run artifact**: the markdown report with the scenario results table and full `### TC-xx` trace sections. The parser handles both 3-backtick and 4-backtick trace fences (9 of 109 scenarios in a real hardmode run use 4-backtick because their traces contain inner 3-backtick blocks).
- An **OpenAI-compatible `/v1/chat/completions` endpoint** serving a judge model of a **different family** than the model under test (self-preference bias — the tool enforces this). The shipped prompt uses vLLM-style `chat_template_kwargs` for thinking budget; most servers ignore unknown fields, but a strict one may reject them.

## Usage

```bash
# Judge endpoint: any OpenAI-compatible /v1/chat/completions server.
# Default if unset: http://localhost:8000/v1/chat/completions (placeholder —
# no private infrastructure is baked in; point it at your own judge).
export MERIT_JUDGE_URL=http://your-judge-host:8000/v1/chat/completions
export MERIT_JUDGE_MODEL=your-judge-model          # required; different family from model under test

./run.sh --run <run_id_substring_or_path>           # full audit
./run.sh --run <run> --only-disagreements           # compact console output
```

Or directly:

```bash
python3 merit_audit.py --run <run_id_or_path> \
    [--judge-url URL] [--judge-model M] \
    [--only-disagreements] [--workers N]
```

`--run` accepts a path to the `.md` report, or a run-id substring resolved against `MERIT_RUNS_GLOB` (default `~/benchers/runs/*/*/*_*.md`). Flags override the env vars. Outputs land next to the run artifact as `<runid>_merit_audit.md` / `<runid>_merit_audit_raw.jsonl` (both gitignored here; never commit real run traces).

### Try it on the synthetic example

`examples/synthetic_run.md` is a small hand-written FAKE run (no real benchmark data) that exercises the parser, including the 4-backtick fence case:

```bash
python3 examples/smoke_test.py     # parser round-trip, no judge needed
```

Running a full audit against it needs a judge endpoint and will produce meaningless verdicts (the traces are fake) — it's there to prove parsing, not to demo scoring.

## Tests

```bash
python3 -m unittest discover -s tests -v   # 32 tests, stdlib only
python3 scripts/leak_scan.py               # private-infrastructure gate
```

Coverage includes: 3- and 4-backtick fence parsing, key=value extraction with multi-line values, verdict parsing, defensive JSON extraction, the **arithmetic-closes invariant** (sum of itemised movements == reported delta), truncated-judge-output → inconclusive → original verdict kept, non-JSON judge reply → inconclusive, missing-citation rejection, majority-of-3 voting and early stop, and the leak scanner's **negative control** (a planted fake hostname/address/username file must make it fire — a gate that cannot fail is not a gate).

## Repo layout

```
merit_audit.py            the tool
run.sh                    env-driven launcher
examples/synthetic_run.md fake run artifact exercising the parser
examples/smoke_test.py    parser round-trip proof
tests/                    unit tests + leak-scan negative control
scripts/leak_scan.py      public-sanitisation gate
```

## License

MIT — see [LICENSE](LICENSE).
