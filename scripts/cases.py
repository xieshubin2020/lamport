"""Run from the repository root to produce a fixed sequence of requests on stdin for audit.rs."""

import random
from pathlib import Path

models = sorted(x.parent.name for x in Path("models").glob("*/config.json"))
machines = sorted(x.stem for x in Path("machines").glob("*.yaml"))
cases = []


def emit(key, *fields):
    cases.append("\t".join([key, *map(str, fields)]))


for mode in ("hal", "engine"):
    for key, model, machine, scale, fmt, batch in [
        ("dense-h100", "llama-3.1-405b", "h100x8-nvlink", 8, "bf16", 64),
        ("dense-sn40l", "llama-3.1-405b", "sn40l-16", 4, "bf16", 64),
        ("moe-h100", "kimi-k2", "h100x8-nvlink", 128, "fp8", 256),
    ]:
        emit(
            f"{mode}-scale-{key}",
            model,
            machine,
            scale,
            fmt,
            mode,
            "rebalance",
            batch,
            4096,
            0,
            0.1,
            1,
            0,
        )
    for partition, limit in [("rebalance", 0), ("even", 0), ("rebalance", 0.5)]:
        grid = "ttft" if limit else partition
        for model in models:
            for machine in machines:
                emit(
                    f"{mode}-{grid}-{model}@{machine}",
                    model,
                    machine,
                    1,
                    "bf16",
                    mode,
                    partition,
                    8,
                    4096,
                    0,
                    0.1,
                    1,
                    limit,
                )

    for model in [
        "llama-3.2-1b",
        "qwen3-0.6b-base",
        "gemma-3-1b",
        "llama-3.1-8b",
        "gemma-3-4b",
        "qwen3-30b-a3b",
    ]:
        for machine in [
            "h100x8-nvlink",
            "sn40l-8",
            "corsair-2card-bridged",
            "rtx4090x4",
        ]:
            emit(
                f"{mode}-exact-{model}@{machine}",
                model,
                machine,
                1,
                "bf16",
                mode,
                "exact",
                4,
                2048,
                2,
                0.1,
                1,
                0,
            )

    rng = random.Random(238591)
    for i in range(256):
        emit(
            f"{mode}-sample-{i:03}",
            rng.choice(models),
            rng.choice(machines),
            1,
            rng.choice(["bf16", "fp8"]),
            mode,
            rng.choice(["rebalance", "even"]),
            rng.choice([1, 2, 4, 8, 16, 32, 64, 128]),
            rng.randint(1, 16384),
            rng.choice([1, 2, 4]),
            rng.choice([0, 1e-8, 0.1, 0.5]),
            rng.randrange(2),
            rng.choice([0, 0.05, 2.5]),
        )

print("\n".join(cases))
