#!/usr/bin/env python3
"""One-shot macOS comparison: primary A/B plus optional B/C incremental comparison."""

from __future__ import annotations

import argparse
import json
import os
import statistics
import subprocess
import tempfile
import time
from pathlib import Path

from linux_bench import command, digest, save, snap
from mac_bench import estimate

# The six triplets contain each permutation once, and the whole sequence
# reads the same in reverse. Each variant occurs twice in each position.
# ABC / BCA / CAB / BAC / ACB / CBA
ORDERS = {2: "ABBABAAB", 3: "ABCBCACABBACACBCBA"}


def read(path):
    return json.loads(path.read_text())


def prepare(args):
    repo = args.repo.resolve()
    root = args.root.resolve()
    root.mkdir(parents=True, exist_ok=False)
    out = root / "measurements"
    out.mkdir()
    variants = dict(zip("ABC"[: len(args.refs)], args.refs, strict=True))
    order = (
        "ABCCBACABBAC" if args.short and len(variants) == 3 else ORDERS[len(variants)]
    )
    meta = {
        "order": order,
        "refs": {},
        "builds": {},
        "rustc": command(["rustc", "-vV"]),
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
            key: os.environ.get(key)
            for key in (
                "RUSTFLAGS",
                "RUSTUP_TOOLCHAIN",
                "CARGO_BUILD_JOBS",
                "CMAKE_BUILD_PARALLEL_LEVEL",
                "LIBCLANG_PATH",
            )
        },
    }
    base = None
    for tag, ref in variants.items():
        revision = command(["git", "-C", str(repo), "rev-parse", ref])
        tree = command(["git", "-C", str(repo), "rev-parse", revision + "^{tree}"])
        meta["refs"][tag] = {"revision": revision, "tree": tree}
        build = root / f"target-{tag}"
        source = root / tag
        build.mkdir()
        source.mkdir()
        with tempfile.TemporaryFile() as archive:
            subprocess.run(
                ["git", "-C", repo, "archive", "--format=tar", revision],
                stdout=archive,
                check=True,
            )
            archive.seek(0)
            subprocess.run(["tar", "-xf", "-", "-C", source], stdin=archive, check=True)
        inputs = snap(source)
        save(out / f"inputs-{tag}.json", inputs)
        if base is None:
            base = inputs
        change = sorted(
            f for f in set(base) | set(inputs) if base.get(f) != inputs.get(f)
        )
        if not all(f.startswith("crates/lamport-core/src/cost/") for f in change):
            raise ValueError(
                f"Unexpected fixture, test, schema or dependency change: {change}"
            )
        print("Compiling", tag, revision, change, flush=True)
        cmd = [
            "cargo",
            "bench",
            "-p",
            "lamport-core",
            "--no-run",
            "--locked",
            "--message-format=json-render-diagnostics",
        ]
        with (out / f"build-{tag}.log").open("w") as log:
            process = subprocess.run(
                cmd,
                check=True,
                cwd=source,
                env=dict(os.environ, CARGO_TARGET_DIR=str(build)),
                stdout=subprocess.PIPE,
                stderr=log,
                text=True,
            )
        binaries = {}
        for line in process.stdout.splitlines():
            artifact = json.loads(line)
            if artifact.get("reason") != "compiler-artifact" or not artifact.get(
                "executable"
            ):
                continue
            name = artifact["target"]["name"]
            if name in ("search", "step"):
                exe = Path(artifact["executable"]).resolve()
                if artifact["fresh"] or not exe.is_relative_to(build):
                    raise ValueError(f"Expected clean {name} binary.")
                binaries[name] = {
                    "path": str(exe.relative_to(root)),
                    "sha256": digest(exe),
                }
        if set(binaries) != {"search", "step"}:
            raise ValueError(binaries)
        if inputs != snap(source):
            raise ValueError(f"Source changed on build {tag}")
        meta["builds"][tag] = {"changed": change, "binaries": binaries, "command": cmd}
    save(out / "manifest.json", meta)


