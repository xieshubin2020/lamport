#!/usr/bin/env bash
# Rebuild exactly one check in fresh directories, leaving the input checkout untouched.
set -euo pipefail
if [[ $# != 3 ]]; then
    echo "usage: $0 <Lamport checkout> <new run directory> <compare|integration|calls|mac|linux>" >&2
    exit 2
fi
scripts=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$1" && pwd)
kind="$3"
case "$kind" in
    compare|integration|calls|mac|linux) ;;
    *) echo "Unknown check $kind" >&2; exit 2 ;;
esac
mkdir "$2"
out=$(cd "$2" && pwd)
a=61c837d9b7c685cece33b8247d19982c2187f35a
b=50e94ccf6ba452523c80dc192d21edae3c9cb361
if [[ "$kind" = integration ]]; then
    a=98a99b153a3cd4fa34e5db18ae9eee44cc64b109
    b=$(git -C "$repo" merge-tree --write-tree "$a" "$b")
    [[ "$b" = 34a8e8f1c4e431d5d9e0254244a38315da53ce37 ]]
fi
extract_revision() {
    local rev="$1" dest="$2"
    mkdir "$dest"
    git -C "$repo" archive --format=tar "$rev" | tar -xf - -C "$dest"
}
extract_revision "$a" "$out/A"
extract_revision "$b" "$out/B"
export CARGO_BUILD_JOBS=2 CMAKE_BUILD_PARALLEL_LEVEL=2
if [[ "$kind" = mac ]]; then
    python3 "$scripts/mac_bench.py" prepare "$out" "$a" "$b"
    python3 "$scripts/mac_bench.py" run "$out"
    exit 0
fi
if [[ "$kind" = linux ]]; then
    python3 "$scripts/linux_bench.py" prepare "$out/A" "$out/B" "$out/results" "$a" "$b"
    python3 "$scripts/linux_bench.py" run "$out/results"
    exit 0
fi
if [[ "$kind" = calls ]]; then
    for tag in A B; do
        cd "$out/$tag"
        git apply --no-index "$scripts/call-log.patch"
        export CARGO_TARGET_DIR="$out/target-$tag"
        cargo bench -p lamport-core --bench search --no-run --locked \
            --message-format=json-render-diagnostics > "$out/$tag.jsonl"
        exe=$(python3 -c 'import json,sys; print(*[a["executable"] for a in map(json.loads,sys.stdin) if a.get("executable") and a.get("target",{}).get("name")=="search"])' < "$out/$tag.jsonl")
        for filter in h100x64 sn40l h100x1024; do
            for n in 1 2 3; do
                log="$out/$tag-$filter-$n.calls"
                "$exe" --test "$filter" 2> "$log"
                printf '%s %s %s ' "$tag" "$filter" "$n"
                grep -c '^L9' "$log"
            done
        done
    done
    exit 0
fi
(cd "$out/A" && python3 "$scripts/cases.py") > "$out/all.tsv"
if [[ "$kind" = integration ]]; then
    awk '$6=="hal" || $1 ~ /^engine-scale-/ || $3=="rtx-pro-6000-maxq-1" || $2=="llama-3.1-8b" || $2=="qwen3-0.6b-base"' \
        "$out/all.tsv" > "$out/cases.tsv"
else
    cp "$out/all.tsv" "$out/cases.tsv"
fi
compare_revision() {
    local tag="$1" rows="$2"
    cd "$out/$tag"
    mkdir -p crates/lamport-core/examples
    cp "$scripts/audit.rs" crates/lamport-core/examples/audit.rs
    export CARGO_TARGET_DIR="$out/target-$tag"
    cargo build --locked --release -p lamport-core --example audit
    "$CARGO_TARGET_DIR/release/examples/audit" < "$rows" > "$out/$tag.tsv" 2> "$out/$tag.log"
    cmp <(cut -f1 "$rows") <(cut -f1 "$out/$tag.tsv")
    awk '$3!="plan" && $3!="none" {bad=1; print} END {exit bad}' "$out/$tag.tsv"
}
compare_revision A "$out/cases.tsv"
compare_revision B "$out/cases.tsv"
cmp "$out/A.tsv" "$out/B.tsv"
wc -l "$out/A.tsv" "$out/B.tsv"
if [[ "$kind" = compare ]]; then
    extract_revision "$b" "$out/shadow"
    (cd "$out/shadow" && git apply --no-index "$scripts/shadow.patch")
    awk '$6=="hal"' "$out/cases.tsv" > "$out/hal.tsv"
    compare_revision shadow "$out/hal.tsv"
    awk '$1~/^hal-/' "$out/A.tsv" | cmp - "$out/shadow.tsv"
    sort "$out/shadow.log" | uniq -c
    if grep -vEx 'omitted-infeasible|lower-infeasible|cut-same' "$out/shadow.log"; then
        exit 1
    fi
fi
