"""Replay the supplementary unassisted run next to 0.9 and 1.0. No live requests."""

import csv
import io
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import replay as paired
from evaluate import check, digest, encode, load, USAGE

VERSIONS = ("solo", *paired.ARMS)


def question(data, plugin):
    # Same handover, business constraints, calculator and output format. The evaluation
    # tool is the only optional instruction. The later baseline was collected separately.
    text = (
        "迁移六份审批过的整数计价规则。请判断每份改写candidates.initial能否在所有合法输入上和spec.reference处处相等。两个变量n,z均取对应闭区间内的任意整数。cases仅是少量已知样例。发现不等时必须给出一对合法输入及准确旧值、新值。全域相同写E，无法得出结论写R。不允许用随机抽测的相同输出证明相等。\n"
        "整数表达式按Python语义。//向下取整，ceildiv向上，rounddiv表示就近取整刚好半数时远离零，%为非负余数。绝对值、最小值、最大值及分支语义不变。请注意负数的取整方向及临界值。\n"
        "请实际调用calculate编写并执行JavaScript程序复算，直接使用data读取原始输入或参数。可先用return Object.keys(data)检查本批原编号。可多次计算，单次20秒CPU。应仔细核对各条件边界和舍入等式。\n"
    )
    if plugin:
        text += "请另外实际调用一次cv_evidence读取本版核验结果。json_format只说明文件结构，业务比对另看comparison。工具专项不支持或未解决时，请自行编程或推导后判断，不得把格式可读判为业务等价。任何建议均须核实，最终由你决定。\n"
    return (
        text
        + "最终只交一个JSON对象，键逐字使用下列六个原编号。每项值为字符串E或R，或四个整数的数组[n,z,基准输出,改写输出]。不另写说明。原编号为"
        + ",".join(data)
        + "。\n"
    ).encode() + encode(data)


def diff(a, b, n):
    return dict(
        change_pp=round(100 * (b - a) / n, 4), relative_pct=round(100 * (b - a) / a, 4) if a else None
    )


def block(index, scores, rounds):
    rows = {}
    items = {}
    for v in VERSIONS:
        group = [r for (g, i, k), r in index.items() if k == v and i in rounds]
        cost = paired.meter(group, 3)
        collected = {
            (i, k): q
            for (g, i, a), vals in scores.items()
            if i in rounds and a == v
            for k, q in vals.items()
        }
        items[v] = collected
        rows[v] = dict(
            total=len(collected),
            counts=paired.count(collected),
            tokens=cost["reported"]["totalTokens"],
            receipts=sum(bool(r["accepted"]) for r in group),
            calculator=sum(
                any(t["calculate"] and t["state"] == "accepted" for t in r["attempts"]) for r in group
            ),
            cv=sum(any(t["tool_ok"] and t["state"] == "accepted" for t in r["attempts"]) for r in group),
            meter=cost,
        )
    deltas = {}
    for a, b in [("solo", "1.0.0"), ("0.9.0", "1.0.0"), ("solo", "0.9.0")]:
        left, right = items[a], items[b]
        check(left.keys() == right.keys() and len(left) == 48 * len(rounds), "matched handovers")
        fixes = []
        drops = []
        for i, k in sorted(left):
            if (left[i, k] == "right") != (right[i, k] == "right"):
                (fixes if right[i, k] == "right" else drops).append([i, k])
        x, y = rows[a], rows[b]
        gain = diff(x["counts"]["right"], y["counts"]["right"], len(left))
        delta = diff(x["tokens"], y["tokens"], 1)["relative_pct"]
        deltas[a + "_to_" + b] = dict(**gain, tokens_pct=delta, corrected=fixes, regressed=drops)
    return dict(versions=rows, changes=deltas)


def results():
    main, _ = paired.recompute()
    supplemental = load((HERE / "solo.json").read_bytes())
    extra = supplemental["unused"]
    check(
        [extra[k] for k in ("set", "group", "repeat", "state")] == ["original", "B", 1, "unused"],
        "unnecessary duplicate",
    )
    v = extra["usage"]
    check(
        set(v) == set(USAGE)
        and all(type(n) is int and n >= 0 for n in v.values())
        and sum(v[k] for k in USAGE[:-1]) == v["totalTokens"] == 45782,
        "duplicate usage",
    )
    standalone = supplemental["records"]
    check(len(standalone) == 32 and all(row["version"] == "solo" for row in standalone), "baseline scope")
    val = load(paired.VALIDATION.read_bytes())
    original = load(paired.DATA.read_bytes())
    result = {"unused": extra}
    buf = io.StringIO(newline="")
    table = csv.writer(buf, lineterminator="\n")
    table.writerow(["set", "task", "repeat", "arm", "attempt", "cv_used", "rule", "decision"])
    for series in ("original", "validation"):
        joined = [r for r in standalone if r["series"] == series] + (
            load(paired.DECISIONS.read_bytes())
            if series == "original"
            else sum((s["submissions"] for s in val), [])
        )
        index = {(r["group"], r["repeat"], r["version"]): r for r in joined}
        check(
            len(joined) == len(index) == 48
            and set(index) == {(g, i, v) for g in paired.GROUPS for i in (1, 2) for v in VERSIONS},
            "three arms",
        )
        scores = {}
        for (g, i, v), row in sorted(index.items()):
            source = dict((original if series == "original" else val[i - 1]["pricing"])[g])
            source["prompt"] = digest(question(source["input"], v != "solo"))
            if v == "solo":
                check(all(a["cv"] == 0 and not a["tool_ok"] for a in row["attempts"]), "tool isolation")
            paired.grade_record(series, table, scores, g, i, v, row, source)
        result[series] = dict(
            all=block(index, scores, [1, 2]), rounds=[block(index, scores, [i]) for i in (1, 2)]
        )
        for arm in paired.ARMS:
            base = (main if series == "original" else main["validation"])["all"]["versions"][arm]
            q = result[series]["all"]["versions"][arm]
            check(q["counts"] == base["all"] and q["meter"] == base["cost"], "published results")
    return result, buf.getvalue()


if __name__ == "__main__":
    counts, table = results()
    check(
        encode(counts, True) == encode(load((HERE / "with_without.json").read_bytes()), True),
        "published summary",
    )
    check(table == (HERE / "with_without.csv").read_text(encoding="utf-8"), "decisions")
    for name in ("original", "validation"):
        print(
            name,
            [
                (k, v["counts"]["right"], v["total"], v["tokens"])
                for k, v in counts[name]["all"]["versions"].items()
            ],
        )
