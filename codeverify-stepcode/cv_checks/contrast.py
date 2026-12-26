"""Demonstrate an unresolved observation using two replayed extensions.

A hypothetical example is never added to the receipt's observations. Only
previously absent keys or a missing suffix may be supplied. Require both an
actual pass and an actual failure of the same predicates before reporting.
"""

from copy import deepcopy

from .audit_core import Report, canon, same, sha

MAX_BYTES = 65536
SUPPORTED = (
    "crossfile",
    "statistics",
    "bom",
    "av_qc",
    "performance",
    "presentation",
    "workflow",
    "persistence",
)


def extends(observed, possible):
    """Existing values, keys and array positions are immutable, including JSON types."""
    if type(observed) is not type(possible):
        return False
    if isinstance(observed, dict):
        return observed.keys() <= possible.keys() and all(
            extends(v, possible[k]) for k, v in observed.items()
        )
    if isinstance(observed, list):
        return len(observed) <= len(possible) and all(
            extends(v, possible[i]) for i, v in enumerate(observed)
        )
    return same(observed, possible)


def _add(x, path, good, bad, question, labels):
    """Only a single absent field may be supplied."""
    a, b = deepcopy(x), deepcopy(x)
    left, right = a, b
    for key in path[:-1]:
        left, right = left[key], right[key]
    k = path[-1]
    if type(left) is not dict or k in left:
        return
    left[k], right[k] = deepcopy(good), deepcopy(bad)
    return a, b, path, question, labels


def _crossfile(e, x):
    docs = x["documents"]
    for rel in e["relations"].values():
        if "value" not in rel or rel.get("op", "same") not in ("sum", "same"):
            continue
        known, absent = [], []
        for d, f in rel["refs"]:
            if d not in docs:
                return
            fields = docs[d]["fields"]
            if f not in fields:
                absent.append((d, f))
            else:
                known.append(fields[f])
        if len(absent) != 1:
            continue
        d, f = absent[0]
        value = rel["value"]
        if rel.get("op") == "sum":
            if type(value) is not int or any(type(n) is not int for n in known):
                return
            value -= sum(known)
        if type(value) is int:
            bad = value + 1
            labels = (f"假设该字段为{value}", f"假设该字段为{bad}")
        elif type(value) is str:
            bad = value + "?"
            labels = ("假设与批准值相同", "假设与批准值不同")
        else:
            return
        return _add(
            x,
            ["documents", d, "fields", f],
            value,
            bad,
            "请从对应文件重新读取缺失字段，不能用合计倒推值代填。",
            labels,
        )


def _performance(e, x):
    rows = x["samples"]
    gap = e["min_samples"] - len(rows)
    if not 0 < gap <= 32:
        return
    last = rows[-1] if rows else {}
    end = max(last.get("at_ms", 0), (rows[0].get("at_ms", 0) if rows else 0) + e.get("min_duration_ms", 0))
    add = []
    for i in range(gap):
        row = dict(ms=0, ok=True, rss_kb=last.get("rss_kb", 0))
        if "cpu_pct" in e:
            row["cpu_pct"] = 0
        if "min_duration_ms" in e:
            row["at_ms"] = end + i
        add.append(row)
    a = dict(samples=deepcopy(rows) + add)
    b = deepcopy(a)
    b["samples"][-1]["ms"] = e["max_ms"] + 1
    return (
        a,
        b,
        ["samples", len(rows)],
        f"请补齐至少{gap}次真实采样，核对实际峰值及P95。",
        (f"假设补足{gap}次且新增延迟为0毫秒", f"假设新增样本中有一次延迟为{e['max_ms'] + 1}毫秒"),
    )


