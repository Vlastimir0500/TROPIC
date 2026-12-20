# Reproducing the study

## Requirements

| Tool | Version used |
|---|---|
| Windows 11, x86-64 with AVX2 | see `environment/environment.json` |
| Rust, `stable-x86_64-pc-windows-gnu` | 1.98.1 |
| MSYS2 UCRT64 GCC and CMake (`C:\msys64\ucrt64\bin`) | GCC 16.2.0 |
| Python | 3.11 |
| TeX with `pdflatex` and `bibtex` (TeX Live or TinyTeX) | for the PDF only |
| PowerShell | 7 |

Crate versions are fixed by `Cargo.lock` and Python packages by `environment/python-requirements.txt`. NASM is not needed (`.cargo/config.toml` selects AWS-LC's prebuilt objects). The first build downloads crates; nothing is uploaded.

## TROPIC

```
python reproduce.py check      recompute and compare all results; about five minutes, no Rust needed
python reproduce.py report     tables, figures, Markdown reports and PDFs from stored results
python reproduce.py all        the whole study, about 3.5 hours
```

`all` moves `data/tropic` and `results/tropic` aside and never overwrites them. It needs a hybrid processor with at least 6 P-cores, 8 E-cores and 2 low-power E-cores, mains power and an idle machine. Expect different numbers on other hardware.

`check` writes `reports/VERIFICATION.json`. Checks that need Git history are marked "incomplete" in a copy without `.git`. Rust tests are read from the logs; to repeat them:

```
cargo fmt --check
cargo clippy --all-targets --release -- -D warnings
cargo test --release
cargo test
```

## The earlier library benchmark

```powershell
pwsh ./run_all.ps1 -SkipBenchmarks              # tests and analysis from the recorded data
pwsh ./run_all.ps1                              # full campaign, about two hours
```

A new campaign moves existing raw data to `data/raw_previous_<time>/`.

## Linux (WSL2 or native)

```bash
bash scripts/wsl_build.sh     # toolchain, crates and objects stay in ~/.pqc-bench-linux
bash scripts/wsl_bench.sh     # ten process runs into data/raw/wsl
```

## What should match

* **Exactly:** tests, key and signature sizes, and, from the same raw data, every file in `results/`.
* **Approximately:** latencies on the same processor. On other processors expect different ratios as well as different times: the study finds that the ratio between two schemes changes with core type, library and operating system.
* **Not expected to match:** signature bytes and Falcon signature lengths, which depend on fresh randomness.

## Checks

`scripts/validate.py` recomputes the library benchmark from raw samples with NumPy and SciPy. `tropic/verify.py` does the same for TROPIC.
