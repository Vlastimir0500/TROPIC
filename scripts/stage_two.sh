#!/usr/bin/env bash
# Runs after the held-out campaign: build, v1 scoring, drift repeats, factorial, v2 training epochs.
set -uo pipefail
cd "$(dirname "$0")/.."
export PATH=/c/msys64/ucrt64/bin:$PATH CARGO_TARGET_DIR=$PWD/target-tropic
until grep -q "^finished\|too often" logs/tropic_heldout.log; do sleep 10; done
grep -q "^finished" logs/tropic_heldout.log || { echo "held-out campaign failed"; exit 1; }
step() { echo "== $(date +%T) $*"; "$@" || { echo "FAILED ($?): $*"; return 1; }; }
step .venv/Scripts/python -m tropic.evaluate > logs/tropic_evaluate.log 2>&1 || echo "v1 scoring failed, see logs/tropic_evaluate.log"
cp -n target-tropic/release/tropic.exe target-tropic/tropic-v1-frozen.exe
step cargo build --release --bin tropic --example clock || exit 1
sleep 90
step bash scripts/drift.sh || exit 1
sleep 60
step python -m tropic.campaign factorial 8 || exit 1
step .venv/Scripts/python -m tropic.plans training || exit 1
sleep 30
step python -m tropic.campaign training 3 || exit 1
echo "== $(date +%T) stage two finished"
