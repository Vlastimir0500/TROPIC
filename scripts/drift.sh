#!/usr/bin/env bash
# Repeats the drift experiment: three times per duty cycle, in alternating order, 40 s idle before each.
set -euo pipefail
cd "$(dirname "$0")/.."
exe=target-tropic/release/examples/clock.exe; [ -x "$exe" ] || exe=target-tropic/release/examples/clock
for r in 0 1 2; do
  for d in 1 0.5 0.15; do
    out=data/tropic/drift/repeat_${d}_${r}.txt
    [ -e "$out" ] && continue
    sleep 40
    "$exe" "$d" 60 > "$out.tmp" && mv "$out.tmp" "$out"
  done
done
