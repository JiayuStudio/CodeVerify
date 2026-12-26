"""Business rules. All money and ratios use explicit integer units."""

import re
from collections import Counter
from datetime import date

from .audit_core import canon, digest, integer, mapping, name, need, seq, sha, shape, same
from .field_ops import names


def day(v):
    d = date.fromisoformat(name(v))
    need(d.isoformat() == v, "日期需为YYYY-MM-DD")
    return d


def crossfile(t, e, x):
    """Use an approved value or total, not agreement alone, as the anchor."""
    shape(e, "relations", "documents")
    shape(x, "", "documents")
    if "documents" not in x:
        t.more("跨文件核验", "各文件的独立读回字段")
        return
    docs = mapping(x["documents"], allow_empty=True)
    hashes = {}
    for key, row in docs.items():
        shape(row, "fields", "sha256")
        mapping(row["fields"], allow_empty=True)
        if "sha256" in row:
            hashes[key] = digest(row["sha256"])
    if "documents" in e:
        for key, value in mapping(e["documents"]).items():
            if key not in hashes:
                t.more("来源 " + key, "指定文件摘要")
            else:
                t.eq("文件版本 " + key, digest(value), hashes[key])
    for item, spec in mapping(e["relations"]).items():
        shape(spec, "refs", "value op")
        op = spec.get("op", "same")
        need(op in ("same", "sum", "set"))
        refs = seq(spec["refs"], 2, 64)
        found, unique = [], set()
        probes = []
        for ref in refs:
            category, field = seq(ref, 2, 2)
            need((name(category), name(field)) not in unique, "重复引用同一字段")
            unique.add((category, field))
            if category not in docs or field not in docs[category]["fields"]:
                t.more(f"{item} · {category}/{field}", "该文件独立读回")
                continue
            v = docs[category]["fields"][field]
            found.append(v)
            if op == "sum":
                replacement = v + 1 if type(v) is int else 0
            else:
                replacement = [None] if op == "set" else ("#" if v != "#" else "##")
            probes.append((["documents", category, "fields", field], replacement))
        need(len({k for k, _ in unique}) >= 2, "每组关系至少两份文件")
        if op == "sum" and len(found) != len(refs):
            # With no complete baseline, editing a known partial amount cannot prove
            # that the complete sum is wrong. Keep this gap explicit in the receipt.
            t.more("无法生成合计反例 " + item, "补齐所有分项后再验证合计")
        else:
            for loc, change in probes:
                t.fault("关联值被改动", loc, change)
        if not found:
            continue
        if op == "sum":
            goal = integer(spec["value"], -(10**15))
            if any(type(v) is not int for v in found):
                t.test("合计类型 " + item, False, "整数", "类型不符")
            elif len(found) == len(refs):
                t.cross("跨表合计 " + item, goal, sum(found), "按批准列合并")
        elif op == "set":
            goal = seq(spec["value"], 0)
            for j, value in enumerate(found):
                if type(value) is list:
                    t.identities(f"{item} 清单{j + 1}", goal, value)
                else:
                    t.test(item, False, "清单", "类型不符")
        else:
            expected = spec.get("value", found[0])
            for j, v in enumerate(found):
                t.cross(f"{item} 关联{j + 1}", expected, v, "按来源逐项比较")
            if "value" not in spec:
                t.more("独立目标 " + item, "仅确认文件间一致，待核原始要求")


