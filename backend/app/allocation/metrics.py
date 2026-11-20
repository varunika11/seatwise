"""Summary numbers for one allocation, as a JSON-safe dict."""


def compute_metrics(assignment, distances_km, capacities, runtime_ms=None):
    assigned_km = [float(d) for j, d in zip(assignment, distances_km) if j is not None]

    load = [0] * len(capacities)
    for j in assignment:
        if j is not None:
            load[int(j)] += 1

    return {
        "assigned": len(assigned_km),
        "unassigned": len(assignment) - len(assigned_km),
        "total_km": float(sum(assigned_km)),
        "avg_km": float(sum(assigned_km) / len(assigned_km)) if assigned_km else None,
        "max_km": float(max(assigned_km)) if assigned_km else None,
        "per_center_load": [
            {"center_index": j, "assigned": load[j], "capacity": int(cap)}
            for j, cap in enumerate(capacities)
        ],
        "runtime_ms": None if runtime_ms is None else float(runtime_ms),
    }
