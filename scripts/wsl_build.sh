#!/usr/bin/env bash
# Builds the harness for Linux inside WSL2. Everything (toolchain, crates, objects) stays in
# $PQC_LINUX_HOME, so removing that directory removes every trace.
# Usage (from the project directory in WSL): bash scripts/wsl_build.sh
set -euo pipefail
export PQC_LINUX_HOME="${PQC_LINUX_HOME:-$HOME/.pqc-bench-linux}"
export RUSTUP_HOME="$PQC_LINUX_HOME/rustup" CARGO_HOME="$PQC_LINUX_HOME/cargo"
mkdir -p "$PQC_LINUX_HOME/src"
if [ ! -x "$CARGO_HOME/bin/cargo" ]; then
  curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh -s -- -y --no-modify-path --profile minimal --default-toolchain 1.98.1
fi
export PATH="$CARGO_HOME/bin:$PATH"
for d in Cargo.toml Cargo.lock .cargo src benches tests config; do
  rm -rf "${PQC_LINUX_HOME:?}/src/$d"; cp -r "$d" "$PQC_LINUX_HOME/src/$d"
done
cd "$PQC_LINUX_HOME/src"
cargo build --release --locked --bins
cargo test --release --locked --no-fail-fast
rustc -vV
