# Measurement and verification

## Source revisions

| Check | Baseline A | Candidate B |
|---|---|---|
| Timings and original result comparisons | `61c837d9b7c685cece33b8247d19982c2187f35a` | `50e94ccf6ba452523c80dc192d21edae3c9cb361` |
| Integration checks after #423 and #431 | `98a99b153a3cd4fa34e5db18ae9eee44cc64b109` | tree `34a8e8f1c4e431d5d9e0254244a38315da53ce37`, from merging the candidate into that revision |

All performance figures refer to the first row. The second row checks the branch against a newer engine placement rule and the expanded machine list. The exact merge tree is verified by [replay.sh](scripts/replay.sh).

## Running the checks

The [scripts](scripts) use Python 3.12 or later, Git with `merge-tree --write-tree` support and the normal Lamport build prerequisites. The archived-result verifier uses only Python's standard library. No model weights, GPU or external inference service are needed.

From this evidence checkout, prepare the source repository in another directory. Each invocation of `replay.sh` expects a new output directory and writes its sources and build artifacts below it.

```bash
python3 scripts/verify.py
git clone https://github.com/inferphysics/lamport.git ../lamport-source
git -C ../lamport-source fetch https://github.com/xieshubin2020/lamport.git 50e94ccf6ba452523c80dc192d21edae3c9cb361
export RUSTUP_TOOLCHAIN=1.100.0
if [ "$(uname -s)" = Darwin ]; then
  export LIBCLANG_PATH=/Library/Developer/CommandLineTools/usr/lib
fi
```

Run timing checks separately on the appropriate host with other heavy jobs stopped. Both use the original benchmark definitions and fresh Cargo targets. The Linux script first verifies the Rust process sees one or two CPUs under the chosen mask. It requires CPUs 0 and 1 to be available.

```bash
bash scripts/replay.sh ../lamport-source ../mac-run mac
bash scripts/replay.sh ../lamport-source ../linux-run linux
```

Run the independent correctness and call-count checks in separate directories. The full sweeps can take hours, particularly with exact stage enumeration and Engine searches subject to TTFT limits.

```bash
bash scripts/replay.sh ../lamport-source ../original-run compare
bash scripts/replay.sh ../lamport-source ../integration-run integration
bash scripts/replay.sh ../lamport-source ../call-run calls
```

## Timing method

- MacBook Pro, Apple M4 Pro, 8 performance and 4 efficiency cores, 24 GiB, macOS 27.3 arm64, CMake 4.4.2. The operating system scheduled the threads. The [Mac driver](scripts/mac_bench.py) ran `cargo bench -p lamport-core` for each observation.
- Ubuntu 24.04.5 arm64 virtual machine, 2 vCPUs, 4 GiB RAM, CMake 3.28.3, kernel 6.8.0-155-generic. The [Linux driver](scripts/linux_bench.py) compiled the unmodified search benchmark, then invoked it with `taskset -c 0` or `taskset -c 0,1` and `--bench --output-format bencher`. No quota was changed during a series.
- Rust 1.100.0, Cargo 1.100.0, highs 2.4.0, highs-sys 1.16.0 and Criterion 0.8.2. Both builds used the committed lock file, the normal release profile and no custom Rust flags. [Build metadata](timings/builds.json) contains executable digests and the digest of each input manifest, which matched across platforms.
- In each series the order was A B B A B A A B. Each build ran four times. For Mac, each run contributed Criterion's slope through the origin for linear sampling, or its mean for flat sampling. Linux used the reported bencher value in ns/iteration. Compare A and B within a configuration. Each total is the median of the four per-run sums of the three search times. The step controls are separate.
- [Mac samples](timings/mac/samples.jsonl) retain the original sample and estimate arrays for all 48 benchmarks. [Mac stdout](timings/mac/stdout.txt) replaces temporary directory prefixes with `<run>`. [Linux output](timings/linux/criterion.txt) contains every bencher line, grouped by affinity and run. The [Linux run records](timings/linux/runs.jsonl) include resource counters with executable paths shortened.

### Memory

Every Linux long run returned 28,940 KiB from `wait4`. This may include the Python launcher's high-water mark. It does not establish equal planner memory usage. An independent check with GNU time ran the same binaries in single-pass test mode. The [six observations](timings/linux/rss.tsv) gave medians of 15,468 and 15,632 KiB, up 164 KiB. They describe short-lived processes only.

```bash
cd ../linux-run/results
for v in A B B A A B; do
  /usr/bin/time -f '%M' taskset -c 0,1 "$PWD/search-$v" --test
done
```

