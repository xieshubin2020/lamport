# Reproducing the measurements

The code under review is [inferphysics/lamport#438](https://github.com/inferphysics/lamport/pull/438). These checks answer the [request for an incremental comparison after #400](https://github.com/inferphysics/lamport/pull/438#issuecomment-8140027108). An AI agent prepared the code and evidence for @xieshubin2020.

## Revisions

| ID | Source | Tree |
|---|---|---|
| A | [d5b0a33](https://github.com/inferphysics/lamport/commit/d5b0a33fa048e9a65e4af54d36eed133132f61e6), the actual merge of #400 | `f23d9b6f1fa39f87f0a2993f5b1722967c18b985` |
| B | [d52254f](https://github.com/xieshubin2020/lamport/commit/d52254f3934297e2e32be22f6b576d7e222cfcbf), the selected changes replayed on A | `fdadff12e1042ad6920c6417e0cf899b28416531` |
| C | B plus the [queued-LP diagnostic](scripts/queued-lp.patch), measured locally as `8822a40ce1b8d53202ca8f3f86c530cf21fa8e48` | `4d033f55391ca184285224715d6f7d59903fdd09` |

The PR update preserves the original history. Its source tree is identical to B. The incremental diff is confined to `placement.rs`, `stats.rs` and the proof in `docs/design/cost-model.md` §14. B leaves #400's `search.rs`, `step.rs`, worker count, scheduling, stage caches and expert memoization intact. C tests one additional change from the original #438. It keeps an even-stage LP result with its queued placement and reapplies the incumbent and capacity checks when consumed. C is included here to explain the choice of B.

## Run locally

From this evidence checkout, use Python 3.12 or later and the Lamport build prerequisites. The verification script needs only Python's standard library. It checks the archived measurements and reconstructs the paired records from the published tables. Use `--base-only` for the three-build comparison against #400.

```bash
python3 -B scripts/verify.py
git clone https://github.com/inferphysics/lamport.git ../lamport-source
git -C ../lamport-source fetch origin refs/pull/438/head
export RUSTUP_TOOLCHAIN=1.100.0
if [ "$(uname -s)" = Darwin ]; then
    export LIBCLANG_PATH=/Library/Developer/CommandLineTools/usr/lib
fi
```

The replay script uses a separate Git index to apply the diagnostic patch to B and checks the resulting C tree. It leaves the normal index, working files and branches alone. Each invocation needs a fresh output path. The first command only exports the source trees and verifies their inputs. Use the matching platform for each timing command and run them separately.

```bash
bash scripts/replay.sh ../lamport-source ../source-check sources
bash scripts/replay.sh ../lamport-source ../mac-run mac
bash scripts/replay.sh ../lamport-source ../linux-run linux
bash scripts/replay.sh ../lamport-source ../output-comparison compare
```

The full comparison can take several hours. To inspect a particular result, set `DUMP_RESULTS=1` and pipe one of the generated input lines into a freshly built `audit-A`, `audit-B` or `audit-C` in the comparison output's `results` directory. The complete record goes to stderr and the digest and counters go to stdout.

## Timing and order

The three builds use fresh target directories, the same Cargo lock file, normal release settings and the original benchmark sources. There are six blocks of three invocations, in the fixed order **ABC, BCA, CAB, BAC, ACB, CBA**. Every build occurs twice in each position and each pair has three observations in each order. All 54 launches and all 7,020 raw samples are retained.

- **Mac.** Apple M4 Pro with 12 CPU cores and 24 GiB, macOS 27.3 ARM64, Rust 1.100.0, CMake 4.4.2. The process ran at niceness 19 with normal CPU visibility. Each invocation used `cargo bench -p lamport-core`. The 18 runs include 108 estimates and 5,940 samples. For linear sampling use Criterion's fitted slope through the origin. For flat sampling use the mean per-iteration time. Each run has 10 samples per search and 100 per step control.
- **Linux.** Ubuntu 24.04.5 ARM64 virtual machine, 2 vCPUs, 4 GiB, Rust 1.100.0, CMake 3.28.3. Each run used the search executable built by `cargo bench -p lamport-core --bench search --locked --no-run`. The guest ran the full sequence once under `taskset -c 0` and once under `taskset -c 0,1`. A small Rust program checked the visible CPU count under each mask. The 36 invocations with `--bench --output-format bencher` yield 108 estimates and 1,080 samples. Criterion 0.8.2 reports the median of the per-iteration times and their sample standard deviation, truncated to whole nanoseconds. The verifier checks both against the raw samples.
- **Summary.** Compare builds within a configuration. For each launch sum the three search estimates, then take each build's median across its six launches. The reduction from A to B is 100 × (1 − median B / median A). Step controls are reported separately. The maintainers' own run determines the competition score.

The order check pairs blocks 1 and 6, 2 and 5, and 3 and 4. For each pair compute 100 × (1 − √((B₁/A₁) × (B₂/A₂))). This sensitivity check cancels a common linear drift in log time with launch position. Nonlinear variation, host contention and build-specific effects can remain. The six-block comparison is descriptive and supplies no independence or significance guarantee.

## Conditions and controls

Host CPU contention affected the two-vCPU run. The [one-minute load samples](timings/host-load.tsv) ranged from 35.74 down to 9.53 on the 12-core host during that sequence. They are snapshots and cannot be attributed precisely to individual samples. In the second block B took 331.454 ms and A took 138.552 ms, a 139.23% increase. The geometric-mean reduction was 22.18% with A first and −16.09% with B first. The reverse-pair reductions were 15.21%, −44.06% and 29.70%. Keep this series separate when interpreting the less variable results. It cannot establish stable dual-core performance or scaling.

GNU time measured user CPU seconds, system CPU seconds and peak resident memory for the entire search process. On one vCPU, median CPU time went from 74.215 to 75.410 s and peak RSS from 20,104 to 20,092 KiB. With two vCPUs the corresponding values were 94.780 to 93.800 s and 21,302 to 21,176 KiB. Criterion adjusts the iteration count to the target measurement time. Whole-process CPU time therefore does not measure CPU per search, and the small RSS differences do not establish memory savings.

## Complete records

The [original evidence](https://github.com/xieshubin2020/lamport/tree/83475b836f3ec333036f8be72495985105f4e137/records) supplied both frozen input lists, in their original order. The first has 11,096 rows, the second 6,083. The two lists share 5,663 complete input lines. Across the 17,179 requests there are 11,516 distinct rows including the request ID. Dropping that label leaves 11,480 distinct argument combinations. Every repeated request was run again. This avoids changing the test population as models and machines are added upstream.

The [original Rust comparison example](scripts/audit.rs) uses SHA-256 over the full Rust search record plus the IR and static launch settings for the winner and each tie. It preserves order, per-layer placements and costs, statistics, objectives and solver gaps. The IR uses the same test-only provenance placeholders in every build. Neither vLLM nor SGLang runs during these checks. The [paired-run driver](scripts/pair_run.py) executes the two lists from the frozen archives, verifies the input and binary fingerprints, and saves lengths, hashes and exit statuses. Comparisons are between builds on the same toolchain. Nothing is rounded or re-sorted before hashing.

The tables store the original ordinal, request fields, shared outcome and counters, and the independent output digest of each build. Reconstructing the original TSV streams from the tables and comparing their hashes with the execution receipts also checks for missing, duplicate or reordered requests. `python3 -B scripts/verify.py --export-inputs DIR` writes the checked input lists. Long-run wall times are excluded from the performance comparison.

## Independent HAL diagnostic

The [diagnostic driver](scripts/hal_check.py) starts from a separate archive of B and applies the [same auxiliary checks](scripts/shadow.patch) used in the [first submission](https://github.com/xieshubin2020/lamport/blob/83475b836f3ec333036f8be72495985105f4e137/scripts/shadow.patch). For each successful exclusion it asks HiGHS to solve the auxiliary problem. When the unrestricted solution used a mask outside the shortlist, it also checks the split point against the restricted LP. To replay the check from this evidence repository use fresh paths.

```bash
python3 -B scripts/verify.py --export-inputs ../frozen-inputs
python3 -B scripts/hal_check.py ../lamport-source ../frozen-inputs ../hal-diagnostic
```

The 5,548 inputs are all HAL requests in the first 11,096-row list. They form a subset of the main comparison. The [log](checks/hal-diagnostic/events.log) counts solver probes, which can vary with speculative scheduling. The [summary](checks/hal-diagnostic/summary.json) records the files, build, counts and output hash. The verifier reconstructs the same subset in order from B's published records and checks the digest against the separate run. These extra calls were absent from all three benchmarks and from the primary output comparison.
