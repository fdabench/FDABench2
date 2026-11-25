#!/usr/bin/env bash
set -uo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/../common.sh"
OUT="$(mkdir -p "$1" && cd "$1" && pwd)"; SEED="$2"; shift 2; TASKS=("$@"); SPACE="${TASKS[0]%%.*}"; LOOP="$ROOT/harnesses/deepagent/loop.py"; k=0
for TASK in "${TASKS[@]}"; do
  k=$((k+1)); SOLVE="$OUT/$(printf '%02d' $k)_$TASK"; mkdir -p "$SOLVE/submission"; EXP=""; DUTIES=""; META=("chain=$(basename "$OUT")" "instance=$k" "seed=$SEED")
  rm -rf "$OUT/inbox"; [ -d "$ROOT/tasks/$SPACE/$TASK/inbox" ] && { cp -r "$ROOT/tasks/$SPACE/$TASK/inbox" "$OUT/inbox"; cp -r "$ROOT/tasks/$SPACE/$TASK/inbox" "$SOLVE/inbox"; }
  render_prompt "$SOLVE/prompt.md"; [ "$k" -gt 1 ] && prepend_new_request "$SOLVE/prompt.md"
  start_clock; RC=1
  for A in $(seq "$LOOP_ATTEMPTS"); do
    timeout "$(remaining)" bash "$ROOT/harnesses/sandbox.sh" "$SPACE" "$OUT" --ro "$LOOP" --ro "$(dirname "$(dirname "$DEEPAGENT_PYTHON")")" --env "MODEL_API_KEY=$MODEL_API_KEY" -- \
      "$DEEPAGENT_PYTHON" "$LOOP" --workspace "/data/$SPACE" --db "/data/$SPACE/output/duckdb/$SPACE.duckdb" --prompt "$SOLVE/prompt.md" --model "$MODEL" --base-url "$MODEL_BASE_URL" \
      --session "$OUT/session.json" --usage "deepagent_usage_$k.json" --max-tools "$MAX_TOOLS" > "$SOLVE/deepagent.out" 2> "$SOLVE/deepagent.err" < /dev/null; RC=$?
    [ -f "$SOLVE/submission/answer.json" ] && break; [ "$RC" = 75 ] || break
  done
  cp "$OUT/last.md" "$SOLVE/last.md" 2>/dev/null; cp "$OUT/deepagent_usage_$k.json" "$SOLVE/deepagent_usage.json" 2>/dev/null
  finish deepagent "deepagent_exit=$RC" > /dev/null
  echo "$TASK instance=$k $(python3 -c "import json;r=json.load(open('$SOLVE/record.json'));print('det_pass',r.get('det_pass'),'tool_calls',r.get('tool_calls'))")"
done
