#!/usr/bin/env bash
# run.sh — thin launcher for merit_audit.py.
# Reads MERIT_JUDGE_URL / MERIT_JUDGE_MODEL from the environment (flags
# passed through to the tool; explicit CLI flags still win) and forwards
# all arguments.
#
#   MERIT_JUDGE_URL=http://your-judge-host:8000/v1/chat/completions \
#   MERIT_JUDGE_MODEL=your-judge-model \
#   ./run.sh --run <run_id_or_path> [--calibrate-only] [--only-disagreements]
set -euo pipefail
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ARGS=()
if [ -n "${MERIT_JUDGE_URL:-}" ]; then ARGS+=(--judge-url "$MERIT_JUDGE_URL"); fi
if [ -n "${MERIT_JUDGE_MODEL:-}" ]; then ARGS+=(--judge-model "$MERIT_JUDGE_MODEL"); fi
exec python3 "$DIR/merit_audit.py" ${ARGS[@]+"${ARGS[@]}"} "$@"
