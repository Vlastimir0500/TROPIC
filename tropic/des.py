"""Independent discrete-event simulation of the testbed pipeline (event heap, explicit queues).

Written separately from the recurrences: entities and events instead of max/min formulas. Used to
check them, and to study random service times. Accepts floats or fractions.Fraction."""
import heapq, itertools
from collections import deque


def simulate(n, block, link, service, record, store, window=512, buffers=2, round_robin=False, arrivals=None):
    """`link`, `record`, `store` are numbers or functions of the index; `service` is a list with one
    number or function per worker. Returns dict of times: received, verified, recorded, stored, worker."""
    call = lambda f, i: f(i) if callable(f) else f
    heap, tick, now = [], itertools.count(), 0
    received, verified, recorded, stored = [None] * n, [None] * n, [None] * n, []
    worker_of = [None] * n
    link_busy = rec_busy = disk_busy = False
    sent = 0
    queue = deque()
    idle = deque(range(len(service)))  # longest-idle worker first
    own = [deque() for _ in service]
    busy = [False] * len(service)
    waiting_blocks, done_blocks, next_rec = deque(), 0, 0

    def at(t, kind, i, w=None):
        heapq.heappush(heap, (t, next(tick), kind, i, w))

    def progress():
        nonlocal link_busy, rec_busy, disk_busy, sent
        while True:
            moved = False
            if not link_busy and sent < n and sent - next_rec < window:
                due = arrivals[sent] if arrivals else 0
                link_busy, i = True, sent
                at(max(now, due) + call(link, i), "received", i)
                sent += 1
                moved = True
            if round_robin:
                for w in range(len(service)):
                    if not busy[w] and own[w]:
                        busy[w], i = True, own[w].popleft()
                        worker_of[i] = w
                        at(now + call(service[w], i), "verified", i, w)
                        moved = True
            else:
                while queue and idle:
                    i, w = queue.popleft(), idle.popleft()
                    worker_of[i] = w
                    at(now + call(service[w], i), "verified", i, w)
                    moved = True
            if not rec_busy and next_rec < n and verified[next_rec] is not None:
                if next_rec % block or next_rec // block - done_blocks < buffers:
                    rec_busy = True
                    at(now + call(record, next_rec), "recorded", next_rec)
                    moved = True
            if not disk_busy and waiting_blocks:
                disk_busy = True
                m = waiting_blocks.popleft()
                at(now + call(store, m), "stored", m)
                moved = True
            if not moved:
                return

    progress()
    while heap:
        now = heap[0][0]
        # All completions at one instant are applied before anything new starts; workers that
        # finish together queue up in index order, the tie rule of the recurrence.
        for _, _, kind, i, w in sorted(iter(lambda: heapq.heappop(heap) if heap and heap[0][0] == now else None, None), key=lambda e: (e[4] is None, e[4] or 0, e[1])):
            if kind == "received":
                received[i], link_busy = now, False
                (own[i % len(service)] if round_robin else queue).append(i)
            elif kind == "verified":
                verified[i] = now
                if round_robin:
                    busy[w] = False
                else:
                    idle.append(w)
            elif kind == "recorded":
                recorded[i], rec_busy, next_rec = now, False, i + 1
                if next_rec % block == 0:
                    waiting_blocks.append(i // block)
            else:
                stored.append(now)
                disk_busy, done_blocks = False, i + 1
        progress()
    return {"received": received, "verified": verified, "recorded": recorded, "stored": stored, "worker": worker_of}
