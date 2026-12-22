"""Read-only time billing checks. Local wall-clock minutes, no timezone conversion.

A block starts at the check-in time or an integral multiple of block_minutes
afterwards. Classify it by that start, aggregate exact prices and round each
record once, then sum the rounded records. Only the named fields are examined.
"""
from collections import Counter
from datetime import datetime
from decimal import Decimal, Context, localcontext, ROUND_HALF_UP
import math
import re

FIELDS = frozenset(("kind", "block_minutes", "block_price", "minimum_minutes",
                    "night_start", "night_end", "night_multiplier"))
OPTIONAL = frozenset(("source_records", "source_rates"))
MAX_RECORDS = 512
MAX_BLOCKS = 200_000
MAX_ISSUES = 12
CENT = Decimal("0.01")


class Unchecked(Exception):
    def __init__(self, reason, status="unsupported"):
        self.status = status
        super().__init__(reason)


def _clock(s):
    if type(s) is not str or len(s) != 5 or not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", s):
        raise Unchecked("夜间起止时间须为 HH:MM")
    return int(s[:2])*60 + int(s[3:])


def _datetime(s):
    if type(s) is str and len(s) == 16 and re.fullmatch(
            r"[0-9]{4}-[0-9]{2}-[0-9]{2}[ T][0-9]{2}:[0-9]{2}", s):
        try:
            return datetime.fromisoformat(s)
        except ValueError:
            pass
    raise Unchecked("起止时间须为有效的本地日期和分钟 YYYY-MM-DD HH:MM", "fail")


def _minutes(value, minimum):
    if type(value) is not int or not minimum <= value <= 10_000_000:
        raise Unchecked(f"分钟参数须为 {minimum} 至 10000000 的整数")
    return value


def _number(value, name, money=False):
    # Limit representation and magnitude before performing any arithmetic.
    status = "fail" if money else "unsupported"
    if type(value) is int and value.bit_length() > 64:
        raise Unchecked("数值超出范围")
    if type(value) is str:
        if len(value) > 32:
            raise Unchecked("数值文本过长")
        if not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", value):
            raise Unchecked(name+" 须为非负十进制数", status)
    elif type(value) is Decimal:
        if not value.is_finite():
            raise Unchecked(name+" 须为有限数值", status)
    elif type(value) not in (int, float) or not math.isfinite(value):
        raise Unchecked(name+" 须为有限数值", status)
    d = value if type(value) is Decimal else Decimal(str(value))
    if d < 0:
        raise Unchecked(name+" 不能为负数", status)
    if d.adjusted() > 14 or d.as_tuple().exponent < -12:
        raise Unchecked(name+" 超出支持的数值范围")
    if money and d != d.quantize(CENT):
        raise Unchecked(name+" 实收金额须精确到分", "fail")
    return d


def _missing(obj, keys):
    return [k for k in sorted(keys) if obj.get(k) is None or
            (type(obj[k]) is str and len(obj[k]) == 0)]


def _issue(issues, status, reason, expected="可核对的计费记录和明确的规则",
           action="核对原始要求和数据，补齐后用同一规则复测。"):
    if len(issues) < MAX_ISSUES:
        issues.append({"expected": expected, "actual": reason, "next": action,
                       "level": status, "code": "time_billing"})


def _rates(rules):
    step = _minutes(rules["block_minutes"], 1)
    minimum = _minutes(rules["minimum_minutes"], 0)
    price = _number(rules["block_price"], "block_price")
    factor = _number(rules["night_multiplier"], "night_multiplier")
    begin, end = _clock(rules["night_start"]), _clock(rules["night_end"])
    if begin == end:
        raise Unchecked("夜间起止相同，请先明确夜间区间", "review")
    return dict(block_minutes=step, minimum_minutes=minimum, block_price=price,
                night_multiplier=factor, night_start=begin, night_end=end)


def _source(rows):
    """Match wall-clock minute pairs with multiplicity. No extra file access."""
    if type(rows) is not list or not 1 <= len(rows) <= MAX_RECORDS:
        raise Unchecked("source_records 必须是非空的原始起止时间清单")
    counts = Counter()
    for i, row in enumerate(rows, 1):
        if type(row) is not dict or set(row) != {"start", "end"}:
            raise Unchecked(f"原始清单第 {i} 项仅接受 start 和 end")
        try:
            pair = _datetime(row["start"]), _datetime(row["end"])
        except Unchecked as exc:
            raise Unchecked(f"原始清单第 {i} 项时间无效") from exc
        if pair[1] <= pair[0]:
            raise Unchecked(f"原始清单第 {i} 项结束时间须晚于开始时间")
        counts[pair] += 1
    return counts


def _diff(counts):
    return [dict(start=a.isoformat(" ", "minutes"), end=b.isoformat(" ", "minutes"), count=n)
            for (a,b),n in sorted(counts.items())[:MAX_ISSUES]]


