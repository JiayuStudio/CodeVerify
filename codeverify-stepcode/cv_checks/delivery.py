"""Explicit project plans. Derive all technical lists from one set of read-only snapshots."""
import json
import re
from pathlib import Path
from hashlib import sha256

from . import cad, reconcile

LIMIT = 512 * 1024
SPEC = {"max_files": 64, "max_groups": 128, "max_plan_bytes": LIMIT,
        "scope": "仅限显式提供的当前目录文件及依赖关系。1 为指定技术项通过，0 为不合格，? 为未确认。"}
STATES = {"pass": "1", "fail": "0", "review": "?"}


def require(value, message="项目清单结构或字段不正确"):
    if not value:
        raise ValueError(message)


def unique(pairs):
    d = dict(pairs)
    require(len(d) == len(pairs), "项目清单含重复键")
    return d


def parse(raw, access, reviewers):
    require(len(raw) <= LIMIT, "项目清单超过 512 KiB")
    plan = json.loads(raw.decode("utf-8"), object_pairs_hook=unique)
    require(isinstance(plan, dict) and {"files", "groups"} <= plan.keys()
            and not plan.keys() - {"files", "groups", "reviewer", "expected_groups"})
    require(plan.get("reviewer", "unknown") in reviewers)
    files, groups = plan["files"], plan["groups"]
    require(isinstance(files, dict) and 1 <= len(files) <= 64 and isinstance(groups, dict)
            and len(groups) <= 128 and all(re.fullmatch(r"[\w.-]{1,64}", k) for k in [*files, *groups]))
    names = set()
    for row in files.values():
        require(isinstance(row, dict) and not row.keys() - {"name", "rules", "independent", "evidence"})
        name = row.get("name")
        require(isinstance(name, str) and 0 < len(name) <= 255 and Path(name).name == name
                and access.name_ok(name) and name.casefold() not in names, "文件名重复或不在当前目录")
        names.add(name.casefold())
        require(isinstance(row.get("rules"), dict) and row["rules"]
                and len(json.dumps(row["rules"], allow_nan=False)) <= 4096, "每件须有明确且有效的条件")
        require(all(row[k] in STATES for k in ("independent", "evidence") if k in row))
    for mapping in (groups, plan.get("expected_groups", groups)):
        require(isinstance(mapping, dict) and mapping.keys() == groups.keys(), "原始清单与交付分组编号不一致")
        for ids in mapping.values():
            require(isinstance(ids, list) and 1 <= len(ids) <= len(files)
                    and all(k in files for k in ids) and len(ids) == len(set(ids)), "分组引用未知、空或重复编号")
    return plan


def technical(item):
    if item["status"] == "fail":
        return "0"
    if item["status"] in ("pass", "review") and item["details"].get("technical_pass") is True:
        return "1"
    return "?"


def alternative(item, rules, sample):
    """Check the same evidence by another method where the measurements are complete."""
    details = item["details"]
    if details.get("domain") == "reconcile" and item["status"] in ("pass", "fail"):
        return reconcile.confirm(sample, rules["reconcile"])
    if "cad" in rules and item["status"] in ("pass", "fail") and details.get("check") == "cad":
        return cad.confirm(details, rules["cad"])


def measure(row, reviewer, inspect, recheck):
    cache = []
    item = inspect(row, reviewer, cache)
    bit = technical(item)
    report = dict(row, status=item["status"], summary=item["summary"], bit=bit)
    if item["details"].get("technical_pass"):
        report["technical_pass"]=True
    if item["details"].get("check") == "cad":
        report["measurements"] = {k: item["details"][k] for k in (
            "geometry_matches", "min_clearance_mm", "max_overlap_mm3", "volume_mm3"
        ) if k in item["details"]}
    if "size_mm" in item["details"]:
        report["dimensions"]=item["details"]["size_mm"]
    if "width" in item["details"] and "height" in item["details"]:
        report["dimensions"]=[item["details"]["width"],item["details"]["height"]]
    if cache:
        report["artifact_sha256"] = sha256(cache[0].data).hexdigest()
    if row["rules"].keys() & {"audit","audit_set", "requirements", "indexed_review", "reconcile", "quality", "handoff"}:
        report["audit"]=item["details"]
    if item["issues"]:
        report["issues"] = item["issues"]
    if "alpha_violation" in item["details"]:
        report["alpha_violation"] = item["details"]["alpha_violation"]
    prior = {STATES[row[key]] for key in ("independent", "evidence") if key in row}
    details = item["details"]
    if "indexed_review" in row["rules"]:
        for key in ("object_status", "original_accuracy", "final_accuracy", "open_conflicts", "unanswered"):
            if key in details:
                report[key] = details[key]
    report["conflict"] = {"1", "0"} <= (prior | {bit}) or bool(report.get("open_conflicts"))
    if report["conflict"] and cache and recheck:
        # Re-run the same declared check on the same snapshot. Never reopen a changed file.
        second = alternative(item, row["rules"], cache[0])
        if second:
            report["secondary"] = dict(second, bit=STATES[second["status"]])
        else:
            again = inspect(row, reviewer, cache)
            report["secondary"] = dict(method="snapshot", bit=technical(again),
                                       status=again["status"], summary=again["summary"])
        second = report["secondary"]
        if (second["status"], second["bit"]) != (item["status"], bit):
            report.update(status="review", bit="?")
    report["needs_review"] = (report["conflict"] or report["status"] in ("review", "unsupported")
                              or "?" in prior or report["bit"] == "?" or bool(report.get("unanswered")))
    if report["needs_review"] and "handoff" in details:
        from .handoff import block_conflict
        if block_conflict(details, "review"):
            report.update(status="review",bit="?",summary="原判或证据仍有分歧，暂不输出")
            report.pop("technical_pass",None)
    return report


def counts(bits):
    return dict(passed=bits.count("1"), failed=bits.count("0"), pending=bits.count("?"))


def audit(plan, inspect, enhanced):
    reviewer = plan.get("reviewer", "unknown")
    files = {key: measure(row, reviewer, inspect, reviewer in enhanced)
             for key, row in plan["files"].items()}
    groups = {}
    for key, refs in plan["groups"].items():
        expected = plan.get("expected_groups", plan["groups"])[key]
        missing = [k for k in expected if k not in refs]
        extra = [k for k in refs if k not in expected]
        blocked = [k for k in refs if files[k]["bit"] == "0"]
        pending = [k for k in refs if files[k]["bit"] == "?"]
        review = [k for k in refs if files[k]["needs_review"]]
        bit = "0" if missing or extra or blocked else "?" if pending else "1"
        groups[key] = dict(refs=refs, missing=missing, extra=extra, blocked=blocked,
                           pending=pending, review=review, bit=bit)
    f = "".join(row["bit"] for row in files.values())
    g = "".join(row["bit"] for row in groups.values())
    conflicts = [k for k in files if files[k]["conflict"]]
    review = [k for k in files if files[k]["needs_review"]]
    state = ("fail" if "0" in f + g else "unsupported" if any(
        row["status"] == "unsupported" for row in files.values()) else "review" if review or "?" in f+g else "pass")
    return dict(status=state, scope=SPEC["scope"], reviewer=reviewer, reviewer_source="self_reported",
                files=files, groups=groups, file_bits=f, group_bits=g, file_counts=counts(f),
                group_counts=counts(g), conflicts=conflicts, needs_review=review,
                file_order=list(files), group_order=list(groups))