def statistics(t, e, x):
    shape(e, "id numerator denominator groups", "source_sha256 scale")
    shape(x, "", "rows results chart")
    col, num, den = [name(e[k]) for k in ("id", "numerator", "denominator")]
    need(len({col, num, den}) == 3)
    scale = integer(e.get("scale", 10000), 1, 10**8)
    groups = mapping(e["groups"])
    targets = []
    for k, ids in groups.items():
        targets.extend(names(ids))
    need(len(set(targets)) == len(targets) and len(targets) <= 4096, "批准分组重复或超限")
    if "rows" not in x:
        t.more("统计样本", "完整样本明细")
        return
    data = seq(x["rows"], 0, 4096)
    if "source_sha256" in e:
        t.eq("批准数据摘要", digest(e["source_sha256"]), sha(canon(data).encode()))
    rows = {}
    for row in data:
        mapping(row)
        r = name(row[col])
        if r in rows:
            t.test("独立样本编号", False, "唯一", r)
        rows[r] = row
        integer(row[num])
        integer(row[den])
    t.identities("入组样本", targets, list(rows))
    for projection in ("results", "chart"):
        if projection not in x:
            t.more("统计输出 " + projection, "分组结果或图表实测")
        else:
            t.identities(
                "输出分组 " + projection, list(groups), list(mapping(x[projection], allow_empty=True))
            )
    for k, ids in groups.items():
        if not all(i in rows for i in ids):
            continue
        a = sum(rows[i][num] for i in ids)
        b = sum(rows[i][den] for i in ids)
        if not b:
            t.more("零分母 " + k, "人工核实定义，不可直接视作零")
            continue
        # Positive integers, nearest unit with halves upwards; no binary float rounding.
        rate = (2 * a * scale + b) // (2 * b)
        if k in x.get("results", {}):
            expected = dict(n=len(ids), sum=a, base=b, ratio=rate)
            t.eq("重新汇总 " + k, expected, x["results"][k])
            t.fault("错用分母", ["results", k], {**expected, "base": b + 1})
        if k in x.get("chart", {}):
            t.cross("图表 " + k, rate, x["chart"][k], "独立汇总比率")
            t.fault("图表尾差", ["chart", k], rate + 1)
    if data:
        t.fault("重复样本", ["rows"], data + [data[0]])


def bom(t, e, x):
    shape(e, "roots parts", "drawing")
    shape(x, "", "materials drawing")
    parts = mapping(e["parts"])
    need(len(parts) <= 512)
    memo = {}

    def expand(node, trail):
        need(name(node) in parts and node not in trail and len(trail) < 48, "BOM循环或缺零件定义")
        if node in memo:
            return memo[node]
        definition = parts[node]
        if "unit" in definition:
            shape(definition, "unit")
            name(definition["unit"])
            answer = Counter({node: 1})
        else:
            shape(definition, "children")
            answer = Counter()
            for child, qty in mapping(definition["children"]).items():
                for k, count in expand(child, trail + [node]).items():
                    answer[k] += count * integer(qty, 1, 10**6)
                    integer(answer[k])
        memo[node] = answer
        return answer

    total = Counter()
    for key, qty in mapping(e["roots"]).items():
        for k, count in expand(key, []).items():
            total[k] += count * integer(qty, 1, 10**6)
            integer(total[k])
    if "materials" in x:
        actual = mapping(x["materials"], allow_empty=True)
        t.identities("物料编号", list(total), list(actual))
        for key, qty in total.items():
            if key in actual:
                need(type(actual[key]) is dict)
                expected = dict(qty=qty, unit=parts[key]["unit"])
                t.eq("数量和单位 " + key, expected, actual[key])
                t.fault("装配乘数错", ["materials", key], {**expected, "qty": qty + 1})
                t.fault("单位错", ["materials", key], {**expected, "unit": "?" + expected["unit"]})
    else:
        t.more("BOM回读", "独立物料表")
    if "drawing" in e:
        drawing = mapping(e["drawing"])
        if "drawing" not in x:
            t.more("图纸计数", "展开后的实际图块")
        else:
            need(len(set(drawing.values())) == len(drawing))
            expected = {name(b): total[k] for k, b in drawing.items() if k in total}
            need(len(expected) == len(drawing))
            t.cross("图块与BOM", expected, x["drawing"], "按图块编号映射配对")
            t.fault("图纸缺件", ["drawing"], {})


