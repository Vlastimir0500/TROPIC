# Records the hardware, OS, toolchain and dependency environment in environment/.
# The machine name, user name and serial numbers are deliberately not collected.
$ErrorActionPreference = 'Stop'
Set-Location (Join-Path $PSScriptRoot '..')
$cpu = Get-CimInstance Win32_Processor | Select-Object -First 1
$os = Get-CimInstance Win32_OperatingSystem
$mem = @(Get-CimInstance Win32_PhysicalMemory)
$dg = Get-CimInstance -Namespace root/Microsoft/Windows/DeviceGuard -ClassName Win32_DeviceGuard -ErrorAction SilentlyContinue
$bat = Get-CimInstance Win32_Battery -ErrorAction SilentlyContinue | Select-Object -First 1
$gcc = (Get-Command gcc -ErrorAction SilentlyContinue)
$env_ = [ordered]@{
  captured_utc = (Get-Date).ToUniversalTime().ToString('o')
  cpu = [ordered]@{ model = $cpu.Name.Trim(); physical_cores = $cpu.NumberOfCores; logical_processors = $cpu.NumberOfLogicalProcessors
    nominal_mhz = $cpu.MaxClockSpeed; l2_kb = $cpu.L2CacheSize; l3_kb = $cpu.L3CacheSize }
  memory = [ordered]@{ total_bytes = [int64]$os.TotalVisibleMemorySize * 1024; modules = $mem.Count; configured_mt_s = ($mem | Select-Object -First 1).ConfiguredClockSpeed }
  os = [ordered]@{ name = $os.Caption; version = $os.Version; build = $os.BuildNumber }
  virtualization_based_security = if ($dg) { $dg.VirtualizationBasedSecurityStatus -eq 2 } else { $null }
  power = [ordered]@{ scheme = ((powercfg /getactivescheme) -replace '.*\((.*)\).*', '$1'); on_mains = if ($bat) { $bat.BatteryStatus -ne 1 } else { $true } }
  rustc = (rustc -vV) -join "`n"
  cargo = cargo -V
  c_compiler = if ($gcc) { (gcc --version | Select-Object -First 1) } else { $null }
  python = python --version
  git_commit = git rev-parse HEAD
  git_dirty = [bool](git status --porcelain --untracked-files=no)
  release_profile = 'opt-level=3, lto=thin, codegen-units=1, target-cpu=x86-64 (baseline) with run-time feature dispatch'
}
$env_ | ConvertTo-Json -Depth 5 | Set-Content environment/environment.json -Encoding utf8NoBOM
cargo tree --locked --edges normal,build --prefix none --format '{p} {f}' | Sort-Object -Unique |
  Where-Object { $_ -notmatch '^pqc-chain-bench' -and $_ -notmatch '\(\*\)$' } | Set-Content environment/dependencies.txt -Encoding utf8NoBOM
Write-Output 'environment captured'
