"""Audit the paired decisions and rerun local file checks. Does not call online models."""

from collections import Counter
from pathlib import Path
from hashlib import sha256
from tempfile import TemporaryDirectory
from io import BytesIO
import csv
import json
import importlib.util
import re
import subprocess
import sys
import zipfile

HERE = Path(__file__).resolve().parent
CORE = HERE.parents[1] / "codeverify-stepcode" / "portable.py"
CLIENTS = ("step5", "amoo", "studio", "grok-bot")
GROUPS = "TPLHDKM"
PARTS = {
    "workflows": "TPL",
    "challenge": "HD",
    "measured": "K",
    "office": "M",
    "structured": "TPLHDK",
    "fresh": "KM",
    "all": "TPLHDKM",
}
MARK = {"pass": "P", "fail": "F", "review": "R"}


def digest(b):
    return sha256(b).hexdigest()


def require(condition, where):
    if not condition:
        raise ValueError("Validation failed for " + str(where))


def canonical(x):
    return json.dumps(
        x, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False
    ).encode()


def readzip(stream, max_entries=48):
    with zipfile.ZipFile(stream) as z:
        entries = z.infolist()
        require(0 < len(entries) <= max_entries and len(set(z.namelist())) == len(entries), "archive count")
        require(sum(f.file_size for f in entries) < 12 * 1024 * 1024, "archive size")
        for item in entries:
            path = Path(item.filename)
            require(
                not item.is_dir()
                and not path.is_absolute()
                and ".." not in path.parts
                and "\\" not in item.filename
                and path.name.lower() != ".ds_store",
                "member name",
            )
        return {item.filename: z.read(item) for item in entries}


def fixtures(folder):
    raw = readzip(folder / "cases.zip")
    specs = json.loads(raw["index.json"])
    require(set(specs) == set(GROUPS), "test sets")
    keys = {}
    for g in GROUPS:
        row = specs[g]
        for f, field in [
            ("material/" + g + ".json", "source"),
            ("material/" + g + ".md", "brief"),
            ("truth/" + g + ".key.json", "ground_truth"),
        ]:
            require(row[field] == digest(raw[f]), f)
        truth = json.loads(raw["truth/" + g + ".key.json"])
        ids = [f"{g}{i:02}" for i in range(1, 25)]
        require(list(truth) == ids and all(x["answer"] in MARK.values() for x in truth.values()), g)
        keys.update(truth)
        data = json.loads(raw["material/" + g + ".json"])
        if g != "M":
            require(list(data["manifest"]) == ids and set(data["records"]) == set(ids), g)
            require(digest(canonical(data["manifest"])) == row["approved"], "manifest " + g)
            require(all(data["manifest"][k]["domain"] == truth[k]["domain"] for k in ids), g)
        else:
            require(
                digest(raw["material/M.zip"]) == row["archive"]
                and digest(raw["brief.md"]) == row["instructions"],
                "office files",
            )
            files = readzip(BytesIO(raw["material/M.zip"]))
            require(len(files) == 25 and digest(files["plan.json"]) == row["approved"], "plan")
            require(
                {n: digest(b) for n, b in files.items()} == json.loads(raw["sources/M.json"]),
                "original hashes",
            )
            plan = json.loads(files["plan.json"])
            require(
                plan == data["plan"] and list(plan["files"]) == ids and list(data["readings"]) == ids,
                "office records",
            )
            require(
                set(files) == {x["name"] for x in plan["files"].values()} | {"plan.json"}, "office members"
            )
            require(all(plan["files"][k]["rules"]["audit"]["domain"] == truth[k]["domain"] for k in ids), g)
    return raw, specs, keys, files, plan


def execute(work, args, stdin=None):
    p = subprocess.run(
        [sys.executable, "-IB", str(CORE), *args], cwd=work, input=stdin, capture_output=True, timeout=90
    )
    require(p.returncode == 1 and not p.stderr, (args[0], p.returncode, p.stderr[:150]))
    r = json.loads(p.stdout)
    require(r["status"] == "fail" and r["report"]["card"], "negative controls")
    return r


