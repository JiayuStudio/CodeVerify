"""Select by ID, materialize from verified data, reparse the exact bytes. No file writes."""

from types import SimpleNamespace

from . import allocation, quality
from .audit_core import canon, digest, mapping, need, read, same, sha, shape
from .trace import fingerprint

SPEC = dict(
    formats=[".json"],
    max_cases=8,
    rule="rules.handoff 必填 manifest_sha256、candidates_sha256，可选 budget、output。附件含 manifest、candidates。",
    choose="先核对 offers。原样带回 offer_sha256 并按编号传 select（initial、proposal 或 hold）。缺证时不生成。",
    output="json 保留原始值，codes 仅适用于单字母分配，按 task_order 列出的顺序拼接。--emit-selected 仅输出核准字节。",
    scope="只读。预览判原稿，选择后判所选内容。审批、原件身份与实际落地须另核对。",
)


def result_state(values):
    statuses = set(values)
    return "fail" if "fail" in statuses else "review" if "review" in statuses else "pass"


def render(spec, value, output):
    if output == "json":
        return value
    need(spec["kind"] == "allocation", "codes 只用于分配方案")
    if value.get("infeasible") is True:
        return value
    order = sorted(spec["jobs"])
    parts = [value["assignment"][k] for k in order]
    need(
        all(len(x) == 1 and x.isascii() and x.isalpha() for x in parts), "codes 需要每个选项为单个英文字母"
    )
    return dict(assignment="".join(parts), cost=value["cost"], penalty=value.get("penalty", 0))


def roundtrip(spec, value, delivered, output):
    if output == "json" or value.get("infeasible") is True:
        return same(value, delivered)
    order = sorted(spec["jobs"])
    expanded = dict(delivered, assignment=dict(zip(order, delivered["assignment"], strict=True)))
    return (
        same(dict(value, penalty=value.get("penalty", 0)), expanded)
        and not allocation.examine(spec, expanded)["errors"]
    )


def mismatch():
    return dict(
        status="fail",
        summary="批准条件、候选内容或预览摘要发生变化，停止生成。",
        details=dict(domain="handoff", technical_pass=False),
        issues=[dict(expected="与已核对的快照一致", actual="摘要不一致", next="重新查看差异并明确选择")],
    )


