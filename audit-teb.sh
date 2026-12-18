#!/usr/bin/env bash
# Merit re-grade of a TEB run. Usage: ./audit-teb.sh <teb-run-id-or-path>
set -euo pipefail

RUN="${1:-}"
if [ -z "$RUN" ]; then
  echo "usage: $0 <teb-run-id-or-path>   e.g. $0 d9c96b92" >&2
  exit 2
fi

# Accept a bare run id; never pick up the tool's own output or a multi-trial summary.
if [ ! -f "$RUN" ]; then
  RUN=$(find "$HOME/benchers/runs" -name "*${RUN}*.md" \
          ! -name "*_merit_audit.md" ! -name "*_summary.md" 2>/dev/null | head -1)
  [ -n "$RUN" ] || { echo "no TEB run found matching: $1" >&2; exit 2; }
fi

# Must be a real run artifact with per-scenario traces.
if ! grep -q "^## Traces" "$RUN" 2>/dev/null; then
  echo "not a TEB run artifact (no \"## Traces\" section): $RUN" >&2
  exit 2
fi

echo "run: $RUN"

# Full endpoint URL, not a base URL.
: "${MERIT_JUDGE_URL:=http://localhost:8000/v1/chat/completions}"; export MERIT_JUDGE_URL
: "${MERIT_JUDGE_MODEL:=}"; export MERIT_JUDGE_MODEL
[ -n "$MERIT_JUDGE_MODEL" ] || { echo "set MERIT_JUDGE_MODEL to a model of a different family than the run under test" >&2; exit 2; }

python3 -u merit_audit.py --run "$RUN" --only-disagreements
