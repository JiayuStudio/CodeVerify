"""Verify the sealed inputs, rescore the delivered objects and reproduce both tables offline.

    python -IB benchmarks/assisted/replay.py

Includes timeouts and unsuccessful protocols. No credentials, browser, external solvers or network.
"""

import csv
import io
import re
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import reference
from evaluate import (
    CLIENTS,
    DESIGN,
    FIELD,
    FILE,
    USAGE,
    check,
    digest,
    evaluate,
    load,
    material,
)

RECORDS = HERE / "records.json"
MODELS = {"S": "Step 5", "D": "DeepSeek V4.1 Flash", "amoo": "Amoo", "studio": "Step Studio"}
SCOPES = {"primary": 3, "restored": 6, "first_attempt": 1}
SCALES = ("right", "substantive", "status", "status_content")


def rounded(x, y):
    return round(100 * x / y, 3) if y else None


def meter(attempts):
    attempts = list(attempts)
    totals = {k: sum(a["usage"].get(k, 0) for a in attempts) for k in USAGE}
    return {
        "reported": totals,
        "attempts": len(attempts),
        "states": dict(Counter(a["state"] for a in attempts)),
        "unmetered": sum(not a["usage"].get("totalTokens", 0) for a in attempts),
        "calculator_calls": sum(a["calculate"] for a in attempts),
        "verification_calls": sum(a["cv"] for a in attempts),
        "accepted_tokens": sum(a["usage"]["totalTokens"] for a in attempts if a["state"] == "accepted"),
    }


def spend(index, keys, limit):
    if not keys or keys[0][1] in CLIENTS:
        return None
    check(len(keys) == len(set(keys)), "shared work double counted")
    return meter(a for key in keys for a in index[key]["attempts"] if a["n"] <= limit)


def answered(index, key, limit):
    n = index[key]["accepted"]
    return n is not None and n <= limit


def stages(study):
    _, _, _, shared, arms, _ = DESIGN[study]
    return shared + arms


def dependencies(study, arm):
    shared = DESIGN[study][3]
    if arm in shared:
        return ("initial",) if arm == "revision" else ()
    return shared


def ready(index, prefix, arm, limit):
    return all(answered(index, (*prefix, t), limit) for t in (*dependencies(prefix[0], arm), arm))


def flags(study, item, grade):
    result = {"right": grade["right"], "substantive": grade["substantive"]}
    actual = item["delivered"]
    expected = grade["expected"]
    if study in ("evidence", "clear", "amount"):
        status = expected[0]
        result.update(
            status=actual[0] == status,
            status_content=item.get("diagnostic", actual)[0] == status,
            false_approval=actual[0] == "P" and status != "P",
            wrong_prefix=item.get("alias", False),
            pending_as_defect=status == "R" and actual[0] == "F",
            defect_missing_as_pending=status == "F" and grade.get("missing", False) and actual[0] == "R",
        )
        if study == "amount":
            result.update(delta=actual[-1] == expected[-1], delta_flipped=actual[-1] == -expected[-1] != 0)
    elif study == "field":
        result["false_approval"] = actual == "P" and expected != "P"
    elif study in ("migration", "client_migration"):
        result["false_approval"] = grade["result"] == "false_approval"
    elif study == "expression":
        result.update(visible_pass=not grade["visible_failed"], holdout_fail=grade["result"] == "holdout")
    elif study in ("allocation", "procurement"):
        result.update(
            cost_optimal=grade["result"] in ("right", "higher_penalty"),
            feasible_nonoptimal=grade["result"] in ("higher_cost", "higher_penalty"),
            infeasible_correct=grade["right"] and expected.get("infeasible", False),
            false_infeasible=grade["result"] == "false_infeasible",
            original_correct=grade.get("original") == "right",
            object_delivered=actual is not None,
        )
    elif study == "dispatch":
        result.update(added_fields=bool(item.get("extra_fields")), one_object="diagnostic" in item)
    return result


