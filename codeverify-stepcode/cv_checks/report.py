"""Read-only round summaries. A previous receipt can inform the display, never the verdict."""

import json
import os
import re
import unicodedata
from collections import Counter, OrderedDict
from hashlib import sha256

LABEL = {"pass": "通过", "fail": "未通过", "review": "待核", "unsupported": "未覆盖"}
NAMES = dict(
    audit_set="批量证据",
    quality="候选复验",
    handoff="按编号取件",
    runtime="代码运行",
    browser="浏览器操作",
    completion="交付回读",
    file_guard="文件操作",
    persistence="持久化",
    workflow="工作流",
    performance="性能",
    crossfile="跨文件核对",
    statistics="统计口径",
    bom="物料清单",
    factcheck="引文核实",
    terms="合同义务",
    directives="多轮需求",
    document="文档版面",
    presentation="演示文稿",
    spreadsheet="电子表格",
    av_qc="成片复核",
    gameplay="游戏流程",
    ui="界面布局",
    flow="功能流程",
    database="数据库写入",
    ledger="凭证对账",
    reconcile="明细对账",
    api="接口",
    automation="自动化",
    backup="备份恢复",
    game="游戏回放",
    manufacture="制造尺寸",
    media="音视频",
    knowledge="来源引用",
    release="发布包",
    contract="合同",
    copy="文案",
    requirements="逐项需求",
    cad="CAD",
    time_billing="计费",
    sokoban="推箱子",
    indexed_review="编号复验",
    json_exact="JSON内容",
    solid="模型实体",
    pcm_wave="音频",
)
ISSUE_NAMES = dict(
    runtime="代码运行",
    browser="浏览器操作",
    completion="交付回读",
    file_guard="文件操作",
    persistence="持久化",
    workflow="工作流",
    performance="性能",
    crossfile="跨文件核对",
    statistics="统计口径",
    bom="物料清单",
    factcheck="引文核实",
    terms="合同义务",
    directives="多轮需求",
    document="文档版面",
    presentation="演示文稿",
    spreadsheet="电子表格",
    av_qc="成片复核",
    gameplay="游戏流程",
    width="图片宽度",
    height="图片高度",
    size_mm="模型尺寸",
    size_X="X轴尺寸",
    size_Y="Y轴尺寸",
    size_Z="Z轴尺寸",
    sum="分期合计",
    uppercase="大写金额",
    numbers="数字清单",
    required="必含内容",
    forbidden="禁用内容",
    counts="出现次数",
    total="合计",
    max_chars="字数上限",
    min_chars="字数下限",
    label="字段完整性",
    date="日期",
    alpha_bounds="透明边界",
    aspect_ratio="宽高比",
    volume_mm3="体积",
)
LIMIT = 8 * 1024**2
MAX_ROWS = 2048
NOTES = dict(
    first="首次记录",
    same="专项结果未变",
    compared="已对照上轮",
    changed="文件或条件变更，重新记录",
    invalid="上轮回执无效，仅列本轮",
    large="记录过多，仅列本轮",
    unavailable="本轮未取得可比数据",
)
SPEC = {
    "field": "report.card",
    "history": "同一MCP连接或项目流。跨进程可用 --previous - 传入上次JSON回执。仅用于展示。",
}


def digest(obj):
    wire = json.dumps(obj, ensure_ascii=True, allow_nan=False, sort_keys=True, separators=(",", ":"))
    return sha256(wire.encode()).hexdigest()


def clean(x, limit=38):
    text = "".join(c for c in str(x) if unicodedata.category(c)[0] != "C" and c not in "<>\x60[]|*")
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def metric(v):
    # Never duplicate free text, SQL, contract clauses, quoted sources or API bodies in the card.
    if type(v) in (int, float) and len(str(v)) <= 18:
        return str(v)
    if type(v) is bool:
        return "是" if v else "否"
    if (
        type(v) is list
        and 1 <= len(v) <= 4
        and all(type(i) in (int, float) and len(str(i)) <= 10 for i in v)
    ):
        return "×".join(map(str, v))
    if type(v) is dict and set(v) == {"in_view", "top"}:
        return "越界" if not v["in_view"] else "可见" if v["top"] is True else "被遮挡"
    if type(v) is str and re.fullmatch(r"SUM\(B\d{1,6}:B\d{1,6}\)", v):
        return v
    return ""


