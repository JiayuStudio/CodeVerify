"""Verify a sealed batch of normalized records via the same single-file transport on all clients."""

from collections import Counter
from types import SimpleNamespace
import re

from . import assurance, trace
from .audit_core import canon, digest, mapping, need, read, shape, name

SPEC = dict(
    max_cases=48,
    max_bytes=2 * 1024**2,
    formats=[".json"],
    rule="audit_set.manifest_sha256 是批准条件表的规范JSON摘要，附件仅包含 manifest 和 records。可附 independent 初判表。",
    scope="仅核验包内结构化证据。不访问附件中指定的路径、不执行命令、不自动认可来源。",
    decision="有实测反例才判失败。仅有未决项时待核。冲突先看case_index.recheck，不覆盖原判。",
)


def evidence_rows(detail):
    records = detail.get("records", [])
    anchors = ("数量和单位 ", "文字框重叠", "公式复算 ", "跨表合计 ", "P95延迟", "并发恰好提交一次", "分母")
    important = [r for state in ("fail", "review") for r in records if r["status"] == state]
    positive = [r for r in records if r["status"] == "pass" and any(k in r["check"] for k in anchors)]
    rows = []
    for r in (important + positive)[:6]:
        row = dict(check=r["check"], state=r["status"], actual=r["actual"])
        if r["status"] != "pass" or "文字框重叠" in r["check"]:
            row["expected"] = r["expected"]
        # Preserve the exact comparison when rounded percentages look identical.
        actual, expected = r["actual"], r["expected"]
        if type(actual) is int and type(expected) is int:
            # Label the direction. A nonzero difference may still satisfy a bound.
            row["expected"] = expected
            row["comparison"] = dict(
                approved=expected, measured=actual, expected_minus_actual=expected-actual,
                meaning="批准值减实测值，是否合格以原规则和state为准。"
            )
        if (
            isinstance(actual, dict)
            and "smaller_area" in actual
            and "area" in actual
            and isinstance(expected, dict)
            and "max_basis_points" in expected
            and "文字框重叠" in r["check"]
            and type(actual["area"]) is int
            and actual["area"]
            and type(actual["smaller_area"]) is int
            and type(expected["max_basis_points"]) is int
        ):
            measured = actual["area"] * 10000
            allowed = actual["smaller_area"] * expected["max_basis_points"]
            row["comparison"] = dict(measured=measured, upper_bound=allowed, excess=measured - allowed)
        rows.append(row)
    return rows


def decision_basis(state, records, short, repeated):
    """A failed predicate takes priority over gaps. Missing observations cannot prove a defect."""
    failed = [r for r in records if r["status"] == "fail"]
    pending = [r for r in records if r["status"] == "review"]
    if repeated is not None and not repeated["reproduced"]:
        return dict(kind="unstable", next="同一输入重验出现差异，保留原判并再次独立取证。")
    if state == "review":
        return dict(
            kind="open",
            confirmed_failures=0,
            open_checks=len(pending),
            request=pending[0]["check"] if pending else short[0] if short else "核对未决项",
            next="待核。请补充观测或指出一条与批准要求矛盾的实测记录。仅缺数据无法认定交付物不合格。",
        )
    if state == "fail":
        return dict(
            kind="contradiction",
            confirmed_failures=len(failed) or 1,
            open_checks=len(pending),
            first=failed[0]["check"] if failed else short[0],
            next="先核实明确的反例，其他读数缺失不抵消已测得的错误。",
        )
    return dict(kind="met", confirmed_failures=0, open_checks=0)


