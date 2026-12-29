#!/usr/bin/env bash
# Rebuild a selected check in a new directory. The normal checkout and its index stay unchanged.
set -euo pipefail
if [[ $# != 3 ]]; then
  echo "usage: $0 <Lamport repo> <new directory> <compare|mac|linux|sources>" >&2
  exit 2
fi
repo=$(cd "$1" && pwd)
scripts=$(cd "$(dirname "$0")" && pwd)
mode="$3"
case "$mode" in compare|mac|linux|sources) ;; *) exit 2 ;; esac
mkdir "$2"
out=$(cd "$2" && pwd)
a=d5b0a33fa048e9a65e4af54d36eed133132f61e6
b=d52254f3934297e2e32be22f6b576d7e222cfcbf
[[ $(git -C "$repo" rev-parse "$a^{tree}") == f23d9b6f1fa39f87f0a2993f5b1722967c18b985 ]]
[[ $(git -C "$repo" rev-parse "$b^{tree}") == fdadff12e1042ad6920c6417e0cf899b28416531 ]]
c=$(
    export GIT_INDEX_FILE="$out/diagnostic.index"
    git -C "$repo" read-tree "$b"
    git -C "$repo" apply --cached --check "$scripts/queued-lp.patch"
    git -C "$repo" apply --cached "$scripts/queued-lp.patch"
    git -C "$repo" write-tree
)
[[ "$c" == 4d033f55391ca184285224715d6f7d59903fdd09 ]]
export CARGO_BUILD_JOBS=1 CMAKE_BUILD_PARALLEL_LEVEL=1
extract_archive() {
    local ref="$1" dst="$2"
    mkdir "$dst"
    git -C "$repo" archive --format=tar "$ref" | tar -xf - -C "$dst"
}
if [[ "$mode" == linux || "$mode" == sources ]]; then
    extract_archive "$a" "$out/A"
    extract_archive "$b" "$out/B"
    extract_archive "$c" "$out/C"
    for tag in A B C; do
        python3 -B - "$scripts" "$out/$tag" "$tag" <<'PY'
from pathlib import Path
import json
import sys
sys.path.insert(0,sys.argv[1])
from linux_bench import snap
ref=Path(sys.argv[1]).parent/"timings"/f"inputs-{sys.argv[3]}.json"
if snap(Path(sys.argv[2]))!=json.loads(ref.read_text()):
    raise SystemExit("Unexpected source or input change")
print("Verified inputs for",sys.argv[3])
PY
    done
fi
case "$mode" in
    sources)
        echo "All three archives are ready in $out"
        ;;
    compare)
        python3 -B "$scripts/verify.py" --export-inputs "$out/inputs"
        /usr/bin/nice -n 19 python3 -B "$scripts/pair_run.py" prepare "$repo" "$a" "$b" "$out/inputs" "$out/results" --extra "$c"
        /usr/bin/nice -n 19 python3 -B "$scripts/pair_run.py" run "$out/inputs" "$out/results" > "$out/comparison.json"
        cat "$out/comparison.json"
        ;;
    mac)
        /usr/bin/nice -n 19 python3 -B "$scripts/mac_variants.py" prepare "$repo" "$out/results" "$a" "$b" "$c"
        /usr/bin/nice -n 19 python3 -B "$scripts/mac_variants.py" run "$out/results"
        ;;
    linux)
        python3 -B "$scripts/linux_variants.py" prepare "$out/A" "$out/B" "$out/results" "$a" "$b" --extra "$out/C" "$c"
        python3 -B "$scripts/linux_variants.py" run "$out/results"
        ;;
esac