def domain(rules):
    if not isinstance(rules, dict):
        return "文件验收"
    if "size_mm" in rules and "solid" not in rules and "cad" not in rules:
        return "模型尺寸"
    if set(rules) & {"width", "height", "aspect_ratio", "alpha_bounds"}:
        return "图片规格"
    audit = rules.get("audit")
    kind = audit.get("domain") if isinstance(audit, dict) else rules.get("kind")
    if isinstance(kind, str) and kind in NAMES:
        return NAMES[kind]
    return next((NAMES[key] for key in rules if key in NAMES), "文件验收")


ALIASES = {
    "存档": "读档结果",
    "恢复": "恢复结果",
    "retry 表名": "重试回读表名",
    "rollback 表名": "回滚回读表名",
    "任务落地": "目标值逐项核对",
    "指定像素": "截图取样",
    "重启或刷新后状态": "状态持久化",
    "副作用": "实际写入编号",
    "安装及启动": "试装后启动",
}


def check_title(label):
    m = re.fullmatch(r"(重放余额|时间顺序|经济上下限) ([0-9]{1,5})", label)
    if m:
        return f"第{int(m[2]) + 1}步{m[1]}"
    return ALIASES.get(label, label)


def rows(item, title):
    """Keep business rule IDs and domain checks distinct. A generic item counts as one."""
    details = item.get("details", item.get("audit", {}))
    records = details.get("records")
    if details.get("domain") and isinstance(records, list) and records:
        for r in records:
            yield (
                check_title(r["check"]),
                r["status"],
                metric(r.get("actual")),
                metric(r.get("expected")),
            )
    elif (
        isinstance(records, dict)
        and records
        and all(isinstance(r, dict) and r.get("status") in LABEL for r in records.values())
    ):
        for key, r in records.items():
            yield "需求 " + key, r["status"], "", ""
    elif (
        isinstance(records, dict)
        and records
        and all(isinstance(r, dict) and "measured" in r for r in records.values())
    ):
        for key, r in records.items():
            state = {True: "pass", False: "fail", None: "review"}[r["measured"]]
            yield "编号 " + key, state, "", ""
    else:
        technical = details.get("technical_pass", item.get("technical_pass", False))
        measurement = details.get("size_mm") or item.get("dimensions")
        if title == "图片规格" and "width" in details and "height" in details:
            measurement = [details["width"], details["height"]]
        outstanding = {
            "模型尺寸": "外观和实际装配",
            "图片规格": "画面内容",
            "合同": "全文语义和签署稿",
            "音频": "实际听审",
        }
        if title in outstanding and item["status"] == "review" and technical is True:
            yield title, "pass", metric(measurement), ""
            yield outstanding[title], "review", "", ""
        else:
            yield title, item["status"], metric(measurement), ""


def read_previous(stream):
    """One bounded line on stdin, never a path supplied by an artifact."""
    raw = stream.readline(LIMIT + 1)
    if len(raw) > LIMIT:
        return {}
    try:
        return json.loads(raw.decode("utf-8-sig")) or {}
    except (ValueError, RecursionError):
        return {}


def unpack(previous):
    try:
        r = previous.get("report", previous)
        if "receipt" in r and r["receipt"] != digest({k: v for k, v in r.items() if k != "receipt"}):
            return None
        s = r.get("snapshot", r)
        if s["checksum"] != digest({k: v for k, v in s.items() if k != "checksum"}):
            return None
        if type(s["round"]) is not int or not 1 <= s["round"] <= 999999:
            return None
        if not isinstance(s["rows"], dict) or not 0 < len(s["rows"]) <= MAX_ROWS:
            return None
        for k, v in s["rows"].items():
            if not isinstance(v, list) or len(v) != 4 or v[0] not in LABEL:
                return None
            if not all(isinstance(x, str) for x in v):
                return None
            if not re.fullmatch(
                r"[\d.eE×+\-]{0,48}|SUM\(B\d{1,6}:B\d{1,6}\)|是|否|越界|可见|被遮挡", v[1]
            ):
                return None
            if v[2] and not re.fullmatch(r"[a-f0-9]{64}", v[2]):
                return None
            if v[3] not in {*ISSUE_NAMES.values(), ""}:
                return None
        return s
    except (TypeError, ValueError, AttributeError, KeyError, RecursionError):
        return None


