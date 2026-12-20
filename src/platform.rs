//! Time-stamp counter, CPU topology, thread placement and process accounting.
use serde::Serialize;

/// Which class of core a logical processor belongs to.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
pub enum CoreClass {
    /// Performance core.
    P,
    /// Efficiency core sharing the last-level cache with the P-cores.
    E,
    /// Low-power efficiency core outside the shared last-level cache domain.
    LpE,
    /// Homogeneous machine, or topology not exposed (e.g. inside a VM).
    Uniform,
}

#[derive(Debug, Clone, Copy, Serialize)]
pub struct LogicalCpu {
    pub id: usize,
    pub core: usize,
    /// 0 for the first hardware thread of a core, 1 for its SMT sibling.
    pub smt: usize,
    pub class: CoreClass,
}

#[cfg(target_arch = "x86_64")]
mod tsc {
    use core::arch::x86_64::{__rdtscp, _mm_lfence, _rdtsc};
    /// Timestamp taken after all earlier instructions have completed.
    #[inline(always)]
    pub fn begin() -> u64 {
        // SAFETY: SSE2 and RDTSC are part of the x86-64 baseline.
        unsafe {
            _mm_lfence();
            let t = _rdtsc();
            _mm_lfence();
            t
        }
    }
    /// Timestamp taken once the timed region has completed.
    #[inline(always)]
    pub fn end() -> u64 {
        let mut aux = 0u32;
        // SAFETY: RDTSCP is available on every CPU with an invariant TSC.
        unsafe {
            let t = __rdtscp(&mut aux);
            _mm_lfence();
            t
        }
    }
}
pub use tsc::{begin, end};

/// Measure the TSC rate against the OS monotonic clock. Returns Hz.
pub fn calibrate_tsc() -> f64 {
    use std::time::{Duration, Instant};
    let mut est: Vec<f64> = (0..5)
        .map(|_| {
            let (w0, c0) = (Instant::now(), begin());
            std::thread::sleep(Duration::from_millis(40));
            let (w1, c1) = (Instant::now(), end());
            (c1 - c0) as f64 / (w1 - w0).as_secs_f64()
        })
        .collect();
    est.sort_by(f64::total_cmp);
    est[2]
}

/// Median cost, in ticks, of an empty timed region.
pub fn timer_overhead_ticks() -> u64 {
    let mut v: Vec<u64> = (0..2001)
        .map(|_| {
            let a = begin();
            let b = end();
            b - a
        })
        .collect();
    v.sort_unstable();
    v[1000]
}

/// Estimate the current core clock from a chain of dependent 32-bit multiplies
/// (latency 3 cycles on the Intel P- and E-core microarchitectures used here).
pub fn estimate_core_ghz(tsc_hz: f64) -> f64 {
    const ITERS: u64 = 4000;
    const CYCLES_PER_ITER: f64 = 8.0 * 3.0;
    let mut best = u64::MAX;
    for _ in 0..3 {
        let t0 = begin();
        // SAFETY: touches only the declared registers.
        unsafe {
            core::arch::asm!(
                "2:",
                "imul {x:e}, {x:e}", "imul {x:e}, {x:e}", "imul {x:e}, {x:e}", "imul {x:e}, {x:e}",
                "imul {x:e}, {x:e}", "imul {x:e}, {x:e}", "imul {x:e}, {x:e}", "imul {x:e}, {x:e}",
                "dec {n}",
                "jnz 2b",
                x = inout(reg) 3u64 => _,
                n = inout(reg) ITERS => _,
                options(nomem, nostack)
            );
        }
        best = best.min(end() - t0);
    }
    ITERS as f64 * CYCLES_PER_ITER / (best as f64 / tsc_hz) / 1e9
}

#[cfg(windows)]
mod os {
    use super::{CoreClass, LogicalCpu};
    use windows_sys::Win32::Foundation::FILETIME;
    use windows_sys::Win32::System::SystemInformation::{
        GetSystemCpuSetInformation, SYSTEM_CPU_SET_INFORMATION,
    };
    use windows_sys::Win32::System::Threading::{
        GetCurrentProcess, GetCurrentProcessorNumber, GetCurrentThread, GetProcessTimes,
        ProcessPowerThrottling, SetPriorityClass, SetProcessInformation, SetThreadAffinityMask,
        SetThreadPriority, HIGH_PRIORITY_CLASS, PROCESS_POWER_THROTTLING_CURRENT_VERSION,
        PROCESS_POWER_THROTTLING_EXECUTION_SPEED, PROCESS_POWER_THROTTLING_STATE,
        THREAD_PRIORITY_HIGHEST,
    };

