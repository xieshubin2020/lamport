# Local project checks

I used clean, independent Cargo targets and virtual environments for the [updated PR tip](pr-tip) and its [local merge with upstream](main-merge). The release under review uses the exact measured B source tree. The integration check covers the newer v0.5.0 tree. Its test counts differ from those at the earlier baseline.

| Checkout | Commit or inputs | Git tree |
|---|---|---|
| PR tip | `2397343f43d4df89c96967cc95fb3e60a09e4db1` | `fdadff12e1042ad6920c6417e0cf899b28416531` |
| Local integration | `0dde64e14a047a09db50c14a8dd5f6b3499b442a` + the PR tip | `ea76d9ed2aa39f5ef37b056cc33ec645db1d9376` |

The earlier PR head `50e94ccf6ba452523c80dc192d21edae3c9cb361` is an ancestor of the updated tip. To inspect the net changes, compare the tip with `d5b0a33`. To reproduce the integration tree, merge the tip into the specific upstream revision in a disposable checkout.

```bash
tip=2397343f43d4df89c96967cc95fb3e60a09e4db1
upstream=0dde64e14a047a09db50c14a8dd5f6b3499b442a
git merge-base --is-ancestor 50e94ccf6ba452523c80dc192d21edae3c9cb361 "$tip"
git diff --exit-code d52254f3934297e2e32be22f6b576d7e222cfcbf "$tip"
git diff --stat d5b0a33fa048e9a65e4af54d36eed133132f61e6 "$tip"
git merge-tree --write-tree "$upstream" "$tip"
```

## Standard checks

macOS 27.3 ARM64, Rust 1.100.0, CMake 4.4.2, Python 3.12.14, NumPy 2.5.5 and SciPy 1.18.1. Each checkout records its command exits and worker counts. The build and test processes used niceness 19, one or two workers, and separate build directories.

```bash
export RUSTUP_TOOLCHAIN=1.100.0
export LIBCLANG_PATH=/Library/Developer/CommandLineTools/usr/lib
export CARGO_TARGET_DIR=$(mktemp -d)
export CARGO_BUILD_JOBS=2 CMAKE_BUILD_PARALLEL_LEVEL=2 RUST_TEST_THREADS=2
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
cargo fmt --all --check
cargo clippy --workspace --all-targets --locked -- -D warnings
cargo test --workspace --locked
uv sync --locked --python 3.12
uv run --no-sync maturin develop --uv --release
uv run --no-sync ruff check python tests experiments tools
uv run --no-sync ruff format --check python tests experiments tools
uv run --no-sync mypy
uv run --no-sync pytest -q -n 2
uv run --no-sync lamport check machines/*.yaml
uv run --no-sync python experiments/headroom/checks.py
```

The headroom command completed. Its diagnostic output retains Check A's miss against the reference, Check B's unspecified card count and Check E's machine validations. The warnings about model switch costs on SN40L are included. These diagnostics do not measure the three search workloads.

## Release-mode grid checks

On the updated tip I also reran the [six statistics tests](pr-tip/release-stats.log) with each of the four original seeds. These include bitwise comparisons between the grouped grid and the scalar reference. The checks are supplementary and repeat existing unit tests.

```bash
export CARGO_BUILD_JOBS=1 CMAKE_BUILD_PARALLEL_LEVEL=1 RUST_TEST_THREADS=1
for seed in 30211 81317 145982 348725; do
    PROPTEST_RNG_SEED="$seed" cargo test --locked --release -p lamport-core --lib cost::stats::tests
done
```

## Conditional tests

The standard runs use Git worktrees and the normal development dependencies. We also checked the optional framework loader in an independent Python 3.13.15 environment using the same ABI3 extension from each build. The CPU packages were JAX and JAXlib 0.12.1, PyTorch 2.15.0 and Transformers 5.27.0.

```bash
modules=$(mktemp -d)
uv pip install --python 3.13.15 --only-binary :all: -r tests/frameworks-requirements.txt --target "$modules"
PYTHONPATH="$PWD/python:$modules" LAMPORT_REQUIRE_FRAMEWORKS=1 HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 \
    python3.13 -B -m pytest -q tests/python/test_framework_loading.py --tb=short
```

For the public-checkout recognition test we used normal Git clones with the actual upstream origin and a real `.git/config`. On each matched checkout we ran `python -B -m pytest --tb=short -q tests/python/test_vendor.py` using the corresponding extension. This reruns six ordinary tests to cover one condition that the linked worktree skips.

Both framework runs passed 23 of 23 checks. Both vendor files passed 7 of 7. The [extension digests and versions](conditional.json) tie these checks to the standard builds. Counts in the main table exclude supplementary runs.

The command logs use generic directory labels in place of temporary local paths. All exit statuses, case counts and SHA-256 values have been retained.
