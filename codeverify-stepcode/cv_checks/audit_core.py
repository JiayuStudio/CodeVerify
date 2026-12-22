"""Small, deterministic checks. No eval, code from a subject or network access."""

import hashlib
import json
import re
from collections import Counter
from copy import deepcopy


def need(ok, label="条件或证据字段无效，请对照域示例"):
    if not ok:
        raise ValueError(label)


def shape(x, keys, optional=""):
    required = set(keys.split())
    need(
        type(x) is dict and required <= x.keys() <= required | set(optional.split()),
        "必需字段 " + keys + ("，可选 " + optional if optional else ""),
    )
    return x


def integer(x, lo=0, hi=10**15):
    need(type(x) is int and lo <= x <= hi, "需要范围内的整数")
    return x


def name(x):
    need(type(x) is str and 0 < len(x) <= 256 and x.strip(), "需要非空名称")
    return x


def seq(x, lo=1, hi=2048):
    need(type(x) is list and lo <= len(x) <= hi, "列表大小不符合要求")
    return x


def mapping(x):
    need(type(x) is dict and 0 < len(x) <= 2048, "需要非空映射")
    for k in x:
        name(k)
    return x


def unique(pairs):
    d = dict(pairs)
    need(len(d) == len(pairs), "不接受重复键")
    return d


def reject(_):
    raise ValueError("小数请先转换为明确的整数单位")


def read(data):
    need(len(data) <= 2 * 1024**2, "JSON 超过2 MiB")
    return json.loads(
        data.decode("utf-8-sig"), object_pairs_hook=unique, parse_float=reject, parse_constant=reject
    )


def canon(x):
    return json.dumps(x, ensure_ascii=False, separators=(",", ":"), sort_keys=True, allow_nan=False)


def sha(b):
    return hashlib.sha256(b).hexdigest()


def digest(s):
    need(type(s) is str and re.fullmatch(r"[a-f0-9]{64}", s), "需要小写SHA-256摘要")
    return s


def short(x):
    s = canon(x)
    return x if len(s) <= 160 else dict(length=len(s), sha256=sha(s.encode()))


class Report:
    def __init__(self, mutate=True):
        self.records = []
        self.probes = []
        self.mutate = mutate

    def test(self, title, ok, expected, actual, level=2, method="规则对照", pending=False):
        status = "review" if pending else ("pass" if ok else "fail")
        self.records.append(
            dict(
                check=title,
                status=status,
                expected=short(expected),
                actual=short(actual),
                level=level,
                method=method,
            )
        )

    def eq(self, title, expected, actual, **options):
        self.test(title, canon(actual) == canon(expected), expected, actual, **options)

    def cross(self, title, expected, actual, method):
        self.eq(title, expected, actual, level=4, method=method)

    def more(self, title, what):
        self.test(title, False, what, "未提供或未覆盖", pending=True)

    def fault(self, label, path, value):
        # Exactly one semantic edit. Never write a mutant to the caller's file.
        if self.mutate and len(self.probes) < 16:
            self.probes.append((label, path, value))

    def identities(self, title, target, actual):
        expected, observed = Counter(map(canon, target)), Counter(map(canon, actual))
        self.test(
            title,
            expected == observed,
            len(target),
            dict(
                count=len(actual),
                missing=list((expected - observed).elements())[:8],
                extra=list((observed - expected).elements())[:8],
            ),
        )

    @property
    def status(self):
        states = {r["status"] for r in self.records}
        return "fail" if "fail" in states else "review" if "review" in states else "pass"

    def challenge(self, data, evaluate):
        trials = []
        if self.status == "fail":
            return dict(state="blocked", reason="先修复原始失败项", cases=[])
        for label, path, replacement in self.probes:
            alternate = deepcopy(data)
            node = alternate
            for key in path[:-1]:
                node = node[key]
            old = node[path[-1]]
            if canon(old) == canon(replacement):
                continue
            node[path[-1]] = replacement
            row = dict(fault=label, path=path, before=short(old), after=short(replacement))
            try:
                again = Report(False)
                evaluate(again, alternate)
                failures = [r["check"] for r in again.records if r["status"] == "fail"]
                row.update(outcome="caught" if failures else "survived", detected_by=failures[:5])
            except (ValueError, TypeError, KeyError, IndexError, ArithmeticError):
                row.update(outcome="unverified")
            trials.append(row)
        counts = Counter(t["outcome"] for t in trials)
        return dict(
            state="tested" if trials else "not_applicable",
            generated=len(trials),
            caught=counts["caught"],
            survived=counts["survived"],
            unverified=counts["unverified"],
            cases=trials,
        )
