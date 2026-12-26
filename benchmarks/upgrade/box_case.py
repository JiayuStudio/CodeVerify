"""Reproduce a boundary case from the published A2 inputs and both rounds, offline."""

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "assisted"), str(HERE.parents[1] / "codeverify-stepcode")]
import reference
from cv_checks import arithmetic, equivalence
from engines import read, check, sha
from evaluate import encode


def example():
    group = read(HERE / "pricing.json")["A"]
    check(sha(encode(group["input"])) == group["source"], "source mismatch")
    row = group["input"]["A2"]
    gold = group["reference"]["A2"]
    spec = row["spec"]
    variables, samples, approved = equivalence.prepare(spec)
    rewritten = arithmetic.parse(row["candidates"]["initial"], variables)
    for doc in (approved, rewritten):
        check(
            len(samples) == 5 and not arithmetic.check(doc, samples)[1], "one of the five examples changed"
        )
    assessment = equivalence.compare(spec, row["candidates"], "deep")["assessments"]["initial"]
    check(assessment["status"] == "fail", "difference not detected")
    issue = assessment["errors"][0]
    trial = [issue["input"]["n"], issue["input"]["z"], issue["expected"], issue["actual"]]
    check(reference.migration(gold, trial) == "right", "invalid engine witness")
    # Show the answer the model actually submitted. Its counterexample
    # need not be the first one the engine found.
    records = [r for r in read(HERE / "submissions.json") if r["group"] == "A"]
    check(
        len(records) == 4 and all(r["source"] == group["source"] and r["accepted"] for r in records),
        "incomplete A2",
    )
    answers = {(r["repeat"], r["version"]): r["answers"]["A2"] for r in records}
    results = [[reference.migration(gold, answers[i, v]) for v in ("0.9.0", "1.0.0")] for i in (1, 2)]
    check(results == [["right", "right"], ["false_approval", "right"]], "A2 answers changed")
    n, z, before, after = answers[2, "1.0.0"]
    check((n, z, before, after) == (2856, 24727, 24852, 24977), "recorded input and charges")
    # Materialize the demonstration from the same interpreters as the test.
    # Check all points by an independent calculation with the problem coefficients.
    readings = []
    for count in range(n - 2, n + 3):
        point = {"n": count, "z": z}
        old = arithmetic.attempt(approved, point)
        new = arithmetic.attempt(rewritten, point)
        check((old, new) == reference.values(gold["params"], count, z), "reference values")
        check(
            old == z + 125 * ((count + n - 1) // n) and new == z + 125 * (count // n + 1),
            "formula reduction",
        )
        readings.append({"n": count, "baseline": old, "candidate": new, "difference": new - old})
    return {
        "case": "A2",
        "area": z,
        "capacity": n,
        "unit": 125,
        "samples": len(samples),
        "rounds": results,
        "points": readings,
    }


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    result = example()
    print("A2 · 冷链整箱计价 · 区域", result["area"])
    print("两式都符合原先的5个样例。比较整箱边界时，得到以下结果。")
    print("数量      基准     改写      差额")
    for r in result["points"]:
        print(f"{r['n']:4}   {r['baseline']:7}  {r['candidate']:7}   {r['difference']:+5}")
    print("Step 5配两版各跑两轮，第一轮都答对。第二轮配0.9时误判等价，配1.0时提交了整箱反例。")
