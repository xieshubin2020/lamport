"""Check the original two #438 input suites and paired outputs without regenerating requests."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from collections import Counter
from pathlib import Path

SPECS = [
    (
        "original",
        "baseline",
        11096,
        "e98bbc46b5af05d9f51bc33dd379bb2eec9b6d3e9ada6a989748bc95246eee18",
    ),
    (
        "expanded",
        "integration",
        6083,
        "2b7d97f42ad0eb1bb96a1a7398e8617f2fa96416a95ecefd219a11f571a173b3",
    ),
]


def sha(blob):
    return hashlib.sha256(blob).hexdigest()


def requests(root, name):
    return (root / f"paired-{name}.tsv").read_bytes()


def rebuild(archive):
    """Recover the exact TSV, including original line order and repeated inputs."""
    indexed = []
    for file in sorted(archive.glob("*.tsv")):
        with file.open(encoding="utf-8") as f:
            reader = csv.reader(f, delimiter="\t")
            header = next(reader)
            if header[:3] != ["index", "case", "model"] or header[13] != "ttft_s":
                raise ValueError(f"Unexpected header in {file}")
            for row in reader:
                if len(row) != len(header):
                    raise ValueError(f"Truncated record in {file}")
                indexed.append((int(row[0]), row[1:14]))
    indexed.sort()
    if [n for n, _ in indexed] != list(range(1, len(indexed) + 1)):
        raise ValueError(f"Missing or repeated ordinal in {archive}")
    return "".join("\t".join(data) + "\n" for _, data in indexed).encode()


def prepare(archive, output):
    output.mkdir(parents=True, exist_ok=True)
    all_inputs = []
    for name, subdir, n, fingerprint in SPECS:
        blob = rebuild(archive / "records" / subdir)
        lines = blob.splitlines()
        if sha(blob) != fingerprint or len(lines) != n:
            raise ValueError(f"Submitted fixture mismatch in {name}")
        out = output / f"paired-{name}.tsv"
        if out.exists():
            if out.read_bytes() != blob:
                raise ValueError(f"Refusing to replace different input {out}")
        else:
            out.write_bytes(blob)
        all_inputs.extend(line.partition(b"\t")[2] for line in lines)
        print(name, len(lines), sha(blob))
    print(
        f"{len(all_inputs)} requests, {len(set(all_inputs))} distinct argument rows. Run both suites in full."
    )


def decode(path, original):
    raw = path.read_bytes()
    lines = raw.decode("utf8").splitlines()
    entries = []
    for idx, (req, result) in enumerate(zip(original, lines, strict=True), 1):
        fields = result.split("\t")
        if fields[0] != req[0]:
            raise ValueError(f"Unexpected key {path}:{idx}")
        if len(fields) == 3 and fields[2] == "error":
            pass
        elif len(fields) != 7 or fields[2] not in {"plan", "none"}:
            raise ValueError(f"Unexpected output {path}:{idx}")
        if len(bytes.fromhex(fields[1])) != 32:
            raise ValueError(f"Invalid digest {path}:{idx}")
        entries.append(fields)
    return raw, entries


def comparison(cases, outputs, variants, only):
    mismatches = []
    errors = []
    groups = {}
    counts = Counter()
    for name in only:
        blob = requests(cases, name)
        expected = next(((n, s) for label, _, n, s in SPECS if label == name), None)
        rows = [r.split("\t") for r in blob.decode("utf8").splitlines()]
        if expected and (len(rows), sha(blob)) != expected:
            raise ValueError(f"Fixture changed in {name}")
        if len({r[0] for r in rows}) != len(rows):
            raise ValueError(f"Duplicate IDs within {name}")
        decoded = [decode(outputs / f"{tag}-{name}.tsv", rows) for tag in variants]
        suite = Counter()
        for idx, rowset in enumerate(zip(*(q[1] for q in decoded), strict=True), 1):
            if any(entry != rowset[0] for entry in rowset):
                mismatches.append([name, idx, rowset])
                continue
            rec = rowset[0]
            if rec[2] == "error":
                errors.append([name, idx, rec[0]])
                continue
            suite[rec[2]] += 1
            suite["matched"] += 1
            suite["ties"] += int(rec[6]) > 0
            suite["unpruned"] += rows[idx - 1][11] == "0"
            suite[rows[idx - 1][5]] += 1
        counts.update(suite)
        groups[name] = {
            "requested": len(rows),
            "inputs_sha256": sha(blob),
            "outputs_sha256": {
                v: sha(r[0]) for v, r in zip(variants, decoded, strict=True)
            },
            "byte_identical": all(q[0] == decoded[0][0] for q in decoded),
            "counts": suite,
        }
    result = {
        "suites": groups,
        "counts": counts,
        "mismatches": mismatches,
        "errors": errors,
    }
    print(json.dumps(result, sort_keys=True, indent=2))
    if mismatches or errors or not all(q["byte_identical"] for q in groups.values()):
        raise SystemExit(1)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    s = p.add_subparsers(required=True, dest="op")
    a = s.add_parser("restore")
    a.add_argument("archive", type=Path)
    a.add_argument("cases", type=Path)
    b = s.add_parser("compare")
    b.add_argument("cases", type=Path)
    b.add_argument("outputs", type=Path)
    b.add_argument("--variants", nargs="+", default=["A", "B"])
    b.add_argument("--suites", nargs="+", default=["original", "expanded"])
    args = p.parse_args()
    if args.op == "restore":
        prepare(args.archive, args.cases)
    else:
        if len(set(args.variants)) < 2:
            raise ValueError("At least two different variants are required")
        comparison(args.cases, args.outputs, args.variants, args.suites)
