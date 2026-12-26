"""Compare two engines without installing either. Input set is fixed, all calls are offline."""

import argparse
import csv
import hashlib
import json
import re
import sys
import tempfile
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def read(path):
    return json.loads(path.read_bytes())


def check(ok, name):
    if not ok:
        raise ValueError(name)


def canon(obj):
    return json.dumps(
        obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode("utf-8")


def sha(content):
    return hashlib.sha256(content).hexdigest()


def snapshot(legacy, work):
    """Never put the caller-supplied directory on sys.path. Stage only pinned, matching source bytes."""
    files = read(HERE / "legacy.json")["files"]
    for name, expected in files.items():
        check(re.fullmatch(r"(?:cv_checks/)?[a-z_0-9]+\.py", name), name)
        src = legacy / name
        check(src.is_file() and not src.is_symlink(), name)
        content = src.read_bytes()
        check(sha(content) == expected, "Expected v0.9.0 sources: " + name)
        dest = work / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(content)
    return work


def classic(cv, d, version):
    """Recreate the exact indexed batch, including original and reviewed decisions."""
    source = read(HERE.parent / "cases.json")
    with (HERE.parent / "decisions.csv").open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.reader(stream))[1:]
    mapping = {(r[0], r[1]): r[2:] for r in rows}
    check(len(mapping) == len(rows) == 96, "legacy IDs")
    results = {}
    for group, items in source.items():
        payload = {}
        for label, item in items.items():
            truth, before, after, *_ = mapping[group, label]
            check(int(truth) == item["gold"], label)
            payload[label] = {
                "data": item["data"],
                "original": {"": None, "True": True, "False": False}[before],
                "final": after == "True",
            }
        p = d / "subject.json"
        p.write_text(json.dumps(payload), encoding="utf-8")
        rule = {
            "indexed_review": {"ids": list(items), "kind": "room" if group.startswith("game") else "tetra"}
        }
        original = [t["original"] for t in payload.values()]
        state = "fail" if False in original else "review" if None in original else "pass"
        report = cv.run([str(p)], rule, independent=state, reviewer="step-5")
        check(report["version"] == version, "wrong engine")
        detail = report["items"][0]["details"]
        check(not detail["pending"], group)
        results[group] = {k: detail["records"][k]["measured"] for k in items}
        for k, x in results[group].items():
            check(x is bool(items[k]["gold"]), (group, k))
    check(sum(len(x) for x in results.values()) == 96, "96 required")
    return results


def domains(cv, d):
    """Count support for this specific extra interface only, not overall file-format support."""
    path = ROOT / "examples" / "audit"
    plan = read(path / "plan.json")["files"]
    check(len(plan) == 30, "30 domains")
    results = {}
    for domain, case in plan.items():
        name = case["name"]
        check(re.fullmatch(r"[a-z_0-9]+\.json", name), name)
        p = d / "subject.json"
        p.write_bytes((path / name).read_bytes())
        report = cv.run([str(p)], case["rules"])
        results[domain] = report["status"]
    return results


def migration(cv, d, cases):
    results = {}
    for g, info in cases.items():
        for key, row in info["input"].items():
            p = d / "subject.json"
            p.write_bytes(canon(row))
            settings = {
                "quality": {
                    "spec_sha256": sha(canon(row["spec"])),
                    "initial_sha256": sha(canon(row["candidates"]["initial"])),
                    "budget": "deep",
                }
            }
            structure = cv.run([str(p)], {})["status"]
            report = cv.run([str(p)], settings)
            check(p.read_bytes() == canon(row), key)
            results[key] = {"json_format": structure, "comparison": report["status"]}
            if report["status"] in ("pass", "fail"):
                expected = "pass" if info["reference"][key]["witness"] is None else "fail"
                check(report["status"] == expected, (g, key))
    check(len(results) == 48, "48 required")
    return results


def run(legacy=None):
    version = "0.9.0" if legacy else "1.0.0"
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp).resolve()
        src = snapshot(legacy, root / "source") if legacy else ROOT / "codeverify-stepcode"
        check("portable" not in sys.modules, "Run each version in a clean interpreter")
        sys.path.insert(0, str(src))
        import portable as cv

        check(Path(cv.__file__).resolve() == (src / "portable.py").resolve(), "unexpected module")
        d = root / "data"
        d.mkdir()
        for part in read(HERE / "validation.json"):
            actual = migration(cv, d, part["pricing"])
            check(actual == part["engines"][version]["pricing"], "held-out pricing results")
        return {
            "version": version,
            "common": classic(cv, d, version),
            "audit": domains(cv, d),
            "pricing": migration(cv, d, read(HERE / "pricing.json")),
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--legacy-root", type=Path, help="Optional path to codeverify-stepcode from v0.9.0")
    result = run(parser.parse_args().legacy_root)
    check(result == read(HERE / "engines.json")[result["version"]], "Engine evidence changed")
    print(result["version"], "96 common measurements matched")
    print("Named domain support probes", dict(Counter(result["audit"].values())))
    print("Pricing input probes", dict(Counter(r["comparison"] for r in result["pricing"].values())))
    print("96 additional pricing inputs matched the recorded capability and outcomes")
