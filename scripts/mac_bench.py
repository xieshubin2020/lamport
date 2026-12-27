#!/usr/bin/env python3
"""Measure unmodified git archives with cargo bench -p lamport-core on macOS.
Create A and B under OUT using git archive before calling prepare.
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import subprocess
import time
from pathlib import Path

from linux_bench import command, digest, save, snap


def compile_pair(o):
    root = o.root.resolve()
    out = root / "measurements"
    out.mkdir()
    ids = {"A": o.base_sha, "B": o.head_sha}
    inputs = {t: snap(root / t) for t in "AB"}
    changes = sorted(
        x
        for x in set(inputs["A"]) | set(inputs["B"])
        if inputs["A"].get(x) != inputs["B"].get(x)
    )
    assert changes and all(
        x.startswith("crates/lamport-core/src/cost/") for x in changes
    ), changes
    meta = {
        "changes": changes,
        "ids": ids,
        "rust": command(["rustc", "-vV"]),
        "cargo": command(["cargo", "--version"]),
        "mac": command(["sw_vers"]),
        "cpu": command(
            [
                "sysctl",
                "machdep.cpu.brand_string",
                "hw.activecpu",
                "hw.memsize",
                "hw.perflevel0.logicalcpu",
                "hw.perflevel1.logicalcpu",
            ]
        ),
        "cmake": command(["cmake", "--version"]).splitlines()[0],
        "environment": {
            k: os.getenv(k)
            for k in [
                "RUSTUP_TOOLCHAIN",
                "LIBCLANG_PATH",
                "CARGO_BUILD_JOBS",
                "CMAKE_BUILD_PARALLEL_LEVEL",
                "RUSTFLAGS",
            ]
        },
        "binary": {},
    }
    for t in "AB":
        save(out / f"inputs-{t}.json", inputs[t])
        target = root / f"target-{t}"
        target.mkdir()
        env = dict(os.environ, CARGO_TARGET_DIR=str(target))
        args = [
            "cargo",
            "bench",
            "-p",
            "lamport-core",
            "--no-run",
            "--locked",
            "--message-format=json-render-diagnostics",
        ]
        print("Compiling", t, ids[t], flush=True)
        with (out / f"build-{t}.txt").open("w") as log:
            p = subprocess.run(
                args,
                check=True,
                cwd=root / t,
                env=env,
                stdout=subprocess.PIPE,
                stderr=log,
                text=True,
            )
        binaries = {}
        for line in p.stdout.splitlines():
            obj = json.loads(line)
            if (
                obj.get("reason") == "compiler-artifact"
                and obj["target"]["name"] in ("search", "step")
                and obj.get("executable")
            ):
                exe = Path(obj["executable"]).resolve()
                assert exe.is_relative_to(target) and not obj["fresh"], exe
                binaries[obj["target"]["name"]] = {
                    "path": str(exe.relative_to(root)),
                    "sha256": digest(exe),
                }
        assert set(binaries) == {"search", "step"}
        meta["binary"][t] = binaries
        assert snap(root / t) == inputs[t]
    save(out / "manifest.json", meta)


def estimate(criterion, full=True):
    points = {}
    for path in sorted(criterion.glob("*/new/benchmark.json")):
        name = json.loads(path.read_text())["full_id"]
        estim = json.loads((path.parent / "estimates.json").read_text())
        stats = estim["slope"] or estim["mean"]
        sample = json.loads((path.parent / "sample.json").read_text())
        n = len(sample["times"])
        assert n in [10, 100]
        assert (name.startswith("search/") and n == 10) or (
            name.startswith("step/") and n == 100
        )
        points[name] = {
            "ns": stats["point_estimate"],
            "ci": stats["confidence_interval"],
            "n": n,
            "median_ns": estim["median"]["point_estimate"],
            "mode": sample["sampling_mode"],
        }
    if full:
        assert len(points) == 6, points
    return points


def run(o):
    root = o.root.resolve()
    out = root / "measurements"
    meta = json.loads((out / "manifest.json").read_text())
    for t in "AB":
        assert snap(root / t) == json.loads((out / f"inputs-{t}.json").read_text())
    for i, t in enumerate(o.order, 1):
        target = root / f"target-{t}"
        label = f"{i:02d}-{t}"
        criterion = out / f"{label}-criterion"
        criterion.mkdir()
        env = dict(
            os.environ, CARGO_TARGET_DIR=str(target), CRITERION_HOME=str(criterion)
        )
        args = ["cargo", "bench", "-p", "lamport-core"]
        print(label, " ".join(args), flush=True)
        start = time.monotonic()
        log = out / f"{label}.txt"
        with log.open("w") as f:
            p = subprocess.Popen(
                args, cwd=root / t, env=env, stdout=f, stderr=subprocess.STDOUT
            )
            _, status, r = os.wait4(p.pid, 0)
            p.returncode = os.waitstatus_to_exitcode(status)
        assert p.returncode == 0, log
        assert "Compiling lamport-core" not in log.read_text(), log
        assert all(
            digest(root / b["path"]) == b["sha256"] for b in meta["binary"][t].values()
        )
        points = estimate(criterion)
        rec = {
            "variant": t,
            "command": args,
            "points": points,
            "elapsed_s": time.monotonic() - start,
            "user_s": r.ru_utime,
            "system_s": r.ru_stime,
            "cargo_maxrss_bytes": r.ru_maxrss,
        }
        save(out / f"{label}.json", rec)
        print({k: round(v["ns"], 2) for k, v in points.items()}, flush=True)
    summary(root)


def summary(root):
    out = root / "measurements"
    records = [json.loads(p.read_text()) for p in sorted(out.glob("[0-9][0-9]-?.json"))]
    assert records
    rows = {}
    for key in [*records[0]["points"], "sum-search"]:

        def read(rec, key=key):
            if key == "sum-search":
                return sum(
                    m["ns"] for k, m in rec["points"].items() if k.startswith("search/")
                )
            return rec["points"][key]["ns"]

        values = {
            tag: [read(r) for r in records if r["variant"] == tag] for tag in "AB"
        }
        med = {k: statistics.median(v) for k, v in values.items()}
        rows[key] = {
            "samples_ns": values,
            "median_ns": med,
            "ratio_A_over_B": med["A"] / med["B"],
        }
        print(key, med, f"speedup {med['A'] / med['B']:.4f}", flush=True)
    save(
        out / "summary.json",
        {"order": "".join(r["variant"] for r in records), "measures": rows},
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(required=True, dest="cmd")
    p = sub.add_parser("prepare")
    p.add_argument("root", type=Path)
    p.add_argument("base_sha")
    p.add_argument("head_sha")
    q = sub.add_parser("run")
    q.add_argument("root", type=Path)
    q.add_argument("--order", default="ABBABAAB")
    r = sub.add_parser("summary")
    r.add_argument("root", type=Path)
    opts = parser.parse_args()
    if opts.cmd == "prepare":
        compile_pair(opts)
    elif opts.cmd == "run":
        run(opts)
    elif opts.cmd == "summary":
        summary(opts.root)
