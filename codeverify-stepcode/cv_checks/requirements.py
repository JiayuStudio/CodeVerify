"""Compare an approved numbered list with one final JSON or text snapshot."""

import json
import re
from collections import Counter, defaultdict, deque
from decimal import Decimal, InvalidOperation

from .contracts import match, scalar_tree

KINDS = {
    dict: "object",
    list: "array",
    int: "integer",
    Decimal: "number",
    str: "string",
    bool: "boolean",
    type(None): "null",
}
UNARY = {"absent", "exists", "unique", "manual"}
BINARY = {"eq", "min", "max", "one_of", "unordered", "length", "type", "contains", "forbid", "count"}
MISSING = object()


def require(ok, message="需求编号、路径、操作或条件值无效"):
    if not ok:
        raise ValueError(message)


def validate(rules, text):
    require(
        type(rules) is dict and set(rules) in ({"source", "checks"}, {"source", "checks", "bindings"})
    )
    source, checks = rules["source"], rules["checks"]
    require(
        type(source) is dict
        and type(checks) is dict
        and source
        and len(source.keys() | checks.keys()) <= 64
    )
    require(all(type(k) is str and re.fullmatch(r"[\w.-]{1,64}", k) for k in [*source, *checks]))
    require(all(type(s) is str and s.strip() for s in source.values()))
    for spec in checks.values():
        require(type(spec) is dict and type(spec.get("op")) is str)
        op, path, value = spec["op"], spec.get("path", ""), spec.get("value")
        require(op in UNARY | BINARY)
        fields = {"op"} | ({"value"} if op in BINARY else set()) | ({"times"} if op == "count" else set())
        require(set(spec) - {"path"} == fields and scalar_tree(value))
        require(
            type(path) is str
            and (not path or (not text and path.startswith("/") and not re.search(r"~(?![01])", path)))
        )
        if op in {"min", "max", "length"}:
            require(type(value) is int and (op != "length" or value >= 0))
        if op in {"one_of", "unordered"}:
            require(type(value) is list and (value or op == "unordered"))
        if op == "type":
            require(value in KINDS.values())
        if op == "count":
            require(type(spec["times"]) is int and spec["times"] >= 0)
    if "bindings" in rules:
        bound = rules["bindings"]
        require(type(bound) is dict and bound.keys() == source.keys(), "批准路径必须覆盖每个需求编号")
        for b in bound.values():
            require(
                type(b) is dict
                and set(b) in ({"path"}, {"path", "items"})
                and type(b["path"]) is str
                and (
                    not b["path"]
                    or (not text and b["path"].startswith("/") and not re.search(r"~(?![01])", b["path"]))
                )
            )
            if "items" in b:
                require(type(b["items"]) is list and scalar_tree(b["items"]))
    return source, checks


def derive(sentence):
    """Only interpret complete, unambiguous sentences with a known grammar."""
    text = sentence.strip().removesuffix("。").strip()
    m = re.fullmatch(
        r"数量\s*(必须为|要求为?|等于|为|至少|至多|不少于|不超过)\s*([0-9]+)\s*[条个份件]?", text
    )
    if m:
        op = {"至少": "min", "不少于": "min", "至多": "max", "不超过": "max"}.get(m[1], "eq")
        return dict(op=op, value=int(m[2]))
    m = re.fullmatch(r"(?:字数|长度|数组长度)\s*(?:必须为|要求为?|等于|为|恰好)\s*([0-9]+)", text)
    if m:
        return dict(op="length", value=int(m[1]))
    m = re.fullmatch(r"(必须包含|禁止包含)「([^「」]+)」", text)
    if m:
        return dict(op="contains" if m[1] == "必须包含" else "forbid", value=m[2])
    m = re.fullmatch(r"「([^「」]+)」出现\s*([0-9]+)\s*次", text)
    if m:
        return dict(op="count", value=m[1], times=int(m[2]))
    return None


