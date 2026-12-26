"""Trace an approved brief to checks, bind evidence and compare bounded historical results."""

from collections import Counter, defaultdict
from .audit_core import canon, digest, mapping, name, need, seq, sha, shape


def fingerprint(obj):
    return sha(canon(obj).encode())


def coverage(t, spec):
    shape(spec, "requirements checks", "source_sha256")
    approved = mapping(spec["requirements"])
    links = mapping(spec["checks"], allow_empty=True)
    need(len(approved) <= 128 and links.keys() <= approved.keys(), "对照表含未知编号或超过128项")
    by_title = defaultdict(list)
    for r in t.records:
        by_title[r["check"]].append(r["status"])
    if "source_sha256" in spec:
        t.eq("批准需求摘要", digest(spec["source_sha256"]), fingerprint(approved))
    counts = Counter()
    rows = {}
    for key, original in approved.items():
        need(type(original) is str and original.strip() and len(original) <= 4096)
        labels = [name(v) for v in seq(links.get(key, []), 0, 128)]
        need(len(set(labels)) == len(labels), "同一项需求内重复的检查名")
        missing = [s for s in labels if s not in by_title]
        flags = {v for s in labels for v in by_title.get(s, [])}
        status = (
            "fail"
            if "fail" in flags
            else "uncovered"
            if not labels or missing
            else "review"
            if "review" in flags
            else "pass"
        )
        if not labels or missing:
            t.more("未覆盖需求 " + key, missing or "请指定至少一项实际检查")
        else:
            counts["linked"] += 1
        counts[status] += 1
        rows[key] = dict(original=original, checks=labels, missing=missing, status=status)
    return dict(
        total=len(approved),
        rows=rows,
        source_sha256=fingerprint(approved),
        **{k: counts[k] for k in ("linked", "pass", "fail", "review", "uncovered")},
    )


def grade(t, sample, rules, x, packet):
    """A digest binds the exact snapshot, not the identity or independence of the author."""
    native = sample.suffix != ".json"
    locked = "observed_sha256" in rules
    if locked:
        ok = digest(rules["observed_sha256"]) == fingerprint(x)
        t.test("读回摘要绑定", ok, rules["observed_sha256"], fingerprint(x))
        locked = ok
    secondary = False
    if "witness_sha256" in rules:
        need("verify_paths" in rules, "先指定第二来源的核对路径")
        second = mapping(packet.get("witness", {}), allow_empty=True)
        h = digest(rules["witness_sha256"])
        if second:
            t.eq("另一来源摘要绑定", h, fingerprint(second))
            secondary = h == fingerprint(second) and fingerprint(x) != h
            if not secondary and fingerprint(x) == h:
                t.more("来源重复", "请核对同一份回读是否被重复提交")
    matched = [r for r in t.records if r["check"].startswith("交叉读取 ")]
    corroborated = secondary and locked and bool(matched) and all(i["status"] == "pass" for i in matched)
    level = "E3" if corroborated else "E2" if native or locked else "E1"
    minimum = rules.get("min_evidence", "E1")
    need(minimum in ("E1", "E2", "E3"))
    if level < minimum:
        t.more("证据未达到指定等级", minimum)
    return dict(
        level=level,
        minimum=minimum,
        native=native,
        observed_bound=locked,
        witness_bound=secondary,
        matched=sum(r["status"] == "pass" for r in matched),
        scope="来源真实性与采集者身份不由文件摘要证明",
    )


def snapshot(domain, expect, rules, sample, records):
    """Keep only comparisons. No raw bytes, observed values or source text."""
    policy = {k: v for k, v in rules.items() if k in ("trace", "verify_paths", "min_evidence")}
    return dict(
        domain=domain,
        subject_sha256=sha(sample.data),
        policy_sha256=fingerprint([domain, expect, policy]),
        checks=[[r["check"], r["status"]] for r in records],
    )


def regression(t, current, previous):
    shape(previous, "domain subject_sha256 policy_sha256 checks")
    digest(previous["subject_sha256"])
    digest(previous["policy_sha256"])
    need(name(previous["domain"]) == current["domain"], "旧回执的领域不同")

    def index(snapshot):
        seen, result = Counter(), {}
        for pair in seq(snapshot["checks"], 1, 32768):
            label, status = seq(pair, 2, 2)
            need(type(label) is str and 1 <= len(label) <= 2048 and status in ("pass", "fail", "review"))
            seen[label] += 1
            result[label, seen[label]] = status
        return result

    before, after = index(previous), index(current)
    if previous["policy_sha256"] != current["policy_sha256"]:
        t.more("历史口径变动", "重跑旧样本或明确批准新的条件，不能直接计为改进")
        return dict(comparable=False, reason="policy_changed")
    changes = defaultdict(list)
    for key, old in before.items():
        new = after.get(key)
        if new is None:
            changes["missing"].append(key[0])
        elif new != old:
            changes[
                "regressed"
                if old == "pass" or new == "fail"
                else "recovered"
                if new == "pass"
                else "pending"
            ].append(key[0])
    for key in after.keys() - before.keys():
        changes["added"].append(key[0])
    if changes["missing"]:
        t.more("历史检查丢失", sorted(changes["missing"])[:12])
    same_object = current["subject_sha256"] == previous["subject_sha256"]
    if same_object and (changes["regressed"] or changes["recovered"]):
        t.more("同一内容出现不同结论", "复核版本、测量方法与历史回执")
    keys = ("recovered", "regressed", "missing", "added", "pending")
    return dict(
        comparable=True,
        same_object=same_object,
        old_total=len(before),
        new_total=len(after),
        counts={k: len(changes[k]) for k in keys},
        examples={k: sorted(changes[k])[:12] for k in keys if changes[k]},
    )