    pub fn topology() -> Vec<LogicalCpu> {
        let mut len = 0u32;
        // SAFETY: the documented size-query call, followed by a call with a buffer that large.
        let sets = unsafe {
            GetSystemCpuSetInformation(
                core::ptr::null_mut(),
                0,
                &mut len,
                core::ptr::null_mut(),
                0,
            );
            let n = len as usize / size_of::<SYSTEM_CPU_SET_INFORMATION>();
            let mut v: Vec<SYSTEM_CPU_SET_INFORMATION> = Vec::with_capacity(n);
            if GetSystemCpuSetInformation(v.as_mut_ptr(), len, &mut len, core::ptr::null_mut(), 0)
                == 0
            {
                return Vec::new();
            }
            v.set_len(n);
            v.iter()
                .map(|s| s.Anonymous.CpuSet)
                .map(|c| {
                    (
                        c.LogicalProcessorIndex as usize,
                        c.CoreIndex as usize,
                        c.EfficiencyClass,
                        c.LastLevelCacheIndex,
                    )
                })
                .collect::<Vec<_>>()
        };
        let top = sets.iter().map(|s| s.2).max().unwrap_or(0);
        let low = sets.iter().map(|s| s.2).min().unwrap_or(0);
        let p_llc = sets.iter().find(|s| s.2 == top).map(|s| s.3);
        let mut out: Vec<LogicalCpu> = Vec::new();
        for (id, core, eff, llc) in sets {
            let class = if top == low {
                CoreClass::Uniform
            } else if eff == top {
                CoreClass::P
            } else if Some(llc) == p_llc {
                CoreClass::E
            } else {
                CoreClass::LpE
            };
            let smt = out.iter().filter(|c| c.core == core).count();
            out.push(LogicalCpu {
                id,
                core,
                smt,
                class,
            });
        }
        out
    }
    pub fn pin(id: usize) -> bool {
        // SAFETY: pseudo-handle to the calling thread.
        unsafe { SetThreadAffinityMask(GetCurrentThread(), 1usize << id) != 0 }
    }
    pub fn raise_priority() -> bool {
        // SAFETY: pseudo-handles to the calling process and thread.
        unsafe {
            SetPriorityClass(GetCurrentProcess(), HIGH_PRIORITY_CLASS) != 0
                && SetThreadPriority(GetCurrentThread(), THREAD_PRIORITY_HIGHEST) != 0
        }
    }
    /// `Some(false)` opts this process out of execution-speed throttling (EcoQoS),
    /// `Some(true)` opts in, and `None` returns control to the system.
    pub fn set_power_throttling(on: Option<bool>) -> bool {
        let speed = PROCESS_POWER_THROTTLING_EXECUTION_SPEED;
        let st = PROCESS_POWER_THROTTLING_STATE {
            Version: PROCESS_POWER_THROTTLING_CURRENT_VERSION,
            ControlMask: if on.is_some() { speed } else { 0 },
            StateMask: if on == Some(true) { speed } else { 0 },
        };
        // SAFETY: `st` is a live structure of the size passed; affects only this process.
        unsafe {
            SetProcessInformation(
                GetCurrentProcess(),
                ProcessPowerThrottling,
                (&raw const st).cast(),
                size_of_val(&st) as u32,
            ) != 0
        }
    }
    pub fn current_cpu() -> usize {
        // SAFETY: no preconditions.
        unsafe { GetCurrentProcessorNumber() as usize }
    }
    /// User plus kernel CPU time consumed by this process, in seconds.
    pub fn process_cpu_seconds() -> f64 {
        let z = FILETIME {
            dwLowDateTime: 0,
            dwHighDateTime: 0,
        };
        let (mut c, mut e, mut k, mut u) = (z, z, z, z);
        // SAFETY: four valid out-pointers.
        unsafe { GetProcessTimes(GetCurrentProcess(), &mut c, &mut e, &mut k, &mut u) };
        let f = |t: FILETIME| ((t.dwHighDateTime as u64) << 32 | t.dwLowDateTime as u64) as f64;
        (f(k) + f(u)) * 100e-9
    }
}

#[cfg(unix)]
mod os {
    use super::{CoreClass, LogicalCpu};
    pub fn topology() -> Vec<LogicalCpu> {
        let n = std::thread::available_parallelism().map_or(1, |n| n.get());
        (0..n)
            .map(|id| LogicalCpu {
                id,
                core: id,
                smt: 0,
                class: CoreClass::Uniform,
            })
            .collect()
    }
    pub fn pin(id: usize) -> bool {
        // SAFETY: a zeroed cpu_set_t is valid and `id` is in range.
        unsafe {
            let mut s: libc::cpu_set_t = core::mem::zeroed();
            libc::CPU_SET(id, &mut s);
            libc::sched_setaffinity(0, size_of::<libc::cpu_set_t>(), &s) == 0
        }
    }
    pub fn raise_priority() -> bool {
        false
    }
    pub fn set_power_throttling(_on: Option<bool>) -> bool {
        false
    }
    pub fn current_cpu() -> usize {
        // SAFETY: no preconditions.
        unsafe { libc::sched_getcpu().max(0) as usize }
    }
    pub fn process_cpu_seconds() -> f64 {
        // SAFETY: valid out-pointer.
        unsafe {
            let mut t: libc::timespec = core::mem::zeroed();
            libc::clock_gettime(libc::CLOCK_PROCESS_CPUTIME_ID, &mut t);
            t.tv_sec as f64 + t.tv_nsec as f64 * 1e-9
        }
    }
}
pub use os::{
    current_cpu, pin, process_cpu_seconds, raise_priority, set_power_throttling, topology,
};

/// Choose the logical processor used for single-threaded measurements: the second
/// physical core of the class (the first P-core tends to service interrupts).
pub fn pick_cpu(class: CoreClass) -> Option<usize> {
    let c: Vec<_> = topology()
        .into_iter()
        .filter(|c| c.class == class && c.smt == 0)
        .collect();
    c.get(1).or(c.first()).map(|c| c.id)
}

/// Placement order for the concurrency study: one thread per P-core, then E-cores,
/// then low-power E-cores, then SMT siblings.
pub fn scaling_order() -> Vec<LogicalCpu> {
    let mut t = topology();
    let rank = |c: &LogicalCpu| {
        let k = match c.class {
            CoreClass::P | CoreClass::Uniform => 0,
            CoreClass::E => 1,
            CoreClass::LpE => 2,
        };
        (c.smt, k, c.id)
    };
    t.sort_by_key(rank);
    t
}
