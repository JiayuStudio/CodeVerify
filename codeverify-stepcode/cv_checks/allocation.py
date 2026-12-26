"""Bounded exact multi-choice allocation. Integer bounds only. Never commits a plan."""

from itertools import combinations, islice
from math import isqrt
from typing import NamedTuple

from .audit_core import integer, mapping, need, seq, shape

SCALE = 4096
BUDGETS = {"check": (0, 0), "standard": (48, 96000), "deep": (220, 2400000)}
MAX_ID = 48


def label(x):
    need(type(x) is str and 0 < len(x) <= MAX_ID and x.strip() == x and x.isprintable(), "请检查编号")
    return x


def validate(spec):
    shape(spec, "kind resources jobs", "exclude description")
    ranges = mapping(spec["resources"])
    jobs = mapping(spec["jobs"])
    need(len(ranges) <= 40 and len(jobs) <= 40, "最多40项资源和40个任务")
    desc = spec.get("description", "")
    need(type(desc) is str and len(desc) <= 4096, "业务说明过长")
    for key, bounds in ranges.items():
        label(key)
        lo, hi = seq(bounds, 2, 2)
        integer(hi, integer(lo, 0, 10**12), 10**12)
    count = 0
    for job, offers in jobs.items():
        label(job)
        need(len(mapping(offers)) <= 16, "单个任务最多16个选择")
        count += len(offers)
        for code, option in offers.items():
            label(code)
            shape(option, "cost use", "penalty")
            integer(option["cost"], -(10**12), 10**12)
            integer(option.get("penalty", 0), 0, 10**12)
            use = mapping(option["use"], allow_empty=True)
            need(use.keys() <= ranges.keys(), "选项使用了未登记的资源")
            for value in use.values():
                integer(value, 0, 10**12)
    need(count <= 240, "最多240个选项")
    exclude = seq(spec.get("exclude", []), 0, 48)
    need(len(ranges) + len(exclude) <= 64, "资源与互斥约束合计最多64项")
    seen = set()
    for row in exclude:
        j, a, k, b = map(label, seq(row, 4, 4))
        need(j != k and a in jobs.get(j, {}) and b in jobs.get(k, {}), "互斥条目引用无效")
        key = tuple(sorted(((j, a), (k, b))))
        need(key not in seen, "互斥条目重复")
        seen.add(key)


def account(spec, assignment):
    """Read the original table afresh. No scalar objective or transformed constraints here."""
    jobs = spec["jobs"]
    need(type(assignment) is dict and assignment.keys() == jobs.keys(), "每项任务恰选一次，不能缺项或增项")
    cost = penalty = 0
    resources = dict.fromkeys(spec["resources"], 0)
    for job, options in jobs.items():
        offer = options.get(label(assignment[job]))
        need(offer is not None, "提交了不存在的选项")
        cost += offer["cost"]
        penalty += offer.get("penalty", 0)
        for k, v in offer["use"].items():
            resources[k] += v
    errors = []
    for k, (lo, hi) in spec["resources"].items():
        if not lo <= resources[k] <= hi:
            errors.append(dict(resource=k, actual=resources[k], allowed=[lo, hi]))
    for j, a, k, b in spec.get("exclude", []):
        if assignment[j] == a and assignment[k] == b:
            errors.append(dict(exclusion=[j, a, k, b]))
    return dict(cost=cost, penalty=penalty, usage=resources, violations=errors)


def examine(spec, value):
    if type(value) is dict and value.get("infeasible") is True and len(value) == 1:
        return dict(claim="infeasible", errors=[])
    try:
        shape(value, "assignment cost", "penalty")
        detail = account(spec, value["assignment"])
    except ValueError as exc:
        return dict(claim="invalid", errors=[str(exc)])
    errors = list(detail["violations"])
    for key in ("cost", "penalty"):
        reported = value.get(key, 0)
        if type(reported) is not int or reported != detail[key]:
            errors.append(dict(recompute=key, expected=detail[key]))
    return dict(
        claim="plan",
        feasible=not detail["violations"],
        cost=detail["cost"],
        penalty=detail["penalty"],
        errors=errors[:6],
        error_count=len(errors),
    )


