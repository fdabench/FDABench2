#!/usr/bin/env bash
set -uo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/../common.sh"
parse_args "$@"
render_prompt "$SOLVE/prompt.md"
CODEX_BIN=$(readlink -f "$(command -v codex)"); CODEX_DIR=$(dirname "$(dirname "$CODEX_BIN")")
HOMEBOX="$SOLVE/.home"; mkdir -p "$HOMEBOX/.codex/sessions"
cp -n ~/.codex/config.toml ~/.codex/auth.json "$HOMEBOX/.codex/" 2>/dev/null
"$PY" "$ROOT/harnesses/codex/no_web.py" "$HOMEBOX/.codex/config.toml"
MODEL_ARGS=(-m "$MODEL" -c model_reasoning_effort="$CODEX_EFFORT"); [ -n "${CODEX_PROFILE:-}" ] && MODEL_ARGS+=(-p "$CODEX_PROFILE")
run_codex() {
  timeout "$(remaining)" bash "$ROOT/harnesses/sandbox.sh" "$SPACE" "$SOLVE" --home "$HOMEBOX" --ro "$CODEX_DIR" -- \
    "$CODEX_BIN" exec "$@" -c 'web_search="disabled"' -c features.web_search_request=false -c features.browser_use=false -c features.computer_use=false
}
start_clock; RC=1; SID=""; GATEWAY=0
for A in $(seq "$CODEX_ATTEMPTS"); do
  LOG="$SOLVE/codex.log"; [ "$A" -gt 1 ] && LOG="$SOLVE/codex.retry$A.log"
  if [ -n "$SID" ]; then
    run_codex resume --skip-git-repo-check -c model="$MODEL" ${CODEX_PROFILE:+-c model_provider="$CODEX_PROFILE"} -c model_reasoning_effort="$CODEX_EFFORT" -o "$SOLVE/last.md" "$SID" \
      "The connection dropped. Continue exactly where you left off and finish the request; write the answer file as instructed." > "$LOG" 2>&1 < /dev/null; RC=$?
  else
    run_codex -C "$SOLVE" -s danger-full-access --skip-git-repo-check "${MODEL_ARGS[@]}" -o "$SOLVE/last.md" "$(cat "$SOLVE/prompt.md")" > "$LOG" 2>&1 < /dev/null; RC=$?
    SID=$(sed 's/\x1b\[[0-9;]*m//g' "$LOG" | grep -m1 -o 'session id: [0-9a-f-]*' | awk '{print $3}')
  fi
  answered && { GATEWAY=0; break; }
  if gateway_failure "$LOG"; then GATEWAY=1; expired && { GATEWAY=0; break; }; continue; fi
  GATEWAY=0; break
done
if ! answered && [ "$GATEWAY" = 1 ]; then echo "$TASK: gateway failure, nothing recorded" >&2; exit 75; fi
finish codex "codex_version=$(codex --version 2>/dev/null | awk '{print $2}')" "codex_exit=$RC" "attempts=$A"
