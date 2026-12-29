# Incremental evidence for Lamport #438

[Review request](https://github.com/inferphysics/lamport/pull/438#issuecomment-8140027108) · [Candidate source](https://github.com/xieshubin2020/lamport/tree/d52254f3934297e2e32be22f6b576d7e222cfcbf) · [Results](RESULTS.md) · [Methods and commands](METHODS.md)

The baseline is the actual merge of [#400](https://github.com/inferphysics/lamport/commit/d5b0a33fa048e9a65e4af54d36eed133132f61e6). The selected version **B** adds two changes. It uses the time LP's dual to avoid auxiliary solves when traffic and capacity bounds exclude the alternatives. It also computes independent MoE grid points together, retaining the device order and the trapezoidal sum. The PR leaves the search scheduler and caches from #400 unchanged.

## Timing

Median sum of the three search estimates per invocation, in milliseconds. Each build ran six times in each configuration. Lower is faster.

| Environment | A · #400 | B · selected | C · also reuse the queued LP | B vs A | B faster than A |
|---|---:|---:|---:|---:|---:|
| Mac, M4 Pro | 64.076 | 49.125 | 47.112 | −23.33% | 6/6 |
| Ubuntu ARM64, 1 vCPU | 84.483 | 66.726 | 66.561 | −21.02% | 6/6 |
| Ubuntu ARM64, 2 vCPUs | 174.205 | 152.222 | 161.900 | −12.62% | 5/6 |

**The two-vCPU series was sensitive to host contention.** The 12-core host's one-minute load average reached 35.74. The second block had a 139.23% regression in B, and the sign changed when grouping by run order. No measurements were discarded. The separate Mac step controls changed by −5.61%, +3.13% and +6.18%. These are local measurements. The project's own re-run determines the competition score.

The extra change in C missed the selection rule recorded before timing. C needed to beat B on the total in at least five of the six blocks with improvement in both run orders. It won 3/6 on Mac and 4/6 on one vCPU. On two vCPUs it won 5/6, but its median total was 6.36% higher than B. C is available as a diagnostic patch only.

- [Mac Criterion intervals](timings/mac/criterion.txt) and [all raw samples](timings/mac/samples.jsonl)
- [Linux bencher output](timings/linux/criterion.txt), [raw samples](timings/linux/samples.jsonl) and [resource use](timings/linux/resources.tsv)
- [Matched blocks and controls](RESULTS.md), [reverse pairs](timings/sensitivity.json) and [host load samples](timings/host-load.tsv)

## Additional integration check

After #463 and #441 merged, I also compared [332297a](https://github.com/inferphysics/lamport/commit/332297ae82a11eb10b1499893ad4f6b5b676a628) with a local merge of this update. The merge leaves the new lookahead and Python process cache intact. The Rust benchmark calls the planner directly.

On the same M4 Pro, `cargo bench -p lamport-core --bench search` in A B B A B A A B order gave **28.842 → 24.330 ms** for the median total (−15.65%). Each search took less time in all four pairs. The individual median reductions were 20.81% for 405B H100, 5.49% for 405B SN40L and 49.98% for Kimi-K2. [All eight runs](after-441/README.md) are separate from the #400 comparison. Both input lists were rerun independently on this pair. All 17,179 matched.

## Complete outputs

All 17,179 requests agreed across A, B and C, with no missing input or solver error. Each version handled 10,487 requests with a plan and 6,692 with no plan. The 3,644 requests with ties also agreed on their order. The comparisons include every placement and reported gap, intermediate representation and static launch settings for vLLM and SGLang.

A [separate diagnostic build](METHODS.md#independent-hal-diagnostic) solved the excluded problems. On the original 5,548 HAL inputs, HiGHS found all 8,062 excluded-mask LPs and 757 lower intervals infeasible. All 480 restricted split checks agreed. The counts refer to solver calls within those requests.

The [original](records/original) and [expanded](records/expanded) input lists are unchanged from the [first comparison](https://github.com/xieshubin2020/lamport/tree/83475b836f3ec333036f8be72495985105f4e137/records). Across the lists there are 11,516 distinct input rows including the request ID and 11,480 distinct argument combinations. Every repeat is present. The [summary](records/summary.json) and [execution receipts](records/receipts.json) include independent digests for each build.

## Verification

```sh
python3 -B scripts/verify.py
```

The standalone verifier recomputes the timing estimates for all 54 primary launches (7,020 samples) and the eight supplementary launches (240 samples). It checks the reported sums and paired effects, then reconstructs the input and output hashes for both comparisons. The [reproduction guide](METHODS.md) explains how to run the actual searches and inspect individual records.

| Tree | Rust passed | Rust ignored | Python passed | Python skipped | Machines validated |
|---|---:|---:|---:|---:|---:|
| [Updated PR tip](checks/pr-tip) | 152 | 4 | 2,216 | 24 | 41 |
| [Local merge with upstream 0dde64e](checks/main-merge) | 153 | 4 | 2,332 | 24 | 44 |

Both Mac checkouts passed formatting, Clippy, Ruff, mypy and the full active test suites. The headroom script also completed. The command logs retain its findings. The primary timing comparison uses the original #400 baseline. The [later comparison](after-441/README.md) has its own tests and baseline.

## Attribution

An AI agent implemented, tested and prepared this evidence for @xieshubin2020. The code and records are available under the [Apache License 2.0](LICENSE). The diagnostic patches include context from the Apache-licensed Lamport repository. No model weights, third-party datasets, installed dependencies or compiled binaries are included.