class Offer(NamedTuple):
    value: int
    code: str
    uses: tuple


def encode(spec):
    # One unit of cost must outweigh even the maximum total secondary penalty.
    jobs = spec["jobs"]
    weight = 1 + sum(max(o.get("penalty", 0) for o in offers.values()) for offers in jobs.values())
    keys = sorted(spec["resources"])
    pairs = [((j, a), (k, b)) for j, a, k, b in spec.get("exclude", [])]
    low = [spec["resources"][k][0] for k in keys] + [0] * len(pairs)
    high = [spec["resources"][k][1] for k in keys] + [1] * len(pairs)
    table = {}
    for j, options in sorted(jobs.items()):
        offers = []
        for a, o in options.items():
            uses = [o["use"].get(k, 0) for k in keys] + [int((j, a) in p) for p in pairs]
            offers.append(Offer(o["cost"] * weight + o.get("penalty", 0), a, tuple(uses)))
        table[j] = sorted(offers)
    return table, weight, low, high


def reduce_options(table, low, high):
    """Filter only choices whose attainable intervals cannot intersect a bound."""
    while True:
        lows = {k: list(map(min, zip(*(o.uses for o in options)))) for k, options in table.items()}
        highs = {k: list(map(max, zip(*(o.uses for o in options)))) for k, options in table.items()}
        lo = list(map(sum, zip(*lows.values())))
        hi = list(map(sum, zip(*highs.values())))
        changed = False
        for k, offers in table.items():
            left = [a - b + c for a, b, c in zip(low, hi, highs[k])]
            right = [a - b + c for a, b, c in zip(high, lo, lows[k])]
            kept = []
            for o in offers:
                if not all(a <= v <= b for a, v, b in zip(left, o.uses, right)):
                    continue
                # A cheaper choice dominates only if it cannot hurt *either* bound.
                if any(
                    all(v == w or (v <= w and l == 0) for v, w, l in zip(x.uses, o.uses, low)) for x in kept
                ):
                    continue
                kept.append(o)
            if not kept:
                return False
            changed |= len(kept) != len(offers)
            table[k] = kept
        if not changed:
            return True


def dot(x, y):
    return sum(a * b for a, b in zip(x, y))


def solution(value, choice, weight):
    cost, penalty = divmod(value, weight)
    return dict(assignment=dict(sorted(choice.items())), cost=cost, penalty=penalty)


