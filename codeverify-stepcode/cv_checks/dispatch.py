"""Exact, read-only reallocation under nested quotas. Integral primal-dual flow."""

import heapq
from . import dispatch_proof as proof
from .audit_core import need, shape

SCOPE = (
    "一项任务只能占一个末级名额，逐级累计。仅覆盖给定的最新报价、上下限、旧排期和锁定项。"
    "时长、技能和时段重叠等其他条件须在获准选项中体现。"
)


def route(graph, s, t, required):
    """Send the imbalances through residual edges. All costs start nonnegative."""
    size = len(graph)
    potential = [0] * size
    searches = 0
    while required:
        searches += 1
        dist = [None] * size
        parent = [None] * size
        dist[s] = 0
        todo = [(0, s)]
        while todo:
            d, u = heapq.heappop(todo)
            if dist[u] != d:
                continue
            if u == t:
                break
            for e in graph[u]:
                v, capacity, cost, _ = e
                if not capacity:
                    continue
                step = cost + potential[u] - potential[v]
                need(step >= 0, "费用下界失效")
                alt = d + step
                if dist[v] is None or alt < dist[v]:
                    dist[v] = alt
                    parent[v] = (u, e)
                    heapq.heappush(todo, (alt, v))
        if dist[t] is None:
            return {i for i, d in enumerate(dist) if d is not None}, None, searches
        # Clip the labels of unreached nodes too. This keeps *all* residual prices feasible.
        for i, d in enumerate(dist):
            potential[i] += min(d, dist[t]) if d is not None else dist[t]
        amount = required
        v = t
        while v != s:
            v, e = parent[v]
            amount = min(amount, e[1])
        v = t
        while v != s:
            v, e = parent[v]
            e[1] -= amount
            graph[e[0]][e[3]][1] += amount
        required -= amount
    return None, potential, searches


def solve(spec):
    """Build a capacitated forest flow. A previous slot need no longer be eligible."""
    proof.validate(spec)
    jobs, slots = spec["jobs"], spec["slots"]
    previous = spec.get("previous", {})
    n = len(jobs)
    job_id = {k: i for i, k in enumerate(sorted(jobs))}
    slot_id = {k: i + n for i, k in enumerate(sorted(slots))}
    sink = n + len(slots)
    s, t = sink + 1, sink + 2
    graph = [[] for _ in range(t + 1)]
    balance = [1] * n + [0] * len(slots) + [-n]
    edges = {}

    def add(u, v, capacity, cost=0):
        forward = [v, capacity, cost, len(graph[v])]
        reverse = [u, 0, -cost, len(graph[u])]
        graph[u].append(forward)
        graph[v].append(reverse)
        return forward

    price_factor, change_factor = proof.scales(spec)
    for job, idx in job_id.items():
        weights = {
            slot: jobs[job][slot] * price_factor
            + change_factor * int(job in previous and slot != previous[job])
            for slot in sorted(proof.allowed(spec, job))
        }
        shift = min(weights.values(), default=0)
        edges[job] = {slot: add(idx, slot_id[slot], 1, w - shift) for slot, w in weights.items()}
    for key, u in slot_id.items():
        rule = slots[key]
        v = slot_id.get(rule.get("parent"), sink)
        low, high = rule["quota"]
        balance[u] -= low
        balance[v] += low
        add(u, v, high - low)
    total = 0
    for idx, amount in enumerate(balance):
        if amount > 0:
            add(s, idx, amount)
            total += amount
        elif amount < 0:
            add(idx, t, -amount)
    reached, prices, rounds = route(graph, s, t, total)
    if reached is not None:
        witness = dict(
            inside=[k for k, i in slot_id.items() if i in reached], includes_sink=sink in reached
        )
        plan = dict(infeasible=True)
    else:
        witness = dict(prices={k: prices[i] - prices[sink] for k, i in slot_id.items()})
        assignment = {}
        for job, offers in edges.items():
            picks = [k for k, e in offers.items() if e[1] == 0]
            need(len(picks) == 1, "流量与任务数不一致")
            assignment[job] = picks[0]
        cost = sum(jobs[j][k] for j, k in assignment.items())
        changes = sum(assignment[j] != old for j, old in previous.items())
        plan = dict(assignment=assignment, cost=cost, changes=changes)
    checked = proof.verify(spec, plan, witness)
    return dict(
        state="infeasible" if "infeasible" in plan else "optimal",
        proposal=plan,
        certificate=witness,
        verification=checked,
        searches=rounds,
    )


