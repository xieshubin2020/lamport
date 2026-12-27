# Lamport Challenge 9 measurements

[Registration](https://github.com/inferphysics/lamport/issues/40#issuecomment-8126450057) · [Candidate source](https://github.com/xieshubin2020/lamport/tree/50e94ccf6ba452523c80dc192d21edae3c9cb361) · [Builds, commands and definitions](METHODS.md)

These measurements and comparison tools accompany the planner speed entry for @xieshubin2020. An AI agent implemented the changes, ran the checks and prepared this evidence. The source changes are on a separate branch.

## Split search

A is [main at 61c837d](https://github.com/inferphysics/lamport/tree/61c837d9b7c685cece33b8247d19982c2187f35a), B is [50e94cc](https://github.com/xieshubin2020/lamport/tree/50e94ccf6ba452523c80dc192d21edae3c9cb361). Each cell shows the median time in milliseconds for A → B and the speedup from four runs per build. All three configurations used A B B A B A A B order. The last row sums the three search times before taking the median. The maintainers' own run determines the score.

| Search | Apple M4 Pro | Ubuntu ARM64, 1 CPU | Ubuntu ARM64, 2 CPUs |
|---|---:|---:|---:|
| Dense 405B, H100 × 64 | 6.723 → 4.511 (1.490×) | 9.046 → 6.891 (1.313×) | 9.978 → 6.522 (1.530×) |
| Dense 405B, SN40L × 64 | 32.870 → 27.903 (1.178×) | 47.792 → 39.998 (1.195×) | 48.418 → 39.199 (1.235×) |
| MoE 1T, H100 × 1,024 | 7.035 → 2.807 (2.506×) | 8.923 → 3.911 (2.281×) | 9.098 → 3.321 (2.739×) |
| Sum per run | 46.651 → 35.253 (1.323×) | 65.845 → 50.801 (1.296×) | 67.550 → 48.996 (1.379×) |

The Mac step controls increased by 0.06% for dense-70b-corsair, 1.22% for dense-70b-per-layer and 1.68% for deepseek-v3-ep-sn40l. The first B run of that last control took 395.23 µs. Its other B runs took 327.71–331.80 µs. All observations are included.

- [Mac Criterion intervals](timings/mac/criterion.txt), [full output](timings/mac/stdout.txt) and [2,640 individual samples](timings/mac/samples.jsonl)
- [Linux bencher lines](timings/linux/criterion.txt), [run records](timings/linux/runs.jsonl) and [short memory check](timings/linux/rss.tsv)
- [Separate HiGHS call counts](records/highs-calls.txt) and [auxiliary LP checks](records/shadow-hal.log)

## Search results

| Compared builds | Paired requests | With a plan | No plan | With ties | Different records | Solver errors |
|---|---:|---:|---:|---:|---:|---:|
| [Original baseline and candidate](records/baseline) | 11,096 | 6,744 | 4,352 | 2,184 | 0 | 0 |
| [98a99b1 and its local merge with the candidate](records/integration) | 6,083 | 3,743 | 2,340 | 1,460 | 0 | 0 |

The original comparison covered 45 model fixtures and 39 machines in both HAL and Engine modes. The second comparison checked all 5,683 HAL requests on the expanded machine list and 400 targeted Engine requests. Each pass used the same inputs on both sides.

Each table has one row per request with the input, counters, tie count and a digest for each build's complete output. The integration pair includes the engine KV ordering fix from [#423](https://github.com/inferphysics/lamport/pull/423). The original and integration pairs are separate experiments. The archived digests compare builds within each pair.

Run `python3 scripts/verify.py` from this evidence checkout to verify the timing summaries and reconstruct the recorded digest files using only Python's standard library. [The reproduction guide](METHODS.md) explains how to rerun the searches, inspect individual records and check the solver certificates.

## License

The code and records in this branch are provided under [Apache License 2.0](LICENSE). The two diagnostic patches include context from the Apache-licensed [Lamport project](https://github.com/inferphysics/lamport) and add instrumentation solely for verification. The examples use Lamport's public API and benchmark configuration. Model weights, machine files, dependency sources and compiled artifacts are absent.
