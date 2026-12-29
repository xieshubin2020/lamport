#!/usr/bin/env python3
"""Check both HAL shortcuts with separate auxiliary solves in an untimed build."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import tempfile
from collections import Counter
from pathlib import Path

from records import SPECS, decode, requests, sha

HERE = Path(__file__).resolve().parent
REV = "d52254f3934297e2e32be22f6b576d7e222cfcbf"
TREE = "fdadff12e1042ad6920c6417e0cf899b28416531"
DRIVER = "f4e151b022cc8e018512e088a0be09e6fa1c68fbe611479eb0e65b78e0994f77"
PATCH = "5070bea7b91630fc1d5170b03db23179bf673f6e8453e03161420034bc03ed4a"


def command(*args):
    return subprocess.check_output(args, text=True).strip()


def run(repo, inputs, destination):
    files = {"audit.rs": DRIVER, "shadow.patch": PATCH}
    for name, expected in files.items():
        if sha((HERE / name).read_bytes()) != expected:
            raise ValueError(name)
    if command("git", "-C", repo, "rev-parse", REV + "^{tree}") != TREE:
        raise ValueError("Expected the measured candidate tree")
    label, _, count, expected = SPECS[0]
    original = requests(inputs, label)
    if sha(original) != expected or len(original.splitlines()) != count:
        raise ValueError("Expected the frozen original inputs")
    rows = [r for r in original.splitlines() if r.split(b"\t")[5] == b"hal"]
    if len(rows) != 5548:
        raise ValueError(len(rows))
    body = b"".join(r + b"\n" for r in rows)
    destination.mkdir(parents=True)
    source = destination / "source"
    target = destination / "target"
    source.mkdir()
    target.mkdir()
    (destination / "requests.tsv").write_bytes(body)
    with tempfile.TemporaryFile() as tar:
        subprocess.run(
            ["git", "-C", repo, "archive", "--format=tar", REV], stdout=tar, check=True
        )
        tar.seek(0)
        subprocess.run(["tar", "-xf", "-", "-C", source], stdin=tar, check=True)
    subprocess.run(
        ["git", "apply", "--no-index", HERE / "shadow.patch"], cwd=source, check=True
    )
    driver = source / "crates/lamport-core/examples/audit.rs"
    driver.parent.mkdir(exist_ok=True)
    if driver.exists():
        raise FileExistsError(driver)
    shutil.copyfile(HERE / "audit.rs", driver)
    env = dict(
        os.environ,
        CARGO_BUILD_JOBS="1",
        CMAKE_BUILD_PARALLEL_LEVEL="1",
        CARGO_TARGET_DIR=str(target),
        CARGO_INCREMENTAL="0",
    )
    env.pop("DUMP_RESULTS", None)
    build = [
        "cargo",
        "build",
        "--locked",
        "--release",
        "-p",
        "lamport-core",
        "--example",
        "audit",
    ]
    subprocess.run(build, cwd=source, env=env, check=True)
    binary = target / "release/examples/audit"
    fingerprint = sha(binary.read_bytes())
    outputs = destination / "outputs.tsv"
    events = destination / "events.log"
    print("Checking", len(rows), "requests with independent LP solves.", flush=True)
    with outputs.open("xb") as sink, events.open("xb") as errors:
        proc = subprocess.run(
            [binary],
            cwd=source,
            env=env,
            input=body,
            stdout=sink,
            stderr=errors,
            check=True,
        )
    if sha(binary.read_bytes()) != fingerprint:
        raise ValueError("Changed executable")
    raw, results = decode(outputs, [r.decode().split("\t") for r in rows])
    if any(r[2] == "error" for r in results):
        raise ValueError("Solver error")
    counts = Counter(events.read_text().splitlines())
    if set(counts) != {"omitted-infeasible", "lower-infeasible", "cut-same"}:
        raise ValueError(counts)
    report = {
        "base_revision": REV,
        "base_tree": TREE,
        "diagnostic_files_sha256": files,
        "build": build,
        "cargo": command("cargo", "-V"),
        "rustc": command("rustc", "-vV"),
        "binary_sha256": fingerprint,
        "input_sha256": sha(body),
        "output_sha256": sha(raw),
        "events_sha256": sha(events.read_bytes()),
        "counts": counts,
        "rows": len(rows),
        "exit": proc.returncode,
    }
    payload = json.dumps(report, indent=2, sort_keys=True) + "\n"
    (destination / "summary.json").write_text(payload)
    print(payload, end="")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("repo", type=Path)
    p.add_argument("inputs", type=Path)
    p.add_argument("destination", type=Path)
    args = p.parse_args()
    run(args.repo.resolve(), args.inputs.resolve(), args.destination.resolve())
