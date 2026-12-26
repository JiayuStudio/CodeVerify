"""Evidence-guided suggestions. The submitted initial result alone owns the verdict."""

import re
from types import SimpleNamespace

from . import allocation, assurance, audit_set, trace
from .audit_core import canon, digest, mapping, need, read, shape

SPEC = dict(
    formats=[".json"],
    kinds=["expression", "equivalence", "allocation", "dispatch", "audit", "decisions"],
    equivalence="含批准的reference整数表达式、variables闭区间与cases。仅全域证明相同才通过，差异交付可重放输入，覆盖不全待核。",
    dispatch="配额改派最多256份任务、128个配额、16层、4096个报价。按报价和改派数的指定优先级求解，独立复算最优下界或容量矛盾。",
    budgets=list(allocation.BUDGETS),
    max_candidates=12,
    expression="可选 output_range=[下限,上限]，relations={变量名:{step:正整数,min_change:下限,max_change:上限}}。增量至少给一侧。只用批准关系判错，有限样本保留待核。",
    rule="rules.quality 必填 spec_sha256，选填 initial_sha256 和 budget（默认standard）。均为规范JSON摘要。",
    packet="附件含spec和candidates。initial为原稿，其他编号为独立候选。spec.kind选择类型。",
    actions="retain保留，suggest提供建议，clarify补证，retry重新构造。回执在details.enhancement。",
    scope="只读。status验原稿，另看proposal_status。批准条件和来源另核。未实际修改、执行或发布。",
)

STATUS = {"pass": "通过", "fail": "未通过", "review": "待核"}
ACTION = dict(retain="保留原稿", suggest="有替代建议", clarify="需补证据", retry="需重新构造")
KIND = dict(allocation="资源分配", dispatch="配额改派", expression="计算规则", equivalence="公式迁移", audit="跨版本候选", decisions="逐项判定表")
IDENTIFIER = re.compile(r"[a-zA-Z][a-zA-Z0-9_-]{0,47}")


def objective(a):
    return a["cost"], a["penalty"]


def plan(spec, candidates, budget):
    allocation.validate(spec)
    states = {k: allocation.examine(spec, x) for k, x in candidates.items()}
    seeds = [candidates[k]["assignment"] for k, r in states.items() if r.get("feasible")]
    result = allocation.solve(spec, seeds, budget)
    candidate = result.pop("proposal", None)
    proof = result["state"]
    proved = proof in ("optimal", "infeasible")
    for row in states.values():
        state = "review"
        if row["errors"]:
            state = "fail"
        elif row["claim"] == "infeasible":
            if proof == "infeasible":
                state = "pass"
            elif candidate is not None:
                state = "fail"
                row["errors"].append("已找到可行分配")
        elif candidate is not None and objective(row) > objective(candidate):
            state = "fail"
            row["errors"].append("存在更优可行方案")
        elif proof == "optimal":
            state = "pass"
        row["status"] = state
        row["error_count"] = max(len(row["errors"]),row.get("error_count",0))
    original = states["initial"]
    rec = dict(
        assessments=states,
        solver=result,
        action="clarify",
        proposal_status="review",
        next="搜索尚未证明最优或无解。可补充更好的可行方案，或增加预算。",
        scope="仅核对清单中的任务、资源上下限、互斥组合。先求总成本最小，再求总附加代价最小。",
    )
    if candidate is not None:
        check = allocation.examine(spec, candidate)
        need(not check["errors"], "生成的建议未通过重新核算")
        matched = next(
            (
                k
                for k, r in states.items()
                if not r["errors"]
                and (
                    r["claim"] == "infeasible"
                    and proof == "infeasible"
                    or r["claim"] == "plan"
                    and proof != "infeasible"
                    and objective(r) == objective(candidate)
                )
            ),
            None,
        )
        if matched is not None:
            candidate = candidates[matched]
            if proof != "infeasible":
                result["usage"] = allocation.account(spec, candidate["assignment"])["usage"]
        rec.update(
            proposal=candidate,
            selected_id=matched,
            source="submitted" if matched else "solver",
            proposal_status="pass" if proved else "review",
            rechecked=True,
        )
        if proved:
            rec.update(
                action="retain" if original["status"] == "pass" else "suggest",
                next="在批准清单内无解，请核实资源或调整授权条件。"
                if proof == "infeasible"
                else "最优性仅对给定清单成立。采用前核实原始需求，改动后再审实际成品。",
            )
        if original.get("feasible") and proof != "infeasible":
            rec["cost_reduction"] = original["cost"] - candidate["cost"]
            if rec["cost_reduction"] == 0:
                rec["penalty_reduction"] = original["penalty"] - candidate.get("penalty", 0)
    return rec