# Roles are evidence of a possible path mix-up, never a substitute for approval.
_PLAN = {"requested", "planned", "expected", "plan", "approved", "计划", "应交", "预计", "预期", "应收", "应付"}
_RESULT = {"delivered", "actual", "output", "observed", "result", "paid", "实交", "实收", "实际", "实付", "实测"}
_ROLES = _PLAN | _RESULT
_ROLE_HINT = re.compile("|".join(sorted(_ROLES)))
_WORD_BREAK = re.compile(r"[_. -]+|(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")


def _role(key):
    """Return the role and both sides of its field name, never field data."""
    if not isinstance(key, str) or not key:
        return None
    lower = key.lower()
    if lower in _ROLES:
        return lower, (), ()
    if not _ROLE_HINT.search(lower) or not key[0].isalnum() or not key[-1].isalnum():
        return None
    parts = []
    for part in _WORD_BREAK.split(key):
        word = part.lower()
        # The Chinese role words are two characters, often joined to the metric.
        if len(word) > 2 and word[:2] in _ROLES:
            parts.extend((word[:2], word[2:]))
        elif len(word) > 2 and word[-2:] in _ROLES:
            parts.extend((word[:-2], word[-2:]))
        else:
            parts.append(word)
    positions = [i for i, part in enumerate(parts) if part in _ROLES]
    if len(positions) == 1:
        i = positions[0]
        return parts[i], tuple(parts[:i]), tuple(parts[i + 1:])
    return None


def is_plan_name(key):
    """Quick prefilter for callers indexing the columns of a record set."""
    role = _role(key)
    return role is not None and role[0] in _PLAN


def _result_names(siblings):
    for name in siblings:
        role = _role(name)
        if role is not None and role[0] in _RESULT:
            yield name, role[1:]


def paired_results(key, siblings):
    """Yield original result names matching a plan field in the same mapping or key iterable."""
    plan = _role(key)
    if plan is None or plan[0] not in _PLAN:
        return
    for name, signature in _result_names(siblings):
        if signature == plan[1:]:
            yield name


def _tokens(path):
    return [s.replace("~1", "/").replace("~0", "~") for s in path.split("/")[1:]]


def _plan_lookup(checks):
    """Index a parent only once per document, retaining only requested metrics."""
    if len(checks) == 1:
        return paired_results
    names = {token for spec in checks.values() for token in _tokens(spec.get("path", ""))}
    plans = {k: r[1:] for k in names if (r := _role(k)) is not None and r[0] in _PLAN}
    if not plans:
        return None
    wanted = set(plans.values())
    indexes = {}

    def candidates(key, siblings):
        if key not in plans:
            return ()
        # The root holds all parents alive throughout this one check.
        parent_id = id(siblings)
        if parent_id not in indexes:
            index = {}
            for name, signature in _result_names(siblings):
                if signature in wanted:
                    index.setdefault(signature, []).append(name)
            indexes[parent_id] = index
        return indexes[parent_id].get(plans[key], ())

    return candidates


class UnboundPlan(Exception):
    """An explicit plan path is ambiguous when sibling results are also present."""


def _child(parent, key):
    if type(parent) is dict:
        return parent.get(key, MISSING)
    if type(parent) is list and re.fullmatch(r"0|[1-9][0-9]*", key):
        i = int(key)
        return parent[i] if i < len(parent) else MISSING
    raise LookupError


def _parallel(plan, result, tail):
    """The selected path is already valid. Check its peer without comparing values."""
    for key in tail:
        if type(result) is not type(plan):
            return False
        # An empty matching container is an unfilled delivery, not a different schema.
        if not result:
            return _child(plan, key) is not MISSING
        plan = _child(plan, key)
        result = _child(result, key)
        if result is MISSING:
            return False
    return True


def locate(value, path, *, check_plan=False):
    """A missing leaf is distinct from null. A bad parent never proves absence."""
    return _resolve(value, _tokens(path), paired_results if check_plan else None)


