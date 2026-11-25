#!/usr/bin/env bash
set -uo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/../common.sh"
[ -n "${AGENT_CMD:-}" ] || { echo "custom harness: set AGENT_CMD (see harnesses/custom/README.md)" >&2; exit 2; }
OUT="$(mkdir -p "$1" && cd "$1" && pwd)"; SEED="$2"; shift 2; TASKS=("$@"); SPACE="${TASKS[0]%%.*}"; k=0
source "$ROOT/harnesses/custom/env.sh"
for TASK in "${TASKS[@]}"; do
  k=$((k+1)); SOLVE="$OUT/$(printf '%02d' $k)_$TASK"; mkdir -p "$SOLVE/submission"; EXP=""; DUTIES=""; META=("chain=$(basename "$OUT")" "instance=$k" "seed=$SEED")
  rm -rf "$OUT/inbox"; [ -d "$ROOT/tasks/$SPACE/$TASK/inbox" ] && { cp -r "$ROOT/tasks/$SPACE/$TASK/inbox" "$OUT/inbox"; cp -r "$ROOT/tasks/$SPACE/$TASK/inbox" "$SOLVE/inbox"; }
  render_prompt "$SOLVE/prompt.md"; [ "$k" -gt 1 ] && prepend_new_request "$SOLVE/prompt.md"
  start_clock; RC=1
  for A in $(seq "$LOOP_ATTEMPTS"); do
    timeout "$(remaining)" bash "$ROOT/harnesses/sandbox.sh" "$SPACE" "$OUT" "${AGENT_RO[@]}" "${AGENT_ENVS[@]}" \
      --env "PROMPT_FILE=$SOLVE/prompt.md" --env "SOLVE_DIR=$SOLVE" --env "SESSION_DIR=$OUT" --env "USAGE_FILE=$SOLVE/agent_usage.json" -- \
      bash -c "cd '$SOLVE' && $AGENT_CMD" > "$SOLVE/agent.out" 2> "$SOLVE/agent.err" < /dev/null; RC=$?
    [ -f "$SOLVE/submission/answer.json" ] && break; [ "$RC" = 75 ] || break
  done
  finish custom "agent_exit=$RC" > /dev/null
  echo "$TASK instance=$k $(python3 -c "import json;r=json.load(open('$SOLVE/record.json'));print('det_pass',r.get('det_pass'),'tool_calls',r.get('tool_calls'))")"
done
