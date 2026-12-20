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

## Steps

```powershell
pwsh ./run_all.ps1 -SkipBenchmarks              # rebuild everything except the raw data
pwsh ./run_all.ps1 -Scale 0.15 -SkipPdf         # short campaign to check the pipeline
pwsh ./run_all.ps1                              # full campaign and report
```

A new campaign moves existing raw data to `data/raw_previous_<time>/`; it is never overwritten. Each step logs to `logs/`.

For the full campaign: connect mains power (the runner waits for it), close other programs and leave the machine alone.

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

`scripts/validate.py` recomputes all results from the raw samples with NumPy and SciPy. `scripts/verify.py` writes `reports/VERIFICATION.json`, and fails if a test log, figure dataset, table or regression test is missing or inconsistent.
