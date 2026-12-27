"""Run inside one prepared checkout to inspect the two Engine symmetry examples in issue 420."""

import json
from pathlib import Path

import numpy as np
from lamport import _core
from lamport.reference import layers, machine
from lamport.reference.costmodel import CostModel, Plan, State
from lamport.reference.placement import solve

name = "llama-3.1-8b"
config = Path("models") / name / "config.json"
device = Path("machines/sn40l-16.yaml")
reference = CostModel(
    layers.from_config(name, json.loads(config.read_text())), machine.load(device)
)
native = _core.CostModel(str(config), str(device))
plan = Plan(tp=16)


def mixed(placements):
    return sorted(
        int(layer) for layer, classes in placements.items() if len(classes["kv"]) > 1
    )


for ctx in (4096, 4132):
    workload = State(contexts=np.asarray([float(ctx)]))
    expected = solve(reference, plan, workload, "engine")
    actual = json.loads(native.place(plan.to_json(), workload.to_json(), "engine"))
    left = {str(i): row["kv"] for i, row in expected.plan.layer_placement.items()}
    right = {str(i): row["kv"] for i, row in actual["plan"]["layer_placement"].items()}
    assert set(left) == set(right)
    different = sorted(int(i) for i, v in left.items() if v.keys() != right[i].keys())
    print(
        json.dumps(
            {
                "context": ctx,
                "rust": mixed(actual["plan"]["layer_placement"]),
                "reference": mixed(expected.plan.layer_placement),
                "different_tier_keys": different,
                "rust_tpot_s": actual["step"]["tpot"],
                "reference_tpot_s": expected.step.tpot,
            },
            sort_keys=True,
        )
    )