def run(root):
    root = root.resolve()
    out = root / "measurements"
    meta = read(out / "manifest.json")
    for tag in meta["builds"]:
        if snap(root / tag) != read(out / f"inputs-{tag}.json"):
            raise ValueError(f"Source changed for {tag}")
    for i, tag in enumerate(meta["order"], 1):
        name = f"{i:02d}-{tag}"
        home = out / f"{name}-criterion"
        home.mkdir()
        env = dict(
            os.environ,
            CARGO_TARGET_DIR=str(root / f"target-{tag}"),
            CRITERION_HOME=str(home),
        )
        args = ["cargo", "bench", "-p", "lamport-core"]
        print(name, " ".join(args), flush=True)
        start = time.monotonic()
        log = out / f"{name}.txt"
        with log.open("w") as f:
            subprocess.run(
                args,
                cwd=root / tag,
                env=env,
                stdout=f,
                stderr=subprocess.STDOUT,
                check=True,
            )
        if "Compiling lamport-core" in log.read_text():
            raise RuntimeError("Unexpected compilation during timing")
        for binary in meta["builds"][tag]["binaries"].values():
            if digest(root / binary["path"]) != binary["sha256"]:
                raise RuntimeError("Benchmark binary changed")
        points = estimate(home)
        save(
            out / f"{name}.json",
            {
                "variant": tag,
                "command": args,
                "points": points,
                "elapsed_s": time.monotonic() - start,
            },
        )
        print({k: round(v["ns"], 2) for k, v in points.items()}, flush=True)
    summary(root)


def summary(root):
    out = root.resolve() / "measurements"
    meta = read(out / "manifest.json")
    order = meta["order"]
    records = [read(out / f"{i:02d}-{tag}.json") for i, tag in enumerate(order, 1)]
    if any(r["variant"] != tag for r, tag in zip(records, order, strict=True)):
        raise ValueError(order)
    tags = sorted(set(order))
    times = {}
    for name in [*records[0]["points"], "sum-search"]:

        def measure(record, key=name):
            if key == "sum-search":
                return sum(
                    v["ns"]
                    for k, v in record["points"].items()
                    if k.startswith("search/")
                )
            return record["points"][key]["ns"]

        samples = {
            tag: [measure(r) for r in records if r["variant"] == tag] for tag in tags
        }
        med = {tag: statistics.median(v) for tag, v in samples.items()}
        ratios = {
            a + "/" + b: med[a] / med[b]
            for a, b in [("A", "B"), ("B", "C"), ("A", "C")]
            if b in med
        }
        pairs = {}
        for pair in ratios:
            a, b = pair.split("/")
            groups = [order[i : i + len(tags)] for i in range(0, len(order), len(tags))]
            before = []
            after = []
            runs = []
            for index, group in enumerate(groups):
                if sorted(group) != tags:
                    raise RuntimeError(
                        f"Expected each build once per group, got {group}"
                    )
                x, y = samples[a][index], samples[b][index]
                (before if group.index(a) < group.index(b) else after).append(x - y)
                runs.append({"group": group, "delta_ns": x - y, "ratio": x / y})
            pairs[pair] = {
                "rounds": runs,
                "wins": sum(t["delta_ns"] > 0 for t in runs),
                "median_delta_ns_first": statistics.median(before),
                "median_delta_ns_second": statistics.median(after),
            }
        times[name] = {
            "samples_ns": samples,
            "median_ns": med,
            "ratios": ratios,
            "pairs": pairs,
        }
        print(name, med, ratios)
    save(out / "summary.json", {"order": order, "measures": times})


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    s = p.add_subparsers(dest="op", required=True)
    q = s.add_parser("prepare")
    q.add_argument("repo", type=Path)
    q.add_argument("root", type=Path)
    q.add_argument("refs", nargs="+")
    q.add_argument(
        "--short",
        action="store_true",
        help="Use the predeclared four-triplet schedule if agreed before measuring.",
    )
    for name in ("run", "summary"):
        s.add_parser(name).add_argument("root", type=Path)
    opt = p.parse_args()
    if opt.op == "prepare":
        prepare(opt)
    elif opt.op == "run":
        run(opt.root)
    else:
        summary(opt.root)