def check(sample, options, version):
    shape(options, "manifest_sha256", "independent")
    need(sample.suffix == ".json", "批量证据限于JSON")
    data = shape(read(sample.data), "manifest records")
    manifest = mapping(data["manifest"])
    need(1 <= len(manifest) <= SPEC["max_cases"])
    need(all(re.fullmatch(r"[\w.-]{1,64}", k) for k in manifest))
    records = mapping(data["records"], allow_empty=True)
    opinions = mapping(options.get("independent", {}), allow_empty=True)
    need(
        opinions.keys() <= manifest.keys()
        and all(v in ("pass", "fail", "review") for v in opinions.values())
    )
    h = trace.fingerprint(manifest)
    if digest(options["manifest_sha256"]) != h or records.keys() - manifest.keys():
        return dict(
            status="fail",
            summary="批准条件摘要不符或含未登记记录",
            details=dict(technical_pass=False),
            issues=[dict(expected="已批准的清单及原编号", actual=h, next="重新核对原始要求")],
        )
    results, rows, issues = {}, [], []
    probes = Counter()
    grades = Counter()
    for key, rule in manifest.items():
        need(len(canon(rule).encode()) <= 65536, "单项条件体积过大")
        shape(
            rule,
            "domain",
            "expect expect_sha256 verify_paths trace stress observed_sha256 "
            "witness_sha256 min_evidence previous previous_sha256",
        )
        name(rule["domain"])
        short = []
        replay = None
        facts = []
        measured = []
        gap = None
        if key not in records:
            state = "review"
            short = ["缺少提交的记录"]
        else:
            part = SimpleNamespace(data=canon(records[key]).encode(), suffix=".json")

            def run():
                return assurance.measure(part, rule, version, None, None, None, fresh=True)

            try:
                item = run()
                detail = item["details"]
                state = item["status"]
                facts = evidence_rows(detail)
                measured = detail.get("records", [])
                gap = detail.get("missing_evidence")
                short = [
                    r["check"] for status in ("fail", "review") for r in measured if r["status"] == status
                ][:5]
                if not short and state != "pass":
                    short = [item["summary"][:128]]
                mutation = detail.get("mutations", {})
                grades[detail.get("evidence_grade", {}).get("level", "unknown")] += 1
                for k in ("caught", "generated", "survived", "unverified", "combined"):
                    probes[k] += mutation.get(k, 0)
                if key in opinions and opinions[key] != state:
                    # A repeat detects non-reproducible output. It is not a new source.
                    repeat = run()
                    replay = dict(
                        method="same_snapshot", status=repeat["status"], reproduced=repeat == item
                    )
                    if not replay["reproduced"]:
                        state = "review"
                        short.append("同份记录重跑不一致")
            except (ValueError, TypeError, KeyError, IndexError, ArithmeticError, RecursionError):
                state = "review"
                measured, facts = [], []
                short = ["条件或记录不受支持"]
        result = dict(domain=rule["domain"], status=state, issues=short)
        result["basis"] = decision_basis(state, measured, short, replay)
        if gap and result["basis"]["kind"] == "open":
            result["missing_evidence"] = gap
            result["basis"]["next"] = gap["question"]
        if facts:
            result["observations"] = facts
        if state == "review":
            result["scope"] = "缺少可判定的证据或存在未决条件。仅在能指出具体反证时判不合格。"
        if replay is not None:
            result["secondary"] = replay
        if key in opinions:
            result["independent"] = opinions[key]
        results[key] = result
        rows.append(
            dict(
                check=key, status=state, expected="pass", actual=state, level=2, method="按登记条件逐项核对"
            )
        )
        if state != "pass":
            issues.append(dict(expected=key, actual=short, next="复核对应原件或补齐证据"))
    counts = Counter(r["status"] for r in rows)
    index = {
        status: [k for k, v in results.items() if v["status"] == status]
        for status in ("pass", "fail", "review")
    }
    index["conflicts"] = [k for k, v in results.items() if k in opinions and opinions[k] != v["status"]]
    index["missing_evidence"] = [k for k, v in results.items() if v.get("missing_evidence")]
    index["reproduced"] = [
        k for k in index["conflicts"] if results[k].get("secondary", {}).get("reproduced")
    ]
    index["recheck"] = {
        k: dict(initial=opinions[k], evidence=results[k]["status"], basis=results[k]["basis"])
        for k in index["conflicts"]
    }
    # The manifest supplies the only valid keys. Do not infer a mapping from array order.
    index["identity"] = dict(
        required=list(manifest),
        count=len(manifest),
        keys_sha256=trace.fingerprint(sorted(manifest)),
        instruction="最终答复只用本次清单原编号，逐字核对前缀和数字。不要复制格式示例的编号。"
        "按键核对是否漏项、重复或多出，不能按行号替换。",
    )
    state = "fail" if counts["fail"] else "review" if counts["review"] else "pass"
    return dict(
        status=state,
        summary=f"批准清单 {len(rows)} 项，通过 {counts['pass']}，不合格 {counts['fail']}，待核 {counts['review']}",
        details=dict(
            domain="audit_set",
            technical_pass=state == "pass",
            records=rows,
            rules_sha256=h,
            verdicts=results,
            case_index=index,
            case_counts=dict(counts),
            grades=dict(grades),
            mutations=dict(probes),
            scope=SPEC["scope"],
            evidence="submitted",
        ),
        issues=issues,
    )
