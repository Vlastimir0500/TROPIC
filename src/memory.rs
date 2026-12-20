//! Heap accounting and stack high-water marks for the memory probe.
use std::alloc::{GlobalAlloc, Layout, System};
use std::sync::atomic::{AtomicUsize, Ordering::Relaxed};

static COUNT: AtomicUsize = AtomicUsize::new(0);
static BYTES: AtomicUsize = AtomicUsize::new(0);
static LIVE: AtomicUsize = AtomicUsize::new(0);
static PEAK: AtomicUsize = AtomicUsize::new(0);

/// Global allocator wrapper that counts Rust allocations.
///
/// Memory obtained by C code through `malloc` is not visible here. PQClean and
/// libsecp256k1 do not allocate; AWS-LC does, so its figures are lower bounds.
/// Installed only in the memory probe, never in timing binaries.
pub struct Counting;

fn grow(n: usize) {
    COUNT.fetch_add(1, Relaxed);
    BYTES.fetch_add(n, Relaxed);
    let live = LIVE.fetch_add(n, Relaxed) + n;
    PEAK.fetch_max(live, Relaxed);
}

// SAFETY: defers to the system allocator and only updates counters.
unsafe impl GlobalAlloc for Counting {
    unsafe fn alloc(&self, l: Layout) -> *mut u8 {
        grow(l.size());
        System.alloc(l)
    }
    unsafe fn dealloc(&self, p: *mut u8, l: Layout) {
        LIVE.fetch_sub(l.size(), Relaxed);
        System.dealloc(p, l)
    }
    unsafe fn realloc(&self, p: *mut u8, l: Layout, n: usize) -> *mut u8 {
        LIVE.fetch_sub(l.size(), Relaxed);
        grow(n);
        System.realloc(p, l, n)
    }
}

#[derive(Debug, Clone, Copy, serde::Serialize)]
pub struct Heap {
    pub allocations: usize,
    pub bytes: usize,
    /// Peak live bytes above the level at entry.
    pub peak: usize,
}

pub fn heap_during<R>(f: impl FnOnce() -> R) -> (Heap, R) {
    let (c, b, l) = (COUNT.load(Relaxed), BYTES.load(Relaxed), LIVE.load(Relaxed));
    PEAK.store(l, Relaxed);
    let r = f();
    (
        Heap {
            allocations: COUNT.load(Relaxed) - c,
            bytes: BYTES.load(Relaxed) - b,
            peak: PEAK.load(Relaxed) - l,
        },
        r,
    )
}

const PAINT: usize = 4 << 20;
const PATTERN: u8 = 0xA5;

#[inline(never)]
fn paint() -> usize {
    let mut a = [core::mem::MaybeUninit::<u8>::uninit(); PAINT];
    let p = a.as_mut_ptr().cast::<u8>();
    for i in 0..PAINT {
        // SAFETY: `i` is within the array.
        unsafe { p.add(i).write_volatile(PATTERN) };
    }
    std::hint::black_box(p as usize)
}

#[inline(never)]
fn scan(base: usize) -> usize {
    let mut i = 0;
    // Start above the deepest page so this frame is not mistaken for usage.
    while i < PAINT {
        // SAFETY: the pages were committed by `paint` on this thread's stack and stay mapped;
        // volatile reads of bytes have no validity requirement.
        if unsafe { (base as *const u8).add(i).read_volatile() } != PATTERN {
            return PAINT - i;
        }
        i += 1;
    }
    0
}

/// Bytes of stack used by `f`, by painting the stack of a fresh thread and locating the
/// deepest overwritten byte. Includes a small constant for the call itself; subtract the
/// value obtained for an empty closure. Exceeding 4 MiB panics.
pub fn stack_during(f: impl FnOnce() + Send) -> usize {
    std::thread::scope(|s| {
        std::thread::Builder::new()
            .stack_size(32 << 20)
            .spawn_scoped(s, || {
                let base = paint();
                f();
                let used = scan(base);
                assert!(used < PAINT, "stack use exceeds the painted region");
                used
            })
            .expect("spawn")
            .join()
            .expect("probe thread")
    })
}
