"""Independently regrade the Step 5 handovers. Standard library only, Python 3.11+."""

import csv
import hashlib
import io
import json
import sys
import zipfile
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from brief import DOMAINS, level, make_prompt, batch_data
from oracle import keys, grade, needs, canonical

PAPERS = "9912abbc94468f7cb4b0f4856a7b8ec1e6ec0c7f8799ee887f4ea37abb7da616"
LOCK = "061fbfadde0343e6c420143996152271accda8c25933bb3eed5c36a9584de6d1"
USAGE = ("input", "output", "cacheRead", "cacheWrite", "totalTokens")
MODES = ["direct", "program"]
ARMS = ["solo", "cv"]


def sha(b):
    return hashlib.sha256(b).hexdigest()


def pairs(it):
    out = dict(it)
    needs(len(it) == len(out), "duplicate JSON key")
    return out


def load(b):
    return json.loads(b, object_pairs_hook=pairs)


def compact(x):
    return json.dumps(x, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode()


def papers():
    data = {}
    archive = (HERE / "papers.zip").read_bytes()
    needs(sha(archive) == PAPERS, "paired input fingerprint")
    with zipfile.ZipFile(io.BytesIO(archive)) as z:
        needs(len(z.namelist()) == 60, "input count")
        for d in range(1, 21):
            for g in (1, 2, 3):
                raw = z.read(f"{d:02d}-{g}.json")
                arr = load(raw)
                needs(
                    len(arr) == 8 and all(len(lot) == 12 for lot in arr) and raw == compact(arr),
                    "input shape",
                )
                data[d, g] = arr
    return data


def natural(x):
    return type(x) is int and x >= 0


def verify_row(r, matrix):
    d, g, p = r["domain"], r["group"], r["part"]
    a = int(r["arm"] == "cv")
    needs(
        all(natural(v) for v in (d, g, p))
        and 1 <= d <= 20
        and 1 <= g <= 3
        and 0 <= p <= 4
        and r["arm"] in ARMS,
        "record id",
    )
    count = 2 if p else 8
    batch = batch_data(matrix[d, g], p)
    needs(r["position"] == (1 if a == (d + g + p) % 2 else 2), "order")
    needs(r["source"] == sha(compact(batch)), "prompt data")
    needs(r["prompt"] == sha(make_prompt(d, p, batch, a).encode()), "prompt")
    num = r["accepted"]
    tries = r["attempts"]
    needs(1 <= len(tries) <= 3 and (num is None or natural(num) and num == len(tries)), "attempts")
    needs(num or len(tries) == 3 or tries[-1]["state"] == "length", "early stop")
    for i, t in enumerate(tries, 1):
        needs(natural(t["n"]) and i == t["n"] and (t["state"] == "accepted") == (i == num), "attempt order")
        needs(t["state"] in ("accepted", "timeout", "length", "service", "protocol"), "attempt state")
        needs(isinstance(t["seconds"], (float, int)) and 0 <= t["seconds"] < 1600, "wall time")
        needs(
            type(t["finished"]) is bool and type(t["read_data"]) is bool and type(t["tool_ok"]) is bool,
            "attempt flags",
        )
        needs(all(natural(t[k]) for k in ("cv", "calculate", "model_errors")), "tool counts")
        needs(not p or t["calculate"] == 0, "no extra calculator")
        needs(a or t["cv"] == 0, "no extra verifier")
        needs((not t["tool_ok"] or t["cv"]) and (not t["read_data"] or t["calculate"]), "successful calls")
        u = t["usage"]
        needs(set(u) == set(USAGE) and all(natural(q) for q in u.values()), "usage fields")
        needs(sum(u[k] for k in USAGE[:-1]) == u["totalTokens"], "usage sum")
        needs(canonical(grade(t["answers"], count)) == canonical(t["answers"]), "normalized row")
        if not t["finished"]:
            needs(t["answers"] == [None] * count, "missing answer")
        if num == i:
            needs(
                t["finished"]
                and u["totalTokens"] > 0
                and not t["model_errors"]
                and (p or t["read_data"])
                and (not a or t["tool_ok"]),
                "required receipt",
            )
    return d, g, p, a


def rate(n, total):
    return round(100 * n / total, 5) if total else None


def change(base, after):
    return rate(after - base, base)


def score(left, right):
    a = left["right"]
    b = right["right"]
    return dict(
        gain_pp=rate(b - a, left["lots"]),
        relative_pct=change(a, b),
        token_change_pct=change(left["tokens"], right["tokens"]),
    )


def answer(r, when):
    if when == "first":
        return r["attempts"][0]
    if when == "returned":
        return next((s for s in r["attempts"] if s["finished"]), None)
    return r["attempts"][-1] if r["accepted"] else None


def stats(rows, truth, when, writer=None):
    counters = [Counter() for _ in ARMS]
    good = bad = both = neither = 0
    paired = [Counter() for _ in ARMS]
    for left, right in rows:
        d, g, p = left["domain"], left["group"], left["part"]
        gold = batch_data(truth[d, g], p)
        hits = []
        attempts = [answer(row, when) for row in (left, right)]
        for k, (r, c, t) in enumerate(zip((left, right), counters, attempts)):
            c["sessions"] += 1
            c["complete"] += int(bool(t and t["finished"]))
            c["calculator"] += int(bool(t and t["read_data"]))
            c["verifier"] += int(bool(t and t["tool_ok"]))
            n = len(r["attempts"]) if when == "final" or not t else t["n"]
            c["calls"] += n
            c["tokens"] += sum(s["usage"]["totalTokens"] for s in r["attempts"][:n])
            c["no_meter"] += sum(s["usage"]["totalTokens"] == 0 for s in r["attempts"][:n])
            c["selected_tokens"] += t["usage"]["totalTokens"] if t else 0
            c["lot_tokens_extra"] += sum(s["usage"]["totalTokens"] for s in r["attempts"][:n] if s is not t)
            c["attempts_with_errors"] += sum(bool(s["model_errors"]) for s in r["attempts"][:n])
            answers = t["answers"] if t else [None] * len(gold)
            hits.append(answers)
            for wanted, received in zip(gold, answers):
                c["lots"] += 1
                c["right"] += int(received == wanted)
                c["pieces"] += 12
                c["bad_pieces"] += len(wanted)
                c["ungraded"] += 12 if received is None else 0
                c["missed"] += len(set(wanted) - set(received)) if received is not None else 0
                c["false_alarm"] += len(set(received) - set(wanted)) if received is not None else 0
                c["piece_right"] += 12 - len(set(wanted) ^ set(received)) if received is not None else 0
                if all(q and q["finished"] for q in attempts):
                    paired[k]["lots"] += 1
                    paired[k]["right"] += int(received == wanted)
        for ix, (target, a, b) in enumerate(zip(gold, *hits), 1):
            before = a == target
            after = b == target
            if before and after:
                both += 1
            elif after:
                good += 1
            elif before:
                bad += 1
            else:
                neither += 1
            if writer:

                def field(v):
                    return "missing" if v is None else " ".join(str(n) for n in v) or "clear"

                writer.writerow(
                    [
                        "direct" if p else "program",
                        d,
                        g,
                        ix + (p - 1) * 2 if p else ix,
                        field(target),
                        field(a),
                        field(b),
                        int(before),
                        int(after),
                        int(after) - int(before),
                    ]
                )
    for c in counters:
        needs(
            c["pieces"] == sum(c[k] for k in ("piece_right", "ungraded", "missed", "false_alarm")), "pieces"
        )
        c["pct"] = rate(c["right"], c["lots"])
        c["piece_pct"] = rate(c["piece_right"], c["pieces"])
    needs(
        good + bad + both + neither == counters[0]["lots"] == counters[1]["lots"]
        and counters[1]["right"] - counters[0]["right"] == good - bad,
        "matched counts",
    )
    paired_only = dict(
        lots=paired[0]["lots"],
        solo=paired[0]["right"],
        cv=paired[1]["right"],
        gain_pp=rate(paired[1]["right"] - paired[0]["right"], paired[0]["lots"]),
    )
    return dict(
        solo=dict(counters[0]),
        cv=dict(counters[1]),
        paired=dict(**score(*counters), corrected=good, regressed=bad, both=both, neither=neither),
        completed_pairs=paired_only,
    )


def recompute():
    matrix = papers()
    truth = {k: keys(k[0], v) for k, v in matrix.items()}
    needs(
        all(sorted(map(len, answers)) == [0, 1, 1, 2, 2, 3, 4, 6] for answers in truth.values()), "case mix"
    )
    raw = load((HERE / "records.json").read_bytes())
    needs(
        (
            raw["model"],
            raw["provider"],
            raw["thinking"],
            raw["plugin"],
            raw["suite_sha256"],
            raw["inputs_sha256"],
        )
        == ("step-5", "step", "high", "1.0.0", LOCK, PAPERS),
        "setup",
    )
    lookup = {verify_row(r, matrix): r for r in raw["records"]}
    needs(len(lookup) == len(raw["records"]) == 600, "protocol coverage")
    table = io.StringIO(newline="")
    writer = csv.writer(table, lineterminator="\n")
    writer.writerow(["mode", "domain", "group", "lot", "expected", "solo", "cv", "solo_ok", "cv_ok", "net"])
    csvtext = io.StringIO(newline="")
    fields = csv.writer(csvtext, lineterminator="\n")
    fields.writerow(
        [
            "mode",
            "domain",
            "measured",
            "coverage_guide",
            "n",
            "solo",
            "cv",
            "solo_pct",
            "cv_pct",
            "gain_pp",
            "relative_pct",
            "corrected",
            "regressed",
            "solo_tokens",
            "cv_tokens",
            "tokens_pct",
        ]
    )
    result = {}
    for mode in MODES:
        parts = range(1, 5) if mode == "direct" else (0,)
        all_rows = []
        details = []
        for d, (title, slice_name, _) in enumerate(DOMAINS, 1):
            rows = [(lookup[d, g, p, 0], lookup[d, g, p, 1]) for g in (1, 2, 3) for p in parts]
            all_rows.extend(rows)
            s = stats(rows, truth, "final", writer)
            a = s["solo"]
            b = s["cv"]
            delta = s["paired"]
            needs(a["lots"] == b["lots"] == 24 and a["pieces"] == b["pieces"] == 288, "per domain")
            fields.writerow(
                [
                    mode,
                    title,
                    slice_name,
                    level(d),
                    24,
                    a["right"],
                    b["right"],
                    a["pct"],
                    b["pct"],
                    delta["gain_pp"],
                    delta["relative_pct"],
                    delta["corrected"],
                    delta["regressed"],
                    a["tokens"],
                    b["tokens"],
                    delta["token_change_pct"],
                ]
            )
            details.append(
                dict(
                    id=d,
                    title=title,
                    slice=slice_name,
                    coverage=level(d),
                    **s,
                    first=stats(rows, truth, "first"),
                    returned=stats(rows, truth, "returned"),
                )
            )
        result[mode] = dict(
            domains=details,
            all=stats(all_rows, truth, "final"),
            first=stats(all_rows, truth, "first"),
            returned=stats(all_rows, truth, "returned"),
        )
        a = result[mode]["all"]["solo"]
        needs(a["lots"] == 480 and a["pieces"] == 5760 and a["bad_pieces"] == 1140, "totals")
    return result, table.getvalue(), csvtext.getvalue()


def check_report(counts):
    """Compare all embedded decisions with the original paired records."""
    html = (HERE / "report.html").read_text(encoding="utf-8")
    anchor = '<script type="application/json" id="data">'
    needs(html.count(anchor) == 1 and "%%" not in html, "report template")
    data = load(html.split(anchor)[1].split("</script>")[0])
    needs(data["private_preview"] is False, "preview not for distribution")
    pricing = load((HERE.parent / "upgrade" / "with_without.json").read_bytes())
    needs(canonical(data["pricing"]) == canonical(pricing), "version panel")
    submission = load((HERE / "records.json").read_bytes())["records"]
    lookup = {(r["domain"], r["group"], r["part"], r["arm"]): r for r in submission}
    matrix = papers()
    views = ["final", "first", "returned"]
    compared = 0
    for mode in MODES:
        source = counts[mode]
        page = data[mode]
        needs(len(page["data"]) == len(DOMAINS), "report rows")
        for v in views:
            needs(canonical(source["all" if v == "final" else v]) == canonical(page[v]), "report totals")
        for row, article in zip(source["domains"], page["data"]):
            d = row["id"]
            title, scope, clause = DOMAINS[d - 1]
            needs(
                (d, title, scope, level(d), clause)
                == tuple(article[k] for k in ("id", "title", "scope", "coverage", "clause")),
                "measured fields",
            )
            fields = ("solo", "cv", "paired", "completed_pairs")
            expected = {k: row[k] for k in fields}
            for v in views:
                needs(
                    canonical(article[v]) == canonical(expected if v == "final" else row[v]), "report rates"
                )
            batches = []
            for g in range(1, 4):
                for i, target in enumerate(keys(d, matrix[d, g])):
                    part, j = (1 + i // 2, i % 2) if mode == "direct" else (0, i)
                    lot = dict(g=g, lot=i + 1, expected=target)
                    for v in views:
                        results = [answer(lookup[d, g, part, arm], v) for arm in ARMS]
                        lot[v] = [a["answers"][j] if a else None for a in results]
                    batches.append(lot)
                    compared += 1
            needs(canonical(batches) == canonical(article["cases"]), "report decisions")
    needs(compared == 960, "report coverage")
    return compared


if __name__ == "__main__":
    counts, table, results = recompute()
    needs(canonical(counts) == canonical(load((HERE / "summary.json").read_bytes())), "published metrics")
    needs(table == (HERE / "decisions.csv").read_text(encoding="utf-8"), "decisions")
    needs(results == (HERE / "results.csv").read_text(encoding="utf-8"), "csv")
    print("Report paired decisions", check_report(counts))
    for mode in MODES:
        x = counts[mode]["all"]
        print(mode, x["solo"]["right"], x["cv"]["right"], x["paired"])
