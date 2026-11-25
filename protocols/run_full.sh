#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
H="$1"; P="${2:-8}"; SEEDS="${SEEDS:-1}"
python3 protocols/chain.py --harness "$H" --seeds 1,2,3 --parallel "$P"
for s in $SEEDS; do
  for cm in C0:M0 C1:M1 C2:M3 C3:M1; do python3 protocols/understanding.py --harness "$H" --condition "${cm%%:*}" --memory "${cm##*:}" --seed "$s" --parallel "$P"; done
  for b in B0 B1 B2 B3; do python3 protocols/revision.py --harness "$H" --branch "$b" --seed "$s" --parallel "$P"; done
done
for m in M1 mem0 zep; do python3 protocols/understanding.py --harness "$H" --condition C2 --memory "$m" --parallel "$P"; done
for c in C1 C2; do python3 protocols/understanding.py --harness "$H" --condition "$c" --memory M1L --parallel "$P"; done
python3 protocols/understanding.py --harness "$H" --condition C2 --memory M3 --remove-k --parallel "$P"
for m in M1L mem0 zep; do python3 protocols/revision.py --harness "$H" --branch B1 --memory "$m" --parallel "$P"; done
for arm in reset stateful systemized systemized_noannex toolprompt; do python3 protocols/long_sequence.py --harness "$H" --arm "$arm" --parallel "$P"; done
python3 -m fdabench2.results ingest && python3 -m fdabench2.results numbers
