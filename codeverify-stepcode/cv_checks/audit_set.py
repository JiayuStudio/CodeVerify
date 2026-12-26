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
)


def evidence_rows(detail):
    records = detail.get("records", [])
    anchors = ("数量和单位 ", "文字框重叠", "公式复算 ", "跨表合计 ", "P95延迟", "并发恰好提交一次", "分母")
    important = [r for r in records if r["status"] != "pass"]
    positive = [r for r in records if r["status"] == "pass" and any(k in r["check"] for k in anchors)]
    rows = []
    for r in (important + positive)[:6]:
        row = dict(check=r["check"], state=r["status"], actual=r["actual"])
        if r["status"] != "pass" or "文字框重叠" in r["check"]:
            row["expected"] = r["expected"]
        # Preserve the exact comparison when rounded percentages look identical.
        actual, expected = r["actual"], r["expected"]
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
                short = [r["check"] for r in detail.get("records", []) if r["status"] != "pass"][:5]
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
                short = ["条件或记录不受支持"]
        result = dict(domain=rule["domain"], status=state, issues=short)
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
    index["reproduced"] = [
        k for k in index["conflicts"] if results[k].get("secondary", {}).get("reproduced")
    ]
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
