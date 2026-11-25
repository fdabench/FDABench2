#!/usr/bin/env bash
ROOT="${FDABENCH2_ROOT:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
export FDABENCH2_ROOT="$ROOT" DATA_ROOT="${DATA_ROOT:-/data}"
PY="${PYTHON_BIN:-python3}"
source "$ROOT/harnesses/limits.sh"

start_clock() { date +%s%3N > "$SOLVE/.started_ms"; DEADLINE=$(( $(date +%s) + SOLVE_TIMEOUT )); }
remaining() { local r=$(( DEADLINE - $(date +%s) )); [ "$r" -lt 1 ] && r=1; echo "$r"; }
expired() { [ "$(date +%s)" -ge "$DEADLINE" ]; }

parse_args() {
  TASK="$1"; SOLVE="$(mkdir -p "$2" && cd "$2" && pwd)"; shift 2
  SPACE="${TASK%%.*}"; EXP=""; DUTIES=""; META=()
  while [ $# -gt 0 ]; do
    case "$1" in
      --experience) EXP="$2"; shift 2;;
      --duties) DUTIES="$2"; shift 2;;
      --meta) shift; while [ $# -gt 0 ] && [[ "$1" == *=* ]]; do META+=("$1"); shift; done;;
      *) shift;;
    esac
  done
  mkdir -p "$SOLVE/submission"
  [ -d "$ROOT/tasks/$SPACE/$TASK/inbox" ] && cp -r "$ROOT/tasks/$SPACE/$TASK/inbox" "$SOLVE/"
}

render_prompt() {
  local args=("$TASK" "${PROMPT_SOLVE:-$SOLVE}")
  [ -n "$EXP" ] && args+=(--experience "$EXP")
  [ -n "$DUTIES" ] && args+=(--duties "$DUTIES")
  (cd "$ROOT" && "$PY" -m fdabench2.prompt "${args[@]}") > "$1"
}

prepend_new_request() {
  printf '\n\n## A new request has arrived\nThe previous request is finished. Treat the following as a separate request from the same team; write its answer to the path given below.\n\n' | cat - "$1" > "$1.tmp" && mv "$1.tmp" "$1"
}

gateway_failure() {
  grep -qiE "at capacity|Too Many Requests|429 |rate limit|overloaded|stream disconnected|ECONNRESET|ETIMEDOUT|fetch failed|502|503|504" "$@" 2>/dev/null
}

answered() { [ -f "$SOLVE/submission/answer.json" ] || [ -f "$SOLVE/answer.json" ]; }

finish() {
  local harness="$1"; shift
  date +%s%3N > "$SOLVE/.ended_ms"
  (cd "$ROOT" && "$PY" -m fdabench2.grade "$TASK" "$SOLVE" --meta "${META[@]}" "harness=$harness" "model=${MODEL:-}" "$@") > "$SOLVE/grade.out" 2> "$SOLVE/grade.err"
  tail -1 "$SOLVE/grade.out" > "$SOLVE/record.json"
  (cd "$ROOT" && "$PY" -m fdabench2.costs "$SOLVE" --harness "$harness" ${COST_ARGS:+$COST_ARGS}) > /dev/null 2>&1 || true
  "$PY" - "$SOLVE/record.json" "$SOLVE/cost.json" <<'PY'
import json, sys
r = json.load(open(sys.argv[1]))
try:
    c = json.load(open(sys.argv[2])); r["tokens"] = c.get("total_tokens"); r["tool_calls"] = c.get("tool_calls"); r["usd"] = c.get("usd")
except Exception:
    pass
json.dump(r, open(sys.argv[1], "w"), ensure_ascii=False)
PY
  cat "$SOLVE/record.json"; echo
}
