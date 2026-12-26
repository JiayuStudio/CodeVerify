"""Grade a submitted audit separately from its subjects. No positional matching."""

from types import SimpleNamespace

from . import audit_set, trace
from .audit_core import canon, mapping, need, shape

LABELS = ("pass", "fail", "review")
SCOPE = "仅比较判定表与逐项复核是否一致。判定表通过不代表被审对象通过。编号只按原文匹配。"


def _assess(answer, expected, unresolved):
    usable = type(answer) is dict
    entries = answer if usable else {}
    keys = entries.keys() & expected.keys()
    missing = sorted(expected.keys() - entries.keys())
    extra = sorted(entries.keys() - expected.keys())
    invalid = sorted(k for k in keys if entries[k] not in LABELS)
    disagree = sorted(
        k for k in keys if k not in invalid and k not in unresolved and entries[k] != expected[k]
    )
    errors = []
    for group, label in (
        (missing, "缺少编号"),
        (extra, "未登记编号"),
        (invalid, "无效结论"),
        (disagree, "结论冲突"),
    ):
        if group:
            errors.append(f"{label} {len(group)} 项")
    if not usable:
        errors.append("需要按编号列出判定")
    status = "fail" if errors else "review" if unresolved else "pass"
    return dict(
        status=status,
        errors=errors,
        missing=missing,
        unknown=extra[:48],
        unknown_count=len(extra),
        invalid=invalid,
        disagreements=disagree,
        matched=len(keys - set(invalid) - set(disagree) - unresolved),
    )


def compare(spec, candidates, version):
    """Never turn a malformed observation, unsupported rule or absent file into a certified opinion."""
    shape(spec, "kind manifest records")
    manifest = mapping(spec["manifest"])
    packet = dict(manifest=manifest, records=spec["records"])
    raw = canon(packet).encode()
    need(len(raw) <= audit_set.SPEC["max_bytes"], "核验材料超限")
    sample = SimpleNamespace(data=raw, suffix=".json")
    options = dict(manifest_sha256=trace.fingerprint(manifest))
    first = audit_set.check(sample, options, version)
    need("verdicts" in first["details"], "清单和材料编号不符")
    again = audit_set.check(sample, options, version)
    rows = first["details"]["verdicts"]
    expected = {k: r["status"] for k, r in rows.items()}
    # A request to hold may itself be reproduced, but only as a request for evidence.
    unresolved = {
        k
        for k, r in rows.items()
        if (r["status"] == "review" and not r.get("missing_evidence"))
        or again["details"].get("verdicts", {}).get(k) != r
    }
    if first != again:
        unresolved = set(rows)
    grades = {k: _assess(v, expected, unresolved) for k, v in candidates.items()}
    claims = dict(
        assessments=grades,
        action="clarify",
        proposal_status="review",
        subject_status=first["status"],
        subject_counts=first["details"]["case_counts"],
        unresolved=sorted(unresolved),
        reproduced=first == again,
        scope=SCOPE,
        next="请核实未决条件或补齐材料。禁止按顺序替换编号。",
    )
    differences = set(grades["initial"]["disagreements"]) | set(grades["initial"]["missing"])
    claims["recheck"] = {
        k: dict(subject=expected[k], basis=rows[k]["basis"]) for k in sorted(differences - unresolved)
    }
    if not unresolved:
        approved = next((k for k, grade in grades.items() if grade["status"] == "pass"), None)
        proposed = dict(sorted(expected.items()))
        need(_assess(proposed, expected, unresolved)["status"] == "pass")
        claims.update(
            proposal=proposed,
            proposal_status="pass",
            rechecked=True,
            action="retain" if approved == "initial" else "suggest",
            source="submitted" if approved else "replay",
            selected_id=approved,
            next="逐项查看原编号和复核依据。仅在明确选择后输出判定表，待核仍需原始证据。",
        )
    return claims
