#!/usr/bin/env python3
"""Compare two or three unmodified git archives on Linux using the upstream search binary.
prepare BASE HEAD OUT BASE_SHA HEAD_SHA [--extra PATH SHA] [--short]
run OUT [--cpus 1,2]
summary OUT
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import shutil
import statistics
import subprocess
import time
from pathlib import Path

NAMES = (
    "search/dense-405b-h100x64",
    "search/dense-405b-sn40l-64",
    "search/moe-1t-h100x1024",
)
LINE = re.compile(r"^test (search/\S+) \.\.\. bench:\s*([\d,]+) ns/iter", re.MULTILINE)


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def command(args, **kw):
    return subprocess.check_output(args, text=True, **kw).strip()


def snap(root):
    paths = [root / "Cargo.toml", root / "Cargo.lock"]
    for rel in ["crates", "models", "machines", "golden"]:
        paths.extend(
            p
            for p in (root / rel).rglob("*")
            if p.is_file() and ".serena" not in p.parts
        )
    return {p.relative_to(root).as_posix(): digest(p) for p in sorted(paths)}


def save(p, data):
    p.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")


def check_affinity(out, n):
    cpus = ",".join(map(str, range(n)))
    prefix = ["taskset", "-c", cpus]
    val = command(prefix + [str(out / "parallelism")])
    if val != str(n):
        raise RuntimeError(f"Rust saw {val} CPUs under taskset {cpus}, expected {n}")
    return prefix


def prepare(o):
    out = o.out.resolve()
    out.mkdir(exist_ok=True, parents=True)
    if (out / "manifest.json").exists():
        raise RuntimeError("use a fresh directory for each pair")
    roots = {"A": o.base.resolve(), "B": o.head.resolve()}
    sha = {"A": o.base_sha, "B": o.head_sha}
    if o.extra:
        roots["C"] = Path(o.extra[0]).resolve()
        sha["C"] = o.extra[1]
    order = (
        ("ABCCBACABBAC" if o.short else "ABCBCACABBACACBCBA") if o.extra else "ABBABAAB"
    )
    snaps = {tag: snap(root) for tag, root in roots.items()}
    differing = {}
    for tag in roots:
        if tag == "A":
            continue
        changes = sorted(
            p
            for p in snaps["A"].keys() | snaps[tag].keys()
            if snaps["A"].get(p) != snaps[tag].get(p)
        )
        if not changes or not all(
            p.startswith("crates/lamport-core/src/cost/") for p in changes
        ):
            raise RuntimeError(f"unexpected source delta {changes}")
        differing[tag] = changes
    print("Source delta", differing, flush=True)
    source = (
        'fn main(){println!("{}",std::thread::available_parallelism().unwrap().get());}'
    )
    subprocess.run(
        ["rustc", "--edition", "2024", "-", "-o", str(out / "parallelism")],
        input=source,
        text=True,
        check=True,
    )
    for n in [1, 2]:
        check_affinity(out, n)
    meta = {
        "os": platform.system(),
        "arch": platform.machine(),
        "kernel": platform.release(),
        "cpu": command(["lscpu"]),
        "rust": command(["rustc", "-vV"]),
        "cargo": command(["cargo", "-V"]),
        "cmake": command(["cmake", "--version"]).splitlines()[0],
        "changes": differing,
        "sha": sha,
        "order": order,
        "measurement": "GNU time around taskset and the executable",
        "builds": {},
    }
    cmd = [
        "cargo",
        "bench",
        "-p",
        "lamport-core",
        "--bench",
        "search",
        "--locked",
        "--no-run",
        "--message-format=json-render-diagnostics",
    ]
    for tag, root in roots.items():
        target = out / f"target-{tag}"
        target.mkdir(exist_ok=False)
        save(out / f"inputs-{tag}.json", snaps[tag])
        env = os.environ.copy()
        env.update(CARGO_TARGET_DIR=str(target), CARGO_INCREMENTAL="0")
        env.setdefault("CARGO_BUILD_JOBS", "2")
        env.setdefault("CMAKE_BUILD_PARALLEL_LEVEL", "2")
        print(tag, meta["sha"][tag], " ".join(cmd), flush=True)
        with (out / f"build-{tag}.txt").open("w") as log:
            p = subprocess.run(
                cmd,
                check=False,
                cwd=root,
                text=True,
                env=env,
                stdout=subprocess.PIPE,
                stderr=log,
            )
        p.check_returncode()
        artifacts = []
        for line in p.stdout.splitlines():
            obj = json.loads(line)
            if (
                obj.get("reason") == "compiler-artifact"
                and obj["target"]["name"] == "search"
                and obj.get("executable")
            ):
                assert not obj["fresh"], "unexpected reused binary"
                artifacts.append(Path(obj["executable"]))
        [exe] = artifacts
        exe = exe.resolve()
        assert exe.is_relative_to(target), "wrong target directory"
        shutil.copy2(exe, out / f"search-{tag}")
        assert snaps[tag] == snap(root)
        meta["builds"][tag] = {
            "root": str(root),
            "sha256": digest(exe),
            "command": cmd,
            "flags": {
                k: env.get(k)
                for k in [
                    "CARGO_BUILD_JOBS",
                    "CMAKE_BUILD_PARALLEL_LEVEL",
                    "CARGO_INCREMENTAL",
                    "RUSTFLAGS",
                ]
            },
        }
    save(out / "manifest.json", meta)
    print("Prepared", out, flush=True)


def run(o):
    out = o.out.resolve()
    meta = json.loads((out / "manifest.json").read_text())
    order = meta["order"]
    if order not in ("ABBABAAB", "ABCCBACABBAC", "ABCBCACABBACACBCBA") or set(
        order
    ) != set(meta["builds"]):
        raise RuntimeError("Unexpected order")
    if not Path("/usr/bin/time").is_file():
        raise RuntimeError("GNU time required at /usr/bin/time")
    for tag, b in meta["builds"].items():
        assert digest(out / f"search-{tag}") == b["sha256"]
        assert snap(Path(b["root"])) == json.loads(
            (out / f"inputs-{tag}.json").read_text()
        )
    counts = [int(x) for x in o.cpus.split(",")]
    assert counts and set(counts) <= {1, 2}
    for n in counts:
        prefix = check_affinity(out, n)
        directory = out / f"cpu-{n}"
        directory.mkdir(exist_ok=False)
        for i, tag in enumerate(order, 1):
            path = directory / f"{i:02d}-{tag}"
            cmd = prefix + [
                str(out / f"search-{tag}"),
                "--bench",
                "--output-format",
                "bencher",
            ]
            print(n, i, tag, " ".join(cmd), flush=True)
            env = dict(os.environ, CRITERION_HOME=str(path) + "-criterion")
            start = time.monotonic()
            timing = path.with_suffix(".usage")
            cmdline = ["/usr/bin/time", "-o", str(timing), "-f", "%M %U %S", *cmd]
            env.update(LC_ALL="C")
            with path.with_suffix(".txt").open("w") as log:
                subprocess.run(
                    cmdline,
                    check=True,
                    cwd=meta["builds"][tag]["root"],
                    stdout=log,
                    stderr=subprocess.STDOUT,
                    env=env,
                )
            rss, user, system = timing.read_text().split()
            times = {
                k: int(v.replace(",", ""))
                for k, v in LINE.findall(path.with_suffix(".txt").read_text())
            }
            assert set(times) == set(NAMES), times
            rec = {
                "variant": tag,
                "cpus": n,
                "command": cmd,
                "ns": times,
                "elapsed_s": time.monotonic() - start,
                "user_s": float(user),
                "system_s": float(system),
                "max_rss_kib": int(rss),
            }
            save(path.with_suffix(".json"), rec)
            print(times, "peak KiB", rss, flush=True)
    summary(out)


def summary(out):
    result = {}
    meta = json.loads((out / "manifest.json").read_text())
    tags = sorted(meta["builds"])
    for d in sorted(out.glob("cpu-*")):
        data = [json.loads(p.read_text()) for p in sorted(d.glob("*.json"))]
        order = "".join(x["variant"] for x in data)
        if order != meta["order"]:
            print("Incomplete series", d, order)
            continue
        rows = {}
        for key in (*NAMES, "sum", "max_rss_kib", "cpu_s"):

            def read(record, key=key):
                if key == "sum":
                    return sum(record["ns"].values())
                if key == "max_rss_kib":
                    return record[key]
                if key == "cpu_s":
                    return record["user_s"] + record["system_s"]
                return record["ns"][key]

            values = {
                tag: [read(r) for r in data if r["variant"] == tag] for tag in tags
            }
            med = {k: statistics.median(v) for k, v in values.items()}
            ratios = {
                a + "/" + b: med[a] / med[b]
                for a, b in [("A", "B"), ("B", "C"), ("A", "C")]
                if b in med
            }
            pairs = {}
            for pair in ratios:
                a, b = pair.split("/")
                groups = [
                    order[i : i + len(tags)] for i in range(0, len(order), len(tags))
                ]
                before = []
                after = []
                obs = []
                for i, group in enumerate(groups):
                    if sorted(group) != tags:
                        raise ValueError(group)
                    x, y = values[a][i], values[b][i]
                    (before if group.index(a) < group.index(b) else after).append(x - y)
                    obs.append({"group": group, "delta": x - y, "ratio": x / y})
                pairs[pair] = {
                    "rounds": obs,
                    "wins": sum(t["delta"] > 0 for t in obs),
                    "median_delta_first": statistics.median(before),
                    "median_delta_second": statistics.median(after),
                }
            rows[key] = {
                "samples": values,
                "median": med,
                "ratios": ratios,
                "pairs": pairs,
            }
            print(d.name, key, med, ratios)
        result[d.name] = {
            "order": "".join(x["variant"] for x in data),
            "measures": rows,
        }
    save(out / "summary.json", result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(required=True, dest="action")
    p = sub.add_parser("prepare")
    for name in ["base", "head", "out"]:
        p.add_argument(name, type=Path)
    p.add_argument("base_sha")
    p.add_argument("head_sha")
    p.add_argument("--extra", nargs=2, metavar=("PATH", "SHA"))
    p.add_argument("--short", action="store_true")
    q = sub.add_parser("run")
    q.add_argument("out", type=Path)
    q.add_argument("--cpus", default="1,2")
    r = sub.add_parser("summary")
    r.add_argument("out", type=Path)
    o = parser.parse_args()
    if o.action == "prepare":
        prepare(o)
    elif o.action == "run":
        run(o)
    elif o.action == "summary":
        summary(o.out.resolve())