def _resolve(value, tokens, peers):
    parents = []
    for pos, key in enumerate(tokens):
        if peers and type(value) is dict and key in value:
            parents.append((value, key, pos + 1))
        value = _child(value, key)
    for parent, key, start in parents:
        for peer in peers(key, parent):
            if _parallel(parent[key], parent[peer], tokens[start:]):
                raise UnboundPlan
    return value


def typed(value):
    """Hash arrays and objects for multiset comparisons without merging 1 and true."""
    if type(value) is list:
        return list, tuple(map(typed, value))
    if type(value) is dict:
        return dict, frozenset((k, typed(v)) for k, v in value.items())
    return type(value), value


def list_difference(actual, approved):
    """Reconstruct one-to-one matches for a failing multiset, without echoing records."""
    if type(actual) is not list or len(actual) > 65536:
        return None
    available = defaultdict(deque)
    for i, value in enumerate(approved, 1):
        available[typed(value)].append(i)
    matched = {}
    surplus = []
    extra = 0
    for i, value in enumerate(actual, 1):
        key = typed(value)
        positions = available.get(key)
        if positions:
            positions.popleft()
            matched.setdefault(key, i)
        else:
            extra += 1
            if len(surplus) < 4:
                sample = {"position": i}
                if key in matched:
                    sample["same_as"] = matched[key]
                surplus.append(sample)
    missing = sorted(i for remaining in available.values() for i in remaining)
    if not missing and not extra:
        return None
    return dict(missing=len(missing), extra=extra, missing_positions=missing[:4],
                extra_examples=surplus, position_base=1)


def difference_text(change):
    parts = []
    if change["missing"]:
        parts.append(f"缺{change['missing']}项，批准清单第{change['missing_positions'][0]}项未匹配")
    if change["extra"]:
        example = change["extra_examples"][0]
        pos = example["position"]
        if "same_as" in example:
            note = f"实交第{pos}项与第{example['same_as']}项相同，超过批准次数"
        else:
            note = f"实交第{pos}项没有对应批准项"
        parts.append(f"多{change['extra']}项，{note}")
    return "。".join(parts)


def compare(actual, spec):
    op, target = spec["op"], spec.get("value")
    if actual is MISSING:
        return op == "absent", "路径不存在"
    kind = KINDS[type(actual)]
    if op in {"exists", "absent"}:
        return op == "exists", "路径存在，类型 " + kind
    if op == "type":
        return kind == target or (target == "number" and kind == "integer"), "类型 " + kind
    if op in {"eq", "one_of"}:
        ok = match(actual, target) if op == "eq" else any(match(actual, x) for x in target)
        return ok, kind + (" 符合指定值" if ok else " 与指定值或类型不符")
    if op in {"min", "max"} and kind in {"integer", "number"}:
        ok = actual >= target if op == "min" else actual <= target
        return ok, "数值" + ("在边界内" if ok else "超出边界")
    if op == "length" and kind in {"string", "array", "object"}:
        return len(actual) == target, f"长度 {len(actual)}"
    if op in {"contains", "forbid", "count"} and kind in {"string", "array"}:
        if kind == "string":
            require(type(target) is str and target, "文本匹配条件应为非空字符串")
            n = actual.count(target)
        else:
            n = sum(match(x, target) for x in actual)
        ok = n == spec["times"] if op == "count" else (n > 0) == (op == "contains")
        return ok, f"出现 {n} 次"
    if op in {"unique", "unordered"} and kind == "array":
        if op == "unordered":
            ok = len(actual) == len(target) and Counter(map(typed, actual)) == Counter(map(typed, target))
            return ok, f"共 {len(actual)} 项，内容及重数" + ("一致" if ok else "不符")
        require(len(actual) <= 65536, "唯一性检查最多支持 65536 个数组元素")
        n = len(actual) - len(set(map(typed, actual)))
        return n == 0, f"多出 {n} 个重复项"
    return False, f"类型 {kind} 不符合 {op} 所需类型"


