"""Small, deterministic checks. No eval, code from a subject or network access."""

import hashlib
import json
import re
from collections import Counter, defaultdict
from itertools import combinations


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


def mapping(x, *, allow_empty=False):
    need(type(x) is dict and len(x) <= 2048 and (allow_empty or x), "映射为空或大小不符")
    for k in x:
        name(k)
    return x


def unique(pairs):
    d = dict(pairs)
    need(len(d) == len(pairs), "不接受重复键")
    return d


def reject(_):
    raise ValueError("小数请先转换为明确的整数单位")


def read(data, *, parse_float=reject):
    need(len(data) <= 2 * 1024**2, "JSON 超过2 MiB")
    return json.loads(
        data.decode("utf-8-sig"),
        object_pairs_hook=unique,
        parse_float=parse_float,
        parse_constant=reject,
    )


def canon(x):
    return json.dumps(x, ensure_ascii=False, separators=(",", ":"), sort_keys=True, allow_nan=False)


def sha(b):
    return hashlib.sha256(b).hexdigest()


def digest(s):
    need(type(s) is str and re.fullmatch(r"[a-f0-9]{64}", s), "需要小写SHA-256摘要")
    return s


def short(x):
    if x is None or type(x) is bool or (type(x) is int and x.bit_length() <= 512):
        return x
    s = canon(x)
    return x if len(s) <= 160 else dict(length=len(s), sha256=sha(s.encode()))


def same(a, b):
    # Python considers 1 and True equal. Preserve JSON types even in nested values.
    if type(a) in (str, int, bool, type(None)):
        return type(a) is type(b) and a == b
    if type(a) in (list, dict) and type(a) is type(b) and a != b:
        return False
    return canon(a) == canon(b)


def select_probes(probes):
    """Spread a bounded budget over fault types and positions, including the last record."""
    if len(probes) <= 16:
        return probes
    groups = defaultdict(list)
    for probe in probes:
        groups[probe[0]].append(probe)
    chosen = []
    for i, group in enumerate(sorted(groups.values(), key=len)):
        count = min(len(group), (16 - len(chosen)) // (len(groups) - i))
        for j in range(count):
            chosen.append(group[j * (len(group) - 1) // max(1, count - 1)])
    return chosen


class Report:
    def __init__(self, mutate=True, *, changed=(), prepared=None):
        self.records = []
        self.probes = []
        self.mutate = mutate
        self.suffix = ".json"
        # Only the original evaluation may prepare an immutable plan for its own probes.
        self.changed = changed
        self.prepared = prepared

    def touches(self, *prefix):
        """A branch must be rechecked if the edit is inside it or replaced an ancestor."""
        n = min(len(prefix), len(self.changed))
        return self.changed[:n] == prefix[:n]

    def test(self, title, ok, expected, actual, level=2, method="规则对照", pending=False):
        status = "review" if pending else ("pass" if ok else "fail")
        if not self.mutate:
            # Rechecks use the same predicates. Only diagnostics are needed for the mutant.
            if status != "pass":
                self.records.append(dict(check=title, status=status))
            return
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
        self.test(title, same(actual, expected), expected, actual, **options)

    def cross(self, title, expected, actual, method):
        self.eq(title, expected, actual, level=4, method=method)

    def more(self, title, what):
        self.test(title, False, what, "未提供或未覆盖", pending=True)

    def fault(self, label, path, value):
        # Exactly one semantic edit. Never write a mutant to the caller's file.
        if self.mutate:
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

    def challenge(self, data, evaluate, *, include_values=True, stress=False):
        trials = []
        if self.status == "fail":
            return dict(state="blocked", reason="先修复原始失败项", cases=[])
        edits = []
        for label, path, replacement in select_probes(self.probes):
            # Evaluators are read-only. Copy just the containers on the edited path,
            # preserving aliases elsewhere (e.g. same input used as a second readback).
            alternate = data.copy()
            node = alternate
            for key in path[:-1]:
                node[key] = node[key].copy()
                node = node[key]
            old = node[path[-1]]
            if same(old, replacement):
                continue
            edits.append((label, path, replacement))
            node[path[-1]] = replacement
            row = dict(fault=label, path=path)
            if include_values:
                row.update(before=short(old), after=short(replacement))
            try:
                again = Report(False, changed=tuple(path), prepared=self.prepared)
                evaluate(again, alternate)
                failures = [r["check"] for r in again.records if r["status"] == "fail"]
                row.update(outcome="caught" if failures else "survived", detected_by=failures[:5])
            except (ValueError, TypeError, KeyError, IndexError, ArithmeticError):
                row.update(outcome="unverified")
            trials.append(row)
        singles = len(trials)
        if stress and len(edits) > 1:
            # Prefer combinations that affect different conditions. Overlapping patches
            # do not commute and could erase one another. All checks are rerun.
            for size, limit in ((2, 5), (3, 3)):
                chosen = 0
                candidates = sorted(
                    combinations(edits, size),
                    key=lambda group: -len({v[0] for v in group}) - len({v[1][0] for v in group}),
                )
                for group in candidates:
                    if any(
                        a[: min(len(a), len(b))] == b[: min(len(a), len(b))]
                        for (_, a, _), (_, b, _) in combinations(group, 2)
                    ):
                        continue
                    alternate = data.copy()
                    steps = []
                    for label, path, replacement in group:
                        node = alternate
                        for key in path[:-1]:
                            node[key] = node[key].copy()
                            node = node[key]
                        step = dict(fault=label, path=path)
                        if include_values:
                            step.update(before=short(node[path[-1]]), after=short(replacement))
                        node[path[-1]] = replacement
                        steps.append(step)
                    row = dict(fault="组合反例", steps=steps)
                    try:
                        again = Report(False)
                        evaluate(again, alternate)
                        errors = [r["check"] for r in again.records if r["status"] == "fail"]
                        row.update(outcome="caught" if errors else "survived", detected_by=errors[:5])
                    except (ValueError, TypeError, KeyError, IndexError, ArithmeticError):
                        row.update(outcome="unverified")
                    trials.append(row)
                    chosen += 1
                    if chosen >= limit:
                        break
        counts = Counter(t["outcome"] for t in trials)
        return dict(
            state="tested" if trials else "not_applicable",
            generated=len(trials),
            combined=len(trials) - singles,
            caught=counts["caught"],
            survived=counts["survived"],
            unverified=counts["unverified"],
            cases=trials,
        )
