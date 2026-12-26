"""Re-grade the same Step 5 tasks with two versions of the verifier. No live model calls."""

import csv
import io
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "assisted"))
sys.path.insert(0, str(HERE))
from box_case import example
import reference
from evaluate import USAGE, check, digest, encode, load

DATA = HERE / "pricing.json"
VALIDATION = HERE / "validation.json"
DECISIONS = HERE / "submissions.json"
ENGINES = HERE / "engines.json"
ARMS = ("0.9.0", "1.0.0")
GROUPS = "ABCDEFGH"


def meter(records, limit):
    attempts = [a for r in records for a in r["attempts"] if a["n"] <= limit]
    return {
        "attempts": len(attempts),
        "reported": {k: sum(a["usage"].get(k, 0) for a in attempts) for k in USAGE},
        "accepted_tokens": sum(a["usage"]["totalTokens"] for a in attempts if a["state"] == "accepted"),
        "unmetered": sum(not a["usage"].get("totalTokens") for a in attempts),
        "states": dict(Counter(a["state"] for a in attempts)),
        "calculator_calls": sum(a["calculate"] for a in attempts),
        "verification_calls": sum(a["cv"] for a in attempts),
    }


def count(tasks):
    return {
        s: sum(item == s for item in tasks.values())
        for s in (
            "right",
            "false_approval",
            "pending",
            "not_replayable",
            "missing",
            "unsubmitted",
            "out_of_range",
        )
    }


def compare(index, graded, rounds, limit):
    pool = [(g, i) for i in rounds for g in GROUPS]
    completed = {v: {p for p in pool if 0 < (index[(*p, v)]["accepted"] or 0) <= limit} for v in ARMS}
    pairs = completed[ARMS[0]] & completed[ARMS[1]]
    stats = {}
    paired = {}
    for v in ARMS:
        all_rows = [index[(*p, v)] for p in pool]
        decisions = {
            (k, i): result if (g, i) in completed[v] else "unsubmitted"
            for g, i in pool
            for k, result in graded[g, i, v].items()
        }
        primary = {q: result for q, result in decisions.items() if (q[0][0], q[1]) in pairs}
        paired[v] = primary
        accepted = [
            row["attempts"][-1] for row in all_rows if (row["group"], row["repeat"]) in completed[v]
        ]
        stats[v] = {
            "planned": len(decisions),
            "complete": 6 * len(completed[v]),
            "tool_used": sum(a["tool_ok"] for a in accepted),
            "calculator_used": sum(a["calculate"] > 0 for a in accepted),
            "batches": len(accepted),
            "all": count(decisions),
            "paired": count(primary),
            "cost": meter(all_rows, limit),
            "paired_cost": meter([index[(*p, v)] for p in sorted(pairs)], limit),
        }
        check(sum(stats[v]["all"].values()) == len(decisions), "unexpected verdict")
    old, new = (paired[v] for v in ARMS)
    changes = [
        [k, i, int(new[k, i] == "right") - int(old[k, i] == "right")]
        for k, i in sorted(new)
        if (old[k, i] == "right") != (new[k, i] == "right")
    ]
    corrected = sum(row[-1] > 0 for row in changes)
    lost = len(changes) - corrected
    check(old.keys() == new.keys(), "pairs")
    total = 6 * len(pool)
    delta = stats[ARMS[1]]["all"]["right"] - stats[ARMS[0]]["all"]["right"]
    before, after = (stats[v]["cost"]["reported"]["totalTokens"] for v in ARMS)
    return {
        "versions": stats,
        "pairs": len(new),
        "scheduled": total,
        "corrected": corrected,
        "regressed": lost,
        "paired_gain_pp": round(100 * (corrected - lost) / len(new), 3) if new else None,
        "full_gain_pp": round(100 * delta / total, 3),
        "reported_tokens_pct": round(100 * (after - before) / before, 3) if before else None,
        "differences": changes,
    }


