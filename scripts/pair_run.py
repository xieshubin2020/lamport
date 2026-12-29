#!/usr/bin/env python3
"""Build and run a paired, exact-output comparison from the two frozen #438 suites."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from records import SPECS, comparison, decode, requests, sha

HERE = Path(__file__).resolve().parent
AUDIT = "f4e151b022cc8e018512e088a0be09e6fa1c68fbe611479eb0e65b78e0994f77"


def out(args, **kw):
    return subprocess.check_output([str(s) for s in args], text=True, **kw).strip()


def put(path, obj):
    path.write_text(json.dumps(obj, indent=2, sort_keys=True) + "\n")


def validate(cases):
    if sha((HERE / "audit.rs").read_bytes()) != AUDIT:
        raise ValueError("Use the original #438 comparison example.")
    for name, _, n, h in SPECS:
        b = requests(cases, name)
        if len(b.splitlines()) != n or sha(b) != h:
            raise ValueError(f"Wrong input fixture: {name}")


def prepare(args):
    repo = args.repo.resolve()
    run = args.run.resolve()
    cases = args.cases.resolve()
    validate(cases)
    run.mkdir(parents=True, exist_ok=False)
    info = {
        "rust": out(["rustc", "-vV"]),
        "cargo": out(["cargo", "-V"]),
        "driver_sha256": AUDIT,
        "builds": {},
    }
    variants = {"A": args.a, "B": args.b}
    if args.extra:
        variants["C"] = args.extra
    for tag, revision in variants.items():
        source = run / f"src-{tag}"
        target = run / f"target-{tag}"
        source.mkdir()
        target.mkdir()
        tree = out(["git", "-C", repo, "rev-parse", revision + "^{tree}"])
        checked = out(["git", "-C", repo, "rev-parse", revision])
        with tempfile.TemporaryFile() as tar:
            subprocess.run(
                ["git", "-C", repo, "archive", "--format=tar", checked],
                stdout=tar,
                check=True,
            )
            tar.seek(0)
            subprocess.run(["tar", "-xf", "-", "-C", source], stdin=tar, check=True)
        dest = source / "crates/lamport-core/examples/audit.rs"
        dest.parent.mkdir(exist_ok=True)
        if dest.exists():
            raise FileExistsError(dest)
        shutil.copyfile(HERE / "audit.rs", dest)
        env = dict(os.environ, CARGO_TARGET_DIR=str(target), CARGO_INCREMENTAL="0")
        env.setdefault("CARGO_BUILD_JOBS", "1")
        env.setdefault("CMAKE_BUILD_PARALLEL_LEVEL", "1")
        cmd = [
            "cargo",
            "build",
            "-p",
            "lamport-core",
            "--example",
            "audit",
            "--release",
            "--locked",
            "--message-format=json-render-diagnostics",
        ]
        print("Build", tag, checked, "tree", tree, flush=True)
        with (run / f"build-{tag}.log").open("w") as log:
            process = subprocess.run(
                cmd,
                cwd=source,
                env=env,
                text=True,
                check=True,
                stdout=subprocess.PIPE,
                stderr=log,
            )
        artifacts = [json.loads(s) for s in process.stdout.splitlines()]
        fresh = [
            m
            for m in artifacts
            if m.get("reason") == "compiler-artifact"
            and m["target"]["name"] in {"lamport_core", "audit"}
        ]
        if not fresh or any(m.get("fresh") for m in fresh):
            raise RuntimeError("Expected newly compiled code in an empty target")
        [exe] = [
            Path(m["executable"])
            for m in fresh
            if m.get("executable") and m["target"]["name"] == "audit"
        ]
        if not exe.resolve().is_relative_to(target):
            raise ValueError(exe)
        shutil.copy2(exe, run / f"audit-{tag}")
        info["builds"][tag] = {
            "revision": checked,
            "tree": tree,
            "cmd": cmd,
            "binary_sha256": sha(exe.read_bytes()),
        }
    put(run / "builds.json", info)


def execute(args):
    run = args.run.resolve()
    cases = args.cases.resolve()
    validate(cases)
    meta = json.loads((run / "builds.json").read_text())
    variants = args.variants or sorted(meta["builds"])
    if len(set(variants)) != len(variants) or not set(variants) <= set(meta["builds"]):
        raise ValueError(f"Choose distinct builds from {sorted(meta['builds'])}")
    selected = args.suites or [x[0] for x in SPECS]
    for name, _, _, _ in SPECS:
        if name not in selected:
            continue
        rows = requests(cases, name).decode().splitlines()
        fields = [r.split("\t") for r in rows]
        for tag in variants:
            exe = run / f"audit-{tag}"
            if sha(exe.read_bytes()) != meta["builds"][tag]["binary_sha256"]:
                raise ValueError(f"Binary changed: {exe}")
            source = run / f"src-{tag}"
            destination = run / f"{tag}-{name}.tsv"
            receipt = destination.with_suffix(".receipt.json")
            running = destination.with_suffix(".active.json")
            if destination.exists():
                decode(destination, fields)
                record = json.loads(receipt.read_text())
                if not (
                    record.get("tag") == tag
                    and record.get("suite") == name
                    and record.get("exit") == 0
                    and record.get("rows") == len(rows)
                    and record.get("sha256") == sha(destination.read_bytes())
                    and record.get("binary_sha256")
                    == meta["builds"][tag]["binary_sha256"]
                ):
                    raise ValueError(f"Cannot verify earlier output {destination}")
                continue
            partial = destination.with_suffix(".partial")
            with (
                (cases / f"paired-{name}.tsv").open("rb") as data,
                partial.open("xb") as sink,
                (run / f"{tag}-{name}.err").open("wb") as errors,
            ):
                proc = subprocess.Popen(
                    [exe], cwd=source, stdin=data, stdout=sink, stderr=errors
                )
                print("Run", tag, name, "pid", proc.pid, file=sys.stderr, flush=True)
                put(
                    running,
                    {"pid": proc.pid, "exe": str(exe), "tag": tag, "suite": name},
                )
                code = proc.wait()
            if code:
                raise RuntimeError(f"{tag}/{name} exit {code}")
            decode(partial, fields)
            partial.rename(destination)
            put(
                receipt,
                {
                    "tag": tag,
                    "suite": name,
                    "exit": code,
                    "rows": len(rows),
                    "sha256": sha(destination.read_bytes()),
                    "binary_sha256": meta["builds"][tag]["binary_sha256"],
                },
            )
            running.unlink(missing_ok=True)
    if len(variants) >= 2:
        comparison(cases, run, variants, selected)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="op", required=True)
    p = sub.add_parser("prepare")
    p.add_argument("repo", type=Path)
    p.add_argument("a")
    p.add_argument("b")
    p.add_argument("--extra")
    p.add_argument("cases", type=Path)
    p.add_argument("run", type=Path)
    q = sub.add_parser("run")
    q.add_argument("cases", type=Path)
    q.add_argument("run", type=Path)
    q.add_argument("--variants", nargs="+")
    q.add_argument("--suites", nargs="+", choices=[s[0] for s in SPECS])
    options = parser.parse_args()
    if options.op == "prepare":
        prepare(options)
    else:
        execute(options)
