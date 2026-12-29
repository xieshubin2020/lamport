#!/usr/bin/env python3
"""Supplementary Mac comparison after #441 merged. Use a fresh directory."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import subprocess
import tempfile
from pathlib import Path

from linux_variants import NAMES, command, digest, save, snap
from mac_bench import estimate
from mac_variants import summary

MAIN = "332297ae82a11eb10b1499893ad4f6b5b676a628"
TIP = "2397343f43d4df89c96967cc95fb3e60a09e4db1"
TREES = {
    "A": "f43954b8e39051b4686b932fe7c064702ee1864e",
    "B": "f340b0bde02cf73fd0a26227e5ad693c795b95a4",
}
ORDER = "ABBABAAB"
MEASURE = ["cargo", "bench", "-p", "lamport-core", "--bench", "search"]
BUILD = MEASURE + ["--locked", "--no-run", "--message-format=json-render-diagnostics"]
CHANGES = [
    "crates/lamport-core/src/cost/placement.rs",
    "crates/lamport-core/src/cost/stats.rs",
    "docs/design/cost-model.md",
]


def now():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def info():
    return {
        "mac": command(["sw_vers"]),
        "cpu": command(
            ["sysctl", "machdep.cpu.brand_string", "hw.activecpu", "hw.memsize"]
        ),
        "rustc": command(["rustc", "-vV"]),
        "cargo": command(["cargo", "--version"]),
        "cmake": command(["cmake", "--version"]).splitlines()[0],
        "nice": int(command(["ps", "-o", "ni=", "-p", str(os.getpid())])),
        "flags": {
            key: os.environ.get(key)
            for key in [
                "RUSTFLAGS",
                "RUSTUP_TOOLCHAIN",
                "CARGO_BUILD_JOBS",
                "CMAKE_BUILD_PARALLEL_LEVEL",
                "RAYON_NUM_THREADS",
                "RUST_TEST_THREADS",
            ]
        },
    }


def snapshot():
    return {
        "timestamp_utc": now(),
        "load_average": os.getloadavg(),
        "pressure": int(
            command(["sysctl", "-n", "kern.memorystatus_vm_pressure_level"])
        ),
    }


def build(repo, root):
    git = ["git", "-C", str(repo)]
    if command(git + ["rev-parse", MAIN + "^{tree}"]) != TREES["A"]:
        raise ValueError("Upstream tree")
    if command(git + ["merge-tree", "--write-tree", MAIN, TIP]) != TREES["B"]:
        raise ValueError("Merge result")
    if (
        command(git + ["diff", "--name-only", TREES["A"], TREES["B"]]).splitlines()
        != CHANGES
    ):
        raise ValueError("Unexpected changes")
    md = root / "measurements"
    md.mkdir(parents=True)
    meta = {
        "order": ORDER,
        "trees": TREES,
        "main": MAIN,
        "tip": TIP,
        "info": info(),
        "builds": {},
    }
    for tag, tree in TREES.items():
        dst = root / tag
        target = root / ("target-" + tag)
        dst.mkdir()
        target.mkdir()
        with tempfile.TemporaryFile() as src:
            subprocess.run(
                git + ["archive", "--format=tar", tree], stdout=src, check=True
            )
            src.seek(0)
            subprocess.run(["tar", "-xf", "-", "-C", dst], stdin=src, check=True)
        inputs = snap(dst)
        save(md / f"inputs-{tag}.json", inputs)
        if tag == "A":
            first = inputs
        elif (
            sorted(
                k for k in inputs.keys() | first.keys() if inputs.get(k) != first.get(k)
            )
            != CHANGES[:2]
        ):
            raise ValueError("Inputs changed")
        print(now(), "Building", tag, tree, flush=True)
        with (root / f"build-{tag}.log").open("w") as log:
            proc = subprocess.run(
                BUILD,
                cwd=dst,
                env=dict(os.environ, CARGO_TARGET_DIR=str(target)),
                stdout=subprocess.PIPE,
                stderr=log,
                text=True,
                check=True,
            )
        artifacts = [json.loads(line) for line in proc.stdout.splitlines()]
        [artifact] = [
            a
            for a in artifacts
            if a["reason"] == "compiler-artifact"
            and a["target"]["name"] == "search"
            and a.get("executable")
        ]
        binary = Path(artifact["executable"]).resolve()
        if (
            artifact["fresh"]
            or not binary.is_relative_to(target)
            or inputs != snap(dst)
        ):
            raise ValueError("Expected an isolated, freshly built benchmark")
        meta["builds"][tag] = {
            "binary": str(binary.relative_to(root)),
            "sha256": digest(binary),
            "command": BUILD,
        }
        print(now(), "Ready", tag, meta["builds"][tag]["sha256"], flush=True)
    save(md / "manifest.json", meta)


def run(root):
    md = root / "measurements"
    meta = json.loads((md / "manifest.json").read_text())
    if meta["info"] != info() or meta["order"] != ORDER:
        raise ValueError("Environment or order changed")
    for tag in TREES:
        if json.loads((md / f"inputs-{tag}.json").read_text()) != snap(root / tag):
            raise ValueError("Source or inputs changed")
    for i, tag in enumerate(ORDER, 1):
        key = f"{i:02d}-{tag}"
        output = md / f"{key}-criterion"
        output.mkdir()
        executable = meta["builds"][tag]
        if digest(root / executable["binary"]) != executable["sha256"]:
            raise ValueError("Changed executable")
        env = dict(
            os.environ,
            CARGO_TARGET_DIR=str(root / ("target-" + tag)),
            CRITERION_HOME=str(output),
        )
        print(now(), key, " ".join(MEASURE), flush=True)
        before = snapshot()
        with (md / f"{key}.txt").open("x") as log:
            subprocess.run(
                MEASURE,
                cwd=root / tag,
                env=env,
                stdout=log,
                stderr=subprocess.STDOUT,
                check=True,
            )
        after = snapshot()
        if (
            "Compiling " in (md / f"{key}.txt").read_text()
            or digest(root / executable["binary"]) != executable["sha256"]
        ):
            raise ValueError("Unexpected build")
        points = estimate(output, full=False)
        if set(points) != set(NAMES):
            raise ValueError(points)
        save(
            md / f"{key}.json",
            {
                "variant": tag,
                "command": MEASURE,
                "points": points,
                "before": before,
                "after": after,
                "binary_sha256": executable["sha256"],
            },
        )
        print(now(), key, {k: v["ns"] for k, v in points.items()}, flush=True)
    summary(root)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="op", required=True)
    build_parser = sub.add_parser("prepare")
    build_parser.add_argument("repo", type=Path)
    build_parser.add_argument("root", type=Path)
    sub.add_parser("run").add_argument("root", type=Path)
    opt = parser.parse_args()
    os.environ.update(CARGO_BUILD_JOBS="1", CMAKE_BUILD_PARALLEL_LEVEL="1")
    if opt.op == "prepare":
        build(opt.repo.resolve(), opt.root.resolve())
    else:
        run(opt.root.resolve())
