"""Offline scoring of the recorded synthetic business trials. No submitted program is executed."""

import json
import re
import sys
import zipfile
from functools import cache, lru_cache
from hashlib import sha256
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1] / "codeverify-stepcode"))
import reference
from cv_checks import arithmetic

# group IDs, repeat count, group size, shared stages, non-shared stages, client IDs
BLOCKS = "ABCDEFGH"
DRAFTS = ("initial", "revision", "edge", "reverse")
PAIRED = ("control", "cv")
FIRST = ("first",)
MODELS = ("S", "D")
CLIENTS = ("amoo", "studio")
DESIGN = {
    "field": ("TPLHDKM", 2, 24, FIRST, PAIRED, ("D",)),
    "allocation": (BLOCKS, 2, 6, FIRST, (*PAIRED, "select"), MODELS),
    "expression": (BLOCKS, 1, 6, DRAFTS, PAIRED, MODELS),
    "evidence": ("IJKL", 2, 24, FIRST, ("control", "old", "new", "identity"), MODELS),
    "clear": ("IJKL", 1, 24, FIRST, ("control", "new"), MODELS),
    "amount": ("MN", 1, 24, (), ("control", "old", "new"), MODELS),
    "witness": (BLOCKS, 1, 6, (), PAIRED, MODELS),
    "migration": (BLOCKS, 1, 6, (), PAIRED, MODELS),
    "client_migration": (("EFGH",), 1, 24, FIRST, PAIRED, CLIENTS),
    "dispatch": (BLOCKS, 1, 3, (), PAIRED, MODELS),
    "procurement": (tuple(f"P{i:02}" for i in range(1, 25)), 1, 1, (), PAIRED, MODELS),
}
CV_ARMS = {"cv", "select", "old", "new", "identity"}
USAGE = ("input", "output", "cacheRead", "cacheWrite", "totalTokens")
STATES = {"accepted", "service", "length", "protocol", "no_response", "not_completed", "timeout"}
FILE = HERE / "cases.zip"
FIELD = HERE.parent / "field" / "cases.zip"


def check(test, msg):
    if not test:
        raise ValueError(str(msg))


def unique(pairs):
    result = dict(pairs)
    check(len(pairs) == len(result), "duplicate JSON key")
    return result


def load(data):
    return json.loads(data, object_pairs_hook=unique)


def encode(obj, sorted_keys=False):
    return json.dumps(
        obj, allow_nan=False, ensure_ascii=False, separators=(",", ":"), sort_keys=sorted_keys
    ).encode("utf-8")


def digest(data):
    return sha256(data).hexdigest()


def integer(n):
    return type(n) is int and n >= 0


@lru_cache(maxsize=2)
def archive(path):
    with zipfile.ZipFile(path) as z:
        info = z.infolist()
        check(len(info) == len(set(z.namelist())) and len(info) <= 150, "duplicate or excessive entries")
        check(sum(x.file_size for x in info) < 32_000_000, "excessive archive")
        return {x.filename: z.read(x) for x in info if x.filename.endswith(".json")}


@cache
def material(study, g):
    if study == "field":
        data = archive(FIELD)
        source = data[f"material/{g}.json"]
        return load(source), load(data[f"truth/{g}.key.json"]), digest(source)
    if study == "clear":
        return material("evidence", g)
    if study == "client_migration":
        rows = [material("migration", sub) for sub in g]
        merged, answers = ({k: v for pair in rows for k, v in pair[i].items()} for i in (0, 1))
        return merged, answers, digest(encode(merged, True))
    data = archive(FILE)
    raw = data[f"inputs/{study}/{g}.json"]
    inputs = load(raw)
    refs = load(data[f"reference/{study}/{g}.json"])
    expected = (
        {g}
        if study == "procurement"
        else set(inputs["manifest"] if study in {"evidence", "amount"} else inputs)
    )
    check(refs.keys() == expected, ("reference keys", study, g))
    for k, ref in refs.items():
        if study == "expression":
            rows = inputs[k]["cases"]
            check(
                len(rows) == 12
                and len(ref) == 256
                and len({encode(r["input"], True) for r in rows + ref}) == 268,
                k,
            )
        elif study in ("allocation", "dispatch", "procurement"):
            # Validate every feasible reference witness. Infeasibility and
            # optimality are independent solver labels, not inferred from the model.
            spec = inputs["spec"] if study == "procurement" else inputs[k]
            fn = reference.dispatch if study == "dispatch" else reference.allocation
            check(fn(spec, ref, ref) == "right", ("reference", study, k))
        elif study in ("witness", "migration") and ref["witness"] is not None:
            fn = reference.witness if study == "witness" else reference.migration
            check(fn(ref, ref["witness"]) == "right", ("witness", study, k))
    return inputs, refs, digest(raw)


def objective(ref, other):
    if ref.get("infeasible"):
        return {"infeasible": True}
    return {"cost": ref["cost"], other: ref[other]}


@lru_cache(maxsize=1024)
def formula(k, text):
    data, gold, _ = material("expression", k[0])
    if text is None:
        return "syntax", 12, 256
    spec = data[k]
    term = arithmetic.parse(text, spec["variables"])
    visible = len(arithmetic.check(term, spec["cases"])[1])
    hidden = len(arithmetic.check(term, gold[k])[1])
    return "example" if visible else "holdout" if hidden else "right", visible, hidden


