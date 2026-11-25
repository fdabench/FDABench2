#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
H="$1"; P="${2:-8}"
python3 protocols/chain.py --harness "$H" --seeds 1,2,3 --lite --parallel "$P"
for cm in C0:M0 C1:M1 C2:M1 C2:M3 C3:M1; do python3 protocols/understanding.py --harness "$H" --condition "${cm%%:*}" --memory "${cm##*:}" --lite --parallel "$P"; done
for b in B0 B1 B2 B3; do python3 protocols/revision.py --harness "$H" --branch "$b" --lite --parallel "$P"; done
python3 -m fdabench2.results ingest && python3 -m fdabench2.results numbers
