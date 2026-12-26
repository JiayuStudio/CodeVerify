"""Rules, two-source audits, adversarial copies and bounded process-local reuse."""

import re
from collections import OrderedDict
from copy import deepcopy
from threading import Lock

from . import artifacts, contrast, domains, requirements, trace
from .audit_core import Report, canon, digest, mapping, name, need, read, sha, shape

LEVELS = {
    1: "结构可解析",
    2: "条件核对",
    3: "执行记录或事件回放",
    4: "交叉核对",
    5: "限定算法的形式化证明",
}
SPEC = dict(
    domains=list(domains.CHECKS),
    missing_evidence=dict(domains=list(contrast.SUPPORTED), max_bytes=contrast.MAX_BYTES,
                          scope="仅内联条件和JSON观测。若补全同一缺口可得相反结论，给出取证请求，保留待核。"),
    native=artifacts.FORMATS,
    evidence_grades={
        "E1": "提交的记录",
        "E2": "直接解析或命中事先登记的读回摘要",
        "E3": "两份不同内容分别命中登记摘要，指定路径全部吻合。来源身份须另核",
    },
    trace="trace.requirements 保存批准的编号和原句，trace.checks 按编号引用实际检查名。缺失待核。",
    regression="previous 或 previous_sha256 对照同领域历史快照。条件有变时标为不可直接比较。",
    levels=LEVELS,
    rule="audit: domain + expect 或 expect_sha256，另可提供 verify_paths。JSON仅核提交的证据。",
    mutations="内存语义反例，原件不变。先保留原判。L5仅独立证明命令。",
    reuse="同一进程内的未变附件与条件。每次重新授权读取并核对摘要。",
)
# No files or caller-supplied cache entries. Core and libraries are fixed per interpreter.
_recent = OrderedDict()
_lock = Lock()


def measure(sample, rules, version, archive, xml, target, *, fresh=False):
    token = (version, sample.suffix, sha(sample.data), sha(canon(rules).encode()))
    if not fresh:
        with _lock:
            if token in _recent:
                item = deepcopy(_recent[token])
                _recent.move_to_end(token)
                item["details"]["reused"] = True
                return item
    try:
        result = inspect(sample, rules, archive, xml, target)
    except artifacts.Defect as ex:
        return dict(
            status="fail",
            summary=str(ex),
            details={"technical_pass": False},
            issues=[dict(expected="有效交付物", actual=str(ex), next="重新导出核对")],
        )
    except (TypeError, KeyError, IndexError, AttributeError) as exc:
        raise ValueError("缺少必要字段、类型不符或证据不完整") from exc
    result["details"].update(reused=False, artifact_sha256=token[2], rules_sha256=token[3])
    if result["status"] == "pass" and len(canon(result).encode()) <= 256 * 1024:
        with _lock:
            _recent[token] = deepcopy(result)
            if len(_recent) > 32:
                _recent.popitem(last=False)
    return result