class History:
    """Bound to one server or input stream. No database or project-directory writes."""

    def __init__(self):
        self.last = OrderedDict()

    def save(self, key, snapshot):
        self.last.pop(key, None)
        if snapshot is not None:
            self.last[key] = {**snapshot, "rows": {k: v.copy() for k, v in snapshot["rows"].items()}}
        if len(self.last) > 24:
            self.last.popitem(last=False)


def path_key(root, raw):
    return digest(os.path.normcase(os.path.abspath(os.path.join(root, raw))))


def candidate_note(rec):
    """Bounded numbers only. The proposal may still be pending or never adopted."""
    before = rec["assessments"]["initial"]
    if rec["kind"] == "equivalence":
        issue = before["errors"][0] if before["errors"] else {}
        if issue.get("kind") in ("different", "undefined_candidate"):
            inputs = ", ".join(f"{key}={v}" for key, v in sorted(issue["input"].items()))
            actual = issue["actual"] if issue["actual"] is not None else "无法计算"
            return f"公式差异 · {clean(inputs, 80)}，基准 {issue['expected']}，原稿 {actual}"
        if before["status"] == "pass":
            return f"公式迁移 · 已证明 {before['total_inputs']} 组允许输入的整数结果一致"
        if issue:
            return rec["next"]
        return "公式迁移 · 仍有未覆盖区间，暂缓判定"
    if rec["kind"] == "dispatch":
        checked = rec["solver"].get("verification", {})
        if checked.get("kind") == "capacity_cut":
            return (f"配额矛盾 · 最少需要 {checked['required']}，容量 {checked['capacity']}，"
                    f"缺口 {checked['deficit']}。未解除任何锁定")
        if checked.get("kind") == "lower_bound":
            cost = str(checked["cost"])
            if before.get("feasible"):
                cost = str(before["cost"]) + " → " + cost
            return f"配额改派 · 成本 {cost}，相对旧表改派 {checked['changes']} 项，已核实最优下界"
        return "配额改派 · 尚未证实最优或无解"
    if rec["kind"] == "allocation":
        if rec.get("cost_reduction",0)>0:
            return f"建议方案成本 {before['cost']} → {rec['proposal']['cost']}，可减少 {rec['cost_reduction']}"
        if rec.get("penalty_reduction",0)>0:
            return f"成本相同 · 建议方案附加代价 {before['penalty']} → {rec['proposal'].get('penalty',0)}"
        if rec["solver"]["state"]=="incomplete":
            return "已达搜索上限，尚未证明最优或无解"
    if rec["kind"] == "expression":
        issue = next(iter(before["errors"]),None)
        if type(issue) is dict and issue.get("rule")=="change":
            var=issue["variable"]
            return (f"增量反例 · {clean(var, 18)} {issue['input'][var]} → {issue['other_input'][var]}，"
                    f"输出 {issue['actual']} → {issue['other_actual']}")
        if "question" in rec:
            return "候选在未标注输入上给出不同答案，请核对一条期望值"
        total=rec["work"]["approved_rows"]
        if rec.get("rechecked") and before["matched"] < total:
            return f"批准样例 · 原稿 {before['matched']}/{total}，建议稿 {total}/{total}"
    if rec["kind"]=="decisions":
        return (f"原稿编号 · 缺少 {len(before['missing'])}，多出 {before['unknown_count']}，"
                f"无效 {len(before['invalid'])}，判定冲突 {len(before['disagreements'])}")
    return ""


