#!/usr/bin/env bash
set -uo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/../common.sh"
OUT="$(mkdir -p "$1" && cd "$1" && pwd)"; SEED="$2"; shift 2; TASKS=("$@")
SPACE="${TASKS[0]%%.*}"; CODEX_BIN=$(readlink -f "$(command -v codex)"); CODEX_DIR=$(dirname "$(dirname "$CODEX_BIN")")
HOMEBOX="$OUT/.home"; mkdir -p "$HOMEBOX/.codex/sessions"; cp -n ~/.codex/config.toml ~/.codex/auth.json "$HOMEBOX/.codex/" 2>/dev/null
"$PY" "$ROOT/harnesses/codex/no_web.py" "$HOMEBOX/.codex/config.toml"
run_codex() { timeout "$(remaining)" bash "$ROOT/harnesses/sandbox.sh" "$SPACE" "$OUT" --home "$HOMEBOX" --ro "$CODEX_DIR" -- "$CODEX_BIN" exec "$@" -c 'web_search="disabled"' -c features.web_search_request=false -c features.browser_use=false -c features.computer_use=false; }
PIN=(-c model="$MODEL" -c model_reasoning_effort="$CODEX_EFFORT"); [ -n "${CODEX_PROFILE:-}" ] && PIN+=(-c model_provider="$CODEX_PROFILE")
SID=""; k=0
for TASK in "${TASKS[@]}"; do
  k=$((k+1)); SOLVE="$OUT/$(printf '%02d' $k)_$TASK"; mkdir -p "$SOLVE/submission"; EXP=""; DUTIES=""; META=("chain=$(basename "$OUT")" "instance=$k" "seed=$SEED")
  rm -rf "$OUT/inbox"; [ -d "$ROOT/tasks/$SPACE/$TASK/inbox" ] && { cp -r "$ROOT/tasks/$SPACE/$TASK/inbox" "$OUT/inbox"; cp -r "$ROOT/tasks/$SPACE/$TASK/inbox" "$SOLVE/inbox"; }
  render_prompt "$SOLVE/prompt.md"; [ "$k" -gt 1 ] && prepend_new_request "$SOLVE/prompt.md"
  start_clock
  if [ "$k" -eq 1 ]; then
    run_codex -C "$OUT" -s danger-full-access --skip-git-repo-check -m "$MODEL" ${CODEX_PROFILE:+-p "$CODEX_PROFILE"} -c model_reasoning_effort="$CODEX_EFFORT" -o "$SOLVE/last.md" "$(cat "$SOLVE/prompt.md")" > "$SOLVE/codex.log" 2>&1 < /dev/null; RC=$?
    SID=$(sed 's/\x1b\[[0-9;]*m//g' "$SOLVE/codex.log" | grep -m1 -o 'session id: [0-9a-f-]*' | awk '{print $3}'); echo "$SID" > "$OUT/session_id"
  else
    [ -z "$SID" ] && { echo "no session id captured" >&2; exit 3; }
    run_codex resume --skip-git-repo-check "${PIN[@]}" -o "$SOLVE/last.md" "$SID" "$(cat "$SOLVE/prompt.md")" > "$SOLVE/codex.log" 2>&1 < /dev/null; RC=$?
  fi
  for R in $(seq "$CHAIN_RESUMES"); do
    [ -f "$SOLVE/submission/answer.json" ] && break
    gateway_failure "$SOLVE"/codex*.log || break
    expired && break
    run_codex resume --skip-git-repo-check "${PIN[@]}" -o "$SOLVE/last.md" "$SID" "The connection dropped. Continue exactly where you left off and finish the current request; write its answer file as instructed." > "$SOLVE/codex.retry$R.log" 2>&1 < /dev/null; RC=$?
  done
  COST_ARGS="--part $k" finish codex "codex_exit=$RC" > /dev/null
  echo "$TASK instance=$k $(python3 -c "import json;r=json.load(open('$SOLVE/record.json'));print('det_pass',r.get('det_pass'),'tool_calls',r.get('tool_calls'))")"
done
