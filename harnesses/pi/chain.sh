#!/usr/bin/env bash
set -uo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/../common.sh"
OUT="$(mkdir -p "$1" && cd "$1" && pwd)"; SEED="$2"; shift 2; TASKS=("$@"); SPACE="${TASKS[0]%%.*}"
PI_BIN="$(readlink -f "${PI_BIN:-$(command -v pi)}")"; PI_ROOT="$(dirname "$(dirname "$PI_BIN")")"
HOMEBOX="$OUT/.home"; mkdir -p "$HOMEBOX/.pi/agent" "$OUT/.pi_sessions"; cp -n ~/.pi/agent/models.json ~/.pi/agent/settings.json "$HOMEBOX/.pi/agent/" 2>/dev/null
run_pi() { timeout "$(remaining)" bash "$ROOT/harnesses/sandbox.sh" "$SPACE" "$OUT" --home "$HOMEBOX" --ro "$PI_ROOT" --env PI_OFFLINE=1 -- \
  "$PI_BIN" --offline --no-extensions --no-skills --no-context-files --no-prompt-templates --no-themes --session-dir "$OUT/.pi_sessions" \
  -p --mode text --provider "$PI_PROVIDER" --model "$MODEL" --api-key "$MODEL_API_KEY" --thinking "$PI_THINKING" "$@"; }
SESS=""; k=0
for TASK in "${TASKS[@]}"; do
  k=$((k+1)); SOLVE="$OUT/$(printf '%02d' $k)_$TASK"; mkdir -p "$SOLVE/submission"; EXP=""; DUTIES=""; META=("chain=$(basename "$OUT")" "instance=$k" "seed=$SEED")
  rm -rf "$OUT/inbox"; [ -d "$ROOT/tasks/$SPACE/$TASK/inbox" ] && { cp -r "$ROOT/tasks/$SPACE/$TASK/inbox" "$OUT/inbox"; cp -r "$ROOT/tasks/$SPACE/$TASK/inbox" "$SOLVE/inbox"; }
  render_prompt "$SOLVE/prompt.md"; [ "$k" -gt 1 ] && prepend_new_request "$SOLVE/prompt.md"
  start_clock
  if [ "$k" -eq 1 ]; then run_pi "$(cat "$SOLVE/prompt.md")" > "$SOLVE/pi.log" 2> "$SOLVE/pi.log.err" < /dev/null; RC=$?
    SESS=$(ls -t "$OUT"/.pi_sessions/*/*.jsonl "$OUT"/.pi_sessions/*.jsonl 2>/dev/null | head -1); [ -n "$SESS" ] && SESS=$(readlink -f "$SESS"); echo "$SESS" > "$OUT/session_file"
  else [ -z "$SESS" ] && { echo "no session file captured" >&2; exit 3; }
    run_pi --session "$SESS" "$(cat "$SOLVE/prompt.md")" > "$SOLVE/pi.log" 2> "$SOLVE/pi.log.err" < /dev/null; RC=$?; fi
  for R in $(seq "$CHAIN_RESUMES"); do
    [ -f "$SOLVE/submission/answer.json" ] && break
    gateway_failure "$SOLVE"/pi.log* || break
    run_pi --session "$SESS" "The connection dropped. Continue exactly where you left off and finish the current request; write its answer file as instructed." > "$SOLVE/pi.retry$R.log" 2> "$SOLVE/pi.retry$R.log.err" < /dev/null; RC=$?
  done
  COST_ARGS="--session $SESS --part $k" finish pi "pi_exit=$RC" > /dev/null
  echo "$TASK instance=$k $(python3 -c "import json;r=json.load(open('$SOLVE/record.json'));print('det_pass',r.get('det_pass'),'tool_calls',r.get('tool_calls'))")"
done