def check(sample, options, version):
    shape(options, "manifest_sha256 candidates_sha256", "budget output select offer_sha256")
    need(sample.suffix == ".json", "按编号取件需要一份JSON")
    budget = options.get("budget", "standard")
    output = options.get("output", "json")
    selecting = "select" in options
    need(selecting == ("offer_sha256" in options), "选择表与预览摘要须同时给出")
    need(output in ("json", "codes"), "取件格式仅支持json或codes")
    packet = shape(read(sample.data), "manifest candidates")
    manifest = mapping(packet["manifest"])
    candidates = mapping(packet["candidates"])
    need(
        1 <= len(manifest) <= SPEC["max_cases"]
        and candidates.keys() == manifest.keys()
        and all(quality.IDENTIFIER.fullmatch(k) for k in manifest),
        "编号不符、编号过长或超过8组",
    )
    mh = fingerprint(manifest)
    ch = fingerprint(candidates)
    if digest(options["manifest_sha256"]) != mh or digest(options["candidates_sha256"]) != ch:
        return mismatch()
    choices = options.get("select", {})
    if selecting:
        need(
            mapping(choices).keys() == manifest.keys()
            and all(x in ("initial", "proposal", "hold") for x in choices.values()),
            "每项都需明确选择 initial、proposal 或 hold",
        )
    offers, orders, verified = {}, {}, {}
    for key in sorted(manifest):
        spec = manifest[key]
        drafts = candidates[key]
        need(type(spec) is dict and type(drafts) is dict and "initial" in drafts, "缺少条件或原稿")
        if output == "codes":
            need(spec.get("kind") == "allocation", "codes 只用于分配方案")
        # A fresh evaluation on each call binds the selected byte stream to the current checks.
        data = canon(dict(spec=spec, candidates=drafts)).encode()
        params = dict(
            spec_sha256=fingerprint(spec), initial_sha256=fingerprint(drafts["initial"]), budget=budget
        )
        row = quality.check(SimpleNamespace(data=data, suffix=".json"), params, version)
        rec = row["details"]["enhancement"]
        if output == "codes":
            orders[key] = sorted(spec["jobs"])
        ready = {}
        if rec["original_status"] == "pass":
            ready["initial"] = drafts["initial"]
        if rec["proposal_status"] == "pass" and rec.get("rechecked"):
            value = rec["proposal"] if "proposal" in rec else drafts[rec["selected_id"]]
            need(fingerprint(value) == rec["proposal_sha256"], "建议内容已改变")
            ready["proposal"] = value
        if "initial" in ready and "proposal" in ready and same(ready["initial"], ready["proposal"]):
            del ready["proposal"]
        verified[key] = ready
        note = dict(
            initial=rec["original_status"],
            action=rec["action"],
            available=list(ready),
            initial_errors=rec["assessments"]["initial"]["errors"][:2],
            next=rec["next"],
        )
        if ready:
            pick = "initial" if "initial" in ready else "proposal"
            shown = render(spec, ready[pick], output)
            note.update(preview_sha256=fingerprint(shown))
            if spec["kind"] == "audit":
                note.update(candidate=pick if pick == "initial" else rec["selected_id"])
            else:
                note.update(preview=shown)
        if "question" in rec:
            note["question"] = rec["question"]
        if spec["kind"] == "decisions":
            note.update(subject_status=rec["subject_status"], subject_counts=rec["subject_counts"],
                        scope=rec["scope"], unresolved=rec["unresolved"])
        if "solver" in rec:
            note["proof_status"] = rec["solver"]["state"]
            if spec["kind"] == "dispatch" and "certificate" in rec["solver"]:
                note.update(
                    certificate=rec["solver"]["certificate"],
                    verification=rec["solver"]["verification"],
                    priority=rec["priority"],
                )
            if "shortage" in rec["solver"]:
                note["shortage"] = rec["solver"]["shortage"]
        offers[key] = note
    seal = fingerprint(
        dict(
            version=version,
            manifest=mh,
            candidates=ch,
            output=output,
            budget=budget,
            offers=offers,
            order=orders,
        )
    )
    if selecting and digest(options["offer_sha256"]) != seal:
        return mismatch()
    original = result_state(v["initial"] for v in offers.values())
    hand = dict(
        phase="selected" if selecting else "preview",
        offer_sha256=seal,
        manifest_sha256=mh,
        candidates_sha256=ch,
        original_status=original,
        offers=offers,
        task_order=orders,
        output=output,
        ready=False,
        applied=False,
    )
    subjects = {k:v["subject_status"] for k,v in offers.items() if "subject_status" in v}
    if subjects:
        hand["subject_statuses"] = subjects
    states = {}
    for key, row in offers.items():
        if not selecting:
            states[key] = row["initial"]
        elif choices[key] == "hold":
            states[key] = "review"
        elif choices[key] in verified[key]:
            states[key] = "pass"
        elif choices[key] == "initial" and row["initial"] == "fail":
            states[key] = "fail"
        else:
            states[key] = "review"
    state = result_state(states.values())
    if selecting:
        hand.update(decisions=choices, selected_status=state)
        if state == "pass":
            selected = {k: verified[k][v] for k, v in choices.items()}
            content = {k: render(manifest[k], v, output) for k, v in selected.items()}
            raw = canon(content).encode()
            # Enforce one output snapshot, even on clients that parse and reserialize JSON.
            decoded = read(raw)
            need(
                decoded.keys() == selected.keys()
                and all(
                    roundtrip(manifest[k], v, decoded[k], output)
                    and fingerprint(decoded[k]) == offers[k]["preview_sha256"]
                    for k, v in selected.items()
                ),
                "取件复核不一致",
            )
            hand.update(ready=True, content=decoded, content_sha256=sha(raw), bytes=len(raw))
    records = [
        dict(check=key, status=st, actual=st, expected="pass", level=2, method="按编号复验")
        for key, st in states.items()
    ]
    detail = dict(
        domain="handoff",
        handoff=hand,
        records=records,
        technical_pass=state == "pass",
        evidence="submitted",
        rules_sha256=mh,
        scope=SPEC["scope"],
    )
    issues = [
        dict(expected=k, actual=st, next="核对该项与可选编号，无法确认时选hold")
        for k, st in states.items()
        if st != "pass"
    ]
    count = sum(bool(v) for v in verified.values())
    if not selecting:
        msg = f"原稿{quality.STATUS[original]} · {count}/{len(states)}项有通过版本，等待逐项选择"
    else:
        msg = f"原稿{quality.STATUS[original]} · 所选内容{quality.STATUS[state]} · " + (
            "输出字节已回读，未写入" if hand["ready"] else "整组暂不输出"
        )
    if subjects:
        msg += " · 判定表与对象分开，被审对象" + quality.STATUS[result_state(subjects.values())]
    return dict(status=state, summary=msg, details=detail, issues=issues)


def block_conflict(details, state):
    delivery = details.get("handoff")
    if delivery and delivery["ready"] and state != "pass":
        delivery.update(ready=False, blocked_by=state)
        delivery.pop("content", None)
        return True
    return False


def selected_bytes(result):
    """Only a passing *second* call may be piped to a consumer; diagnostics stay off stdout."""
    if result.get("status") != "pass" or len(result.get("items", [])) != 1:
        return None
    h = result["items"][0]["details"].get("handoff", {})
    if h.get("phase") != "selected" or not h.get("ready") or h.get("selected_status") != "pass":
        return None
    raw = canon(h["content"]).encode()
    return raw if sha(raw) == h["content_sha256"] else None
