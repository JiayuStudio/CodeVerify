"""Reconcile two authorized record sets. Row numbers are one-based, never primary keys."""

from .audit_core import Report, canon, digest, mapping, name, need, read, seq, sha, shape
from .requirements import is_plan_name, paired_results

LIMIT = 20000
DISPLAY = 12
SPEC = {
    "formats": [".json"],
    "fields": ["keys", "fields", "expect", "expect_sha256", "mapping_sha256"],
    "scope": "按唯一键逐行对账。keys和fields从原始列映射到实交列。小表给expect，大表给expect_sha256并附baseline和observed。可用独立批准的mapping_sha256核对映射。未确认的计划列与实交列并存时提示复核。",
}


def mapping_digest(rules):
    """Canonical, order-independent identifier of both approved column maps."""
    keys = mapping(rules["keys"])
    fields = mapping(rules["fields"])
    need(len(keys) <= 8 and len(fields) <= 32, "最多8个键列和32个核对列")
    need(not keys.keys() & fields.keys(), "键列和核对列不得重叠")
    columns = [name(v) for v in (*keys.values(), *fields.values())]
    need(len(columns) == len(set(columns)), "实交列映射不可重复")
    return sha(canon(dict(keys=keys, fields=fields)).encode())


def unpack(sample, rules):
    shape(rules, "keys fields", "expect expect_sha256 mapping_sha256")
    mapping_id = mapping_digest(rules)
    need(("expect" in rules) != ("expect_sha256" in rules), "请提供原始清单或独立批准的原始清单摘要")
    if "mapping_sha256" in rules and digest(rules["mapping_sha256"]) != mapping_id:
        return None, None, "列映射与批准摘要不一致，先核对唯一键和实交列"
    # Decimal metadata outside the projection is common. Never round it or
    # accept it as an integer. Duplicate keys and nonfinite literals remain invalid.
    has_decimal = False
    decimal = object()

    def mark_decimal(_):
        nonlocal has_decimal
        has_decimal = True
        return decimal

    data = read(sample.data, parse_float=mark_decimal)
    if "expect" in rules:
        source, target = rules["expect"], data
    else:
        packet = shape(data, "", "baseline observed")
        expected = digest(rules["expect_sha256"])
        try:
            matched = "baseline" in packet and sha(canon(packet["baseline"]).encode()) == expected
        except TypeError:
            raise ValueError("原始清单含小数，请先确认精确整数单位") from None
        if not matched:
            return None, None, "原始清单缺失或与批准摘要不一致"
        if "observed" not in packet:
            return None, None, "缺少实交明细，需另取实交记录"
        source, target = packet["baseline"], packet["observed"]
    seq(source, 0, LIMIT)
    seq(target, 0, LIMIT)
    if has_decimal:
        selected = (*rules["keys"].values(), *rules["fields"].values())
        for row in target:
            if type(row) is dict:
                need(all(row.get(col) is not decimal for col in selected), "所选列含小数，请先确认精确整数单位")
    return source, target, None


def unconfirmed_columns(rows, rules):
    """Check a few column schemas per call. Never choose a different field on the caller's behalf."""
    if "mapping_sha256" in rules:
        return {}
    plans = [k for k in (*rules["keys"].values(), *rules["fields"].values()) if is_plan_name(k)]
    if not plans:
        return {}
    layouts = {}
    uncertain = {}
    for line, row in enumerate(rows, 1):
        if type(row) is not dict:
            continue
        schema = tuple(row)
        if schema not in layouts:
            if len(layouts) >= 32:
                layouts.clear()
            layouts[schema] = [k for k in plans if k in row and next(paired_results(k, schema), None) is not None]
        for key in layouts[schema]:
            uncertain.setdefault(key, line)
        if len(uncertain) == len(plans):
            break
    return uncertain