def attach(result, *, root=None, paths=None, history=None, previous=None):
    project = "files" in result
    items = result.get("items") or []
    if not project and not items:
        return dict(
            report={
                "card": "CV · 未覆盖\n未取得可核对的交付物，请检查输入与授权。",
                "comparison": "unavailable",
                "status": "unsupported",
            },
            **result,
        )
    base = root if root is not None else os.getcwd()
    if project:
        units = [(k, v, v["rules"], v["name"]) for k, v in sorted(result["files"].items())]
    else:
        units = [("", r, result["rules"], p) for r, p in zip(items, paths)]
    title = "项目验收" if project else domain(result["rules"])
    subject = digest([project, sorted((tag, path_key(base, p)) for tag, _, _, p in units)])
    rules = digest(
        [
            result.get("version"),
            result.get("reviewer") or "unknown",
            sorted((tag, path_key(base, p), digest(spec)) for tag, _, spec, p in units),
            [
                (key, sorted(group["refs"]), sorted(group["missing"]), sorted(group["extra"]))
                for key, group in sorted(result.get("groups", {}).items())
            ],
        ]
    )
    old = history.last.get(subject) if history else None
    reason = "first"
    if previous is not None:
        old = unpack(previous)
        if not old:
            reason = "invalid"
    if old and (old.get("subject") != subject or old.get("rules") != rules):
        old = None
        reason = "changed"
    if not project and len(units) == 1 and units[0][1]["status"] != "unsupported":
        title += " · " + clean(units[0][1]["name"], 24)
    observations = {}
    labels = {}
    count = Counter()
    # Retain bounded examples even if the only failed check is the last one.
    samples = {"failed": [], "pending": []}
    seen = 0
    occurrences = Counter()
    mutations = Counter()
    grades = Counter()
    coverage = Counter()
    regressions = Counter()
    multi = len(units) > 1 or project
    for tag, item, spec, path in units:
        details = item.get("details", item.get("audit", {}))
        content = details.get("artifact_sha256") or item.get("artifact_sha256") or ""
        probes = details.get("mutations") or {}
        for k in ("caught", "generated", "survived", "unverified", "combined"):
            mutations[k] += probes.get(k, 0)
        if "evidence_grade" in details:
            grades[details["evidence_grade"]["level"]] += 1
        grades.update(details.get("grades",{}))
        if "coverage" in details:
            for k in ("linked","total","pass"):
                coverage[k]+=details["coverage"][k]
        regressions.update(details.get("regression",{}).get("counts",{}))
        hint = next(
            (ISSUE_NAMES[x["code"]] for x in item.get("issues", []) if x.get("code") in ISSUE_NAMES), ""
        )
        unit = domain(spec)
        prefix = (clean(tag or item["name"], 18) + " / ") if multi else ""
        ident = (tag, path_key(base, path))
        for label, state, value, goal in rows(item, unit):
            display = prefix + clean(label)
            if unit == "逐项需求" and label.startswith("需求 "):
                change = details.get("records", {}).get(label[3:], {}).get("list_difference")
                if change:
                    display += f" · 清单缺{change['missing']}项，多{change['extra']}项"
            count[state] += 1
            seen += 1
            if state != "pass":
                kind = "failed" if state == "fail" else "pending"
                if len(samples[kind]) < 3:
                    name = display
                    if kind == "failed" and hint and not name.endswith(hint):
                        name += " · " + hint
                    samples[kind].append(dict(kind=kind, label=name, before="", after=value, expected=goal))
            if seen > MAX_ROWS:
                continue
            part = (ident, label)
            occurrences[part] += 1
            key = digest([part, occurrences[part]])[:32]
            observations[key] = [state, value, content, hint]
            labels[key] = (display, goal, part)
    size = sum(count.values())
    counts = dict(
        passed=count["pass"],
        failed=count["fail"],
        pending=count["review"] + count["unsupported"],
        total=size,
    )
    warnings = []
    conflict = bool(result.get("conflicts"))
    if project:
        if result["conflicts"]:
            warnings.append(f"原判冲突 {len(result['conflicts'])} 件")
        elif result["needs_review"] and not counts["pending"]:
            warnings.append("待复核 " + str(len(result["needs_review"])) + " 件")
        if result["groups"]:
            g = result["group_counts"]
            warnings.append(f"分组通过 {g['passed']}/{len(result['groups'])}")
            for group_id, group in result["groups"].items():
                parts = []
                for field, caption in (("missing", "缺少"), ("extra", "多出")):
                    refs = group[field]
                    if refs:
                        listed = "、".join(clean(v, 20) for v in refs[:3])
                        parts.append(caption + " " + listed + (" 等" if len(refs) > 3 else ""))
                if parts:
                    warnings.append("分组 " + clean(group_id, 22) + " " + "，".join(parts))
                    break
    elif result.get("independent") and result["independent"] != result.get("supplemental"):
        conflict = True
        warnings.append("原判" + LABEL[result["independent"]] + "，专项" + LABEL[result["supplemental"]])
    for _, item, _, _ in units:
        index = item.get("details", {}).get("case_index", {})
        ids = index.get("conflicts", [])
        if ids:
            conflict = True
            listed = "、".join(clean(v, 14) for v in ids[:3]) + ("等" if len(ids) > 3 else "")
            warnings.append(
                f"原判分歧 {len(ids)} 项（{listed}），同份证据重验一致 {len(index['reproduced'])} 项，保留原判"
            )
    if mutations["survived"] or mutations["unverified"]:
        warnings.append(f"反例漏过 {mutations['survived']}，未验证 {mutations['unverified']}")
    retain = size <= MAX_ROWS and len(
        {(k, path_key(base, p)) for k, _, _, p in units}
    ) == len(units)
    if not retain:
        reason = "large" if size > MAX_ROWS else "unavailable"
        old = None
    before = old["rows"] if old else {}
    number = old["round"] + 1 if old else 1
    if old:
        reason = "same" if before == observations else "compared"
    snapshot = None
    if retain:
        snapshot = dict(subject=subject, rules=rules, round=number, rows=observations)
        snapshot["checksum"] = digest(snapshot)
    if history is not None:
        history.save(subject, snapshot)
    totals = Counter()
    events = []
    if size > MAX_ROWS:
        observations.clear()
        for kind, sample in samples.items():
            totals[kind] = counts[kind]
            events.extend(sample)
    for key, (state, val, content, hint) in observations.items():
        label, goal, part = labels[key]
        prior = before.get(key)
        if prior and (occurrences[part] > 1 or digest([part, 2])[:32] in before):
            prior = None
        last = prior[0] if prior else None
        if state == "fail":
            kind = (
                "new"
                if old and last != "fail" and not (occurrences[part] > 1 and key in before)
                else "failed"
            )
        elif state != "pass":
            kind = "pending"
        elif (last == "fail" and content and prior[2] and content != prior[2]
              and not (result["files"][part[0][0]]["conflict"] if project else conflict)):
            kind = "fixed"
        elif last and last != "pass":
            kind = "confirmed"
        else:
            continue
        totals[kind] += 1
        if len(events) >= MAX_ROWS:
            continue
        note = hint or (prior[3] if prior else "")
        if note and not label.endswith(note) and kind in ("fixed", "failed", "new"):
            label += " · " + note
        events.append(
            dict(kind=kind, label=label, before=prior[1] if prior else "", after=val, expected=goal)
        )
    changes = {k: totals[k] for k in ("fixed", "confirmed", "new", "failed", "pending")}
    removed = len(before.keys() - observations.keys())
    if removed:
        warnings.append(f"本轮未对应 {removed} 项")
    order = {"fixed": 0, "new": 1, "confirmed": 2, "failed": 3, "pending": 4}
    events.sort(key=lambda row: order[row["kind"]])
    report = dict(
        title=title,
        round=number,
        comparison=reason,
        status=result["status"],
        counts=counts,
        previous_passed=sum(r[0] == "pass" for r in before.values()) if old else None,
        previous_total=len(before) if old else None,
        changes=changes,
        events=events,
        warnings=warnings,
        conflict=conflict,
        source="provided" if previous is not None and old else "live",
        mutations=dict(mutations),
        coverage=dict(coverage), evidence_grades=dict(grades), regression=dict(regressions),
        snapshot=snapshot,
    )
    # A suggestion is not a change to a user's file. Show counts, never echo a candidate body.
    gaps = []
    for _, item, _, _ in units:
        details = item.get("details", item.get("audit", {}))
        gaps.extend(row["missing_evidence"] for row in [details, *details.get("verdicts", {}).values()]
                    if row.get("missing_evidence"))
    if gaps:
        report["missing_evidence"] = dict(count=len(gaps), next=clean(gaps[0]["question"], 72))
    choices = [item.get("details", item.get("audit", {})).get("enhancement")
               for _, item, _, _ in units]
    choices = [rec for rec in choices if rec]
    if choices:
        report["choices"] = dict(
            compared=sum(len(rec["assessments"]) for rec in choices),
            retained=sum(rec["action"] == "retain" for rec in choices),
            proposed=sum(rec["action"] == "suggest" for rec in choices),
            unresolved=sum(rec["proposal_status"] == "review" for rec in choices),
        )
        if len(choices)==1:
            note = candidate_note(choices[0])
            if note:
                report["candidate_note"] = note
    handoffs = [item.get("details", item.get("audit", {})).get("handoff") for _, item, _, _ in units]
    subject_states = Counter()
    for rec in choices:
        subject_states.update(rec.get("subject_counts", {}))
    for bundle in handoffs:
        if bundle:
            for offer in bundle["offers"].values():
                subject_states.update(offer.get("subject_counts", {}))
    if subject_states:
        report["subject_states"] = dict(subject_states)
    if any(handoffs):
        report["handoff"] = dict(
            bundles=sum(1 for x in handoffs if x),
            ready=sum(1 for x in handoffs if x and x["ready"]),
            replacements=sum(sum(v=="proposal" for v in x.get("decisions",{}).values()) for x in handoffs if x and x["ready"]),
        )
    report = dict(card=card(report), previous_checksum=old["checksum"] if old else None, **report)
    report["receipt"] = digest(report)
    return dict(report=report, **result)


