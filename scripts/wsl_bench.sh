#!/usr/bin/env bash
# Ten process runs of the main operations on Linux, written to data/raw/wsl.
# WSL2 hides the core type from the guest, so the estimated clock stored with each cell is
# the only evidence of where a cell ran.
set -euo pipefail
home="${PQC_LINUX_HOME:-$HOME/.pqc-bench-linux}"
out="$(pwd)/data/raw/wsl"; mkdir -p "$out"
for r in $(seq 0 9); do
  "$home/src/target/release/bench" --run "$r" --seed "$((20261220 + r))" --budget-ms 150 --tag wsl \
    --ops keygen,sign,verify,verify_wire --out "$home/run.jsonl" \
    --imps ed25519,ecdsa-secp256k1,ecdsa-p256,falcon-512,falcon-padded-512,falcon-1024,ml-dsa-44,ml-dsa-65,ml-dsa-87
  cp "$home/run.jsonl" "$out/run_$(printf %02d "$r").jsonl"
  echo "wsl run $r done"
done