def distinct(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError("JSON 解码后字段重名")
    return data


def reject(_):
    raise ValueError("JSON 存在非标准数值")


def check(sample, rules):
    require(sample.suffix in {".json", ".md", ".txt"}, "精准需求仅支持 JSON、TXT 和 Markdown")
    require(len(sample.data) <= 2 * 1024**2, "精准需求单件上限 2 MiB")
    source, checks = validate(rules, sample.suffix != ".json")
    try:
        root = sample.data.decode("utf-8-sig")
        if sample.suffix == ".json":
            root = json.loads(
                root, object_pairs_hook=distinct, parse_float=Decimal, parse_constant=reject
            )
    except (ValueError, InvalidOperation) as error:
        msg = "JSON 含重复键" if str(error) == "JSON 解码后字段重名" else "文件格式、编码或数值无效"
        return dict(
            status="fail",
            summary=msg,
            details=dict(technical_pass=False, records={}),
            issues=[dict(expected="可解析的 UTF-8 交付文件", actual=msg, next="检查原件后重试")],
        )

    records, issues, probes = {}, [], []
    peers = None if "bindings" in rules else _plan_lookup(checks)
    for key in dict.fromkeys([*source, *checks]):
        spec = checks.get(key)
        difference = None
        unresolved_path = False
        derived = derive(source[key]) if key in source else None
        linked = False
        binding = rules.get("bindings", {}).get(key)
        path_ok = bool(binding and spec and binding["path"] == spec.get("path", ""))
        if key not in source:
            status, actual = "fail", "条件编号未经原始清单批准"
        elif not spec:
            status, actual = "review", "原始需求缺少验收条件"
        elif spec["op"] == "manual":
            status, actual = "review", "原始需求须人工确认"
        elif binding and not path_ok:
            unresolved_path = True
            status, actual = "review", "条件路径与批准路径不同，本项未检查值或是否缺失，不能据此判错或改件"
        elif derived and not match(derived, {k: v for k, v in spec.items() if k != "path"}):
            status, actual = "fail", "条件与原句中的操作或目标值不符"
        elif (binding and "items" in binding and spec["op"] == "unordered"
              and not same_items(spec["value"], binding["items"])):
            status, actual = "fail", "无序条件与批准清单冲突，请先核对规则，不能据此修改成品"
        else:
            linked = bool(derived)
            try:
                value = _resolve(root, _tokens(spec.get("path", "")), peers)
            except UnboundPlan:
                status, actual = "review", "当前路径指向计划或批准值，同层有对应的实交字段或空占位。请核对原始要求并在bindings中确认验收路径"
            except LookupError:
                status, actual = "fail", "父路径缺失、类型错误或数组下标无效"
            else:
                ok, actual = compare(value, spec)
                if not ok and binding and "items" in binding:
                    difference = list_difference(value, binding["items"])
                elif not ok and spec["op"] == "unordered":
                    difference = list_difference(value, spec["value"])
                if ok and linked and spec["op"] == "length":
                    sentence = source[key].lstrip()
                    if sentence.startswith("数组长度") and type(value) is not list:
                        ok, actual = False, "原句要求数组长度，实交字段不是数组"
                    elif sentence.startswith("字数") and type(value) is not str:
                        ok, actual = False, "原句要求字数，实交字段不是字符串"
                status = "pass" if ok else "fail"
        if status == "pass":
            if binding and "items" in binding and not same_items(value, binding["items"]):
                status, actual = "fail", "实交编号或重复次数与独立清单不符"
                difference = list_difference(value, binding["items"])
            elif len(probes) < 64:
                trials = challenge(value, spec, binding)[:64 - len(probes)]
                probes.extend(dict(id=key, **t) for t in trials)
                if any(t["outcome"] == "survived" for t in trials):
                    actual += "，单项条件过宽，已另用批准明细逐件比对"
        if difference:
            actual += "。" + difference_text(difference)
        records[key] = dict(status=status, source_checked=linked, path_checked=path_ok, actual=actual)
        if difference:
            records[key]["list_difference"] = difference
        if status != "pass":
            issues.append(
                dict(
                    expected=f"满足原始需求 {key}",
                    actual=actual,
                    next=("从1开始按标注位置对照两份清单，核实缺项和多出的项" if difference
                          else "先对照原文、条件与目标路径，再复核成品"),
                )
            )
            if difference:
                issues[-1]["list_difference"] = difference
            if unresolved_path:
                records[key]["reason"] = "path_conflict"
                issues[-1].update(condition=key, status="review", reason="path_conflict",
                                  evaluated=False, next="核准该项路径后重验，其他条件的结论仍有效")
    failed = [k for k, row in records.items() if row["status"] == "fail"]
    review = [k for k, row in records.items() if row["status"] == "review"]
    status = "fail" if failed else "review" if review else "pass"
    summary = f"原始需求 {len(source)} 项，失败 {len(failed)} 项，待确认 {len(review)} 项"
    if any(r.get("reason") == "path_conflict" for r in records.values()):
        groups = []
        for state, label in (("fail", "失败"), ("review", "待核"), ("pass", "符合")):
            keys = [k for k, r in records.items() if r["status"] == state]
            if keys:
                groups.append(label + " " + "、".join(keys[:4]) + ("等" if len(keys) > 4 else ""))
        summary += "。" + "，".join(groups)
    return dict(
        status=status,
        summary=summary,
        issues=issues,
        details=dict(
            technical_pass=status == "pass",
            records=records,
            failed=failed,
            pending=review,
            mutations=dict(
                generated=len(probes),
                cases=probes,
                **{k: sum(t["outcome"] == k for t in probes) for k in ("caught", "allowed", "survived")},
            ),
            levels=(
                [1, 2, 4]
                if status == "pass" and any("items" in b for b in rules.get("bindings", {}).values())
                else [1, 2]
                if status == "pass"
                else [1]
            ),
            scope="仅按已给条件检查。source_checked 仅表示按固定原句复核了操作和目标值，不核实路径与原文来源。",
        ),
    )


def challenge(value, spec, binding):
    """Test sensitivity of the predicate to edits in its approved target."""
    if value is MISSING:
        return []
    trials = []
    if isinstance(value, list) and value:
        trials.append(("漏项", value[:-1]))
        trials.append(("重项", value + [value[0]]))
        for i in range(1, len(value)):
            if not match(value[0], value[i]):
                edited = value.copy()
                edited[i] = value[0]
                trials.append(("等量重复替换", edited))
                break
        else:
            if binding and "items" in binding:
                edited = value.copy()
                edited[0] = None if value[0] is not None else ""
                trials.append(("等量替换明细", edited))
    elif type(value) is int:
        boundary = spec.get("value")
        pivot = boundary if type(boundary) is int else value
        trials = [("边界减一", pivot - 1), ("边界加一", pivot + 1)]
    elif type(value) is str and value:
        trials = [("缺失末字", value[:-1]), ("附加文字", value + "X")]
    elif type(value) is bool:
        trials = [("布尔值翻转", not value)]
    rows = []
    for label, edit in trials:
        if match(edit, value):
            continue
        ok, _ = compare(edit, spec)
        # A passing edit might still meet a deliberately narrow requirement.
        violates = binding and "items" in binding and not same_items(edit, binding["items"])
        rows.append(
            dict(fault=label, outcome="caught" if not ok else "survived" if violates else "allowed")
        )
    return rows


def same_items(actual, approved):
    if not isinstance(actual, list) or len(actual) != len(approved):
        return False

    # Separate implementation from the checker's Counter-based comparison.
    def ordered(values):
        return sorted(json.dumps(v, sort_keys=True, ensure_ascii=True, allow_nan=False) for v in values)

    try:
        return ordered(actual) == ordered(approved)
    except TypeError:
        return False