def replay(raw, specs, keys, files):
    stats = {}
    for g in GROUPS:
        with TemporaryDirectory(prefix="cv-files-") as root:
            d = Path(root)
            if g != "M":
                src = raw["material/" + g + ".json"]
                target = d / (g + ".json")
                target.write_bytes(src)
                rules = {"audit_set": {"manifest_sha256": specs[g]["approved"]}}
                r = execute(d, ["check", target.name, "--rules", json.dumps(rules), "--brief"])
                item = r["items"][0]
                require(
                    item["artifact_sha256"] == digest(src) and target.read_bytes() == src, "unchanged " + g
                )
                result = {k: MARK[v["status"]] for k, v in item["verdicts"].items()}
                values = [item["mutations"]]
            else:
                for name, b in files.items():
                    require(
                        name == "plan.json" or re.fullmatch(r"S0[1-8]-M[0-2][0-9]\.(docx|xlsx|pptx)", name),
                        name,
                    )
                    (d / name).write_bytes(b)
                # Compare the common field inputs received by both arms to the original files.
                module = importlib.util.spec_from_file_location("field_reader", HERE / "read_office.py")
                reader = importlib.util.module_from_spec(module)
                module.loader.exec_module(reader)
                independent = reader.unpack(d)
                require(
                    canonical(independent) == canonical(json.loads(raw["material/M.json"])),
                    "independent office readings",
                )
                r = execute(d, ["project"], files["plan.json"])
                require(all((d / n).read_bytes() == b for n, b in files.items()), "unchanged office files")
                result = {k: MARK[v["status"]] for k, v in r["files"].items()}
                require(
                    all(x["artifact_sha256"] == digest(files[x["name"]]) for x in r["files"].values()),
                    "office source",
                )
                values = [x["audit"]["mutations"] for x in r["files"].values()]
                require(r["group_bits"] == "100?0100", "station results")
            require(result == {k: t["answer"] for k, t in keys.items() if k.startswith(g)}, "verifier " + g)
            counts = {
                n: sum(m.get(n, 0) for m in values)
                for n in ("generated", "caught", "combined", "survived", "unverified")
            }
            require(
                counts["generated"] == counts["caught"]
                and not counts["unverified"]
                and not counts["survived"],
                g,
            )
            stats[g] = dict(matched=len(result), **counts)
    return stats


def pct(a, b):
    return round(a * 100 / b, 4)


def pair(rows):
    n = len(rows)
    require(n > 0, "no decisions")
    t = lambda r: r["truth"]
    ok = lambda arm: sum(r[arm] == t(r) for r in rows)
    unsafe = lambda arm: sum(t(r) != "P" and r[arm] == "P" for r in rows)
    reject = lambda arm: sum(t(r) == "P" and r[arm] == "F" for r in rows)

    def ids(f):
        return [r["case"] + "." + str(r["repeat"]) for r in rows if f(r)]

    plus = ids(lambda r: r["control"] != t(r) == r["assisted"])
    minus = ids(lambda r: r["control"] == t(r) != r["assisted"])
    wrong = ids(lambda r: r["assisted"] != t(r))
    require(len(plus) - len(minus) == ok("assisted") - ok("control"), "paired identity")
    return dict(
        n=n,
        first=ok("first"),
        control=ok("control"),
        assisted=ok("assisted"),
        control_pct=pct(ok("control"), n),
        assisted_pct=pct(ok("assisted"), n),
        gain_pp=pct(len(plus) - len(minus), n),
        corrected=len(plus),
        introduced=len(minus),
        false_pass=[unsafe(k) for k in ("control", "assisted")],
        false_reject=[reject(k) for k in ("control", "assisted")],
        pending=[sum(r[k] == "R" for r in rows) for k in ("control", "assisted")],
        fixes=plus,
        regressions=minus,
        remaining=wrong,
    )


def token_stats(sessions, groups, development=None):
    total = Counter()
    for v in sessions:
        if v["group"] not in groups:
            continue
        arm = v["arm"]
        active = development or ("fixed" if v["group"] in "TPLHD" else "tuned")
        if arm in ("first", "control", active):
            label = "assisted" if arm == active else arm
            total[label] += v["usage"]["totalTokens"]
    require(all(total[k] > 0 for k in ("first", "control", "assisted")), "usage totals")
    extra = total["assisted"] - total["control"]
    return dict(
        total,
        control_flow=total["first"] + total["control"],
        assisted_flow=total["first"] + total["assisted"],
        review_delta_pct=pct(extra, total["control"]),
        flow_delta_pct=pct(extra, total["first"] + total["control"]),
    )


def station_results(rows, plan):
    scope = [x for x in rows if x["batch"] == "M"]
    out = []
    for rep in sorted(set(r["repeat"] for r in scope)):
        answers = {x["case"]: x for x in scope if x["repeat"] == rep}
        for k, group in plan["groups"].items():
            choices = {
                v: max((answers[j][v] for j in group), key="PRF".index)
                for v in ("truth", "first", "control", "assisted")
            }
            out.append(dict(case=k, repeat=rep, **choices))
    return pair(out)