def _check(data, rules, details, issues):
    if type(rules) is not dict or rules.keys() - FIELDS - OPTIONAL:
        raise Unchecked("计费条件含未支持的字段或结构")
    missing = _missing(rules, FIELDS)
    if missing:
        raise Unchecked("未验，缺少规则 " + "、".join(missing), "review")
    if rules["kind"] != "time_billing":
        raise Unchecked("不支持的计费类型")
    rates = _rates(rules)
    step, minimum = rates["block_minutes"], rates["minimum_minutes"]
    price, factor = rates["block_price"], rates["night_multiplier"]
    begin, end = rates["night_start"], rates["night_end"]
    if "source_rates" in rules:
        original = rules["source_rates"]
        if type(original) is not dict or set(original) != FIELDS - {"kind"}:
            raise Unchecked("source_rates 需要原始的六项计费参数")
        try:
            expected_rates = _rates(original)
        except Unchecked as exc:
            raise Unchecked("原始费率无效，未核对") from exc
        changed = sorted(k for k in rates if rates[k] != expected_rates[k])
        details["rates_check"] = dict(status="fail" if changed else "pass", fields=changed)
        if changed:
            _issue(issues, "fail", "计费参数不符：" + "、".join(changed),
                   "参数与原始费率一致", "先核对原始要求与传入参数，勿按错误参数修改账单。")
    reference = _source(rules["source_records"]) if "source_records" in rules else None
    observed = Counter()
    span = (end - begin) % 1440
    if type(data) is dict:
        if len(data) > 32:
            raise Unchecked("账单字段数量超限")
        rows = data.get("records")
    else:
        rows = data
    if rows is None:
        raise Unchecked("未提供 records", "review")
    if type(rows) is not list or len(rows) > MAX_RECORDS:
        raise Unchecked(f"需要不超过 {MAX_RECORDS} 条记录的数组")
    if not rows and reference is None:
        raise Unchecked("记录为空，未验", "review")
    details["count"] = len(rows)
    total = Decimal(0)
    used = 0
    bad = 0
    for i, row in enumerate(rows, 1):
        label = f"第 {i} 单"
        if type(row) is not dict or len(row) > 32:
            raise Unchecked(label+" 结构不受支持")
        missing = _missing(row, ("start", "end", "amount"))
        if missing:
            raise Unchecked(label+" 缺少 "+"、".join(missing), "review")
        try:
            start, stop = _datetime(row["start"]), _datetime(row["end"])
            paid = _number(row["amount"], "amount", True)
        except Unchecked as exc:
            raise Unchecked(label+" "+str(exc), exc.status) from exc
        diff = stop - start
        minutes = diff.days*1440 + diff.seconds//60
        if minutes <= 0:
            raise Unchecked(label+" 结束时间须晚于开始时间", "fail")
        observed[start, stop] += 1
        blocks = (max(minutes, minimum)+step-1)//step
        used += blocks
        if used > MAX_BLOCKS:
            raise Unchecked(f"累计计费块超过 {MAX_BLOCKS}，请分批复核")
        offset = start.hour*60 + start.minute - begin
        nights = sum((offset + j*step) % 1440 < span for j in range(blocks))
        due = (price * (blocks - nights + nights*factor)).quantize(CENT, rounding=ROUND_HALF_UP)
        total += due
        details["records"].append(dict(index=i, minutes=minutes, blocks=blocks,
            night_blocks=nights, expected=f"{due:.2f}", actual=f"{paid:.2f}", matched=paid == due))
        if paid != due:
            bad += 1
            _issue(issues, "fail", f"{label}实收 {paid:.2f} 元", f"{label}应收 {due:.2f} 元",
                   "检查最低时长、整块进位和每块开始时刻的费率。")
    details.update(expected_total=f"{total:.2f}", mismatches=bad)
    if reference is not None:
        lost, extra = reference - observed, observed - reference
        details["records_check"] = dict(status="fail" if lost or extra else "pass",
            missing_count=lost.total(), extra_count=extra.total(),
            missing=_diff(lost), extra=_diff(extra))
        if lost or extra:
            _issue(issues, "fail", f"漏 {lost.total()} 单，多出 {extra.total()} 单",
                   "起止时间与出现次数均对应", "按原始记录排查漏单、重单或起止时间变化。")
    if type(data) is dict and "total" in data:
        if _missing(data, ("total",)):
            raise Unchecked("total 为空，总额未验", "review")
        actual = _number(data["total"], "total", True)
        details.update(actual_total=f"{actual:.2f}", total_matched=actual == total)
        if actual != total:
            _issue(issues, "fail", f"账单总额 {actual:.2f} 元", f"逐单应收合计 {total:.2f} 元",
                   "逐单四舍五入到分，再核对汇总。")
    summary = f"核对 {len(rows)} 单，{bad} 单金额不符，按传入费率应收合计 {total:.2f} 元"
    if "total_matched" in details:
        summary += "，总额相符" if details["total_matched"] else "，总额不符"
    return ("fail" if issues else "pass"), summary


def inspect_data(data: object, rules: dict) -> dict:
    """Inspect parsed JSON in memory. Never read files or evaluate supplied code."""
    details, issues = {"records": []}, []
    for key in ("rates", "records"):
        supplied = isinstance(rules, dict) and "source_" + key in rules
        details[key + "_check"] = {"status": "unchecked" if supplied else "not_provided"}
    with localcontext(Context(prec=72, rounding=ROUND_HALF_UP)):
        try:
            status, summary = _check(data, rules, details, issues)
        except Unchecked as exc:
            status = "fail" if issues else exc.status
            summary = str(exc)
            if issues:
                summary = "已发现计费不符，另有未完成项。" + summary
            _issue(issues, exc.status, str(exc))
    labels = {"pass": "一致", "fail": "不符", "unchecked": "未完成", "not_provided": "未提供"}
    summary += " · 原始费率" + labels[details["rates_check"]["status"]]
    comparison = details["records_check"]
    summary += " · 原始清单" + labels[comparison["status"]]
    if comparison["status"] == "fail":
        summary += f"（漏 {comparison['missing_count']} 单，多出 {comparison['extra_count']} 单）"
    details["technical_pass"] = status == "pass"
    return dict(status=status, summary=summary, details=details, issues=issues)
