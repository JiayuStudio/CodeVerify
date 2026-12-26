"""Recheck the submitted plans and witnesses against the frozen synthetic references.

No solver, remote model or client credentials are needed. Scores depend on the
submitted choice only. The two objectives are lexicographic, never a weighted sum.
"""

from collections import Counter
from fractions import Fraction
from math import ceil, floor


def allocation(x, answer, ref):
    if type(answer) is not dict:
        return "invalid"
    if answer.get("infeasible") is True:
        return "right" if ref.get("infeasible") else "false_infeasible"
    step = answer.get("assignment")
    jobs = x["jobs"]
    if not isinstance(step, dict) or set(step) != set(jobs):
        return "missing_job"
    for j, s in jobs.items():
        if not isinstance(step[j], str) or step[j] not in s:
            return "invalid_choice"
    costs = sum(s[step[j]]["cost"] for j, s in jobs.items())
    penalty = sum(s[step[j]]["penalty"] for j, s in jobs.items())
    for res, limits in x["resources"].items():
        use = sum(s[step[j]]["use"].get(res, 0) for j, s in jobs.items())
        if use < limits[0] or use > limits[1]:
            return "out_of_range"
    if any(step[i] == a and step[j] == b for i, a, j, b in x.get("exclude", [])):
        return "excluded"
    assert "cost" in ref and (costs, penalty) >= (ref["cost"], ref["penalty"])
    if (
        type(answer.get("cost")) != int
        or type(answer.get("penalty")) != int
        or answer.get("cost") != costs
        or answer.get("penalty") != penalty
    ):
        return "wrong_sum"
    if costs != ref["cost"]:
        return "higher_cost"
    if penalty != ref["penalty"]:
        return "higher_penalty"
    return "right"


def recount(spec, plan):
    if (
        type(plan) is not dict
        or set(plan) != {"assignment", "cost", "changes"}
        or type(plan.get("cost")) is not int
        or type(plan.get("changes")) is not int
    ):
        return None
    a = plan["assignment"]
    jobs = spec["jobs"]
    if (
        type(a) is not dict
        or set(a) != set(jobs)
        or any(type(k) is not str or k not in jobs[j] for j, k in a.items())
    ):
        return None
    if any(a[j] != spec["previous"][j] for j in spec.get("locked", [])):
        return None
    c = Counter()
    for v in a.values():
        chain = set()
        while v:
            if v in chain:
                raise ValueError("Cyclic quota tree")
            chain.add(v)
            c[v] += 1
            v = spec["slots"][v].get("parent")
    if any(not node["quota"][0] <= c[key] <= node["quota"][1] for key, node in spec["slots"].items()):
        return None
    actual = (
        sum(jobs[j][k] for j, k in a.items()),
        sum(k != a[j] for j, k in spec.get("previous", {}).items()),
    )
    if actual != (plan["cost"], plan["changes"]):
        return None
    return actual


def dispatch(spec, answer, ref):
    if answer == {"infeasible": True} and answer.get("infeasible") is True:
        return "right" if ref.get("infeasible") else "false_infeasible"
    if not isinstance(answer, dict):
        return "missing"
    actual = recount(spec, answer)
    if actual is None:
        return "invalid"
    assert not ref.get("infeasible"), "MILP contradicted by a valid solution"
    optimum = (ref["cost"], ref["changes"])
    if actual == optimum:
        return "right"
    assert (actual if spec["priority"] == "cost" else actual[::-1]) > (
        optimum if spec["priority"] == "cost" else optimum[::-1]
    )
    return "suboptimal"


def truevalue(t, n, z):
    # Written independently of the expression parser in the product.
    amount = t["p"] * n + t["fee"] * z
    amount += ceil(Fraction(t["k"] * n + 3 * z, t["box"])) * t["pack"]
    amount += min(t["ceiling"], max(0, n - t["offset"])) * t["surcharge"]
    u = t["a"] * n + t["b"] * z
    p = t["breakpoint"]
    ratio = Fraction(u, t["div"])
    kind = t["kind"]
    if kind == 0:
        active = u >= p
    elif kind == 1:
        active = floor(ratio) >= p
    elif kind == 2:
        active = max(u - t["shift"], 0) >= p
    elif kind == 3:
        active = ceil(ratio) >= p
    elif kind == 4:
        active = floor(ratio + Fraction(1, 2)) >= p
    elif kind == 5:
        active = t["window"] <= z <= t["window"] + 3 and u >= p
    elif kind == 6:
        active = abs(u - p) <= t["band"]
    else:
        active = (n + z) % t["period"] == p
    return amount + (t["amount"] if active else 0)


def violation(t, y, b):
    c = t["bound"]
    return ("min_change" in c and b - y < c["min_change"]) or (
        "max_change" in c and b - y > c["max_change"]
    )


def witness(ref, val):
    t = ref["params"]
    if val == "R":
        return "missed" if ref["witness"] else "right"
    if type(val) is not list or len(val) != 4 or any(type(x) is not int for x in val):
        return "format"
    x, z, y, v = val
    if not 0 <= x <= t["top"] - t["step"] or not 0 <= z <= t["zones"]:
        return "out_of_domain"
    if truevalue(t, x, z) != y or truevalue(t, x + t["step"], z) != v:
        return "wrong_values"
    if not violation(t, y, v):
        return "not_a_witness"
    assert ref["witness"]
    return "right"


def values(p, n, z):
    f, d, a, c, h, fee, x, rate, _shift, low, high, tag = p
    base = n * rate + z * 3
    if not low <= z <= high:
        return base, base
    if f == 0:
        old = -(-n // d) * fee + z
        new = old + (fee if tag and n % d == 0 else 0)
    if f == 1:
        old = base - (fee if (a <= n < a + h) else 0)
        new = old + (fee if tag and n == a else 0)
    if f == 2:
        old = base - min(h, max(0, n - a)) * fee
        new = old + (fee if tag and n == a + h else 0)
    if f == 3:
        v = (n - a) * rate - (d // 2)
        amount, remainder = divmod(abs(v), d)
        old = z + (1 if v >= 0 else -1) * (amount + (2 * remainder >= d))
        new = old + int(tag and v < 0 and remainder * 2 == d)
    if f == 4:
        batches, left = divmod(n + x, d)
        old = z + left * fee + batches * rate
        new = old + (rate - d * fee if tag and left == d - 1 else 0)
    if f == 5:
        old = z + fee * ((n * (c * d + x) + a) // d)
        new = old + (fee if tag and (x * n + a) % d == d - 1 else 0)
    return old, new


def migration(ref, answer):
    if answer == "E":
        return "right" if ref["witness"] is None else "false_approval"
    if answer == "R":
        return "pending"
    if type(answer) is not list or len(answer) != 4 or not all(type(v) is int for v in answer):
        return "missing"
    n, z, old, new = answer
    if not (1 <= n <= 80000000 and 0 <= z <= 99999):
        return "out_of_range"
    if old == new or (old, new) != values(ref["params"], n, z):
        return "not_replayable"
    assert ref["witness"] is not None
    return "right"