def programmable(folder, index, active, prior_sessions, plan):
    """Match fresh reviews with the same initial decision and the same calculation facility."""
    data = json.loads((folder / "calculator.json").read_bytes())
    sessions = {}
    by_arm = {}
    fields = ("input", "output", "cacheRead", "cacheWrite", "reasoning", "totalTokens")
    for run in data["sessions"]:
        g, rep, arm = run["group"], run["repeat"], run["arm"]
        key = (g, rep, arm)
        require(
            g in tuple(GROUPS) and rep in (1, 2) and arm in ("control", "cv") and key not in sessions, key
        )
        require(index[g]["source"] == run["source_sha256"] and run["seconds"] > 0, g)
        require(0 <= run["errors"] < run["calls"] and 1 <= run["attempt"] <= 3, key)
        require(re.fullmatch("[PFR]{24}", run["answers"]), key)
        require(digest(run["answers"].encode()) == run["answer_sha256"], key)
        for name in ("receipt", "prompt", "calculations") + (("tool",) if arm == "cv" else ()):
            require(re.fullmatch("[0-9a-f]{64}", run[name + "_sha256"]), name)
        if arm == "cv":
            require(run["tool_version"] == "0.15.0" and re.fullmatch("[PFR]{24}", run["verifier"]), key)
        else:
            require("verifier" not in run and "tool_sha256" not in run, key)
        usage = run["usage"]
        require(usage["totalTokens"] == sum(usage[f] for f in fields[:4]), key)
        sessions[key] = run
    require(len(sessions) == 28, "programmable reviews")
    pairs = []
    for g in GROUPS:
        for rep in (1, 2):
            a, b = (sessions[g, rep, label] for label in ("control", "cv"))
            for i in range(24):
                row = active["step5", rep, f"{g}{i + 1:02}"]
                require(row["tool"] == b["verifier"][i], "same tool reading")
                pairs.append(dict(row, control=a["answers"][i], assisted=b["answers"][i]))
    first = [v for v in prior_sessions if v["arm"] == "first"]
    require(len(first) == 14, "original first readings")
    for label in ("control", "cv"):
        selected = [v for v in data["sessions"] if v["arm"] == label]
        by_arm[label] = dict(
            usage={k: sum(v["usage"][k] for v in selected) for k in fields},
            calls=sum(v["calls"] for v in selected),
            errors=sum(v["errors"] for v in selected),
            seconds=round(sum(v["seconds"] for v in selected), 1),
        )
    tokens = token_stats(first + data["sessions"], GROUPS, "cv")
    return dict(
        all=pair(pairs),
        by_arm=by_arm,
        tokens=tokens,
        fresh=pair([r for r in pairs if r["batch"] in "KM"]),
        decisive=pair([r for r in pairs if r["truth"] != "R"]),
        sensitivity=pair([r for r in pairs if r["case"] not in ("T08", "P21", "L11")]),
        batches={g: pair([r for r in pairs if r["batch"] == g]) for g in GROUPS},
        runs={i: pair([r for r in pairs if r["repeat"] == i]) for i in ("1", "2")},
        stations=station_results(pairs, plan),
        extra_tokens=sum(v["tokens"] for v in data["extra_runs"]),
    )