def audit(spec, candidates, version):
    shape(spec, "kind rule")
    rule = mapping(spec["rule"])
    need(len(canon(rule).encode()) <= 65536, "单份条件过大")

    def run(value):
        sample = SimpleNamespace(data=canon(value).encode(), suffix=".json")
        try:
            obj = assurance.measure(sample, rule, version, None, None, None, fresh=True)
        except (ValueError, TypeError, KeyError, IndexError, ArithmeticError, RecursionError):
            return dict(status="review", errors=["该项条件或证据未能执行"])
        d = obj["details"]
        faults = [r["check"] for r in d.get("records", []) if r["status"] != "pass"]
        return dict(
            status=obj["status"],
            errors=faults[:6] or ([obj["summary"]] if obj["status"] != "pass" else []),
            grade=d.get("evidence_grade", {}).get("level"),
            measurements=audit_set.evidence_rows(d)[:3],
        )

    states = {k: run(v) for k, v in candidates.items()}
    passed = [k for k, v in states.items() if v["status"] == "pass"]
    rec = dict(
        assessments=states,
        action="retry",
        proposal_status="review",
        next="无完整通过项。补齐缺失证据或修复确有反证的字段。",
        scope="按相同的专项条件复核所有候选。仅比较提交的结构化证据，不鉴定来源或代替原件回读。",
    )
    if passed:
        if "initial" not in passed and len({trace.fingerprint(candidates[k]) for k in passed}) > 1:
            rec.update(action="clarify", next="多个不同版本均满足已列条件，请补充区分版本的验收要求。")
        else:
            key = passed[0]
            need(run(candidates[key]) == states[key], "复验不一致，暂停选择")
            rec.update(
                action="retain" if key == "initial" else "suggest",
                selected_id=key,
                proposal_status="pass",
                source="submitted",
                rechecked=True,
                next="请核对候选编号及摘要，在实际交付路径另行回读。",
            )
    elif any(v["status"] == "review" for v in states.values()):
        rec.update(action="clarify")
    return rec


def check(sample, options, version):
    shape(options, "spec_sha256", "initial_sha256 budget")
    need(sample.suffix == ".json", "候选验证接收一份JSON附件")
    budget = options.get("budget", "standard")
    need(type(budget) is str and budget in allocation.BUDGETS, "预算须为check、standard或deep")
    packet = shape(read(sample.data), "spec candidates")
    spec = mapping(packet["spec"])
    values = mapping(packet["candidates"])
    need(
        "initial" in values
        and len(values) <= SPEC["max_candidates"]
        and all(IDENTIFIER.fullmatch(x) for x in values),
        "须含initial，最多12份候选，使用简短的英文编号",
    )
    candidates = {"initial": values["initial"], **{k: values[k] for k in sorted(values) if k != "initial"}}
    kind = spec.get("kind")
    need(kind in SPEC["kinds"], "未知的候选类型")
    h = trace.fingerprint(spec)
    hashes = {k: trace.fingerprint(v) for k, v in candidates.items()}
    if h != digest(options["spec_sha256"]) or (
        "initial_sha256" in options and hashes["initial"] != digest(options["initial_sha256"])
    ):
        return dict(
            status="fail",
            summary="批准条件或原稿摘要不符，未进行选择",
            details=dict(domain="quality", technical_pass=False, rules_sha256=h),
            issues=[dict(expected="事先确认的原件", actual="摘要不一致", next="恢复批准的输入")],
        )
    if kind == "decisions":
        from . import decisions

        rec = decisions.compare(spec, candidates, version)
    elif kind == "allocation":
        rec = plan(spec, candidates, budget)
    elif kind == "dispatch":
        from . import dispatch

        rec = dispatch.compare(spec, candidates, budget)
    elif kind == "equivalence":
        from . import equivalence

        rec = equivalence.compare(spec, candidates, budget)
    elif kind == "expression":
        from . import search

        rec = search.compare(spec, candidates, budget)
    else:
        rec = audit(spec, candidates, version)
    original = rec["assessments"]["initial"]
    status = original["status"]
    rec.update(
        original_status=status,
        original_sealed="initial_sha256" in options,
        kind=kind,
        budget=budget,
        candidate_sha256=hashes,
        applied=False,
    )
    if rec.get("selected_id"):
        rec["proposal_sha256"] = hashes[rec["selected_id"]]
    if "proposal" in rec:
        result_hash = trace.fingerprint(rec["proposal"])
        need(rec.get("proposal_sha256", result_hash) == result_hash, "候选摘要回读异常")
        rec["proposal_sha256"] = result_hash
    msg = KIND[kind] + " · 原稿" + STATUS[status] + " · " + ACTION[rec["action"]]
    if kind == "decisions":
        msg += " · 被审对象" + STATUS[rec["subject_status"]]
    if "proposal_sha256" in rec:
        msg += " · 建议稿" + STATUS[rec["proposal_status"]] + "，未写入"
    rows = [
        dict(
            check=KIND[kind] + "原稿",
            status=status,
            expected="pass",
            actual=status,
            level=2,
            method="同条件实测",
        )
    ]
    details = dict(
        domain="quality",
        technical_pass=status == "pass",
        records=rows,
        rules_sha256=h,
        enhancement=rec,
        evidence="submitted",
        scope=SPEC["scope"],
    )
    issues = (
        []
        if status == "pass"
        else [dict(expected="原稿通过", actual=original["errors"][:3] or STATUS[status], next=rec["next"])]
    )
    return dict(status=status, summary=msg, details=details, issues=issues)