def aggregate_arm(index, graded, bases, arm, limit):
    study = bases[0][0]
    available = [p for p in bases if ready(index, p, arm, limit)]
    all_keys = [(*p, t) for p in bases for t in (*dependencies(study, arm), arm)]
    keys = [(*p, arm) for p in available]
    marks = Counter()
    reasons = Counter()
    picks = Counter()
    for k in keys:
        for label, grade in graded[k].items():
            item = index[k]["tasks"][label]
            marks.update({v: int(x) for v, x in flags(study, item, grade).items()})
            reasons[grade["result"]] += 1
            if item.get("pick"):
                picks["calculator" if item["pick"].startswith("calc") else item["pick"]] += 1
    n = len(bases) * DESIGN[study][2]
    available_n = len(keys) * DESIGN[study][2]
    return {
        "scheduled": n,
        "completed": available_n,
        "missing": n - available_n,
        "correct": marks["right"],
        "score_pct": rounded(marks["right"], n),
        "answered_pct": rounded(marks["right"], available_n),
        "checks": dict(marks),
        "reasons": dict(reasons),
        "selections": dict(picks),
        "own": spend(index, [(*p, arm) for p in bases], limit),
        "with_shared": spend(index, all_keys, limit),
    }


def changes(raw):
    """Within-pair changes. Repeated inputs are never interpreted as independent trials."""
    wins = sum(not before and after for before, after in raw)
    losses = sum(before and not after for before, after in raw)
    before = sum(v for v, _ in raw)
    after = sum(v for _, v in raw)
    check(after - before == wins - losses, "inconsistent pairing")
    return {
        "n": len(raw),
        "control": before,
        "assisted": after,
        "corrected": wins,
        "regressed": losses,
        "control_pct": rounded(before, len(raw)),
        "assisted_pct": rounded(after, len(raw)),
        "gain_pp": rounded(after - before, len(raw)),
    }


def paired(index, graded, bases, variant, limit):
    test = bases[0][0]
    complete = [p for p in bases if ready(index, p, "control", limit) and ready(index, p, variant, limit)]
    measures = SCALES if test in {"clear", "evidence", "amount"} else SCALES[:2]
    pairs = {field: [] for field in measures}
    groups = Counter()
    changesets = []
    for p in complete:
        c = (*p, "control")
        v = (*p, variant)
        check(graded[c].keys() == graded[v].keys(), "pair IDs")
        for k, g in graded[c].items():
            before = flags(test, index[c]["tasks"][k], g)
            after = flags(test, index[v]["tasks"][k], graded[v][k])
            for f in measures:
                pairs[f].append((before[f], after[f]))
            diff = int(after["right"]) - int(before["right"])
            groups[p[2]] += diff
            if diff:
                changesets.append([k, p[3], diff])
    totals = {k: changes(x) for k, x in pairs.items()}
    shared = dependencies(test, variant)

    def cost(arm):
        return spend(index, [(*p, t) for p in complete for t in (*shared, arm)], limit)

    a, b = cost("control"), cost(variant)
    delta = None
    if a and b:
        t = a["reported"]["totalTokens"]
        delta = rounded(b["reported"]["totalTokens"] - t, t)
    return dict(
        **totals,
        by_group=dict(groups),
        differences=changesets,
        control_cost=a,
        assisted_cost=b,
        tokens_change_pct=delta,
        excluded_batches=[[p[2], p[3]] for p in bases if p not in complete],
    )


def overview(index, graded, test, model, variant, limit, exclude_a=False):
    groups, n, _, _, _, _ = DESIGN[test]
    bases = [(test, model, g, i) for i in range(1, n + 1) for g in groups if not (exclude_a and g == "A")]
    left = aggregate_arm(index, graded, bases, "control", limit)
    right = aggregate_arm(index, graded, bases, variant, limit)
    matched = paired(index, graded, bases, variant, limit)
    full = rounded(right["correct"] - left["correct"], left["scheduled"])
    return {"control": left, "assisted": right, "full_gain_pp": full, "paired": matched}


def first_normal(index, graded, model, variant):
    """Post-hoc check. Keep the actual shared draft but allow first normal answers without tool proof.

    If there was no materialized, verified selection, no other object is substituted for it.
    This metric is never used to replace a trial, a token count or the registered score.
    """
    pairs = []
    recovered = []
    for group in DESIGN["allocation"][0]:
        data, refs, _ = material("allocation", group)
        for rep in (1, 2):
            prefix = ("allocation", model, group, rep)
            choices = []
            for arm in ("control", variant):
                key = (*prefix, arm)
                raw = next((a for a in index[key]["attempts"] if "unqualified" in a), None)
                if raw is None:
                    choices.append({k: t["right"] for k, t in graded[key].items()})
                else:
                    answers = raw["unqualified"]
                    check(answers.keys() == refs.keys() and raw["state"] == "protocol", key)
                    scores = {
                        k: reference.allocation(data[k], answers[k], ref) == "right"
                        for k, ref in refs.items()
                    }
                    choices.append(scores)
                    recovered.append([group, rep, arm, raw["n"], sum(scores.values())])
            left, right = choices
            if left and right:
                pairs.extend((left[k], right[k]) for k in refs)
    return {"paired": changes(pairs), "unqualified_submissions": recovered}


