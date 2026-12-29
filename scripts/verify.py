#!/usr/bin/env python3
"""Recompute the archived measurements and output digests. Python 3.10+, standard library."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import re
from collections import Counter
from itertools import combinations, permutations
from pathlib import Path
from statistics import geometric_mean, mean, median, stdev

ROOT = Path(__file__).resolve().parents[1]
TIMING = ROOT / "timings"
BUILDS = "ABC"
BLOCKS = ["ABC", "BCA", "CAB", "BAC", "ACB", "CBA"]
ORDER = "".join(BLOCKS)
LABELS = [f"{i:02d}-{tag}" for i, tag in enumerate(ORDER, 1)]
SEARCH = [
    "search/dense-405b-h100x64",
    "search/dense-405b-sn40l-64",
    "search/moe-1t-h100x1024",
]
OLD = {
    "original": (
        11096,
        "e98bbc46b5af05d9f51bc33dd379bb2eec9b6d3e9ada6a989748bc95246eee18",
    ),
    "expanded": (
        6083,
        "2b7d97f42ad0eb1bb96a1a7398e8617f2fa96416a95ecefd219a11f571a173b3",
    ),
}


def read(path):
    return json.loads(path.read_bytes())


def read_lines(path):
    return [json.loads(s) for s in path.read_text().splitlines()]


def check(condition, context):
    if not condition:
        raise ValueError(context)


def close(x, y):
    check(math.isclose(x, y, rel_tol=1e-10, abs_tol=1e-7), (x, y))


def digest(b):
    return hashlib.sha256(b).hexdigest()


def check_inputs():
    check(
        ORDER == ORDER[::-1]
        and set(BLOCKS) == {"".join(x) for x in permutations(BUILDS)},
        BLOCKS,
    )
    mac = read(TIMING / "mac/builds.json")
    linux = read(TIMING / "linux/builds.json")
    other = read(TIMING / "sensitivity.json")
    check(mac["order"] == linux["order"] == ORDER, "run order")
    check(
        linux["sha"]
        == {k: v["revision"] for k, v in mac["refs"].items()}
        == other["revisions"],
        "measured revisions",
    )
    inputs = {}
    for tag in BUILDS:
        path = TIMING / f"inputs-{tag}.json"
        inputs[tag] = read(path)
        # Sensitivity analysis hashes the sorted JSON document, independent
        # of indentation and platform-specific line endings.
        check(
            digest(json.dumps(inputs[tag], sort_keys=True).encode())
            == other["input_hashes"][tag],
            path,
        )
        check(len(inputs[tag]) == 150, tag)
    for a, b, files in [
        ("A", "B", ["placement.rs", "stats.rs"]),
        ("B", "C", ["search.rs"]),
    ]:
        changed = {
            k
            for k in inputs[a].keys() | inputs[b].keys()
            if inputs[a].get(k) != inputs[b].get(k)
        }
        check(changed == {"crates/lamport-core/src/cost/" + f for f in files}, changed)


def raw_samples(folder, cpus, extra=False):
    observed = {}
    count = 0
    for row in read_lines(folder / "samples.jsonl"):
        if row.get("cpus") != cpus:
            continue
        s = row["sample"]
        iters, times = s["iters"], s["times"]
        name = row["name"]
        check(len(iters) == len(times) == (10 if name in SEARCH else 100), name)
        check(all(math.isfinite(n) and n > 0 for n in iters + times), name)
        count += len(times)
        per_iter = [t / n for n, t in zip(iters, times, strict=True)]
        estimates = row["estimates"]
        if s["sampling_mode"] == "Linear":
            point = sum(n * t for n, t in zip(iters, times, strict=True)) / sum(
                n * n for n in iters
            )
        elif s["sampling_mode"] == "Flat":
            point = mean(per_iter)
        else:
            raise ValueError(s["sampling_mode"])
        close(point, (estimates["slope"] or estimates["mean"])["point_estimate"])
        close(median(per_iter), estimates["median"]["point_estimate"])
        close(stdev(per_iter), estimates["std_dev"]["point_estimate"])
        key = (row["run"], name)
        check(key not in observed, key)
        observed[key] = (point, int(median(per_iter)), int(stdev(per_iter)))
    check(count == (240 if extra else 540 if cpus else 5940), count)
    check(len(observed) == (24 if extra else 54 if cpus else 108), len(observed))
    return observed


def bencher_output(cpus):
    printed = {}
    label = None
    for s in (TIMING / "linux/criterion.txt").read_text().splitlines():
        if s.startswith("cpu-"):
            affinity, run = s.split()
            label = run if affinity == f"cpu-{cpus}" else None
        elif s.startswith("test ") and label:
            name, ns, sd = re.search(
                r"^test (search/\S+) \.\.\. bench:\s*([\d,]+) ns/iter \(\+/- ([\d,]+)\)",
                s,
            ).groups()
            check((label, name) not in printed, (label, name))
            printed[label, name] = (int(ns.replace(",", "")), int(sd.replace(",", "")))
    check(len(printed) == 54, "Linux bencher rows")
    return printed


def observations(cpus):
    folder = TIMING / ("linux" if cpus else "mac")
    raw = raw_samples(folder, cpus)
    runs = [r for r in read_lines(folder / "runs.jsonl") if r.get("cpus") == cpus]
    check([r["run"] for r in runs] == LABELS, "run labels")
    if cpus:
        printed = bencher_output(cpus)
        with (folder / "resources.tsv").open() as f:
            usage = {
                r["run"]: r
                for r in csv.DictReader(f, delimiter="\t")
                if int(r["cpus"]) == cpus
            }
        check(sorted(usage) == LABELS, "resource records")
    result = []
    for label, r in zip(LABELS, runs, strict=True):
        check(r["variant"] == label[-1] and r["elapsed_s"] > 0, label)
        if cpus:
            check(
                r["command"][:3] == ["taskset", "-c", ",".join(map(str, range(cpus)))],
                label,
            )
            row = r["ns"].copy()
            check(set(row) == set(SEARCH), label)
            for name, ns in row.items():
                _, mid, spread = raw[label, name]
                check(
                    ns == mid and printed[label, name] == (mid, spread), (label, name)
                )
            for key in ["user_s", "system_s", "max_rss_kib"]:
                close(r[key], float(usage[label][key]))
            row["cpu_s"] = r["user_s"] + r["system_s"]
            row["max_rss_kib"] = r["max_rss_kib"]
        else:
            check(r["command"] == ["cargo", "bench", "-p", "lamport-core"], label)
            row = {n: v["ns"] for n, v in r["points"].items()}
            check(len(row) == 6, label)
            for name, ns in row.items():
                close(raw[label, name][0], ns)
        row["sum" if cpus else "sum-search"] = sum(row[n] for n in SEARCH)
        result.append(row)
    return result


def check_timings(cpus):
    series = f"cpu-{cpus}" if cpus else "Mac"
    rows = observations(cpus)
    summary = read(TIMING / ("linux" if cpus else "mac") / "summary.json")
    if cpus:
        summary = summary[series]
    detail = read(TIMING / "sensitivity.json")["series"][series]
    check(summary["order"] == ORDER, series)
    for name, stats in summary["measures"].items():
        values = {
            tag: [r[name] for (v, r) in zip(ORDER, rows, strict=True) if v == tag]
            for tag in BUILDS
        }
        mids = {tag: median(vs) for tag, vs in values.items()}
        for tag in BUILDS:
            close(mids[tag], stats["median" if cpus else "median_ns"][tag])
            close(mids[tag], detail[name]["median"][tag])
            for obs, reported in zip(
                values[tag],
                stats["samples" if cpus else "samples_ns"][tag],
                strict=True,
            ):
                close(obs, reported)
        for x, y in combinations(BUILDS, 2):
            key = f"{x}/{y}"
            details = detail[name]["comparisons"][key]
            ratios = [v / u for u, v in zip(values[x], values[y], strict=True)]
            close(mids[x] / mids[y], stats["ratios"][key])
            close(100 * (1 - mids[y] / mids[x]), details["median_time_reduction_pct"])
            check(
                sum(r < 1 for r in ratios)
                == details["wins"]
                == stats["pairs"][key]["wins"],
                key,
            )
            for i, r in enumerate(ratios):
                close(100 * (1 - r), details["block_reductions_pct"][i])
                close(1 / r, stats["pairs"][key]["rounds"][i]["ratio"])
            for i in range(3):
                close(
                    100 * (1 - math.sqrt(ratios[i] * ratios[-i - 1])),
                    details["reverse_pair_reductions_pct"][i],
                )
            if key == "A/B" and name in ("sum", "sum-search"):
                split = [
                    100
                    * (
                        1
                        - geometric_mean(
                            [
                                r
                                for r, g in zip(ratios, BLOCKS, strict=True)
                                if (g.index(x) < g.index(y)) == b
                            ]
                        )
                    )
                    for b in (True, False)
                ]
                print(
                    series, "time reduction (%) by order", [round(v, 3) for v in split]
                )
        scale = 1 if name in ("cpu_s", "max_rss_kib") else 1e6
        print(series, name, [round(mids[t] / scale, 6) for t in BUILDS])


def supplemental_timings():
    folder = ROOT / "after-441/timings"
    metadata = read(folder / "manifest.json")
    order = "ABBABAAB"
    check(
        metadata["order"] == order and metadata["info"]["nice"] == 19,
        "supplementary environment",
    )
    check(
        metadata["main"] == "332297ae82a11eb10b1499893ad4f6b5b676a628",
        "supplementary base",
    )
    check(metadata["tip"] == "2397343f43d4df89c96967cc95fb3e60a09e4db1", "PR tip")
    a, b = (read(folder / f"inputs-{tag}.json") for tag in "AB")
    changed = {k for k in a.keys() | b.keys() if a.get(k) != b.get(k)}
    check(
        changed
        == {
            "crates/lamport-core/src/cost/placement.rs",
            "crates/lamport-core/src/cost/stats.rs",
        },
        changed,
    )
    check(
        a["crates/lamport-core/benches/search.rs"]
        == read(TIMING / "inputs-A.json")["crates/lamport-core/benches/search.rs"],
        "same benchmark",
    )
    raw = raw_samples(folder, None, extra=True)
    runs = read_lines(folder / "runs.jsonl")
    measured = {k: {"A": [], "B": []} for k in [*SEARCH, "sum-search"]}
    check(len(runs) == len(order), "supplementary launches")
    for i, (tag, row) in enumerate(zip(order, runs, strict=True), 1):
        label = f"{i:02d}-{tag}"
        check(row["run"] == label and row["variant"] == tag, label)
        check(
            row["command"]
            == ["cargo", "bench", "-p", "lamport-core", "--bench", "search"],
            label,
        )
        check(row["binary_sha256"] == metadata["builds"][tag]["sha256"], label)
        check(set(row["points"]) == set(SEARCH), label)
        for name in SEARCH:
            ns = raw[label, name][0]
            close(row["points"][name]["ns"], ns)
            measured[name][tag].append(ns)
        measured["sum-search"][tag].append(
            sum(measured[name][tag][-1] for name in SEARCH)
        )
    reported = read(folder / "summary.json")
    check(reported["order"] == order, "supplementary order")
    for name, data in measured.items():
        result = reported["measures"][name]
        for tag in "AB":
            for v, ns in zip(data[tag], result["samples_ns"][tag], strict=True):
                close(v, ns)
            close(result["median_ns"][tag], median(data[tag]))
        x, y = map(median, [data["A"], data["B"]])
        close(result["ratios"]["A/B"], x / y)
        pair = result["pairs"]["A/B"]
        wins = 0
        deltas = {"AB": [], "BA": []}
        for i, (u, v) in enumerate(zip(data["A"], data["B"], strict=True)):
            wins += v < u
            block = order[2 * i : 2 * i + 2]
            deltas[block].append(u - v)
            r = pair["rounds"][i]
            check(r["group"] == block, r)
            close(r["delta_ns"], u - v)
            close(r["ratio"], u / v)
        check(pair["wins"] == wins, name)
        close(pair["median_delta_ns_first"], median(deltas["AB"]))
        close(pair["median_delta_ns_second"], median(deltas["BA"]))
        print(
            "After #441",
            name,
            [round(n / 1e6, 6) for n in (x, y)],
            "ms",
            round(100 * (1 - y / x), 3),
            "% lower,",
            wins,
            "of 4 blocks",
        )
    print("Verified 8 additional launches, 24 estimates and 240 raw samples.")


def check_hal(rows):
    path = ROOT / "checks" / "hal-diagnostic"
    result = read(path / "summary.json")
    refs = read(TIMING / "mac/builds.json")["refs"]["B"]
    check(
        result["base_revision"] == refs["revision"]
        and result["base_tree"] == refs["tree"],
        "diagnostic source",
    )
    check(
        set(result["diagnostic_files_sha256"]) == {"audit.rs", "shadow.patch"},
        "diagnostic file list",
    )
    for name, sha in result["diagnostic_files_sha256"].items():
        check(digest((ROOT / "scripts" / name).read_bytes()) == sha, name)
    events = (path / "events.log").read_bytes()
    counts = Counter(events.decode().splitlines())
    check(
        digest(events) == result["events_sha256"] and counts == result["counts"],
        "diagnostic log",
    )
    check(
        set(counts) == {"omitted-infeasible", "lower-infeasible", "cut-same"},
        dict(counts),
    )
    hal = [r for r in rows if r[6] == "hal"]
    check(
        len(hal) == result["rows"] == 5548 and result["exit"] == 0, "diagnostic results"
    )
    requests = "".join("\t".join(r[1:14]) + "\n" for r in hal)
    outputs = "".join("\t".join([r[1], r[20], *r[14:19]]) + "\n" for r in hal)
    check(digest(requests.encode()) == result["input_sha256"], "diagnostic requests")
    check(
        digest(outputs.encode()) == result["output_sha256"],
        "diagnostic outputs differ from B",
    )
    print("Separate HAL diagnostics on the original 5,548 HAL requests", dict(counts))


def check_records(output_dir, extra=False):
    root = ROOT / ("after-441/records" if extra else "records")
    builds = "AB" if extra else BUILDS
    manifest = read(root / "builds.json")
    receipts = read(root / "receipts.json")
    report = read(root / "summary.json")
    if output_dir:
        output_dir.mkdir(exist_ok=True, parents=True)
    check(not report["errors"] and not report["mismatches"], "comparison errors")
    check(
        digest((ROOT / "scripts/audit.rs").read_bytes()) == manifest["driver_sha256"],
        "comparison example",
    )
    if extra:
        timing = read(ROOT / "after-441/timings/manifest.json")
        expected_trees = timing["trees"]
        check(manifest["builds"]["A"]["revision"] == timing["main"], "new baseline")
    else:
        expected_trees = {
            t: b["tree"] for t, b in read(TIMING / "mac/builds.json")["refs"].items()
        }
        check(
            {t: meta["revision"] for t, meta in manifest["builds"].items()}
            == read(TIMING / "linux/builds.json")["sha"],
            "comparison revisions",
        )
    check(
        {tag: b["tree"] for tag, b in manifest["builds"].items()} == expected_trees,
        "comparison source trees",
    )
    check(set(manifest["builds"]) == set(builds), "build list")
    all_inputs = []
    full_rows = set()
    totals = Counter()
    for suite, (expected, sha) in OLD.items():
        rows = []
        for file in sorted((root / suite).glob("*.tsv")):
            with file.open() as stream:
                data = csv.reader(stream, delimiter="\t")
                header = next(data)
                check(
                    header[0] == "ordinal"
                    and header[13] == "ttft_limit_s"
                    and header[19:] == ["sha256_" + t for t in builds],
                    file,
                )
                rows.extend(data)
        rows.sort(key=lambda r: int(r[0]))
        check(len(rows) == len({r[1] for r in rows}) == expected, suite)
        fixture = bytearray()
        hashes = {t: hashlib.sha256() for t in builds}
        counters = Counter()
        for i, r in enumerate(rows, 1):
            check(len(r) == 19 + len(builds) and int(r[0]) == i, (suite, i))
            check(len(set(r[19:])) == 1 and len(bytes.fromhex(r[19])) == 32, (suite, i))
            check(r[14] in ("plan", "none") and r[6] in ("hal", "engine"), (suite, i))
            full_rows.add(tuple(r[1:14]))
            fixture.extend(("\t".join(r[1:14]) + "\n").encode())
            all_inputs.append(tuple(r[2:14]))
            counters["matched"] += 1
            counters[r[14]] += 1
            counters[r[6]] += 1
            counters["ties"] += int(r[18]) > 0
            counters["unpruned"] += r[12] == "0"
            for j, tag in enumerate(builds, 19):
                hashes[tag].update(("\t".join([r[1], r[j], *r[14:19]]) + "\n").encode())
        if not extra and suite == "original":
            check_hal(rows)
        record = report["suites"][suite]
        check(record["requested"] == expected, suite)
        check(digest(fixture) == sha == record["inputs_sha256"], suite)
        check(counters == Counter(record["counts"]) and record["byte_identical"], suite)
        for tag in builds:
            receipt = receipts[suite][tag]
            check(
                (receipt["tag"], receipt["suite"]) == (tag, suite), "receipt identity"
            )
            check(receipt["rows"] == expected and receipt["exit"] == 0, (suite, tag))
            check(
                receipt["binary_sha256"] == manifest["builds"][tag]["binary_sha256"],
                (suite, tag),
            )
            check(
                hashes[tag].hexdigest()
                == receipt["sha256"]
                == record["outputs_sha256"][tag],
                (suite, tag),
            )
        if output_dir:
            target = output_dir / f"paired-{suite}.tsv"
            if target.exists() and target.read_bytes() != fixture:
                raise ValueError(f"Refusing to replace {target}")
            target.write_bytes(fixture)
        totals.update(counters)
        print(suite, dict(counters))
    check(totals == Counter(report["counts"]), totals)
    check(len(full_rows) == 11516, "serialized request rows")
    check(len(all_inputs) == 17179 and len(set(all_inputs)) == 11480, "input counts")
    print(f"Verified {builds} on 17,179 requests (11,480 distinct argument rows).")


def check_gates(extra=False):
    checks = ROOT / ("after-441/checks" if extra else "checks")
    if extra:
        variants = ("A", "B")
        trees = read(ROOT / "after-441/timings/manifest.json")["trees"]
        for filename in ["headroom.log", "machines.log", "cache_records.log"]:
            check(
                (checks / "A" / filename).read_bytes()
                == (checks / "B" / filename).read_bytes(),
                filename,
            )
        cached = read(checks / "A/cache_records.log")
        check(
            cached == read(checks / "B/cache_records.log") and len(cached) == 36,
            "cache outputs",
        )
        check(
            all(r["calls"] == 3 and r["entries"] == [1, 0] for r in cached),
            "cache counts",
        )
        check(
            Counter(r["outcome"] for r in cached) == {"plan": 32, "none": 4},
            "cache outcomes",
        )
        check(
            len(
                {
                    (tuple(r["case"]), tuple(r["contexts"]), r["rebalanced"])
                    for r in cached
                }
            )
            == 36,
            "distinct cache cases",
        )
    else:
        variants = ("pr-tip", "main-merge")
        package = read(checks / "conditional.json")
        stats = (checks / "pr-tip/release-stats.log").read_text()
        check(
            stats.count("test result: ok. 6 passed; 0 failed;") == 4,
            "statistics checks",
        )
        check(
            all(
                f"PROPTEST_RNG_SEED={s} " in stats
                for s in [30211, 81317, 145982, 348725]
            ),
            "statistics seeds",
        )
        target = read(TIMING / "mac/builds.json")["refs"]["B"]["tree"]
        tip = read(checks / "pr-tip/summary.json")
        check(tip["source_tree"] == target, "PR tree differs from timed B")
    for variant in variants:
        path = checks / variant
        reports = read(path / "summary.json")
        commands = {
            r[1]: int(r[3])
            for r in csv.reader(
                (path / "commands.tsv").read_text().splitlines(), delimiter="\t"
            )
            if r[2] == "exit"
        }
        check(
            commands == reports["commands"]
            and all(code == 0 for code in commands.values()),
            (variant, "exit status"),
        )
        suites = re.findall(
            r"test result: ok\. (\d+) passed; (\d+) failed; (\d+) ignored;",
            (path / "rust.log").read_text(),
        )
        check(bool(suites), variant)
        passed, failed, ignored = [
            sum(map(int, values)) for values in zip(*suites, strict=True)
        ]
        check(
            failed == 0
            and reports["rust"] == {"passed": passed, "failed": 0, "ignored": ignored},
            variant,
        )
        py, skipped = map(
            int,
            re.search(
                r"(\d+) passed, (\d+) skipped in", (path / "python.log").read_text()
            ).groups(),
        )
        check(
            reports["pytest"] == {"passed": py, "failed": 0, "skipped": skipped},
            variant,
        )
        machines = re.findall(
            r"^machines/.+?: ok ", (path / "machines.log").read_text(), re.MULTILINE
        )
        check(len(machines) == reports["machines"], (variant, "machines"))
        if extra:
            attempts = [
                int(r[3])
                for r in csv.reader(
                    (path / "commands.tsv").read_text().splitlines(), delimiter="\t"
                )
                if r[1] == "cache_records" and r[2] == "exit"
            ]
            check(
                attempts
                == reports["cache_diagnostic_attempt_exits"]
                == ([1, 0] if variant == "B" else [0]),
                "cache probe attempts",
            )
            if variant == "B":
                check(
                    "ValueError: Expected both types of outcome"
                    in (path / "cache_probe_initial.log").read_text(),
                    "original probe",
                )
            check(reports["source_tree"] == trees[variant], "tested source tree")
            check(
                "3 passed in" in (path / "plan_cache.log").read_text(),
                "upstream cache tests",
            )
            print(
                "After #441",
                variant,
                "Rust",
                passed,
                "Python",
                py,
                "standard skips",
                skipped,
                "machines",
                len(machines),
            )
            continue
        sha = (path / "native.sha256").read_text().split()[0]
        check(
            sha == package[variant]["extension_sha256"]
            and sha in (path / "vendor.log").read_text(),
            (variant, "extension"),
        )
        check(reports["source_tree"] == package[variant]["tree"], variant)
        check(
            "23 passed in" in (path / "framework.log").read_text()
            and "7 passed in" in (path / "vendor.log").read_text(),
            (variant, "conditions"),
        )
        print(
            variant,
            "Rust",
            passed,
            "Python",
            py,
            "standard skips",
            skipped,
            "machines",
            len(machines),
            "supplementary suites 23/23 and 7/7",
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--timings-only", action="store_true")
    parser.add_argument(
        "--base-only",
        action="store_true",
        help="Check the comparison against #400 only",
    )
    parser.add_argument("--export-inputs", type=Path)
    args = parser.parse_args()
    check_inputs()
    for affinity in [None, 1, 2]:
        check_timings(affinity)
    print("Verified 54 invocations, 216 estimates and 7,020 raw samples.")
    if not args.base_only:
        supplemental_timings()
    if not args.timings_only:
        check_records(args.export_inputs)
        check_gates()
        if not args.base_only:
            check_records(None, extra=True)
            check_gates(extra=True)