MARKS = {
    "fixed": "✓ 已修复",
    "confirmed": "✓ 已核实",
    "new": "! 新增问题",
    "failed": "× 未通过",
    "pending": "? 待核",
}


def change_text(row):
    value = row["after"]
    if row["before"] and value and row["before"] != value:
        value = row["before"] + " → " + value
    if row["kind"] in ("failed", "new") and row["expected"]:
        value += ("，" if value else "") + "要求 " + row["expected"]
    return row["label"] + ("  " + value if value else "")


def card(r):
    n = r["counts"]
    ok, total = n["passed"], n["total"]
    width = min(10, total)
    filled = width if ok == total else width * ok // total
    bar = "■" * filled + "□" * (width - filled)
    prior = f"{r['previous_passed']}/{r['previous_total']} → " if r["previous_total"] else ""
    caption = LABEL[r["status"]]
    lines = [f"CV 第{r['round']}轮 · {r['title']} · {caption}", f"{bar}  {prior}{ok}/{total} 项通过"]
    if "handoff" in r:
        h = r["handoff"]
        lines.append(f"按编号取件 · {h['ready']}/{h['bundles']} 组可用，选取建议 {h['replacements']} 项，未写入")
    if "missing_evidence" in r:
        gap = r["missing_evidence"]
        lines.append(f"待核 {gap['count']} 项 · 缺失数据会改变结论。{gap['next']}")
    if "subject_states" in r:
        s = r["subject_states"]
        lines.append(f"判定表单独计分 · 被审对象通过 {s.get('pass', 0)}，不合格 {s.get('fail', 0)}，待核 {s.get('review', 0)}")
    if "choices" in r:
        c = r["choices"]
        lines.append(f"原稿计分 · 核对 {c['compared']} 份，保留 {c['retained']}，建议替换 {c['proposed']}，待核 {c['unresolved']}，未写入")
        if r.get("candidate_note"):
            lines.append(r["candidate_note"])
    extra=[]
    coverage=r.get("coverage",{})
    if coverage:
        extra.append(f"需求覆盖 {coverage['linked']}/{coverage['total']}，满足 {coverage['pass']} 项")
    g=r.get("evidence_grades",{})
    if g:
        extra.append("证据 " + "、".join(k+("×"+str(g[k]) if g[k]>1 else "") for k in sorted(g)))
    if r.get("regression"):
        a=r["regression"]
        extra.append(f"历史回归 {a.get('regressed',0)}，缺项 {a.get('missing',0)}，转好 {a.get('recovered',0)}")
    if extra:
        lines.append(" / ".join(extra))
    c = r["changes"]
    metrics = []
    event_count = sum(c.values())
    if event_count > 3 and c["fixed"]:
        metrics.append(f"已修复 {c['fixed']}")
    if event_count > 3 and c["confirmed"]:
        metrics.append(f"已核实 {c['confirmed']}")
    if event_count > 3 and c["new"]:
        metrics.append(f"新增 {c['new']}")
    if event_count > 3 and n["failed"]:
        metrics.append(f"未通过 {n['failed']}")
    if event_count > 3 and n["pending"]:
        metrics.append(f"待核 {n['pending']}")
    if r["comparison"] not in ("first", "compared"):
        metrics.append(NOTES[r["comparison"]])
    if r["source"] == "provided":
        metrics.append("对照所给回执")
    if metrics:
        lines.append("　".join(metrics))
    events = r["events"]
    if len(events) > 3:
        # Keep regressions and outstanding work visible even after a large repair.
        picks = []
        for kind in ("new", "fixed", "failed", "pending", "confirmed"):
            first = next((e for e in events if e["kind"] == kind), None)
            if first:
                picks.append(first)
        events = picks + [e for e in events if e not in picks]
    for event in events[:3]:
        lines.append(MARKS[event["kind"]] + "  " + change_text(event))
    if event_count > 3:
        lines.append(f"另有 {event_count - 3} 项，详见逐项记录")
    if r["warnings"]:
        lines.append(" / ".join(r["warnings"]))
    return "\n".join(lines)
