# Supplementary comparison after #463 and #441

These measurements use a later upstream revision. The [original incremental comparison against #400](../README.md) is unchanged.

| Build | Source | Git tree |
|---|---|---|
| A | [Upstream 332297a](https://github.com/inferphysics/lamport/commit/332297ae82a11eb10b1499893ad4f6b5b676a628) | `f43954b8e39051b4686b932fe7c064702ee1864e` |
| B | Merge the [PR update](https://github.com/xieshubin2020/lamport/commit/2397343f43d4df89c96967cc95fb3e60a09e4db1) into A | `f340b0bde02cf73fd0a26227e5ad693c795b95a4` |

The supplemental output check used a local merge commit `8245c758172566cbaeb7982838857220376104b0`. The tree is reproducible from the two public commits above. Merging the rebased changes at `d52254f` directly produces exactly the same tree. The three changed files are the same as in the comparison with #400, including the design note. Neither the [upstream Rust search from #441](https://github.com/inferphysics/lamport/pull/441) nor the [Python process cache from #463](https://github.com/inferphysics/lamport/pull/463) changes between A and B. The benchmark calls Rust's `search_with_ties` directly.

## Search benchmark

Both builds ran on the M4 Pro using Rust 1.100.0 with separate clean targets, niceness 19 and all 12 CPU cores visible. No additional Criterion flags were passed. Each of the eight invocations ran the upstream command `cargo bench -p lamport-core --bench search`. All three point estimates come from Criterion, using the fitted slope for linear sampling or the mean for flat sampling. Each total is the sum of the three search times in that invocation. Lower is faster.

| Search | Median A (ms) | Median B (ms) | Change | B faster |
|---|---:|---:|---:|---:|
| 405B, H100 × 64 | 4.065 | 3.219 | -20.81% | 4/4 |
| 405B, SN40L × 64 | 19.596 | 18.519 | -5.49% | 4/4 |
| Kimi-K2, H100 × 1,024 | 5.148 | 2.575 | -49.98% | 4/4 |
| Sum per invocation | 28.842 | 24.330 | -15.65% | 4/4 |

Each build ran four times in the fixed order A B B A B A A B. Each row below compares the adjacent pair indicated in the first column. Negative values indicate lower time for B.

| Order | A (ms) | B (ms) | Change |
|---|---:|---:|---:|
| AB | 28.561 | 24.369 | -14.68% |
| BA | 28.912 | 24.220 | -16.23% |
| BA | 28.773 | 24.291 | -15.58% |
| AB | 28.972 | 24.395 | -15.80% |

The median difference A − B was +4.385 ms when A came first and +4.587 ms when B came first. The host's one-minute load average ranged from 5.69 to 12.71 at the sampled boundaries. These observations describe the local runs. The maintainers' rerun determines the score.

- [Build manifest](timings/manifest.json), [Criterion output](timings/criterion.txt) and [all 240 individual samples](timings/samples.jsonl)
- [Run records](timings/runs.jsonl), including the one-minute, five-minute and fifteen-minute load averages before and after each invocation
- [Per-workload medians and paired results](timings/summary.json)

## Output equivalence

All [17,179 paired searches](records) agreed, including 10,487 with a plan, 6,692 without one and 3,644 with ordered ties. All four processes for the [original](records/original) and [expanded](records/expanded) lists exited successfully. [Build and output hashes](records/receipts.json) are separate from the three-build experiment against #400. The recorded search digests are compared only within this new pair. The planner version is part of the exported IR.

| Checkout | Rust passed | Rust ignored | Python passed | Python skipped | Machines validated |
|---|---:|---:|---:|---:|---:|
| [A](checks/A) | 151 | 4 | 2,335 | 24 | 44 |
| [B](checks/B) | 154 | 4 | 2,335 | 24 | 44 |

The two builds produced identical machine validation and headroom logs, including the diagnostic miss for SN40L. The three additional Rust tests cover shared-node traffic, strict capacity bounds and bitwise grid equivalence. The supplementary checkouts used the standard Mac dependency set. The [additional optional-package checks](../checks/README.md#conditional-tests) belong to the earlier checkouts.

Both new builds passed the three upstream Python cache tests. A [separate comparison](../scripts/cache_check.py) made three calls for each of 36 requests, checking a cold search, a repeat on a new model instance and a run with the process cache disabled. Each group returned identical JSON or the same no-plan result. The records from [A](checks/A/cache_records.log) and [B](checks/B/cache_records.log) matched. This is a correctness check and contributes no benchmark timings.

On B the [first diagnostic](checks/B/cache_probe_initial.log) stopped at its final coverage assertion. All 32 requests returned plans. I kept those cases and added four for a 405B model on a single RTX 4060 so the check would require both plans and no-plan results. Both builds then ran the full 36-request set. The [command log](checks/B/commands.tsv) retains both exits. The planner, benchmarks and upstream tests were unchanged.

## Reproduction

Start as in the [reproduction guide](../METHODS.md) with a clone of Lamport in `../lamport-source` next to this evidence checkout. Run these commands from the evidence repository root. The extra Rust builds use the same [comparison example](../scripts/audit.rs) and both original input lists. Use separate fresh working directories for timing, comparison and project checks.

```bash
base=332297ae82a11eb10b1499893ad4f6b5b676a628
tip=2397343f43d4df89c96967cc95fb3e60a09e4db1
tree=$(git -C ../lamport-source merge-tree --write-tree "$base" "$tip")
test "$tree" = f340b0bde02cf73fd0a26227e5ad693c795b95a4
git -C ../lamport-source diff --stat "$base" "$tree"

unset RUST_TEST_THREADS RAYON_NUM_THREADS
nice -n 19 python3 -B scripts/after_441.py prepare ../lamport-source ../check-441
nice -n 19 python3 -B scripts/after_441.py run ../check-441

python3 -B scripts/verify.py --export-inputs ../inputs-441
python3 -B scripts/pair_run.py prepare ../lamport-source "$base" "$tree" ../inputs-441 ../results-441
python3 -B scripts/pair_run.py run ../inputs-441 ../results-441
```

For the [standard checks](../checks/README.md#standard-checks) use two clean Lamport checkouts. In one check out `$base`. In the other start at the same commit, run `git merge --no-commit --no-ff "$tip"` and verify `git write-tree` equals the tree above. The additional direct cache test should be run from each Lamport checkout after building its local Python extension. Set `EVIDENCE` to the absolute path to this evidence repository. No hardware inference or download of model weights is involved.

```bash
uv run --no-sync pytest -q tests/python/test_plan_cache.py --tb=short
uv run --no-sync python -B "$EVIDENCE/scripts/cache_check.py"
```
