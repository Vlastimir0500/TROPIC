//! The memory probe must report known allocations and stack frames.
use pqcbench::memory::*;
use std::hint::black_box;

#[global_allocator]
static A: Counting = Counting;

// One test only: the counters are process-wide, so tests must not run in parallel.
#[test]
fn probes_report_known_usage() {
    let (h, _) = heap_during(|| {
        drop(black_box(Vec::<u8>::with_capacity(1000)));
        black_box(Vec::<u8>::with_capacity(300))
    });
    assert_eq!((h.allocations, h.bytes, h.peak), (2, 1300, 1000));
    let (h, _) = heap_during(|| black_box([0u8; 4096]));
    assert_eq!(h.allocations, 0);

    #[inline(never)]
    fn frame<const N: usize>() {
        let mut a = [0u8; N];
        black_box(&mut a);
    }
    // The empty-call baseline can exceed the call overhead of a deeper frame, so results are
    // accurate to about half a KiB, not to the byte.
    const TOLERANCE: usize = 512;
    let base = stack_during(|| {});
    for (n, used) in [
        (10_000, stack_during(frame::<10_000>)),
        (200_000, stack_during(frame::<200_000>)),
    ] {
        let d = used - base;
        assert!(
            d + TOLERANCE >= n && d < n + 4096,
            "frame of {n} B measured as {d}"
        );
    }
}