def inspect(sample, rules, archive, xml, target):
    shape(
        rules,
        "domain",
        "expect expect_sha256 verify_paths trace stress observed_sha256 "
        "witness_sha256 min_evidence previous previous_sha256",
    )
    domain = name(rules["domain"])
    need(domain in domains.CHECKS, "未知专项")
    inline = "expect" in rules
    need(inline != ("expect_sha256" in rules), "直接给批准条件或提供已登记的外部基线摘要，二选一")
    need(not ("previous" in rules and "previous_sha256" in rules))
    packet = {}
    needs_packet = not inline or "verify_paths" in rules or "previous_sha256" in rules
    if needs_packet:
        need(sample.suffix == ".json", "双来源或外部基线使用JSON证据包")
        packet = read(sample.data)
        shape(
            packet,
            "observed" + ("" if inline else " baseline"),
            ("witness " if "verify_paths" in rules else "")
            + ("previous" if "previous_sha256" in rules else ""),
        )
        x = packet["observed"]
        if not inline:
            e = mapping(packet["baseline"])
            if sha(canon(e).encode()) != digest(rules["expect_sha256"]):
                raise artifacts.Defect("基线内容与预先登记的批准摘要不一致")
        else:
            e = rules["expect"]
    else:
        e = mapping(rules["expect"])
        x = artifacts.extract(sample, domain, e, archive, xml, target)
    mapping(e)
    mapping(x, allow_empty=domain in domains.FIELD_CHECKS)
    # Never let a submitted attachment select a domain, a verifier, a path or an executable.
    if "verify_paths" in rules:
        for src, dst in mapping(rules["verify_paths"]).items():
            for pointer in (src, dst):
                need(
                    name(pointer).startswith("/") and not re.search(r"~(?![01])", pointer),
                    "需要有效的JSON Pointer",
                )

    def evaluate(t, row):
        t.suffix = sample.suffix
        domains.CHECKS[domain](t, e, row)
        if "verify_paths" not in rules:
            return
        links = mapping(rules["verify_paths"])
        need(len(links) <= 32)
        for src, dst in links.items():
            need(src.startswith("/") and name(dst).startswith("/"))
            try:
                left = requirements.locate(row, src)
                right = requirements.locate(packet.get("witness", {}), dst)
            except LookupError:
                left = right = requirements.MISSING
            if left is requirements.MISSING or right is requirements.MISSING:
                t.more("交叉读取 " + src, "主记录和另一来源均须存在")
            else:
                t.cross("交叉读取 " + src, right, left, "独立回读 " + dst)

    t = Report()
    evaluate(t, x)
    need(t.records, "没有可用的验收条件")
    stress = rules.get("stress", domain in domains.FIELD_CHECKS)
    need(type(stress) is bool)
    probes = t.challenge(x, evaluate, stress=stress)
    current = trace.snapshot(domain, e, rules, sample, t.records)
    if needs_packet:
        current["subject_sha256"] = trace.fingerprint(x)
    extras = dict(evidence_grade=trace.grade(t, sample, rules, x, packet), history=current)
    if "trace" in rules:
        extras["coverage"] = trace.coverage(t, rules["trace"])
    if "previous_sha256" in rules:
        previous = packet.get("previous")
        if previous is None:
            t.more("缺历史回执", "指定的上一版快照")
        elif trace.fingerprint(previous) != digest(rules["previous_sha256"]):
            raise artifacts.Defect("历史回执与预登记摘要不一致")
        else:
            extras["regression"] = trace.regression(t, current, previous)
    elif "previous" in rules:
        extras["regression"] = trace.regression(t, current, rules["previous"])
    if probes.get("survived") or probes.get("unverified"):
        t.more("反例未全部拦截", "核对验收条件、证据类型和范围")
    if (t.status == "review" and sample.suffix == ".json" and inline
            and rules.keys() <= {"domain", "expect", "stress"}):
        pair = contrast.demonstrate(domain, e, x, evaluate, stress)
        if pair:
            extras["missing_evidence"] = pair
    issues = [
        dict(expected=r["expected"], actual=r["actual"], next="复核 " + r["check"])
        for r in t.records
        if r["status"] != "pass"
    ]
    summary = f"{domain} · {len(t.records)}项，{len(issues)}项异常或待确认，反例拦截 {probes.get('caught', 0)}/{probes.get('generated', 0)}"
    details = dict(
        technical_pass=t.status == "pass",
        domain=domain,
        records=t.records,
        levels=sorted({1} | {r["level"] for r in t.records if r["status"] == "pass"}),
        evidence="submitted" if sample.suffix == ".json" else "artifact",
        cross_sources="verify_paths" in rules,
        mutations=probes,
        **extras,
        scope="仅限列出的检查。回执、来源独立性与环境真实性须另行核实。反例更改解析后的副本。",
    )
    return dict(status=t.status, summary=summary, details=details, issues=issues)


def evidence(item, sample):
    d = item["details"]
    d.setdefault("levels", [1] if d.get("technical_pass") else [])
    if sample is not None and "artifact_sha256" not in d:
        d["artifact_sha256"] = sha(sample.data)
    return item


def brief(result):
    # Keep failed fields, traces with unresolved counterexamples, conflicts and scope.
    out = {k: v for k, v in result.items() if k not in ("rules", "items", "files", "groups")}

    def compact(row):
        d = row.get("details", row.get("audit", {}))
        p = d.get("mutations", {})
        rec = dict(summary=row["summary"], status=row["status"])
        for k in (
            "name",
            "issues",
            "needs_review",
            "conflict",
            "secondary",
            "measurements",
            "independent",
            "evidence",
            "bit",
            "dimensions",
            "artifact_sha256",
            "technical_pass",
            "object_status",
            "original_accuracy",
            "final_accuracy",
            "open_conflicts",
            "unanswered",
        ):
            if k in row:
                rec[k] = row[k]
        rec.update(
            {
                k: d[k]
                for k in (
                    "levels",
                    "reused",
                    "scope",
                    "artifact_sha256",
                    "rules_sha256",
                    "coverage",
                    "evidence_grade",
                    "regression",
                    "verdicts",
                    "missing_evidence",
                    "enhancement",
                    "handoff",
                    "case_index",
                    "case_counts",
                    "differences",
                    "locations",
                    "location_limit",
                    "mapping_checked",
                    "pending_columns",
                )
                if k in d
            }
        )
        if "evidence" in d:
            # File opinions belong to the caller. Keep artifact provenance separate.
            rec["evidence_source"] = d["evidence"]
            if "bit" not in row and "evidence" not in row:
                rec["evidence"] = d["evidence"]
        if p:
            rec["mutations"] = {k: v for k, v in p.items() if k != "cases"}
            rec["mutations"]["unresolved"] = [r for r in p.get("cases", []) if r["outcome"] != "caught"]
        return rec

    if "items" in result:
        out["items"] = [compact(r) for r in result["items"]]
    if "files" in result:
        out["files"] = {k: compact(r) for k, r in result["files"].items()}
        out["groups"] = {k: r for k, r in result["groups"].items() if r["bit"] != "1" or r["review"]}
    return dict(out, compact=True)