## Result comparison

[The request generator](scripts/cases.py) covers shipped models and machines and adds seeded cases, unpruned calls, small exact stage spaces, TTFT limits and the scaled benchmark workloads. The integration subset contains all HAL cases plus the scaled Engine cases, the added Max-Q machine and the models in #420 and #431. Each row in [records](records) includes the original input, outcome, counters, ordered tie count and independent build digests. Rows are grouped for browsing and carry their original ordinal.

[The Rust example](scripts/audit.rs) hashes the complete search record, including the winner, ties in order, all placements, per-layer costs, objective, reported gap and counters. For each plan and tie it appends the plan IR and static vLLM and SGLang launch settings, using the same test provenance with placeholder checksums. Debug formatting round-trips finite floats. The objective and gap also have explicit bit patterns. These digests compare paired builds on the same toolchain. To see full records for one request, use `DUMP_RESULTS=1` and pipe one line from a generated `cases.tsv` to either audit executable.

The [shadow patch](scripts/shadow.patch) applies only to a third correctness build. It actually runs the LPs excluded by the two time bounds and checks the restricted-relaxation cut where applicable. [The raw diagnostic log](records/shadow-hal.log) records these checks. Worker speculation may affect the number of probes. [The separate call-count patch](scripts/call-log.patch) logs successful returns, including infeasibility decisions, at the HiGHS boundary. In [the counts](records/highs-calls.txt), `trace` denotes the baseline and `final-calls` the candidate. Neither diagnostic patch was present in any timed run.

## Project checks

Run from a separate Lamport checkout. On Ubuntu the paired Python environments used Python 3.10.20, NumPy 2.2.6 and SciPy 1.15.3. On Mac they used Python 3.12.14, NumPy 2.5.5 and SciPy 1.18.1. The targeted symmetry check below directly reports the two #420 inputs. The old Mac revisions expose the same order discrepancy. The clean newer baseline and its merge agree at both contexts after #423.

```bash
cargo fmt --all --check
cargo clippy --workspace --all-targets --locked -- -D warnings
RUST_TEST_THREADS=2 cargo test --workspace --locked
for seed in 30211 81317 145982 348725; do
  PROPTEST_RNG_SEED="$seed" cargo test --locked --release -p lamport-core --lib cost::stats::tests
done
uv sync --locked --python 3.12  # Use 3.10.20 for the paired Ubuntu Python checks.
uv run --no-sync maturin develop --uv --release
uv run --no-sync ruff check python tests experiments tools
uv run --no-sync ruff format --check python tests experiments tools
uv run --no-sync mypy
uv run --no-sync python "$EVIDENCE/scripts/check_kv.py"  # EVIDENCE is the absolute evidence checkout path.
uv run --no-sync pytest -q -n 2
uv run --no-sync lamport check machines/*.yaml
uv run --no-sync python experiments/headroom/checks.py
```

| Revision | macOS Python 3.12.14 | Ubuntu ARM64 Python 3.10.20 |
|---|---|---|
| 61c837d | 2,100 passed, 24 skipped, 1 failed (#420) | 2,100 passed, 25 skipped |
| 50e94cc | 2,100 passed, 24 skipped, 1 failed (#420) | 2,100 passed, 25 skipped |
| 98a99b1 merged locally with 50e94cc | 2,125 passed, 24 skipped | 2,124 passed, 25 skipped |

The additional Ubuntu integration run used `uv run --no-sync pytest -q -n 1`. The table reports correctness only. On the Mac, Rust formatting, Clippy and the full workspace suite passed for both the candidate and its local merge, with 149 passed and 4 ignored each. Ruff and mypy also passed. Machine validation and headroom runs gave the same console output as their corresponding baselines. This includes the existing SN40L warnings and the headroom script's existing findings for checks A and B.

For the paired Mac tests of #420, the old baseline and candidate both placed the mixed KV layer at 15 in Rust and 17 in the reference for context 4,096, and at 17 vs. 19 for 4,132. After #423 both implementations chose 15 for both contexts on the newer baseline and the local merge. The predicted token time stayed the same.

### Process status during the long comparison

The paired Mac comparison processes were paused and resumed to keep them out of the timing windows. The outer zsh wait for B returned 145, corresponding to SIGSTOP. A separate stop/resume check reproduced that zsh status even when the child wrote its completion record. B wrote all 11,096 expected lines, no stderr and the same 1,315,516 output bytes as A. I also reran the last ten B requests in the foreground and got the same records with exit status zero. The result comparison is based on the complete records. None of the performance measurements used these comparison processes.