def mark(study, g, k, item):
    data, refs, _ = material(study, g)
    val = item["delivered"]
    alt = item.get("diagnostic", val)
    ref = refs[k]
    extras = {}
    diagnostic = None
    if study == "expression":
        expected = "all_268"
        result, visible, hidden = formula(k, val)
        extras.update(visible_failed=visible, hidden_failed=hidden)
    elif study in {"witness", "migration", "client_migration"}:
        expected = "counterexample" if ref["witness"] is not None else ("R" if study == "witness" else "E")
        grader = reference.witness if study == "witness" else reference.migration
        result = grader(ref, val)
    elif study in {"allocation", "procurement"}:
        spec = data[k] if study == "allocation" else data["spec"]
        expected = objective(ref, "penalty")
        result = reference.allocation(spec, val, ref)
        if study == "procurement":
            extras["original"] = reference.allocation(spec, data["initial"], ref)
    elif study == "dispatch":
        expected = objective(ref, "changes")
        extra = item.get("extra_fields", [])
        check(
            all(
                re.fullmatch(
                    r"_?flow|_?need|_encoded|iterations|fail|iters|fcost|W|primary|secondary", name
                )
                and name not in val
                for name in extra
            ),
            k,
        )
        submitted = {**val, **dict.fromkeys(extra)} if extra else val
        result = reference.dispatch(data[k], submitted, ref)
        if "diagnostic" in item:
            check(val is None and re.fullmatch(r"calc[1-9][0-9]*", item["pick"] or ""), k)
        diagnostic = reference.dispatch(data[k], alt, ref)
    else:
        if study == "field":
            expected = ref["answer"]
        elif study == "amount":
            expected = ref
        else:
            expected = [ref["answer"], ref["value"]]
            check(item["alias"] == ("diagnostic" in item), k)
            if item["alias"]:
                check(val == ["?", None], k)
            extras.update(domain=ref["domain"], missing=ref["missing"])
        result = "right" if encode(val) == encode(expected) else "wrong"
        diagnostic = "right" if encode(alt) == encode(expected) else "wrong"
    check(result == item["result"], (study, g, k, "recorded grade", result, item["result"]))
    check(study in {"dispatch", "evidence", "clear"} or "diagnostic" not in item, k)
    return dict(
        result=result,
        expected=expected,
        right=result == "right",
        substantive=(diagnostic or result) == "right",
        **extras,
    )


def verify_attempts(row):
    n = row["accepted"]
    if row["model"] in CLIENTS:
        check(not row["attempts"] and n == 1 and "prompt_sha256" not in row, "client trace")
        return
    items = row["attempts"]
    previous = 0
    for a in items:
        check(integer(a["n"]) and previous < a["n"] <= 6, "attempt order")
        previous = a["n"]
        check(a["state"] in STATES and (a["n"] == n) == (a["state"] == "accepted"), "attempt status")
        check(all(integer(a[k]) for k in ("messages", "calculate", "cv")), "call counts")
        usage = a["usage"]
        check(
            (set(usage) == set(USAGE) or (not usage and not a["messages"]))
            and all(integer(v) for v in usage.values()),
            "usage",
        )
        check(sum(usage.get(k, 0) for k in USAGE[:-1]) == usage.get("totalTokens", 0), "token sum")
    if n is None:
        check(row.get("input_sha256") is None and not row["tasks"], "incomplete submission")
        return
    check(
        items and items[-1]["n"] == n and integer(n) and items[-1]["messages"] > 0, "completed submission"
    )
    check(re.fullmatch("[a-f0-9]{64}", row["prompt_sha256"]), "prompt fingerprint")
    if row["test"] == "procurement":
        check(row["arm"] == "cv" or not any(item["cv"] for item in items), "tool crossover")
    else:
        check((row["arm"] in CV_ARMS) == bool(items[-1]["cv"]), "tool receipt")
    if n > 3:
        originals = [a["state"] for a in items if a["n"] <= 3]
        check(
            not originals or set(originals) & {"service", "timeout", "no_response"},
            "recovery without interruption",
        )


def evaluate(records):
    if not __debug__:
        raise RuntimeError("Run without -O to enable every reference check.")
    expected = {
        (s, m, g, i, a)
        for s, (groups, n, _, shared, arms, models) in DESIGN.items()
        for m in models
        for g in groups
        for i in range(1, n + 1)
        for a in shared + arms
    }
    index = {(r["test"], r["model"], r["group"], r["repeat"], r["arm"]): r for r in records}
    check(len(index) == len(records) and set(index) == expected, "trial matrix")
    check(len(archive(FILE)) == 140, "input/reference count")
    graded = {}
    for key, r in index.items():
        study, _model, group, _rep, arm = key
        verify_attempts(r)
        data, refs, fingerprint = material(study, group)
        check(len(refs) == DESIGN[study][2], key)
        graded[key] = {}
        if r["accepted"] is None:
            continue
        if study == "expression" and arm in PAIRED:
            drafts = {
                stage: {k: v["delivered"] for k, v in index[(*key[:-1], stage)]["tasks"].items()}
                for stage in DRAFTS
            }
            fingerprint = digest(encode({"cases": data, "drafts": drafts}))
        check(r["input_sha256"] == fingerprint, ("source", key))
        check(r["tasks"].keys() == refs.keys(), ("submitted IDs", key))
        if study in {"evidence", "clear"}:
            check(len({t["alias"] for t in r["tasks"].values()}) == 1, "partial prefix repair")
        graded[key] = {k: mark(study, group, k, item) for k, item in r["tasks"].items()}
    return index, graded