def factcheck(t, e, x):
    shape(e, "as_of sources claims", "max_age_days")
    shape(x, "", "sources citations")
    now = day(e["as_of"])
    sources = mapping(e["sources"])
    for k, meta in sources.items():
        shape(meta, "sha256 published")
        digest(meta["sha256"])
        day(meta["published"])
    urls = mapping(x.get("sources", {}), allow_empty=True)
    cites = mapping(x.get("citations", {}), allow_empty=True)
    expected = mapping(e["claims"])
    extra = cites.keys() - expected.keys()
    t.test("未批准观点", not extra, [], sorted(extra))
    for k, rule in expected.items():
        shape(rule, "source quote", "value")
        src = name(rule["source"])
        need(src in sources and type(rule["quote"]) is str and rule["quote"].strip())
        if src not in urls or k not in cites:
            t.more("引文 " + k, "原始正文和引用位置")
            continue
        body = urls[src]
        need(type(body) is str)
        t.eq("原文摘要 " + src, sources[src]["sha256"], sha(body.encode()))
        age = (now - day(sources[src]["published"])).days
        t.test("时间范围 " + k, age >= 0, ">=0", age)
        if "max_age_days" in e and age > integer(e["max_age_days"]):
            t.test(
                "来源时效 " + k,
                False,
                e["max_age_days"],
                age,
                method="原文超过有效日期，等待新证据",
                pending=True,
            )
        row = shape(cites[k], "source start quote", "value")
        offset = integer(row["start"])
        q = rule["quote"]
        t.eq("来源编号 " + k, src, row["source"])
        t.eq("登记引文 " + k, q, row["quote"])
        t.cross("原文位置 " + k, q, body[offset : offset + len(q)], "原文逐字比较")
        if "value" in rule:
            value = rule["value"]
            need(type(value) in (str, int) and bool(str(value)))
            t.eq("提取值 " + k, value, row.get("value"))
            # Match standalone numbers, not digits embedded in a larger quantity.
            if type(value) is int:
                # Match the token in the full source: a quotation starting inside
                # a larger, negative or decimal quantity cannot establish the number.
                start = max(0, offset - 2)
                window = body[start : offset + len(q) + 2]
                tokens = re.finditer(r"(?<![0-9.,+\-])[-+]?[0-9]+(?:\.[0-9]+)?(?![0-9.]|,[0-9])", window)
                supported = any(
                    m.group() == str(value)
                    and m.start() + start >= offset
                    and m.end() + start <= offset + len(q)
                    for m in tokens
                )
            else:
                supported = value in q
            if not supported:
                t.more("原话支持度 " + k, "摘录不能直接支持指定值")
        else:
            t.more("语义 " + k, "仅定位引文，未核实观点")
        t.fault("原话截断", ["citations", k, "quote"], q[:-1])
        t.fault("指向其他来源", ["citations", k, "source"], src + "?")


def terms(t, e, x):
    """Explicit labelled obligations, dates, parties and declared exceptions."""
    shape(e, "roles obligations", "prohibited conflicts")
    shape(x, "", "roles obligations text ambiguous")
    roles = mapping(e["roles"])
    need(len(roles) >= 2 and len({name(v) for v in roles.values()}) == len(roles))
    if "roles" not in x:
        t.more("主体", "合同列明的角色")
    else:
        t.eq("签约各方", roles, x["roles"])
        t.fault("甲乙方错换", ["roles"], {})
    expected = mapping(e["obligations"])
    if "obligations" in x:
        rows = mapping(x["obligations"], allow_empty=True)
        t.identities("义务编号", list(expected), list(rows))
        for code, rule in expected.items():
            shape(rule, "payer payee cents", "from_date within_days due")
            payer, payee = rule["payer"], rule["payee"]
            need(payer != payee and {payer, payee} <= roles.keys())
            amount = integer(rule["cents"], 1)
            want = dict(payer=roles[payer], payee=roles[payee], cents=amount)
            if "from_date" in rule or "within_days" in rule:
                start = day(rule["from_date"])
                days = integer(rule["within_days"], 0, 36500)
                end = date.fromordinal(start.toordinal() + days)
                if "due" in rule:
                    need(day(rule["due"]) == end, "批准期限自身冲突")
                want["due"] = end.isoformat()
            else:
                want["due"] = day(rule["due"]).isoformat()
            if code in rows:
                t.eq("付款方向、金额与期限 " + code, want, rows[code])
                t.fault(
                    "付款方反转",
                    ["obligations", code],
                    {**want, "payer": want["payee"], "payee": want["payer"]},
                )
                t.fault("金额增加一分", ["obligations", code], {**want, "cents": amount + 1})
    else:
        t.more("履约条目", "实际义务清单")
    if e.get("prohibited") or e.get("conflicts"):
        if "text" not in x:
            t.more("条款原文", "当前合同正文")
        else:
            body = x["text"]
            need(type(body) is str)
            for i, token in enumerate(seq(e.get("prohibited", []), 0)):
                t.test(f"禁用条款{i + 1}", name(token) not in body, "不含指定文字", body.count(token))
            for i, pair in enumerate(seq(e.get("conflicts", []), 0)):
                a, b = seq(pair, 2, 2)
                t.test(
                    f"互斥条款{i + 1}",
                    not (name(a) in body and name(b) in body),
                    "不得并存",
                    int(a in body) + int(b in body),
                )
    if x.get("ambiguous"):
        t.more("非标准表述", "核对例外和未能解析的义务")


