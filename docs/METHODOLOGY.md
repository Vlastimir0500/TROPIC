# Measurement method

## What is timed

| Operation | Timed region |
|---|---|
| `keygen` | Generate a key pair, including the library's random number generation |
| `sign` / `verify` | Operation only: keys and signatures already parsed into library types |
| `sign_wire` / `verify_wire` | From encoded keys (and signature) to encoded signature or accept/reject |
| `auth_e2e` | Build transaction bytes, sign, serialise, parse, verify |
| `decode_*`, `encode_*` | Parsing and serialisation alone |
| shared components | SHA-256, SHAKE, OS randomness, an empty call through C, copying |

Libraries disagree about what a parsed key contains (a decompressed point, an expanded matrix, or only the bytes), so operation-only numbers are not strictly like for like. `verify_wire` is the comparable number and the one the cost model uses.

## How it is timed

* `RDTSC` with `LFENCE` before and `RDTSCP`/`LFENCE` after. The TSC rate is calibrated against the OS clock in each process. The timer overhead is recorded and not subtracted.
* One sample is one operation. Only sub-microsecond parsing steps are batched, and no percentile is reported for batched cells.
* Inputs cycle through 256 distinct message/signature pairs (32 keys for the wire boundary). SLH-DSA signs too slowly for this and uses as many as one second of set-up yields, at least 2. The count is in every record.
* `black_box` guards inputs and outputs, and every timed verification result is checked.
* Each cell is warmed up before sampling. Every fixture signature is verified before use.

## Control of the machine

* Threads pinned to the second P-core's first hardware thread, high process priority, Windows execution-speed throttling disabled for the process.
* A dependent-multiply loop estimates the core clock before and after every cell.
* Mains power is required. A run in which the power source changes is kept aside and repeated.
* The power plan, other programs, Turbo, SMT and firmware settings are left as found. Background load is logged before each process.

## Design

* The independent unit is a **process run**. The schedule of all processes over all campaigns is shuffled with a recorded seed, as is the cell order within a process.
* Interval: mean of run means (or medians) ± Student-t over runs. Ratios: t interval on paired log ratios from the same run.
* P95 needs at least 200 and P99 at least 1,000 pooled samples (ten observations beyond the quantile).
* No sample is removed. Interrupt-length outliers stay in means, maxima and standard deviations; medians are given beside means.

| Campaign | Runs | Question |
|---|---|---|
| main | 15 | All implementations and operations at 32 B |
| sweep | 10 | Message length, 32 B to 64 KiB |
| pool | 8 × 6 | Effect of input diversity |
| cores | 8 × 3 | P, E and LP-E cores |
| placement | 12 × 2 | Controlled against uncontrolled execution |
| builds | 8 × 3 | Baseline, `target-cpu=native`, scalar curve25519 backend |
| power | 6 × 2 | Mains against battery |
| concurrent | 8 | 1 to 22 threads |
| wsl | 10 | Same source on Linux in WSL2 |

Primary implementations, classification rules and model parameters are in `config/` and were committed before the main campaign.
