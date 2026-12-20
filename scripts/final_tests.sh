#!/usr/bin/env bash
# Formatting, lints and all Rust tests on the current code. Logs go to logs/final.
cd "$(dirname "$0")/.."; export CARGO_TARGET_DIR=$PWD/target-tropic
[ -d /c/msys64/ucrt64/bin ] && export PATH=/c/msys64/ucrt64/bin:$PATH
mkdir -p logs/final; : > logs/final/summary.log; bad=0
step() { local n=$1; shift; "$@" > logs/final/$n.log 2>&1; local r=$?; echo "$n exit $r" | tee -a logs/final/summary.log; [ $r = 0 ] || bad=1; }
step fmt cargo fmt --check
step clippy cargo clippy --locked --all-targets --release -- -D warnings
step test_release cargo test --locked --release --no-fail-fast
step test_debug cargo test --locked --no-fail-fast
# Keep local paths out of the recorded logs.
root=$(pwd -W 2>/dev/null || pwd)
python - "$root" <<'PY'
import pathlib, sys
r = sys.argv[1]
for f in pathlib.Path("logs/final").glob("*.log"):
    t = f.read_bytes()
    for p in {r, r.replace("/", "\\")}:
        t = t.replace(p.encode(), b"<project>")
    f.write_bytes(t)
PY
exit $bad
