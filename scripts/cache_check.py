#!/usr/bin/env python3
"""Compare complete Python CostModel.plan outputs with the upstream cache on and off."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

from lamport import _core

# Calls use shipped files. Include both dense and sparse models and a configuration
# too small for its weights, so a repeated no-plan outcome is also exercised.
CASES = [
    ("llama-3.1-8b", "h100x8-nvlink", 8, "engine"),
    ("llama-3.1-8b", "sn40l-8", 8, "engine"),
    ("llama-3.1-405b", "sn40l-16", 16, "hal"),
    ("llama-3.1-405b", "h100x8-nvlink", 8, "hal"),
    ("qwen3-30b-a3b", "h100x8-nvlink", 8, "hal"),
    ("qwen3-30b-a3b", "sn40l-8", 8, "engine"),
    ("kimi-k2", "sn40l-16", 16, "hal"),
    ("kimi-k2", "h100x8-nvlink", 8, "hal"),
    ("llama-3.1-405b", "rtx4060-1", 1, "hal"),
]


def search(case, contexts, rebalanced):
    model, machine, devices, mode = case
    cm = _core.CostModel(f"models/{model}/config.json", f"machines/{machine}.yaml")
    return cm.plan(
        "{}",
        json.dumps({"contexts": contexts}),
        devices,
        [1, 2, 4],
        mode,
        uneven_pp=rebalanced,
    )


def main():
    if (
        Path(_core.__file__).resolve().parent
        != (Path.cwd() / "python/lamport").resolve()
    ):
        raise ValueError("Run inside the checkout with its own local extension")
    records = []
    for case in CASES:
        for contexts in ([512.0, 2048.0], [4096.0] * 8):
            for rebalanced in [False, True]:
                _core.clear_plan_cache()
                os.environ.pop("LAMPORT_PLAN_CACHE", None)
                first = search(case, contexts, rebalanced)
                second = search(case, contexts, rebalanced)
                entries = _core.clear_plan_cache()
                os.environ["LAMPORT_PLAN_CACHE"] = "0"
                direct = search(case, contexts, rebalanced)
                disabled = _core.clear_plan_cache()
                if (entries, disabled) != (1, 0) or first != second or first != direct:
                    raise ValueError((case, contexts, rebalanced, entries, disabled))
                raw = b"null" if first is None else first.encode()
                records.append(
                    {
                        "case": list(case),
                        "contexts": contexts,
                        "rebalanced": rebalanced,
                        "calls": 3,
                        "entries": [entries, disabled],
                        "outcome": "none" if first is None else "plan",
                        "bytes": len(raw),
                        "sha256": hashlib.sha256(raw).hexdigest(),
                    }
                )
    if {r["outcome"] for r in records} != {"none", "plan"}:
        raise ValueError("Expected both types of outcome")
    print(json.dumps(records, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