def ceil_scaled(value):
    return -((-value) // SCALE)


def projections(branches, low, high, deep):
    """Lower bounds for simultaneous resource targets in the unfinished suffix.

    For each projected resource include all allowed final totals. Work backwards
    one complete job at a time. Never consult a partially built layer. Dropping
    other dimensions is a relaxation, even if different projections disagree.
    """
    n = len(branches)
    layers = [[] for _ in range(n)]
    fixed = [i for i, (a, b) in enumerate(zip(low, high)) if 0 < a == b]
    tight = [i for i, (a, b) in enumerate(zip(low, high)) if 0 < a < b <= a + 2]
    available = fixed + tight
    if n < 6 or not available:
        return layers, 0
    views = []
    if len(fixed) >= 4:
        views.append(fixed[:9])
    for offset in range(0, min(12, len(available)), 3):
        view = available[offset : offset + 3]
        if view not in views:
            views.append(view)
    # Encoded resource totals use exact integer arithmetic. The affine form
    # allows incremental transitions without materializing a tuple per cell.
    cells = 160000 if deep else 32000
    spent = 0
    for view in views:
        step = [0] * len(low)
        weight = 1
        prev = {0: 0}
        for k in view:
            step[k] = weight
            prev = {state + t * weight: 0 for state in prev for t in range(low[k], high[k] + 1)}
            weight *= 1 + max(high[k], sum(max(o.uses[k] for _, o in rows) for _, _, rows in branches))
        cap = max(2500, cells // len(views))
        terms = [(k, step[k]) for k in view]
        for i in range(n - 1, -1, -1):
            offers = branches[i][2]
            offsets = {}
            for costs, option in offers:
                shift = dot(step, option.uses)
                offsets[shift] = min(costs[0], offsets.get(shift, costs[0]))
            if len(prev) * len(offsets) > cap * 5:
                break
            current = {}
            for shift, cost in offsets.items():
                for key, price in prev.items():
                    value = key - shift
                    if value >= 0 and (value not in current or price + cost < current[value]):
                        current[value] = price + cost
                if len(current) > cap:
                    break
            if len(current) > cap:
                break
            cap -= len(current)
            spent += len(current)
            layers[i].append((terms, current))
            prev = current
    return layers, spent


def capacity_witness(spec):
    """Prove a resource shortfall even with every job free to use its own best option."""
    resources = spec["resources"]
    subsets = (r for length in range(1, 5) for r in combinations(sorted(resources), length))
    for group in islice(subsets, 480):
        required = sum(resources[r][0] for r in group)
        allowed = sum(resources[r][1] for r in group)
        lower = upper = 0
        for job in spec["jobs"].values():
            sums = [sum(offer["use"].get(r, 0) for r in group) for offer in job.values()]
            lower += min(sums)
            upper += max(sums)
        if required > upper or lower > allowed:
            return dict(
                resources=list(group),
                attainable_bounds=[lower, upper],
                required_bounds=[required, allowed],
                gap=max(required - upper, lower - allowed),
            )
    return None


def solve(spec, seeds=(), budget="standard", *, max_tests=None):
    """Minimize (cost, penalty) lexicographically, or explicitly report a search cutoff."""
    rounds, limit = BUDGETS[budget]
    table, weight, low, high = encode(spec)
    dimensions = len(low)
    # Cap both the tree and its widest inner loops. No wall clock or platform dependence.
    limit = min(limit, 32000000 // dimensions)
    if max_tests is not None:
        limit = min(limit, max_tests)
    best = choice = None
    stats = dict(tested=0, dual_iterations=0, pruned=0, cached=0, test_limit=limit, objective_weight=weight)
    for plan in seeds:
        a = account(spec, plan)
        if not a["violations"]:
            value = a["cost"] * weight + a["penalty"]
            if best is None or value < best:
                best, choice = value, plan

    def finish(state):
        need(state != "infeasible" or choice is None, "可行方案与无解判断冲突")
        result = dict(state=state, work=stats)
        if choice is not None:
            candidate = solution(best, choice, weight)
            a = account(spec, choice)
            if a["violations"] or (a["cost"], a["penalty"]) != (candidate["cost"], candidate["penalty"]):
                raise ValueError("方案回读不一致，暂停使用")
            result.update(proposal=candidate, usage=a["usage"])
        elif state == "infeasible":
            result["proposal"] = {"infeasible": True}
            reason = capacity_witness(spec)
            if reason:
                result["shortage"] = reason
                stats["proof"] = "resource_bounds"
        return result

    if not rounds:
        return finish("unchecked")
    n = len(table)
    before = sum(map(len, table.values()))
    if not reduce_options(table, low, high):
        stats["proof"] = "filter"
        return finish("infeasible")
    stats["eliminated"] = before - sum(map(len, table.values()))
    # Signed Lagrange multipliers give valid lower bounds even if subgradient search stalls.
    # Positive price uses an upper limit, negative price uses a lower limit.
    zeros = (0,) * dimensions
    price = zeros
    span = max(1, sum(items[-1].value - items[0].value for items in table.values()) // n)
    dual = {}
    for turn in range(rounds):
        if price in dual:
            break
        stats["dual_iterations"] += 1
        offset = sum(p * (b if p >= 0 else a) for p, a, b in zip(price, low, high))
        plan, sums, value, lower = {}, [0] * dimensions, 0, -offset
        for job, offers in table.items():
            estimate, o = min((w.value * SCALE + dot(w.uses, price), w) for w in offers)
            lower += estimate
            value += o.value
            plan[job] = o.code
            for k, v in enumerate(o.uses):
                sums[k] += v
        dual[price] = lower
        if all(a <= v <= b for a, v, b in zip(low, sums, high)) and (best is None or value < best):
            best, choice = value, plan
        if best is not None and ceil_scaled(lower) >= best:
            stats.update(root_lower_bound=ceil_scaled(lower), proof="dual", prices=list(price), scale=SCALE)
            return finish("optimal")
        # The step size is heuristic only, never used to conclude correctness.
        grad = [
            v - (b if p > 0 else a if p < 0 else min(b, max(a, v)))
            for p, a, b, v in zip(price, low, high, sums)
        ]
        norm = max(1, dot(grad, grad))
        step = max(1, span * SCALE // (isqrt(norm * (turn + 1)) + 1))
        if best is not None:
            step = min(step, max(1, (best * SCALE - lower) * 3 // (2 * norm)))
        price = tuple(
            (max(0, p + step * g) if p > 0 else min(0, p + step * g) if p < 0 else step * g)
            for p, g in zip(price, grad)
        )
    ranked = sorted(dual, key=dual.get, reverse=True)
    p = ranked[0]
    stats["root_lower_bound"] = ceil_scaled(dual[p])
    if best is not None and stats["root_lower_bound"] >= best:
        stats.update(proof="dual", prices=list(p), scale=SCALE)
        return finish("optimal")
    # An offer's excess over the minimum reduced cost for its job is nonnegative.
    # Add these regrets along a branch to update each bound in constant time.
    prices = list(dict.fromkeys([p, zeros, *ranked[1:4]]))

    def regret(offers, price):
        values = [o.value * SCALE + dot(o.uses, price) for o in offers]
        m = min(values)
        return [v - m for v in values]

    branches = []
    for j, offers in table.items():
        excesses = zip(*(regret(offers, x) for x in prices))
        rows = sorted(zip(excesses, offers))
        touch = sum(1 for t in zip(*(o.uses for o in offers)) if max(t) != min(t))
        key = (len(offers) > 1, -touch, len(offers), -(rows[1][0][0] if len(rows) > 1 else 0), j)
        branches.append((key, j, rows))
    branches.sort()
    hints, stats["projections"] = projections(branches, low, high, budget == "deep")
    # Tight forward feasibility windows using the remaining jobs' attainable ranges.
    windows = [None] * n
    remain_lo, remain_hi = [0] * dimensions, [0] * dimensions
    for i in range(n - 1, -1, -1):
        rows = branches[i][2]
        windows[i] = ([x - y for x, y in zip(low, remain_hi)], [x - y for x, y in zip(high, remain_lo)])
        for k, col in enumerate(zip(*(o.uses for _, o in rows))):
            remain_lo[k] += min(col)
            remain_hi[k] += max(col)
    path, visited = {}, {}
    max_states = 360000 // dimensions

    def search(i, used, value, bounds):
        nonlocal best, choice
        if i == n:
            if best is None or value < best:
                best, choice = value, path.copy()
            return True
        for terms, table in hints[i]:
            delta = table.get(sum(used[k] * mult for k, mult in terms))
            if delta is None or (best is not None and bounds[0] + delta > (best - 1) * SCALE):
                stats["pruned"] += 1
                return True
        state = (i, used)
        if state in visited and visited[state] <= value:
            stats["cached"] += 1
            return True
        if len(visited) < max_states:
            visited[state] = value
        _, job, rows = branches[i]
        a, b = windows[i]
        for delta, o in rows:
            if stats["tested"] >= limit:
                return False
            stats["tested"] += 1
            if best is not None and bounds[0] + delta[0] > (best - 1) * SCALE:
                stats["pruned"] += 1
                break
            next_bounds = tuple(x + y for x, y in zip(bounds, delta))
            if best is not None and max(next_bounds) > (best - 1) * SCALE:
                stats["pruned"] += 1
                continue
            totals = tuple(x + y for x, y in zip(used, o.uses))
            if not all(l <= v <= h for l, v, h in zip(a, totals, b)):
                stats["pruned"] += 1
                continue
            path[job] = o.code
            if not search(i + 1, totals, value + o.value, next_bounds):
                return False
        return True

    done = search(0, zeros, 0, tuple(dual[x] for x in prices))
    if not done and (best is None or best > stats["root_lower_bound"]):
        return finish("incomplete")
    stats["proof"] = "full_search" if done else "dual"
    if not done:
        stats.update(prices=list(p), scale=SCALE)
    return finish("infeasible" if choice is None else "optimal")
