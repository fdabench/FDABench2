#!/usr/bin/env bash
set -uo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/../common.sh"
parse_args "$@"
render_prompt "$SOLVE/prompt.md"
PI_BIN="$(readlink -f "${PI_BIN:-$(command -v pi)}")"; PI_ROOT="$(dirname "$(dirname "$PI_BIN")")"
HOMEBOX="$SOLVE/.home"; mkdir -p "$HOMEBOX/.pi/agent" "$SOLVE/.pi_sessions"
cp -n ~/.pi/agent/models.json ~/.pi/agent/settings.json "$HOMEBOX/.pi/agent/" 2>/dev/null
"$PY" - "$HOMEBOX/.pi/agent/settings.json" <<'PY' 2>/dev/null
import json, sys
p = sys.argv[1]; d = json.load(open(p)); d["quietStartup"] = True; json.dump(d, open(p, "w"), indent=2)
PY
run_pi() { timeout "$(remaining)" bash "$ROOT/harnesses/sandbox.sh" "$SPACE" "$SOLVE" --home "$HOMEBOX" --ro "$PI_ROOT" --env PI_OFFLINE=1 -- \
  "$PI_BIN" --offline --no-extensions --no-skills --no-context-files --no-prompt-templates --no-themes --session-dir "$SOLVE/.pi_sessions" \
  -p --mode text --provider "$PI_PROVIDER" --model "$MODEL" --api-key "$MODEL_API_KEY" --thinking "$PI_THINKING" "$@"; }
start_clock; RC=1; SESS=""; GATEWAY=0
for A in $(seq "$PI_ATTEMPTS"); do
  LOG="$SOLVE/pi.log"; [ "$A" -gt 1 ] && LOG="$SOLVE/pi.retry$A.log"
  if [ -n "$SESS" ]; then run_pi --session "$SESS" "The connection dropped. Continue exactly where you left off and finish the request; write the answer file as instructed." > "$LOG" 2> "$LOG.err" < /dev/null; RC=$?
  else run_pi "$(cat "$SOLVE/prompt.md")" > "$LOG" 2> "$LOG.err" < /dev/null; RC=$?; fi
  [ -z "$SESS" ] && SESS=$(ls -t "$SOLVE"/.pi_sessions/*/*.jsonl "$SOLVE"/.pi_sessions/*.jsonl 2>/dev/null | head -1); [ -n "$SESS" ] && SESS=$(readlink -f "$SESS")
  answered && { GATEWAY=0; break; }
  if gateway_failure "$LOG" "$LOG.err"; then GATEWAY=1; expired && { GATEWAY=0; break; }; continue; fi
  GATEWAY=0; break
done
if ! answered && [ "$GATEWAY" = 1 ]; then echo "$TASK: gateway failure, nothing recorded" >&2; exit 75; fi
finish pi "pi_version=$("$PI_BIN" --version 2>/dev/null | head -1)" "pi_exit=$RC" "attempts=$A"