def recompute():
    src = load(DATA.read_bytes())
    records = load(DECISIONS.read_bytes())
    engines = load(ENGINES.read_bytes())
    check(set(src) == set(GROUPS) and set(engines) == set(ARMS), "groups")
    check(engines[ARMS[0]]["common"] == engines[ARMS[1]]["common"], "common input results")
    for v in ARMS:
        e = engines[v]
        check(sum(len(x) for x in e["common"].values()) == 96 and len(e["audit"]) == 30, "probe count")
        check(set(e["audit"].values()) == ({"pass"} if v == ARMS[1] else {"unsupported"}), "coverage")
    validation = load(VALIDATION.read_bytes())
    check(len(validation) == 2, "two held-out sets")
    seen = set()
    for data in (src, *(part["pricing"] for part in validation)):
        check(set(data) == set(GROUPS), "input groups")
        check(
            sum(bool(t["witness"]) for a in data.values() for t in a["reference"].values()) == 24,
            "case balance",
        )
        for a in data.values():
            check(a["source"] == digest(encode(a["input"])), "input fingerprint")
            for row in a["input"].values():
                key = digest(encode(row, sorted_keys=True))
                check(key not in seen, "duplicate inputs")
                seen.add(key)
    check(len(seen) == 144, "distinct inputs")
    output = io.StringIO(newline="")
    table = csv.writer(output, lineterminator="\n")
    table.writerow(
        ("series", "case", "round_or_set", "version", "attempt", "used_verifier", "expected", "result")
    )
    result = grade("original", table, records, [(src, engines)])
    result.update(
        {
            "model": "step-5",
            "thinking": "high",
            "provider": "step",
            "unique": 48,
            "sha256": {p.name: digest(p.read_bytes()) for p in (DATA, ENGINES, DECISIONS, VALIDATION)},
            "box_example": example(),
        }
    )
    extra = []
    for i, part in enumerate(validation, 1):
        check(
            part["set"] == i and all(row["repeat"] == i for row in part["submissions"]), "validation order"
        )
        extra.extend(part["submissions"])
    result["validation"] = grade(
        "validation", table, extra, [(p["pricing"], p["engines"]) for p in validation]
    )
    result["validation"]["unique"] = 96
    return result, output.getvalue()


def grade(series, table, records, batches):
    index = {(r["group"], r["repeat"], r["version"]): r for r in records}
    check(
        len(index) == len(records) == 32
        and set(index) == {(g, i, v) for g in GROUPS for i in (1, 2) for v in ARMS},
        "experiment design",
    )
    graded = {}
    for src, engines in batches:
        for g, info in src.items():
            validate_group(g, info, engines)
    for group, i, v in sorted(index):
        rec = index[group, i, v]
        source = batches[(i - 1) % len(batches)][0][group]
        grade_record(series, table, graded, group, i, v, rec, source)
    return {
        "all": compare(index, graded, [1, 2], 3),
        "first_attempt": compare(index, graded, [1, 2], 1),
        "rounds": [compare(index, graded, [i], 3) for i in (1, 2)],
    }


def validate_group(g, info, engines):
    check(info["source"] == digest(encode(info["input"])), "input fingerprint")
    keys = info["reference"].keys()
    check(info["input"].keys() == keys == {g + str(k) for k in range(1, 7)}, "IDs")
    for k, truth in info["reference"].items():
        check(reference.migration(truth, truth["witness"] or "E") == "right", k)
        for v in ARMS:
            m = engines[v]["pricing"][k]
            check(
                m["json_format"] == "pass"
                and m["comparison"]
                == ("unsupported" if v == ARMS[0] else "fail" if truth["witness"] else "pass"),
                k,
            )


def grade_record(series, table, graded, group, i, v, rec, source):
    check(rec["source"] == source["source"] and rec["prompt"] == source["prompt"], "condition match")
    no = rec["accepted"]
    attempts = rec["attempts"]
    check(
        [a["n"] for a in attempts] == list(range(1, len(attempts) + 1)) and len(attempts) <= 3,
        "attempt order",
    )
    check(
        (no is None and not rec["answers"])
        or (no == len(attempts) and no and rec["answers"].keys() == source["reference"].keys()),
        "delivery",
    )
    for a in attempts:
        check((a["state"] == "accepted") == (a["n"] == no), "attempt state")
        check(
            a["state"] in ("accepted", "timeout", "no_response", "length", "service", "not_completed"),
            "attempt kind",
        )
        check(not a["tool_ok"] or a["cv"] >= 1, "receipt")
        u = a["usage"]
        check(
            (set(u) == set(USAGE) or u == {}) and all(type(z) is int and z >= 0 for z in u.values()),
            "usage",
        )
        check(sum(u.get(k, 0) for k in USAGE[:-1]) == u.get("totalTokens", 0), "usage sum")
    graded[group, i, v] = {}
    for k, t in source["reference"].items():
        result = reference.migration(t, rec["answers"][k]) if no else "unsubmitted"
        graded[group, i, v][k] = result
        table.writerow(
            (
                series,
                k,
                i,
                v,
                no or "",
                int(bool(no and attempts[-1]["tool_ok"])),
                "counterexample" if t["witness"] else "E",
                result,
            )
        )


if __name__ == "__main__":
    result, text = recompute()
    check(result == load((HERE / "summary.json").read_bytes()), "summary")
    check(text.encode() == (HERE / "decisions.csv").read_bytes(), "decisions")
    for version, stats in result["validation"]["all"]["versions"].items():
        print(
            "Unseen inputs",
            version,
            stats["all"]["right"],
            "/",
            stats["planned"],
            "complete",
            stats["complete"],
        )
    for version, stats in result["all"]["versions"].items():
        print(
            version,
            stats["all"]["right"],
            "/",
            stats["planned"],
            "complete",
            stats["complete"],
            "of",
            stats["planned"],
        )
