"""Independent, search-free checks of an assignment, a price bound or a capacity cut.

Inputs are the approved forest and the submitted assignments. No solver graph, augmented
flows, cached totals, external calls or numerical tolerances are used by these checks.
"""

from .allocation import label
from .audit_core import integer, mapping, need, seq, shape

MAX_JOBS = 256
MAX_SLOTS = 128
MAX_QUOTES = 4096
MAX_PRICE = 10**12


def validate(spec):
    shape(spec, "kind slots jobs", "previous locked priority description")
    need(spec["kind"] == "dispatch")
    need(spec.get("priority", "cost") in ("changes", "cost"), "请指定先比较成本或改派数")
    desc = spec.get("description", "")
    need(type(desc) is str and len(desc) <= 4096)
    jobs, slots = mapping(spec["jobs"]), mapping(spec["slots"])
    need(len(jobs) <= MAX_JOBS and len(slots) <= MAX_SLOTS, "任务或配额超出上限")
    branches = set()
    for key, slot in slots.items():
        label(key)
        shape(slot, "quota", "parent")
        lo, hi = seq(slot["quota"], 2, 2)
        integer(hi, integer(lo, 0, 10**9), 10**9)
        if "parent" in slot:
            parent = label(slot["parent"])
            need(parent in slots, "父级配额不存在")
            branches.add(parent)
    for key in slots:
        seen = set()
        while key is not None:
            need(key not in seen and len(seen) < 16, "配额必须无环且不超过16层")
            seen.add(key)
            key = slots[key].get("parent")
    count = 0
    for job, offers in jobs.items():
        label(job)
        mapping(offers, allow_empty=True)
        count += len(offers)
        need(count <= MAX_QUOTES, "报价超过上限")
        for slot, cost in offers.items():
            need(slot in slots and slot not in branches, "报价只能指向末级配额")
            integer(cost, -MAX_PRICE, MAX_PRICE)
    previous = mapping(spec.get("previous", {}), allow_empty=True)
    need(previous.keys() <= jobs.keys(), "旧排期含未知任务")
    for choice in previous.values():
        # A retired slot can still occur on the previous schedule.
        label(choice)
    locked = seq(spec.get("locked", []), 0, len(jobs))
    need(
        all(label(k) in previous for k in locked) and len(set(locked)) == len(locked),
        "锁定项必须有旧排期，不能重复",
    )
    need(spec.get("priority") != "changes" or previous, "优先减少改派需要旧排期")


def allowed(spec, job):
    original = spec.get("previous", {}).get(job)
    if job in spec.get("locked", ()):
        return (original,) if original in spec["jobs"][job] else ()
    return spec["jobs"][job].keys()


def read_plan(spec, plan):
    shape(plan, "assignment cost changes", "certificate")
    choices = mapping(plan["assignment"])
    need(choices.keys() == spec["jobs"].keys(), "必须按原编号覆盖所有任务")
    integer(plan["cost"], -MAX_JOBS * MAX_PRICE, MAX_JOBS * MAX_PRICE)
    integer(plan["changes"], 0, len(spec["jobs"]))
    previous = spec.get("previous", {})
    count = dict.fromkeys(spec["slots"], 0)
    issues = []
    changed = []
    total = 0
    for job, slot in choices.items():
        label(slot)
        need(slot in spec["jobs"][job], "选了不在最新报价里的时段")
        total += spec["jobs"][job][slot]
        if job in previous and slot != previous[job]:
            changed.append(job)
            if job in spec.get("locked", ()):
                issues.append(dict(locked=job, expected=previous[job], actual=slot))
        while slot is not None:
            count[slot] += 1
            slot = spec["slots"][slot].get("parent")
    for key, load in count.items():
        low, high = spec["slots"][key]["quota"]
        if not low <= load <= high:
            issues.append(dict(slot=key, allowed=[low, high], actual=load))
    feasible = not issues
    for name, measured in (("cost", total), ("changes", len(changed))):
        if measured != plan[name]:
            issues.append(dict(field=name, actual=plan[name], expected=measured))
    return dict(
        cost=total,
        changes=len(changed),
        feasible=feasible,
        usage=count,
        changed=sorted(changed),
        issues=issues,
    )


def scales(spec):
    if spec.get("priority") == "changes":
        # One change outweighs the full attainable cost range.
        width = sum(
            max(options.values()) - min(options.values()) for options in spec["jobs"].values() if options
        )
        return 1, width + 1
    return len(spec["jobs"]) + 1, 1


def price_check(spec, plan, certificate):
    """Subtract the terminal price per job and telescope the prices along the slot tree."""
    verified = read_plan(spec, plan)
    need(not verified["issues"], "方案自身不符合要求")
    shape(certificate, "prices")
    prices = mapping(certificate["prices"])
    need(prices.keys() == spec["slots"].keys(), "价格证明缺项或多项")
    for v in prices.values():
        integer(v, -(10**30), 10**30)
    a, b = scales(spec)
    low = 0
    old = spec.get("previous", {})
    for job, offers in spec["jobs"].items():
        low += min(
            a * offers[k] + b * int(job in old and k != old[job]) - prices[k] for k in allowed(spec, job)
        )
    for key, node in spec["slots"].items():
        gap = prices[key] - prices.get(node.get("parent"), 0)
        low += min(gap * n for n in node["quota"])
    actual = a * verified["cost"] + b * verified["changes"]
    need(actual == low, "未证实所报方案达到全局下界")
    return dict(
        kind="lower_bound",
        cost_weight=a,
        change_weight=b,
        lower_bound=low,
        objective=actual,
        cost=verified["cost"],
        changes=verified["changes"],
    )


def cut_check(spec, certificate):
    """Every forced job and every inbound lower quota must fit the outbound capacities."""
    shape(certificate, "inside includes_sink")
    slots = spec["slots"]
    members = seq(certificate["inside"], 0, len(slots))
    need(all(label(k) in slots for k in members) and len(set(members)) == len(members))
    side = set(members)
    sink = certificate["includes_sink"]
    need(type(sink) is bool)
    forced = [job for job in spec["jobs"] if all(k in side for k in allowed(spec, job))]
    incoming = 0
    capacity = len(spec["jobs"]) if sink else 0
    for key, node in slots.items():
        parent_inside = node["parent"] in side if "parent" in node else sink
        if key in side and not parent_inside:
            capacity += node["quota"][1]
        elif key not in side and parent_inside:
            incoming += node["quota"][0]
    required = len(forced) + incoming
    need(required > capacity, "所报瓶颈未能证明无解")
    return dict(
        kind="capacity_cut",
        forced_jobs=sorted(forced),
        minimum_incoming=incoming,
        required=required,
        capacity=capacity,
        deficit=required - capacity,
    )


def verify(spec, plan, certificate):
    """A standalone entry point for rechecking an independently saved certificate."""
    validate(spec)
    if type(plan) is dict and plan.get("infeasible") is True:
        shape(plan, "infeasible", "certificate")
        return cut_check(spec, certificate)
    return price_check(spec, plan, certificate)