def examine(spec, value):
    row = dict(errors=[], status="review")
    try:
        if type(value) is dict and value.get("infeasible") is True:
            shape(value, "infeasible", "certificate")
            row["claim"] = "infeasible"
        else:
            info = proof.read_plan(spec, value)
            row["claim"] = "plan"
            row.update({k: info[k] for k in ("feasible", "cost", "changes")})
            row["errors"] = info["issues"]
        if not row["errors"] and "certificate" in value:
            row["verified"] = proof.verify(spec, value, value["certificate"])
    except ValueError as exc:
        row["errors"].append(str(exc))
    return row


def compare(spec, candidates, budget):
    proof.validate(spec)
    states = {key: examine(spec, v) for key, v in candidates.items()}
    priority = spec.get("priority", "cost")
    order = ("cost", "changes") if priority == "cost" else ("changes", "cost")

    def objective(d):
        return tuple(d[k] for k in order)

    if budget == "check":
        certified = next((k for k, v in states.items() if "verified" in v), None)
        result = dict(state="incomplete", searches=0)
        if certified:
            obj = candidates[certified]
            result.update(
                state="infeasible" if "infeasible" in obj else "optimal",
                proposal=obj,
                certificate=obj["certificate"],
                verification=states[certified]["verified"],
            )
    else:
        result = solve(spec)
    plan = result.pop("proposal", None)
    feasible = [objective(v) for v in states.values() if v.get("feasible")]
    if result["state"] == "optimal":
        feasible.append(objective(plan))
    best = min(feasible) if feasible else None
    for row in states.values():
        errors = row["errors"]
        if not errors:
            if row["claim"] == "infeasible":
                if best is not None:
                    errors.append("已有可行排期")
                elif result["state"] == "infeasible":
                    row["status"] = "pass"
            elif best is not None and objective(row) > best:
                errors.append("存在优先级更高的可行排期")
            elif result["state"] == "optimal":
                row["status"] = "pass"
        row["error_count"] = len(errors)
        if errors:
            row.update(errors=errors[:6], status="fail")
    rec = dict(
        assessments=states,
        solver=result,
        action="clarify",
        proposal_status="review",
        next="需对照最新需求和锁定项，核实最优性或无解依据。",
        scope=SCOPE,
        priority=priority,
    )
    if plan is None:
        return rec
    matched = next((k for k, r in states.items() if r["status"] == "pass"), None)
    if matched is not None:
        plan = candidates[matched]
    # Check the *chosen* proposal again, even when a different submitted optimum was kept.
    proof.verify(spec, plan, result["certificate"])
    rec.update(
        action="retain" if matched == "initial" else "suggest",
        proposal=plan,
        proposal_status="pass",
        selected_id=matched,
        source="submitted" if matched else "solver",
        rechecked=True,
    )
    if result["state"] == "infeasible":
        rec["next"] = "已核实容量矛盾。请核对瓶颈处的可选时段、配额和锁定承诺。不得自行解锁。"
    else:
        checked = proof.read_plan(spec, plan)
        result.update(usage=checked["usage"], changed=checked["changed"])
        rec["next"] = "全局下界与方案目标一致。实施前对照已批准的报价、配额和改派优先级。"
        if states["initial"].get("feasible"):
            rec["cost_reduction"] = states["initial"]["cost"] - plan["cost"]
            rec["change_reduction"] = states["initial"]["changes"] - plan["changes"]
    return rec
