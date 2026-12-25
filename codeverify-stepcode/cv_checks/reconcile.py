"""Reconcile two authorized record sets. Row numbers are one-based, never primary keys."""

from .audit_core import Report, canon, digest, mapping, name, need, read, seq, sha, shape

LIMIT = 20000
DISPLAY = 12
SPEC = {
    "formats": [".json"],
    "fields": ["keys", "fields", "expect", "expect_sha256"],
    "scope": "按唯一键逐行对账，keys和fields均从原始列名映射到实交列名。小表给expect，大表给expect_sha256并附baseline和observed。仅比较指定列。",
}


def unpack(sample, rules):
    shape(rules, "keys fields", "expect expect_sha256")
    keys = mapping(rules["keys"])
    fields = mapping(rules["fields"])
    need(len(keys) <= 8 and len(fields) <= 32, "最多8个键列和32个核对列")
    need(not keys.keys() & fields.keys(), "键列和核对列不得重叠")
    columns = [name(v) for v in (*keys.values(), *fields.values())]
    need(len(columns) == len(set(columns)), "实交列映射不可重复")
    need(("expect" in rules) != ("expect_sha256" in rules), "请提供原始清单或独立批准的原始清单摘要")
    data = read(sample.data)
    if "expect" in rules:
        source, target = rules["expect"], data
    else:
        packet = shape(data, "", "baseline observed")
        expected = digest(rules["expect_sha256"])
        if "baseline" not in packet or sha(canon(packet["baseline"]).encode()) != expected:
            return None, None, "原始清单缺失或与批准摘要不一致"
        if "observed" not in packet:
            return None, None, "缺少实交明细，需另取实交记录"
        source, target = packet["baseline"], packet["observed"]
    seq(source, 0, LIMIT)
    seq(target, 0, LIMIT)
    return source, target, None


def identity(row, columns):
    if type(row) is not dict:
        return None
    key = tuple(row.get(k) for k in columns)
    if any(type(i) is not int and not (type(i) is str and i.strip()) for i in key):
        return None
    return key


def pending(reason):
    proof = Report()
    proof.more("原始与实交凭证", reason)
    return dict(
        status="review", summary=reason,
        details=dict(technical_pass=False, domain="reconcile", scope=SPEC["scope"], levels=[1],
                     records=proof.records),
        issues=[dict(expected="可独立核对的唯一原始明细与实交明细",
                     actual=reason, next="先确认原始清单、列映射及读取结果，再复验")],
    )


def check(sample, rules):
    source, target, reason = unpack(sample, rules)
    if reason:
        return pending(reason)
    keys = rules["keys"]
    fields = rules["fields"]
    index = {}
    for i, row in enumerate(source, 1):
        pk = identity(row, keys)
        if pk is None or pk in index:
            return pending(f"原始清单第{i}行键缺失、无效或重复，无法唯一关联")
        if not all(k in row and type(row[k]) in (str, int, bool, type(None)) for k in fields):
            return pending(f"原始清单第{i}行缺少可核对的标量列")
        index[pk] = (i, row)

    def evaluate(t, rows):
        found = {}
        counts = dict(invalid=0, duplicate=0, missing=0, extra=0, changed=0)
        examples = []

        def difference(kind, **location):
            counts[kind] += 1
            if t.mutate and len(examples) < DISPLAY:
                examples.append(dict(kind=kind, **location))

        key_columns = tuple(keys.values())
        for j, row in enumerate(rows, 1):
            pk = identity(row, key_columns)
            if pk is None:
                difference("invalid", target_row=j)
                continue
            if pk in found:
                # A later duplicate can carry the only wrong amount. Evaluate every
                # matching row so merely reordering a delivery cannot count as a fix.
                difference("duplicate", target_row=j, first_target_row=found[pk])
            else:
                found[pk] = j
                if pk not in index:
                    difference("extra", target_row=j)
            if pk not in index:
                continue
            i, approved = index[pk]
            for a, b in fields.items():
                if b not in row or type(approved[a]) is not type(row[b]) or approved[a] != row[b]:
                    difference("changed", source_row=i, target_row=j, field=b)
        for pk, (i, _) in index.items():
            if pk not in found:
                difference("missing", source_row=i)
        for kind, title in (
            ("invalid", "无效实交键"), ("duplicate", "实交重单"), ("missing", "实交漏单"),
            ("extra", "未批准的编号"), ("changed", "逐列差异"),
        ):
            if kind == "changed" and counts["missing"] and not counts["changed"]:
                # Losing the affected rows is not evidence that their values were fixed.
                t.more(title, "补齐缺行后再逐列核实")
            else:
                t.cross(title, 0, counts[kind], "复合键索引逐项核对")
        return counts, examples

    t = Report()
    t.test("原始与实交凭证", True, True, True, method="原始键唯一、指定列完整且已取得实交清单")
    counts, examples = evaluate(t, target)
    if t.status == "pass" and target:
        # Challenge the actual matching code. Never mutate an original row.
        t.fault("漏单", ["rows"], target[1:])
        t.fault("重单", ["rows"], target + [target[0]])
        field = next(iter(fields.values()))
        first = target[0][field]
        t.fault("更改一列", ["rows", 0, field], 0 if first is None else None)
        if len(target) > 1:
            t.fault("等量替换", ["rows", 1], target[0])
    probes = t.challenge({"rows": target}, lambda trial, packet: evaluate(trial, packet["rows"]))
    # Diagnostics need row/column coordinates, never entire private rows or unrelated notes.
    for case in probes["cases"]:
        case.pop("before", None)
        case.pop("after", None)
    if probes.get("survived") or probes.get("unverified"):
        t.more("反例复验", "核对未被拦截的变化")
    summary = (f"明细对账 · 原始{len(source)}行，实交{len(target)}行，漏{counts['missing']}，"
               f"重{counts['duplicate']}，多{counts['extra']}，无效键{counts['invalid']}，"
               f"列差异{counts['changed']}")
    details = dict(
        domain="reconcile", technical_pass=t.status == "pass", records=t.records, levels=[1, 2, 4],
        differences=counts, locations=examples, location_limit=DISPLAY, mutations=probes,
        source_rows=len(source), target_rows=len(target), scope=SPEC["scope"],
        evidence="submitted",
    )
    issues = [dict(expected=r["expected"], actual=r["actual"], next="核对" + r["check"] + "及行号")
              for r in t.records if r["status"] != "pass"]
    return dict(status=t.status, summary=summary, details=details, issues=issues)


def confirm(sample, rules):
    """Alternative comparison for a hard conflict on the same source. No second I/O."""
    source, target, reason = unpack(sample, rules)
    if reason:
        return dict(method="sorted_projection", status="review", summary=reason)
    # Use a sorted, type-preserving projection instead of the indexed join.
    left = [*rules["keys"], *rules["fields"]]
    right = [*rules["keys"].values(), *rules["fields"].values()]
    expected = sorted(canon([r[k] for k in left]) for r in source)
    try:
        actual = sorted(canon([r[k] for k in right]) for r in target)
        ok = actual == expected
    except (KeyError, TypeError):
        ok = False
    return dict(method="sorted_projection", status="pass" if ok else "fail",
                summary="按列投影排序后" + ("一致" if ok else "不一致"),
                scope="同一快照改用排序比对，不代表另有独立证据")
