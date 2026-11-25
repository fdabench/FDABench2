AGENT_RO=(); AGENT_ENVS=()
if [ -n "${AGENT_HOME:-}" ]; then AGENT_HOME="$(cd "$AGENT_HOME" && pwd)"; AGENT_RO+=(--ro "$AGENT_HOME" --env "AGENT_HOME=$AGENT_HOME"); fi
for v in MODEL MODEL_BASE_URL MODEL_API_KEY ${AGENT_ENV:-}; do AGENT_ENVS+=(--env "$v=${!v:-}"); done
AGENT_ENVS+=(--env "WORKSPACE=/data/$SPACE" --env "DB=/data/$SPACE/output/duckdb/$SPACE.duckdb")
