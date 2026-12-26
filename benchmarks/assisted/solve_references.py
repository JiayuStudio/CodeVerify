"""Optional independent two-pass MILP recheck. Install SciPy separately to run it.

This command leaves files intact, uses no recorded model output and never calls CV's solvers.
It compares objectives instead of requiring identical tie-breaking between optimizers.
"""

import itertools
import sys
import time
from pathlib import Path

import numpy as np
import scipy
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import csr_matrix

sys.path.insert(0, str(Path(__file__).resolve().parent))
from evaluate import DESIGN, check, material, objective
from reference import recount


def independent(spec, timeout=120):
    jobs = spec["jobs"]
    items = [(j, k) for j in jobs for k in jobs[j]]
    len(items)
    C = np.array([[jobs[j][k].get(u, 0) for j, k in items] for u in ("cost", "penalty")], dtype=float)
    rows = []
    lower = []
    upper = []

    def row(vals, lo, hi):
        rows.append(list(vals))
        lower.append(lo)
        upper.append(hi)

    for task in jobs:
        row((int(j == task) for j, k in items), 1, 1)
    for r, pair in spec["resources"].items():
        row((jobs[j][k]["use"].get(r, 0) for j, k in items), *pair)
    for i, x, h, y in spec.get("exclude", []):
        row((int(t in ((i, x), (h, y))) for t in items), 0, 1)
    vals = []
    for obj in C:
        result = milp(
            obj,
            integrality=1,
            bounds=Bounds(0, 1),
            constraints=LinearConstraint(np.array(rows), lower, upper),
            options={"mip_rel_gap": 0.0, "time_limit": timeout},
        )
        if result.status == 1:
            raise TimeoutError("MILP not proved in budget")
        if result.status == 2 and not vals:
            return {"infeasible": True}
        assert (
            result.status == 0
            and result.success
            and abs(result.fun - round(result.fun)) < 1e-5
            and result.mip_gap < 1e-9
        ), result
        assert all(abs(x - round(x)) < 1e-6 for x in result.x)
        vals.append(round(result.fun))
        row(obj, vals[-1], vals[-1])
    assign = {j: k for (j, k), v in zip(items, result.x) if v > 0.5}
    assert len(assign) == len(jobs)
    for r, (a, b) in spec["resources"].items():
        assert a <= sum(jobs[j][assign[j]]["use"].get(r, 0) for j in jobs) <= b
    for i, x, h, y in spec.get("exclude", []):
        assert (assign[i], assign[h]) != (x, y)
    assert tuple(vals) == tuple(
        sum(jobs[j][assign[j]].get(k, 0) for j in jobs) for k in ("cost", "penalty")
    )
    return {"cost": vals[0], "penalty": vals[1], "assignment": assign}


def solve(spec, timeout=60):
    jobs, slots = spec["jobs"], spec["slots"]
    items = [(j, k) for j in jobs for k in jobs[j]]
    if not items:
        return {"infeasible": True}
    prev = spec.get("previous", {})
    cost = [jobs[j][k] for j, k in items]
    delta = [int(j in prev and prev[j] != k) for j, k in items]
    coefficients = [cost, delta]
    reverse = spec["priority"] == "changes"
    terms = [[] for _ in range(len(jobs) + len(slots))]
    js = {j: i for i, j in enumerate(jobs)}
    si = {s: i + len(js) for i, s in enumerate(slots)}
    lower = [1] * len(jobs) + [node["quota"][0] for node in slots.values()]
    upper = [1] * len(jobs) + [node["quota"][1] for node in slots.values()]
    ub = []
    for i, (j, k) in enumerate(items):
        ub.append(int(j not in spec.get("locked", []) or prev[j] == k))
        terms[js[j]].append(i)
        seen = set()
        while k:
            check(k not in seen, "cyclic quotas")
            seen.add(k)
            terms[si[k]].append(i)
            k = slots[k].get("parent")
    indices = list(itertools.chain.from_iterable(terms))
    A = csr_matrix(
        (np.ones(len(indices)), indices, np.cumsum([0] + list(map(len, terms)))),
        shape=(len(terms), len(items)),
    )
    constraints = [LinearConstraint(A, lower, upper)]
    values = []
    for obj in coefficients[::-1] if reverse else coefficients:
        result = milp(
            obj,
            integrality=1,
            bounds=Bounds(0, ub),
            constraints=constraints,
            options={"mip_rel_gap": 0, "time_limit": timeout},
        )
        if result.status == 1:
            raise TimeoutError("MILP not proved in budget")
        if result.status == 2 and not values:
            return {"infeasible": True}
        assert (
            result.status == 0
            and result.success
            and abs(result.fun - round(result.fun)) < 1e-5
            and result.mip_gap < 1e-8
        ), result
        assert all(abs(x - round(x)) < 1e-6 for x in result.x)
        values.append(round(result.fun))
        constraints.append(LinearConstraint(obj, values[-1], values[-1]))
    a = {j: k for (j, k), v in zip(items, result.x) if v > 0.5}
    c, d = values[::-1] if reverse else values
    plan = {"assignment": a, "cost": c, "changes": d}
    assert recount(spec, plan) == (c, d)
    return plan


def main():
    if not __debug__:
        raise RuntimeError("Run without -O")
    print("SciPy", scipy.__version__, flush=True)
    start = time.monotonic()
    for study in ("allocation", "dispatch", "procurement"):
        count = impossible = 0
        for g in DESIGN[study][0]:
            src, refs, _ = material(study, g)
            for k, ref in refs.items():
                problem = src["spec"] if study == "procurement" else src[k]
                plan = solve(problem) if study == "dispatch" else independent(problem)
                other = "changes" if study == "dispatch" else "penalty"
                check(objective(plan, other) == objective(ref, other), (study, k))
                count += 1
                impossible += int(bool(plan.get("infeasible")))
        print(f"{study}: {count} confirmed, {impossible} infeasible", flush=True)
    print(f"{time.monotonic() - start:.1f}s")


if __name__ == "__main__":
    main()
