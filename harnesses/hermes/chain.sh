#!/usr/bin/env bash
set -uo pipefail
ROOT="${FDABENCH2_ROOT:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)}"
OUT="$(mkdir -p "$1" && cd "$1" && pwd)"; SEED="$2"; shift 2; TASKS=("$@"); RUNDIR="$OUT/.hermes_run"; rm -rf "$RUNDIR"; SID=""; k=0
for TASK in "${TASKS[@]}"; do
  k=$((k+1)); D="$OUT/$(printf '%02d' $k)_$TASK"; mkdir -p "$D"
  CHAIN_PREFIX=$([ "$k" -gt 1 ] && echo 1 || echo "") bash "$ROOT/harnesses/hermes/solve.sh" "$TASK" "$D" --run-dir "$RUNDIR" ${SID:+--resume "$SID"} --meta "chain=$(basename "$OUT")" "instance=$k" "seed=$SEED" > "$D/attempt.out" 2> "$D/attempt.err"; RC=$?
  [ "$RC" = 75 ] && { echo "$TASK: chain aborted (gateway)" >&2; exit 75; }
  f=$(ls -t "$RUNDIR"/.hermes/sessions/session_*.json 2>/dev/null | head -1); [ -n "$f" ] && SID=$(basename "$f" .json | sed 's/^session_//')
  echo "$TASK instance=$k $(python3 -c "import json;r=json.load(open('$D/record.json'));print('det_pass',r.get('det_pass'),'tool_calls',r.get('tool_calls'))" 2>/dev/null)"
done
rm -rf "$RUNDIR"
