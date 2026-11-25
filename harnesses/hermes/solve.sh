#!/usr/bin/env bash
set -uo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/../common.sh"
RUNDIR=""; RESUME=""; ARGS=()
while [ $# -gt 0 ]; do case "$1" in --run-dir) RUNDIR="$2"; shift 2;; --resume) RESUME="$2"; shift 2;; *) ARGS+=("$1"); shift;; esac; done
parse_args "${ARGS[@]}"
HERMES_APP="${HERMES_APP:-$HOME/.hermes/hermes-agent}"
if [ -n "$RUNDIR" ]; then RUN="$(mkdir -p "$RUNDIR" && cd "$RUNDIR" && pwd)"; else RUN="$SOLVE/.run"; rm -rf "$RUN"; fi
mkdir -p "$RUN/submission" "$RUN/.hermes"; rm -rf "$RUN/submission"/* "$RUN/inbox" "$RUN/last.md" 2>/dev/null
[ -d "$SOLVE/inbox" ] && cp -r "$SOLVE/inbox" "$RUN/"
[ -n "$EXP" ] && cp "$EXP" "$RUN/experience.md"; [ -n "$DUTIES" ] && cp "$DUTIES" "$RUN/duties.md"; [ -d "$SOLVE/annex" ] && cp -a "$SOLVE/annex" "$RUN/annex"
[ -f "$RUN/.hermes/config.yaml" ] || cp ~/.hermes/config.yaml "$RUN/.hermes/" 2>/dev/null; cp -n ~/.hermes/auth.json "$RUN/.hermes/" 2>/dev/null
"$PY" - "$RUN/.hermes/config.yaml" "$HERMES_MAX_TURNS" "$HERMES_REASONING" <<'PY'
import sys, yaml
p, turns, effort = sys.argv[1], int(sys.argv[2]), sys.argv[3]
try:
    cfg = yaml.safe_load(open(p)) or {}
except Exception:
    cfg = {}
agent = cfg.setdefault("agent", {})
agent["max_turns"] = turns
agent["reasoning_effort"] = effort
yaml.safe_dump(cfg, open(p, "w"), sort_keys=False)
PY
PROMPT_SOLVE="$RUN" render_prompt "$RUN/prompt.md"; [ -n "${CHAIN_PREFIX:-}" ] && prepend_new_request "$RUN/prompt.md"; cp "$RUN/prompt.md" "$SOLVE/prompt.md"
[ -f "$RUN/.hermes/state.db" ] && "$PY" -m fdabench2.costs x --snapshot "$RUN/.hermes/state.db" > "$SOLVE/.cost_before.json" 2>/dev/null
if [ -n "$RESUME" ]; then HBIN="$HERMES_APP/venv/bin/python"; HCMD=("$ROOT/harnesses/hermes/resume.py" "$RESUME" "$RUN/prompt.md"); else HBIN="$HERMES_APP/venv/bin/hermes"; HCMD=(-z "$(cat "$RUN/prompt.md")"); fi
run_hermes() { timeout "$(remaining)" bash "$ROOT/harnesses/sandbox.sh" "$SPACE" "$RUN" --home "$RUN" --ro "$HERMES_APP" --ro "$ROOT/harnesses/hermes/resume.py" \
  --env "${HERMES_KEY_ENV:-MODEL_API_KEY}=${MODEL_API_KEY:-}" --env "HERMES_APP=$HERMES_APP" --env "PATH=$HERMES_APP/venv/bin:/usr/local/bin:/usr/bin:/bin" -- \
  "$HBIN" "${HCMD[@]}" -m "$MODEL" --provider "$HERMES_PROVIDER" -t hermes-cli --ignore-rules --yolo; }
start_clock; RC=1
for A in 1 2 3; do
  LOG="$SOLVE/hermes.log"; [ "$A" -gt 1 ] && LOG="$SOLVE/hermes.retry$A.log"
  run_hermes > "$LOG" 2>&1 < /dev/null; RC=$?
  cp -r "$RUN/submission/." "$SOLVE/submission/" 2>/dev/null
  answered && break
  if gateway_failure "$LOG"; then
    [ "$A" = 3 ] && { echo "$TASK: gateway failure, nothing recorded" >&2; exit 75; }
    expired && break
    SID=$(ls -t "$RUN/.hermes/sessions"/session_*.json 2>/dev/null | head -1 | xargs -r basename | sed 's/^session_//; s/\.json$//')
    [ -n "$SID" ] && { HBIN="$HERMES_APP/venv/bin/python"; HCMD=("$ROOT/harnesses/hermes/resume.py" "$SID" "$RUN/prompt.md"); }
    sleep $((A*60)); continue
  fi
  break
done
mkdir -p "$SOLVE/hermes_state"; cp -r "$RUN/.hermes/sessions" "$SOLVE/hermes_state/" 2>/dev/null; cp "$RUN/.hermes/state.db" "$SOLVE/hermes_state/state.db" 2>/dev/null
cp "$RUN/last.md" "$SOLVE/last.md" 2>/dev/null; cp "$RUN/notes.md" "$SOLVE/notes.md" 2>/dev/null; [ -d "$RUN/annex" ] && { rm -rf "$SOLVE/annex"; cp -a "$RUN/annex" "$SOLVE/annex"; }
[ -z "$RUNDIR" ] && rm -rf "$RUN"
[ -s "$SOLVE/.cost_before.json" ] && COST_ARGS="--before $SOLVE/.cost_before.json"
COST_ARGS="${COST_ARGS:-}" finish hermes "hermes_exit=$RC" "attempts=$A"