def _pair(domain, e, x):
    if domain == "crossfile":
        return _crossfile(e, x)
    if domain == "performance":
        return _performance(e, x)
    if domain == "statistics" and "chart" not in x:
        values = {k: v["ratio"] for k, v in x["results"].items()}
        if values:
            key = sorted(values)[0]
            return _add(
                x,
                ["chart"],
                values,
                {**values, key: values[key] + 1},
                "请从实际图表回读各组比率。",
                ("假设均与重算值相符", "假设一组高出一个计量单位"),
            )
    if domain == "bom" and "drawing" not in x:
        values = {block: x["materials"][part]["qty"] for part, block in e["drawing"].items()}
        if values:
            key = sorted(values)[0]
            return _add(
                x,
                ["drawing"],
                values,
                {**values, key: values[key] + 1},
                "请按实际图块编号重新计数。",
                ("假设计数均相符", "假设多出一个图块"),
            )
    if domain == "workflow" and "readback" not in x:
        jobs = list(e["jobs"])
        return _add(
            x,
            ["readback"],
            jobs,
            jobs + jobs[:1],
            "请独立回读落地步骤及各自出现次数。",
            ("假设每步各落地一次", "假设有一步重复落地"),
        )
    if domain == "persistence" and "reopened" not in x:
        rows = x["committed"]
        return _add(
            x,
            ["reopened"],
            rows,
            rows[:-1] if rows else [{e["key"]: "residue"}],
            "请断开后重新连接，独立读表并核对主键。",
            ("假设与提交后结果相同", "假设重开后少一行" if rows else "假设重开后多一行"),
        )
    if domain == "presentation":
        gaps = [i for i, p in enumerate(x["pages"]) if "master" not in p]
        if len(gaps) == 1:
            i = gaps[0]
            wanted = e["masters"][i]
            return _add(
                x,
                ["pages", i, "master"],
                wanted,
                wanted + "?",
                f"请读取第{i + 1}页实际关联的母版。",
                ("假设母版相符", "假设指向另一母版"),
            )
    if domain == "av_qc":
        for k in (
            "peak_dbtp100",
            "loudness_lufs100",
            "duration_ms",
            "repeat_ms",
            "silence_ms",
            "black_ms",
            "freeze_ms",
        ):
            target = k if k in e else "max_" + k
            if k not in x and target in e:
                tol = (
                    e.get("loudness_tolerance", 0)
                    if k == "loudness_lufs100"
                    else e["tolerance_ms"]
                    if k == "duration_ms"
                    else 0
                )
                value = e[target]
                return _add(
                    x,
                    [k],
                    value,
                    value + tol + 1,
                    "请对交付原片重新测量缺失指标，并沿用原单位。",
                    (f"假设读数为{value}", f"假设读数为{value + tol + 1}"),
                )


def demonstrate(domain, e, x, evaluate, stress):
    """Only return a diagnostic if two valid completions actually disagree."""
    if domain not in SUPPORTED:
        return
    try:
        if len(canon([e, x]).encode()) > MAX_BYTES:
            return
        pair = _pair(domain, e, x)
        if pair is None:
            return
        a, b, path, question, labels = pair
        cases = []
        for variant, need, label in zip((a, b), ("pass", "fail"), labels):
            data = canon(variant).encode()
            if len(data) > 2 * MAX_BYTES or not extends(x, variant):
                return
            t = Report()
            evaluate(t, variant)
            if not t.records or t.status != need:
                return
            probes = t.challenge(variant, evaluate, stress=stress)
            if probes.get("survived") or probes.get("unverified"):
                return
            cases.append(dict(scenario=label, outcome=t.status, example_sha256=sha(data)))
        return dict(
            kind="underdetermined",
            hypothetical=True,
            observed_status="review",
            missing_at=path,
            question=question,
            alternatives=cases,
            scope="以下均为假设，未改动已知观测。两种补全会得出相反结果，须取回缺失原件再判。",
        )
    except (KeyError, IndexError, TypeError, ValueError, AttributeError, ArithmeticError, RecursionError):
        # A missing explanation can never suppress a finding or a request for evidence.
        return