def metrics(folder=HERE):
    raw, spec, keys, files, plan = fixtures(folder)
    with (folder / "decisions.csv").open(encoding="utf8", newline="") as f:
        decisions = list(csv.DictReader(f))
    cost = json.loads((folder / "usage.json").read_bytes())
    billed = cost["sessions"]
    active = {}
    find = set()
    for r in decisions:
        k = r["case"]
        g = r["batch"]
        who = r["client"]
        n = int(r["repeat"])
        require(who in CLIENTS and g in GROUPS and n in ((1, 2) if who == "step5" else (1,)), "identity")
        require(k[0] == g and r["truth"] == keys[k]["answer"] and r["domain"] == keys[k]["domain"], k)
        require(all(r[a] in ("P", "F", "R") for a in ("first", "control", "assisted")), k)
        if who == "step5":
            require(r["tool"] in ("P", "F", "R"), k)
        else:
            require(not r["tool"], k)
        trial = (who, n, k, r["build"])
        require(trial not in find, "duplicate " + repr(trial))
        find.add(trial)
        baseline = (who, n, k)
        if r["series"] == "main":
            require(
                baseline not in active and r["build"] == ("rc2" if who == "step5" or g in "KM" else "rc1"),
                k,
            )
            active[baseline] = r
        else:
            require(
                who == "step5"
                and r["series"] == "development"
                and ((r["build"] == "draft" and g in "TPL") or (r["build"] == "rc1" and g in "TPLHD")),
                k,
            )
    require(len(active) == 840 and len(find) == 1224, "number of pairs")
    for r in decisions:
        a = active[(r["client"], int(r["repeat"]), r["case"])]
        require((r["first"], r["control"]) == (a["first"], a["control"]), r["case"])
    runs = set()
    for item in billed:
        g = item["group"]
        arm = item["arm"]
        bill = item["usage"]
        stamp = (g, item["repeat"], arm)
        require(g in GROUPS and stamp not in runs and item["repeat"] in (1, 2), "session")
        runs.add(stamp)
        require(
            arm in ("first", "control", "tuned")
            or arm == "fixed"
            and g in "TPLHD"
            or arm == "assisted"
            and g in "TPL",
            "arm",
        )
        require(item["source_sha256"] == spec[g]["source"] and item["seconds"] > 0, g)
        require(
            bill["totalTokens"] == sum(bill[n] for n in ("input", "output", "cacheRead", "cacheWrite")),
            "token sum",
        )
        for key in ("prompt_sha256", "receipt_sha256") + (
            () if arm in ("first", "control") else ("tool_sha256",)
        ):
            require(re.fullmatch("[0-9a-f]{64}", item[key]), "receipt")
    require(len(runs) == 58 and len(cost["extra_runs"]) == 6, "session count")
    seen = set()
    for item in cost["ui"]:
        who = item["client"]
        g = item["group"]
        arm = item["arm"]
        require(
            who in CLIENTS[1:] and arm in ("first", "control", "assisted") and g in GROUPS, "client answer"
        )
        word = "".join(active[(who, 1, f"{g}{i:02}")][arm] for i in range(1, 25))
        require(digest(word.encode()) == item["answer_sha256"], "decision order")
        seen.add((who, g, arm))
    require(len(seen) == len(cost["ui"]) == 63, "client receipts")
    out = {"clients": {}, "step5_tokens": {}, "evolution": {}}
    for who in CLIENTS:
        scope = [r for r in active.values() if r["client"] == who]
        stats = {k: pair([r for r in scope if r["batch"] in groups]) for k, groups in PARTS.items()}
        stats["batches"] = {g: pair([r for r in scope if r["batch"] == g]) for g in GROUPS}
        stats["runs"] = {
            str(i): pair([r for r in scope if r["repeat"] == str(i)])
            for i in ((1, 2) if who == "step5" else (1,))
        }
        stats["stations"] = station_results(scope, plan)
        stats["sensitivity"] = {}
        for mask in ("L11", "L11 P21", "L11 P21 T08"):
            stats["sensitivity"][mask] = pair([r for r in scope if r["case"] not in mask.split()])
        stats["sensitivity"]["decisive"] = pair([r for r in scope if r["truth"] != "R"])
        out["clients"][who] = stats
    for label, groups in PARTS.items():
        out["step5_tokens"][label] = token_stats(billed, groups)
    for build, g, arm in [("draft", "TPL", "assisted"), ("rc1", "TPL", "tuned"), ("rc1", "HD", "tuned")]:
        group = [r for r in decisions if r["client"] == "step5" and r["batch"] in g and r["build"] == build]
        out["evolution"][build + "_" + g] = dict(
            pair(group),
            tokens=token_stats(billed, g, arm),
            tool_errors=[r["case"] + "." + r["repeat"] for r in group if r["tool"] != r["truth"]],
        )
    step = [r for r in active.values() if r["client"] == "step5"]
    out["step5_tool_matches"] = sum(r["tool"] == r["truth"] for r in step)
    out["usage_accounting"] = dict(
        scored_and_development=sum(r["usage"]["totalTokens"] for r in billed),
        extra_runs=sum(r["tokens"] for r in cost["extra_runs"]),
    )
    out["programmable"] = programmable(folder, spec, active, billed, plan)
    out["technical"] = replay(raw, spec, keys, files)
    return out


def main():
    if len(sys.argv) != 1:
        raise SystemExit("Usage: python3 -IB benchmarks/field/replay.py")
    data = metrics()
    require(data == json.loads((HERE / "summary.json").read_bytes()), "recorded summary")
    for name, v in [*data["clients"].items(), ("step5+js", data["programmable"])]:
        r = v["all"]
        print(
            f"{name:7} {r['control']}/{r['n']} -> {r['assisted']}/{r['n']}  {r['gain_pp']:+.2f} pp   +{r['corrected']} -{r['introduced']}"
        )
    print("Offline replay OK. 168 distinct cases. Stored decisions only. No model requests.")


if __name__ == "__main__":
    main()
