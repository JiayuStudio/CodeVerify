"""Bounded translation check for a named, approved integer expression.

Both expressions are interpreted, not executed. A matching probe never closes a box.
A verified interval proof or a singleton check closes it. Everything else stays open.
"""

from math import prod

from . import arithmetic as ar, boundaries
from .affine_bounds import Box, Split, sub
from .audit_core import need, shape

LIMITS = {"check": 1, "standard": 192, "deep": 1536}
SCOPE = (
    "仅核对批准的两种整数计算写法在闭区间内能否处处得到相同值。"
    "不核实原公式是否符合委托，也不保证外部表格、浮点运算或脚本使用了相同语义。"
)


def size(ranges):
    return prod(hi - lo + 1 for lo, hi in ranges.values())


def witness(left, right, point):
    old = ar.attempt(left, point)
    if old is None:
        return dict(kind="undefined_reference", input=point)
    new = ar.attempt(right, point)
    if old != new:
        return dict(
            kind="different" if new is not None else "undefined_candidate",
            input=point,
            expected=old,
            actual=new,
        )
    return None


def check_pair(left, right, ranges, probes, limit):
    total = size(ranges)
    covered = boxes = splits = closed = sampled = 0
    sweep_budget = min(4096, max(0, limit - 1) * 4)
    swept = 0
    stack = [ranges]

    def result(state, issue=None):
        if issue:
            # Replay the witness under the concrete semantics, independent of symbolic bounds.
            need(witness(left, right, issue["input"]) == issue, "反例复算不一致")
            state = "review" if issue["kind"] == "undefined_reference" else "fail"
        elif state == "pass":
            need(not stack and covered == total, "区间覆盖不完整")
        return dict(
            status=state,
            errors=[issue] if issue else [],
            boxes=boxes,
            closed=closed,
            splits=splits,
            concrete=sampled,
            adjacent=swept,
            total_inputs=str(total),
            proved_inputs=str(covered),
            open_boxes=len(stack),
            exhausted=bool(stack and not issue),
        )

    for p in probes:
        sampled += 1
        issue = witness(left, right, p)
        if issue:
            return result("review", issue)
    while stack and boxes < limit:
        domain = stack.pop()
        boxes += 1
        volume = size(domain)
        ctx = Box(domain)
        if volume == 1:
            sampled += 1
            issue = witness(left, right, {k: lo for k, (lo, hi) in domain.items()})
            if issue:
                return result("review", issue)
            closed += 1
            covered += 1
            continue
        residual = None
        try:
            diff = sub(ctx.eval(left), ctx.eval(right))
            if ctx.bounds(diff) == (0, 0):
                closed += 1
                covered += volume
                continue
            reason = Split(diff, "==")
            names = ctx.support(diff)
            if len(names) == 1:
                residual = next(iter(names))
        except Split as exc:
            reason = exc
        for where in (0, 1, 2):
            p = {k: ab[where] if where < 2 else sum(ab) // 2 for k, ab in domain.items()}
            sampled += 1
            issue = witness(left, right, p)
            if issue:
                return result("review", issue)
        # At an active rounding branch adjacent units can disagree even when the
        # low, high and midpoint all match. Never close a box on this evidence.
        if residual is not None and swept < sweep_budget:
            a, b = domain[residual]
            p = {k: bounds[0] for k, bounds in domain.items()}
            for n in range(a + 1, min(b, a + 1 + sweep_budget - swept)):
                p[residual] = n
                sampled += 1
                swept += 1
                issue = witness(left, right, p)
                if issue:
                    return result("review", issue)
        pair = ctx.bisect(reason)
        need(pair is not None, "无法继续区间划分")
        k, cut = pair
        lo, hi = domain[k]
        need(lo <= cut < hi)
        one = dict(domain)
        two = dict(domain)
        one[k] = (lo, cut)
        two[k] = (cut + 1, hi)
        # The shallowest useful branch is usually a narrow exceptional range.
        stack.extend((two, one) if cut - lo < hi - cut else (one, two))
        splits += 1
    return result("review" if stack else "pass")


def prepare(spec):
    shape(spec, "kind variables reference cases", "description probes")
    base = {k: v for k, v in spec.items() if k != "reference"}
    variables, rows = ar.validate(base)
    reference = ar.parse(spec["reference"], variables)
    return variables, rows, reference


def compare(spec, candidates, budget):
    variables, rows, reference = prepare(spec)
    mismatch = ar.check(reference, rows)[1]
    limit = LIMITS[budget]
    results = {}
    rec = dict(
        assessments=results,
        action="clarify",
        proposal_status="review",
        scope=SCOPE,
        next="尚有未覆盖区间。补充经核实的条件、细分区间或增加复核预算。",
    )
    if mismatch:
        anchor = rows[mismatch[0]]
        issue = dict(
            kind="reference_conflict",
            input=anchor["input"],
            expected=anchor["output"],
            actual=ar.attempt(reference, anchor["input"]),
        )
        for key in candidates:
            results[key] = dict(status="review", errors=[issue])
        rec.update(next="原公式与批准的对照样本冲突，先核实基准。")
        return rec
    parses = {}
    for key, text in candidates.items():
        try:
            parses[key] = ar.parse(text, variables)
        except ValueError as exc:
            results[key] = dict(status="fail", errors=[dict(kind="syntax", reason=str(exc))])
    points, _ = ar.probes(spec, 64)
    points.extend(boundaries.directed(spec, [reference, *parses.values()], points, 96))
    probes = [r["input"] for r in rows] + points
    memo = {}
    # Share a packet-wide work ceiling. An exact duplicate cannot consume the budget twice.
    per_term = min(limit, max(1, 3072 // max(1, len(set(parses.values())))))
    for key, term in parses.items():
        if term not in memo:
            memo[term] = check_pair(reference, term, variables, probes, per_term)
        results[key] = memo[term]
    rec["work"] = dict(
        box_limit=per_term,
        boxes=sum(x["boxes"] for x in memo.values()),
        probes=len(probes),
        distinct_terms=len(memo),
        total_inputs=str(size(variables)),
    )
    chosen = next((k for k in candidates if results[k]["status"] == "pass"), None)
    if chosen is not None:
        # Reparse the exact proposed text before relying on the coverage result.
        final = ar.parse(candidates[chosen], variables)
        need(final == parses[chosen] and not ar.check(final, rows)[1])
        rec.update(
            action="retain" if chosen == "initial" else "suggest",
            proposal=candidates[chosen],
            selected_id=chosen,
            proposal_status="pass",
            rechecked=True,
            source="submitted",
            next="已证明与批准的整数基准在指定区间一致。实际运行环境与取整语义仍需回读。",
        )
    elif all(t["status"] == "fail" for t in results.values()):
        rec.update(action="retry", next="按首个可复算差异或表达式错误修订，保留当前原稿。")
    elif any(t["errors"] and t["errors"][0]["kind"] == "undefined_reference" for t in results.values()):
        rec.update(next="发现原公式本身无法计算的输入，先核实基准和定义域。")
    return rec
