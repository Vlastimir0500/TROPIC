<#
Reproduces the whole study from a clean checkout on Windows 11 / x86-64.

  pwsh ./run_all.ps1                 everything (about 2 hours; leave the machine idle)
  pwsh ./run_all.ps1 -Scale 0.15     short run to check the pipeline
  pwsh ./run_all.ps1 -SkipBenchmarks rebuild tests, analysis, figures and PDF from data/raw

Requires: rustup (stable-gnu), MSYS2 UCRT64 gcc and cmake on PATH, Python 3.11+, and a TeX
distribution with latexmk or pdflatex and bibtex. Nothing is uploaded or published.
#>
param([double]$Scale = 1.0, [switch]$SkipBenchmarks, [switch]$SkipTests, [switch]$SkipPdf)
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false
Set-Location $PSScriptRoot
if (Test-Path 'C:\msys64\ucrt64\bin') { $env:PATH = "C:\msys64\ucrt64\bin;$env:PATH" }
New-Item -ItemType Directory -Force logs, results, figures, environment | Out-Null

function Invoke-Step([string]$Name, [scriptblock]$Body) {
  Write-Host "==> $Name"
  & $Body *>&1 | ForEach-Object { "$_" } | Tee-Object -FilePath "logs/$Name.log" | Select-Object -Last 4
  if ($LASTEXITCODE) { throw "$Name failed with exit code $LASTEXITCODE (see logs/$Name.log)" }
}

if (-not (Test-Path .venv)) { python -m venv .venv }
$py = '.venv/Scripts/python.exe'
Invoke-Step 'python_packages' { & $py -m pip install --disable-pip-version-check -r environment/python-requirements.txt }
Invoke-Step 'build' { cargo build --release --locked --bins }

if (-not $SkipTests) {
  Invoke-Step 'fmt' { cargo fmt --check }
  Invoke-Step 'clippy' { cargo clippy --locked --all-targets --all-features -- -D warnings }
  Invoke-Step 'test_debug' { cargo test --locked --no-fail-fast }
  Invoke-Step 'test_release' { cargo test --locked --release --no-fail-fast }
}
if (-not $SkipBenchmarks) {
  $env:RUSTFLAGS = '-C target-cpu=native'
  Invoke-Step 'build_native' { cargo build --release --locked --bin bench --target-dir target-native }
  $env:RUSTFLAGS = '--cfg curve25519_dalek_backend="serial"'
  Invoke-Step 'build_serial' { cargo build --release --locked --bin bench --target-dir target-serial }
  Remove-Item Env:RUSTFLAGS
  Invoke-Step 'environment' { & ./scripts/capture_environment.ps1; $global:LASTEXITCODE = 0 }
  if (Test-Path data/raw/schedule.jsonl) {
    # Keep the previous campaign instead of mixing two campaigns or deleting data.
    $old = "data/raw_previous_$(Get-Date -Format yyyyMMdd_HHmmss)"
    New-Item -ItemType Directory $old | Out-Null
    Get-ChildItem data/raw -Exclude 'baseline_v0.json', 'criterion.json' | Move-Item -Destination $old
    Write-Host "Previous raw data moved to $old"
  }
  Invoke-Step 'campaign' { & $py scripts/run_campaign.py --scale $Scale }
  Invoke-Step 'cargo_bench' { cargo bench --locked --bench signatures }
  Invoke-Step 'criterion_collect' { & $py scripts/criterion.py }
}
Invoke-Step 'analyze' { & ./target/release/analyze.exe }
Invoke-Step 'model' { & ./target/release/model.exe }
Invoke-Step 'validate' { & $py scripts/validate.py }
Invoke-Step 'figures' { & $py scripts/figures.py }
Invoke-Step 'tables' { & $py scripts/tables.py }
if (-not $SkipPdf) {
  Push-Location reports
  try {
    foreach ($c in 'pdflatex', 'bibtex', 'pdflatex', 'pdflatex', 'pdflatex') {
      $a = if ($c -eq 'bibtex') { @('PQC_Blockchain_Research_Report') } else { @('-interaction=nonstopmode', '-halt-on-error', 'PQC_Blockchain_Research_Report.tex') }
      & $c @a | Out-File "../logs/$c.log"
      if ($LASTEXITCODE) { throw "$c failed (see logs/$c.log)" }
    }
  } finally { Pop-Location }
}
Invoke-Step 'verification' { & $py scripts/verify.py }
Write-Host 'Done. Report: reports/PQC_Blockchain_Research_Report.pdf'
