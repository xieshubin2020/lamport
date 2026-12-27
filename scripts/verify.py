#!/usr/bin/env python3
"""Recompute all reported benchmark estimates and verify the archived comparison tables."""

import csv
import hashlib
import json
import math
import re
import statistics
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TIME = ROOT / "timings"
RUNS = [f"{i:02d}-{tag}" for i, tag in enumerate("ABBABAAB", 1)]


def read(p):
    return json.loads(p.read_text())


def close(x, y):
    if not math.isclose(x, y, rel_tol=1e-12):
        raise ValueError((x, y))


def check_series(title, series, summary, total):
    assert list(series) == RUNS
    names = sorted(series[RUNS[0]])
    searches = [k for k in names if k.startswith("search/")]
    assert len(searches) == 3 and all(sorted(row) == names for row in series.values())
    for name in [*names, total]:
        stats = {}
        for tag in ("A", "B"):
            rows = [v for k, v in series.items() if k.endswith(tag)]
            observations = [
                sum(v[s] for s in searches) if name == total else v[name] for v in rows
            ]
            report = summary["measures"][name]
            expected = report.get("samples_ns", report.get("samples"))[tag]
            for x, y in zip(observations, expected, strict=True):
                close(x, y)
            stats[tag] = statistics.median(observations)
        a, b = stats["A"], stats["B"]
        close(a / b, report["ratio_A_over_B"])
        print(
            f"{title:10} {name:30} {a / 1e6:10.6f} -> {b / 1e6:10.6f} ms  {a / b:.4f}x"
        )


def timings():
    mac = {run: {} for run in RUNS}
    samples = 0
    for line in (TIME / "mac/samples.jsonl").read_text().splitlines():
        row = json.loads(line)
        sample = row["sample"]
        n, t = sample["iters"], sample["times"]
        assert (
            len(n) == len(t) == (10 if row["benchmark"].startswith("search/") else 100)
        )
        samples += len(t)
        if sample["sampling_mode"] == "Linear":
            value = sum(x * y for x, y in zip(n, t, strict=True)) / sum(
                x * x for x in n
            )
        elif sample["sampling_mode"] == "Flat":
            value = statistics.mean(y / x for x, y in zip(n, t, strict=True))
        else:
            raise ValueError(sample["sampling_mode"])
        estimate = row["estimates"]
        close(value, (estimate["slope"] or estimate["mean"])["point_estimate"])
        mac[row["run"]][row["benchmark"]] = value
    print(f"{samples} Mac samples")
    assert samples == 2640
    check_series("Mac", mac, read(TIME / "mac/summary.json"), "sum-search")
    series = {}
    for line in (TIME / "linux/criterion.txt").read_text().splitlines():
        if line.startswith("cpu-"):
            key, run = line.split()
            series.setdefault(key, {})[run] = {}
        elif line.startswith("test "):
            name, value = re.search(
                r"test (\S+) \.\.\. bench:\s*([\d,]+) ns/iter", line
            ).groups()
            series[key][run][name] = int(value.replace(",", ""))
    for line in (TIME / "linux/runs.jsonl").read_text().splitlines():
        row = json.loads(line)
        assert series[f"cpu-{row['cpus']}"][row["run"]] == row["ns"]
    for key in ("cpu-1", "cpu-2"):
        check_series(key, series[key], read(TIME / "linux/summary.json")[key], "sum")


def records(which):
    directory = ROOT / "records" / which
    report = read(directory / "summary.json")
    names = ["base", "candidate"] if which == "baseline" else ["A", "B"]
    hashes = {name: hashlib.sha256() for name in ["cases", *names, "shadow-hal"]}
    rows = []
    for p in sorted(directory.glob("*.tsv")):
        with p.open() as f:
            data = csv.reader(f, delimiter="\t")
            next(data)
            rows.extend(data)
    rows.sort(key=lambda r: int(r[0]))
    assert (
        len(rows)
        == len({r[1] for r in rows})
        == report["identical_results"]
        == report["requested"]
    )
    assert not report["errors"]
    tally = Counter()
    for index, r in enumerate(rows, 1):
        assert int(r[0]) == index and len(r) == 22
        assert r[19] == r[20] and len(r[19]) == 64
        assert r[14] in ("plan", "none")
        tally[r[14]] += 1
        tally["with ties"] += int(r[18]) > 0
        hashes["cases"].update(("\t".join(r[1:14]) + "\n").encode())
        for tag, h in zip(names, r[19:21], strict=True):
            hashes[tag].update(("\t".join([r[1], h, *r[14:19]]) + "\n").encode())
        if which == "baseline" and r[6] == "hal":
            assert r[21] == r[19]
            hashes["shadow-hal"].update(
                ("\t".join([r[1], r[21], *r[14:19]]) + "\n").encode()
            )
        else:
            assert r[21] == "-"
    for name, digest in report["sha256"].items():
        assert hashes[name].hexdigest() == digest, name
    if which == "baseline":
        counts = Counter((ROOT / "records/shadow-hal.log").read_text().splitlines())
        assert counts == report["shadow_checks"]
        print("Shadow LP checks", dict(counts))
    print(which, len(rows), dict(tally))


if __name__ == "__main__":
    timings()
    records("integration")
    records("baseline")
