"""The Criterion estimate reader used by the Mac driver."""

import json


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