def calculate(records):
    index, graded = evaluate(records)
    comparisons = []
    stages_all = []
    data = io.StringIO(newline="")
    table = csv.writer(data, lineterminator="\n")
    table.writerow(
        [
            "study",
            "model",
            "group",
            "repeat",
            "stage",
            "case",
            "accepted_attempt",
            "in_primary",
            "result",
            "correct",
            "content_correct",
            "status_correct",
            "false_approval",
            "wrong_prefix",
            "pick",
        ]
    )
    for test, (groups, n, size, _, arms, models) in DESIGN.items():
        for model in models:
            bases = [(test, model, g, i) for i in range(1, n + 1) for g in groups]
            for a in stages(test):
                value = aggregate_arm(index, graded, bases, a, 6)
                stages_all.append(dict(study=test, model=model, stage=a, **value))
                for p in bases:
                    key = (*p, a)
                    row = index[key]
                    for k in sorted(material(test, p[2])[1]):
                        grade = graded[key].get(k)
                        item = row["tasks"].get(k, {})
                        marks = flags(test, item, grade) if grade else {}
                        table.writerow(
                            [
                                test,
                                model,
                                p[2],
                                p[3],
                                a,
                                k,
                                row["accepted"] or "",
                                int(ready(index, p, a, 3)),
                                grade["result"] if grade else "unsubmitted",
                                *(
                                    int(marks[x]) if x in marks else ""
                                    for x in (
                                        "right",
                                        "substantive",
                                        "status",
                                        "false_approval",
                                        "wrong_prefix",
                                    )
                                ),
                                item.get("pick") or "",
                            ]
                        )
            for a in arms[1:]:
                result = {
                    "study": test,
                    "model": model,
                    "stage": a,
                    "unique_inputs": len(groups) * size,
                    "repeats": n,
                }
                for ref, limit in SCOPES.items():
                    result[ref] = overview(index, graded, test, model, a, limit)
                if a == "select":
                    result["without_a"] = overview(index, graded, test, model, a, 6, True)
                if test == "allocation":
                    result["first_normal"] = first_normal(index, graded, model, a)
                comparisons.append(result)
    attempts = [u for r in records for u in r["attempts"]]
    total = meter(attempts)
    by_model = {k: meter(u for r in records if r["model"] == k for u in r["attempts"]) for k in ("S", "D")}
    identities = {
        str(k): digest(p.read_bytes()) for k, p in (("cases", FILE), ("field", FIELD), ("records", RECORDS))
    }
    report = {
        "format_version": 1,
        "files_sha256": identities,
        "model_names": MODELS,
        "planned_stages": len(records),
        "answered_stages": sum(bool(r["accepted"]) for r in records),
        "scored_outputs": sum(len(r["tasks"]) for r in records),
        "attempts": total,
        "recovery": meter(u for u in attempts if u["n"] > 3),
        "by_model": by_model,
        "comparisons": comparisons,
        "stages": stages_all,
    }
    return report, data.getvalue()


def main():
    summary, csv_text = calculate(load(RECORDS.read_bytes()))
    check((HERE / "decisions.csv").read_bytes() == csv_text.encode("utf-8"), "decisions.csv changed")
    check(load((HERE / "summary.json").read_bytes()) == summary, "summary.json changed")
    page = (HERE / "report.html").read_text(encoding="utf-8")
    for identifier, expected in (
        ("study-data", summary),
        ("upgrade-data", load((HERE.parent / "upgrade" / "summary.json").read_bytes())),
    ):
        entries = re.findall(
            '<script type="application/json" id="' + identifier + '">([^<]+)</script>', page
        )
        check(len(entries) == 1 and load(entries[0]) == expected, ("report differs", identifier))
    print(
        f"{summary['scored_outputs']} submitted outputs verified across {summary['planned_stages']} planned stages"
    )
    for item in summary["comparisons"]:
        paired_row = item["restored"]["paired"]
        strict = paired_row["right"]
        print(
            item["study"],
            item["model"],
            item["stage"],
            strict["control"],
            "->",
            strict["assisted"],
            "/",
            strict["n"],
        )


if __name__ == "__main__":
    main()