def balanced_edit(rows, fields):
    """Move one integer unit between two rows without changing any identifier or total."""
    def priority(pair):
        words = ("amount", "paid", "price", "cent", "net", "金额", "实收", "分")
        return (not any(w in s.lower() for s in pair for w in words), pair)

    for _, field in sorted(fields.items(), key=priority):
        eligible = (i for i, row in enumerate(rows) if type(row[field]) is int)
        a, b = next(eligible, None), next(eligible, None)
        if b is None:
            continue
        result = rows.copy()
        delta = 1 if rows[b][field] >= rows[a][field] else -1
        result[a] = {**rows[a], field: rows[a][field] + delta}
        result[b] = {**rows[b], field: rows[b][field] - delta}
        return result, field, [a + 1, b + 1]
    return None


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
    uncertain = unconfirmed_columns(target, rules)
    if any(key in uncertain for key in keys.values()):
        return pending("用于关联的键指向计划列，存在对应实交列，请先确认键映射")
    fields = {k: v for k, v in rules["fields"].items() if v not in uncertain}
    index = {}
    for i, row in enumerate(source, 1):
        pk = identity(row, keys)
        if pk is None or pk in index:
            return pending(f"原始清单第{i}行键缺失、无效或重复，无法唯一关联")
        if not all(k in row and type(row[k]) in (str, int, bool, type(None)) for k in rules["fields"]):
            return pending(f"原始清单第{i}行缺少可核对的标量列")
        index[pk] = (i, row)

    # A passing original has a unique key and correct fields for every row.
    # Probes use copy-on-write. Reuse those facts only for the exact same
    # retained row objects, inside this call. Always recount the full key set.
    known_rows = {}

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
            known = None if t.mutate else known_rows.get(id(row))
            pk = known if known is not None else identity(row, key_columns)
            if pk is None:
                difference("invalid", target_row=j)
                continue
            if pk in found:
                # A later duplicate can carry the only wrong amount. Evaluate every
                # matching row so merely reordering a delivery cannot count as a fix.
                difference("duplicate", target_row=j, first_target_row=found[pk])
            else:
                found[pk] = j
                if known is not None:
                    continue
                if pk not in index:
                    difference("extra", target_row=j)
            if known is not None or pk not in index:
                continue
            i, approved = index[pk]
            for a, b in fields.items():
                if b not in row or type(approved[a]) is not type(row[b]) or approved[a] != row[b]:
                    difference("changed", source_row=i, target_row=j, field=b)
            if t.mutate and not any(counts.values()):
                known_rows[id(row)] = pk
        for pk, (i, _) in index.items():
            if pk not in found:
                difference("missing", source_row=i)
        for kind, title in (
            ("invalid", "无效实交键"), ("duplicate", "实交重单"), ("missing", "实交漏单"),
            ("extra", "未批准的编号"), ("changed", "逐列差异"),
        ):
            if kind == "changed" and uncertain and not counts["changed"]:
                t.more(title, "核准列映射后再逐列核实")
            elif kind == "changed" and counts["missing"] and not counts["changed"]:
                # Losing the affected rows is not evidence that their values were fixed.
                t.more(title, "补齐缺行后再逐列核实")
            else:
                t.cross(title, 0, counts[kind], "复合键索引逐项核对")
        return counts, examples

    t = Report()
    t.test("原始与实交凭证", True, True, True, method="原始键唯一、指定列完整且已取得实交清单")
    if uncertain:
        t.test("计划与实交列映射", False, "确认计划与实交列映射",
               "有同一指标的计划列和实交列", pending=True)
    counts, examples = evaluate(t, target)
    balanced = None
    if t.status == "pass" and target:
        # Challenge the actual matching code. Never mutate an original row.
        t.fault("漏单", ["rows"], target[1:])
        t.fault("重单", ["rows"], target + [target[0]])
        field = min(fields.values())
        first = target[0][field]
        t.fault("更改一列", ["rows", 0, field], 0 if first is None else None)
        if len(target) > 1:
            t.fault("等量替换", ["rows", 1], target[0])
            balanced = balanced_edit(target, fields)
            if balanced:
                t.fault("合计不变的两行错额", ["rows"], balanced[0])
    probes = t.challenge({"rows": target}, lambda trial, packet: evaluate(trial, packet["rows"]),
                         include_values=False)
    for case in probes["cases"]:
        if case["fault"] == "合计不变的两行错额":
            case.update(field=balanced[1], target_rows=balanced[2])
    if probes.get("survived") or probes.get("unverified"):
        t.more("反例复验", "核对未被拦截的变化")
    summary = (f"明细对账 · 原始{len(source)}行，实交{len(target)}行，漏{counts['missing']}，"
               f"重{counts['duplicate']}，多{counts['extra']}，无效键{counts['invalid']}，"
               f"列差异{counts['changed']}")
    if uncertain:
        summary += f"，另有{len(uncertain)}个计划列待确认，未计入差异"
    details = dict(
        domain="reconcile", technical_pass=t.status == "pass", records=t.records, levels=[1, 2, 4],
        differences=counts, locations=examples, location_limit=DISPLAY, mutations=probes,
        source_rows=len(source), target_rows=len(target), scope=SPEC["scope"],
        evidence="submitted", mapping_checked="mapping_sha256" in rules,
        pending_columns=[dict(field=k, target_row=v) for k, v in uncertain.items()],
    )
    issues = [dict(expected=r["expected"], actual=r["actual"], next="核对" + r["check"] + "及行号")
              for r in t.records if r["status"] != "pass"]
    if uncertain:
        column, line = next(iter(uncertain.items()))
        issues[0]["next"] = f"先按原始要求核准第{line}行的映射列{column}。需检查实交时改用实交列，确认要查计划时使用独立批准的映射摘要"
    return dict(status=t.status, summary=summary, details=details, issues=issues)


def confirm(sample, rules):
    """Alternative comparison for a hard conflict on the same source. No second I/O."""
    source, target, reason = unpack(sample, rules)
    if reason:
        return dict(method="sorted_projection", status="review", summary=reason)
    # Use a sorted, type-preserving projection instead of the indexed join.
    uncertain = unconfirmed_columns(target, rules)
    if any(key in uncertain for key in rules["keys"].values()):
        return dict(method="sorted_projection", status="review", summary="需确认关联键映射")
    fields = {k: v for k, v in rules["fields"].items() if v not in uncertain}
    left = [*rules["keys"], *fields]
    right = [*rules["keys"].values(), *fields.values()]
    expected = sorted(canon([r[k] for k in left]) for r in source)
    try:
        actual = sorted(canon([r[k] for k in right]) for r in target)
        ok = actual == expected
    except (KeyError, TypeError):
        ok = False
    return dict(method="sorted_projection", status=("review" if uncertain else "pass") if ok else "fail",
                summary="按列投影排序后" + ("一致" if ok else "不一致") + ("，另有列映射待核" if uncertain else ""),
                scope="同一快照改用排序比对，不代表另有独立证据")