def parse_statement(text):
    """Parse only whole clauses. Unknown constructions are never silently dropped."""
    line = name(text).strip().removesuffix("。").strip()
    numeric = re.fullmatch(
        r"(数量|字数|时长|金额|宽度|高度)?(必须为|等于|不得少于|不能少于|至少|不少于|最多|不得超过|不超过|至多)([0-9]+)([份件条字秒分个张页]?)",
        line,
    )
    if numeric:
        word = numeric[2]
        op = (
            "eq"
            if word in ("必须为", "等于")
            else "min"
            if word in ("不得少于", "不能少于", "至少", "不少于")
            else "max"
        )
        unit = numeric[4]
        if numeric[1] == "字数" or unit == "字":
            op = "length_" + op
        return op, int(numeric[3])
    m = re.fullmatch(
        r"(必须包含|需包含|不得包含|不能出现|禁止包含|不得出现|必须为|不得为)「([^「」]+)」", line
    )
    if m:
        op = {"必须包含": "contains", "需包含": "contains", "必须为": "eq", "不得为": "ne"}.get(
            m[1], "forbid"
        )
        return op, m[2]
    m = re.fullmatch(r"「([^「」]+)」出现([0-9]+)次", line)
    if m:
        return "count", (m[1], int(m[2]))
    if line in ("必须提供", "必须存在", "不得存在", "必须为真", "必须为假"):
        return (
            ("presence", not line.startswith("不得"))
            if "存在" in line or "提供" in line
            else ("eq", line.endswith("真"))
        )
    return None


def directives(t, e, x):
    shape(e, "turns", "approved_paths")
    shape(x, "", "result")
    active, seen = {}, set()
    for entries in seq(e["turns"], 1, 64):
        for row in seq(entries, 1, 128):
            shape(row, "id text path", "replaces")
            k = name(row["id"])
            need(k not in seen, "重复需求编号")
            if "replaces" in row:
                previous = name(row["replaces"])
                need(previous in active, "替换目标已失效或不存在")
                del active[previous]
            seen.add(k)
            p = row["path"]
            need(type(p) is str and (not p or (p.startswith("/") and not re.search("~(?![01])", p))))
            active[k] = row
    need(len(active) <= 128)
    for k, row in active.items():
        code = "需求 " + k
        if "approved_paths" in e and e["approved_paths"].get(k) != row["path"]:
            t.more(code, "条件路径未经原始清单核准")
            continue
        spec = parse_statement(row["text"])
        if spec is None:
            t.more(code, "原句含歧义或未支持的句式")
            continue
        if "result" not in x:
            t.more(code, "交付回读")
            continue
        tokens = (
            [v.replace("~1", "/").replace("~0", "~") for v in row["path"][1:].split("/")]
            if row["path"]
            else []
        )
        value = x["result"]
        loc = ["result"]
        missing = False
        bad_parent = False
        for pos, key in enumerate(tokens):
            if type(value) is list and re.fullmatch("0|[1-9][0-9]*", key):
                key = int(key)
                if key >= len(value):
                    bad_parent = pos < len(tokens) - 1
                    missing = True
                    break
            elif type(value) is not dict or key not in value:
                bad_parent = pos < len(tokens) - 1 or type(value) is not dict
                missing = True
                break
            value = value[key]
            loc.append(key)
        op, target = spec
        bad = None
        cmp = value
        if op == "presence":
            if not target and bad_parent:
                t.more(code, "上级对象缺失或结构错误，无法确认字段确实不存在")
                continue
            ok = target == (not missing)
            cmp = not missing
        elif missing:
            ok = False
        elif op in ("contains", "forbid", "count"):
            token = target[0] if op == "count" else target
            count = value.count(token) if type(value) is str else None
            ok = count is not None and (
                count == target[1] if op == "count" else count > 0 if op == "contains" else count == 0
            )
            bad = (
                value + token
                if op == "forbid" and type(value) is str
                else (token * (target[1] + 1) if op == "count" and target[1] < 32 else "")
            )
            cmp = count
        else:
            if op.startswith("length_"):
                op = op[7:]
                cmp = len(value) if type(value) is str else None
            if op in ("eq", "ne"):
                ok = (
                    same(cmp, target) if op == "eq" else type(cmp) == type(target) and not same(cmp, target)
                )
                bad = target if op == "ne" else None
            else:
                ok = type(cmp) is int and (cmp >= target if op == "min" else cmp <= target)
                bad = target - 1 if op == "min" else target + 1
                if cmp is not value and type(value) is str:
                    bad = None
        t.test(code, ok, list(spec), cmp if not missing else "字段不存在", method="原句完整匹配")
        if ok and op != "presence":
            t.fault("违反原句 " + k, loc, bad)
