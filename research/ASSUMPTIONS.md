# Assumptions

| # | Assumption | Where it can fail | How it is tested or handled |
|---|---|---|---|
| A1 | Stage times are constant, or stationary with the stated means | Interrupts, frequency changes, Falcon's variable work | Medians over independent runs; the event simulation also runs with sampled times |
| A2 | Each stage has its own hardware thread; workers do not share a core with other stages | Default OS scheduling; all cores used as workers | "Reserved" layouts satisfy it. OS-scheduled layouts violate it and are reported separately |
| A3 | One transaction is the unit of work; workers take the next one in order | – | Ticket counter in the implementation |
| A4 | Results are recorded in order | – | Implemented as such |
| A5 | Window `W = 512` and `K = 2` buffers | Very large `t_max/M` | Condition of Theorem 1 is checked for every configuration |
| A6 | The source is saturated: transactions are always waiting | Open arrivals | Throughput runs are saturated; latency runs use a controlled arrival rate |
| A7 | Workers of one core class do not slow workers of the other | Shared power budget, L3, memory bandwidth | Mixed-core configurations are held out and test it |
| A8 | Network and storage limits are emulated by pacing inside the process | Real networks have loss, kernel and interrupt cost, and CPU use | Stated with every result. Nothing here measures a network |
| A9 | Durable writes cost `alpha + beta * bytes` | Device caches, garbage collection, file system | Calibrated separately from the pipeline; errors reported per storage type |
| A10 | Valid and invalid transactions cost the same to check | Early rejection | One in 128 is invalid; counts of rejections are checked exactly |

Outside the model: consensus, gossip, mempool policy, state access, execution, adversarial load, batch verification.
