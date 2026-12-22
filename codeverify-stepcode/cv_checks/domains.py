"""Twelve bounded audits. The caller supplies independent requirements and readbacks."""

from datetime import date

from . import db_audit
from .audit_core import canon, digest, integer, mapping, name, need, seq, sha, shape


def ui(t, e, x):
    shape(e, "viewport nodes tolerance", "pixels screenshot")
    shape(x, "viewport nodes", "pixels screenshot")
    w, h = [integer(v, 1, 100000) for v in seq(e["viewport"], 2, 2)]
    tol = integer(e["tolerance"], 0, min(w, h) // 2)
    t.eq("视口", e["viewport"], x["viewport"])
    seen = x["nodes"]
    need(type(seen) is dict)
    for key, node in mapping(e["nodes"]).items():
        shape(node, "box font color")
        left, top, width, height = [integer(v) for v in seq(node["box"], 4, 4)]
        need(width > 0 and height > 0 and left + width <= w and top + height <= h, "基准控件越出指定视口")
        integer(node["font"], 1)
        name(node["color"])
        if key not in seen:
            t.eq("缺控件 " + key, True, False)
            continue
        actual = shape(seen[key], "box font color top")
        a, b, c, d = [integer(v, -(10**7)) for v in seq(actual["box"], 4, 4)]
        inside = 0 <= a < a + c <= w and 0 <= b < b + d <= h
        t.test(
            key + "可见且未被遮挡",
            inside and actual["top"] is True,
            True,
            dict(in_view=inside, top=actual["top"]),
        )
        t.test(
            key + "几何",
            all(abs(v - u) <= tol for v, u in zip(node["box"], actual["box"])),
            node["box"],
            actual["box"],
        )
        for field in ("font", "color"):
            t.eq(key + "." + field, node[field], actual[field])
        t.fault("遮挡", ["nodes", key, "top"], False)
        t.fault("水平偏移", ["nodes", key, "box", 0], left + tol + 1)
    if "screenshot" in e:
        ref = shape(e["screenshot"], "reference max_changed")
        threshold = integer(ref["max_changed"], 0, w * h)
        digest(ref["reference"])
        if "screenshot" not in x:
            t.more("全图像素差", "独立设计稿与实测截图差异")
        else:
            report = shape(x["screenshot"], "reference actual size changed box max_delta")
            t.eq("基准图摘要", ref["reference"], report["reference"])
            t.eq("截图像素", e["viewport"], report["size"])
            n = integer(report["changed"])
            delta = integer(report["max_delta"], 0, 255)
            box = report["box"]
            consistent = n == 0 and box is None and delta == 0
            if box is not None:
                x0, y0, x1, y1 = [integer(a) for a in seq(box, 4, 4)]
                consistent = (
                    0 <= x0 < x1 <= w
                    and 0 <= y0 < y1 <= h
                    and 0 < n <= (x1 - x0) * (y1 - y0)
                    and delta > 0
                )
            t.test(
                "变化像素数、范围与色差相符", consistent, True, dict(changed=n, box=box, max_delta=delta)
            )
            t.test("全图变化像素上限", n <= threshold, threshold, n)
            t.test(
                "像素差与文件摘要一致", report["reference"] != digest(report["actual"]) or n == 0, 0, n
            )
            t.fault("像素变化超限", ["screenshot", "changed"], threshold + 1)
    if "pixels" in e:
        if "pixels" not in x:
            t.more("指定像素", "截图像素读数")
        else:
            t.cross("截图取样", mapping(e["pixels"]), x["pixels"], "基准色与截图读回")


def flow(t, e, x):
    shape(e, "steps saved")
    shape(x, "events", "reopened")
    steps = seq(e["steps"])
    for s in steps:
        shape(s, "action target result")
        name(s["action"])
        name(s["target"])
    events = seq(x["events"], 0)
    t.eq("按顺序核对操作与返回值", steps, events, level=3, method="逐步回放提交记录")
    mapping(e["saved"])
    if "reopened" not in x:
        t.more("重启或刷新后状态", "新会话回读")
    else:
        t.cross("状态持久化", e["saved"], x["reopened"], "操作记录与重开后的实测状态")
        t.fault("重开后状态丢失", ["reopened"], {})
    t.fault("少最后一步", ["events"], events[:-1])
    if events:
        t.fault("重复提交", ["events"], events + [events[-1]])


def database(t, e, x):
    shape(e, "tables links", "retry rollback")
    shape(x, "tables", "retry rollback")
    plans = mapping(e["tables"])
    need(len(plans) <= 16, "最多16张表")
    for k in ("retry", "rollback"):
        need(type(e.get(k, False)) is bool)
    intended = {}
    for key, rule in plans.items():
        db_audit.table_name({"table": key})
        need(type(rule) is dict and set(rule) <= {"before", "key", "update", "insert", "delete"})
        intended[key] = db_audit.plan(rule, False)
    for phase in ("tables", "retry", "rollback"):
        if phase not in x:
            if e.get(phase) is True:
                t.more(phase, "需要独立事务回读")
            continue
        actual = mapping(x[phase])
        t.identities(phase + " 表名", list(plans), list(actual))
        for key, (pk, before, after, _) in intended.items():
            if key not in actual:
                continue
            rows = seq(actual[key], 0, 10000)
            try:
                idx = db_audit.index(rows, pk, phase)
            except ValueError as exc:
                t.test(phase + "/" + key, False, "唯一主键及完整列", str(exc))
                continue
            target = before if phase == "rollback" else after
            message = db_audit.diff(idx, target, phase)
            t.test(
                phase + "/" + key,
                not message,
                len(target),
                message or len(rows),
                level=4,
                method="按批准变更重建全表再逐列比对",
            )
            if rows:
                t.fault("漏写记录", [phase, key], rows[:-1])
                t.fault("重复主键", [phase, key], rows + [rows[0]])
    for rel in seq(e["links"], 0, 64):
        child, fk, parent = seq(rel, 3, 3)
        need(child in plans and parent in plans and name(fk))
        pks = intended[parent][2]
        need(
            all(
                fk in r and db_audit.valid_key(r[fk]) and r[fk] in pks
                for r in intended[child][2].values()
            ),
            "批准计划自身有悬空引用",
        )
        for phase in ("tables", "retry", "rollback"):
            if phase not in x or not {child, parent} <= x[phase].keys():
                continue
            parent_ids = {canon(row.get(intended[parent][0])) for row in x[phase][parent]}
            orphans = sum(fk not in row or canon(row[fk]) not in parent_ids for row in x[phase][child])
            t.eq(
                phase + " " + child + "." + fk + " 悬空引用", 0, orphans, method="从实测父表重新建立索引"
            )


def ledger(t, e, x):
    shape(e, "amounts", "sheet")
    shape(x, "rows total formula")
    amounts = mapping(e["amounts"])
    if "sheet" in e:
        name(e["sheet"])
    for v in amounts.values():
        integer(v, -(10**15))
    rows = seq(x["rows"])
    for row in rows:
        shape(row, "id cents")
        name(row["id"])
        integer(row["cents"], -(10**16), 10**16)
    ids = [r["id"] for r in rows]
    t.identities("凭证编号及出现次数", list(amounts), ids)
    for r in rows:
        t.eq("凭证分值 " + r["id"], amounts.get(r["id"]), r["cents"])
    formula = "SUM(B2:B" + str(len(rows) + 1) + ")"
    t.eq("汇总引用范围", formula, x["formula"])
    total = sum(r["cents"] for r in rows)
    t.eq("按明细复算合计", total, x["total"])
    t.cross("与原始凭证对账", sum(amounts.values()), x["total"], "独立来源逐笔加总")
    t.fault("少一分", ["rows", 0, "cents"], rows[0]["cents"] - 1)
    t.fault("重复凭证", ["rows"], rows + [rows[0]])
    t.fault("公式偏移", ["formula"], "SUM(B3:B" + str(len(rows) + 1) + ")")
    if len(rows) > 1:
        t.fault("相同金额下替换编号", ["rows", 1, "id"], rows[0]["id"])


def api(t, e, x):
    shape(e, "requests effects", "max_ms")
    shape(x, "requests", "readback")
    requests = seq(e["requests"])
    for r in requests:
        shape(r, "key method path status body")
        need(r["method"] in ("GET", "HEAD", "POST", "PUT", "PATCH", "DELETE"))
        need(name(r["path"]).startswith("/"))
        integer(r["status"], 100, 599)
        name(r["key"])
    if "max_ms" in e:
        integer(e["max_ms"], 1)
    catalog = {}
    for r in requests:
        pair = (r["method"], r["path"], r["key"])
        need(pair not in catalog or catalog[pair] == canon(r["body"]), "同一幂等请求的批准响应互相矛盾")
        catalog[pair] = canon(r["body"])
    seen = {}
    events = seq(x["requests"])
    t.eq("请求数", len(requests), len(events))
    for i, r in enumerate(events):
        shape(r, "key method path status body ms")
        ms = integer(r["ms"])
        if "max_ms" in e:
            t.test("请求耗时上限", ms <= e["max_ms"], e["max_ms"], ms)
        if i < len(requests):
            t.eq(
                "请求及响应 " + str(i + 1),
                requests[i],
                {k: v for k, v in r.items() if k != "ms"},
                level=3,
                method="HTTP记录回放",
            )
        k = (r["method"], r["path"], name(r["key"]))
        if k in seen:
            t.eq("幂等重试响应 " + k[2], seen[k], r["body"])
        seen[k] = r["body"]
    seq(e["effects"], 0)
    if "readback" not in x:
        t.more("副作用", "独立读取最终记录编号")
    else:
        t.identities("实际写入编号", e["effects"], seq(x["readback"], 0))
        t.cross("重试后的实际条数", len(e["effects"]), len(x["readback"]), "接口记录与落库回读")
        t.fault("多一次写入", ["readback"], x["readback"] + ["extra"])
    t.fault("响应码改变", ["requests", 0, "status"], 500 if events[0]["status"] != 500 else 200)
    t.fault("重复请求", ["requests"], events + events[:1])


def automation(t, e, x):
    shape(e, "targets")
    shape(x, "receipts", "readback")
    expected = mapping(e["targets"])
    receipts = seq(x["receipts"], 0)
    for r in receipts:
        shape(r, "id result")
        name(r["id"])
        t.eq("执行结果 " + r["id"], "done", r["result"], level=3, method="回放任务回执")
    t.identities("任务执行次数", list(expected), [r["id"] for r in receipts])
    if "readback" not in x:
        t.more("任务落地", "目标端读回")
    else:
        t.cross("目标值逐项核对", expected, x["readback"], "对照计划与目标端导出")
        t.fault("未写入目标", ["readback"], {})
    if receipts:
        t.fault("重复执行", ["receipts"], receipts + receipts[:1])
        t.fault("执行未完成", ["receipts", 0, "result"], "queued")


def backup(t, e, x):
    shape(e, "files", "restore")
    shape(x, "remote", "restored")
    files = mapping(e["files"])
    for path, meta in files.items():
        shape(meta, "bytes sha256")
        integer(meta["bytes"])
        digest(meta["sha256"])
    selected = seq(e.get("restore", list(files)))
    need(len(set(selected)) == len(selected) and set(selected) <= files.keys(), "恢复清单须属于原件")
    t.eq("远端路径、字节与内容摘要", files, x["remote"])
    if "restored" not in x:
        t.more("恢复", "独立下载后重新计算文件摘要")
    else:
        t.cross("恢复结果", {k: files[k] for k in selected}, x["restored"], "原件与恢复副本重新散列")
        t.fault("缺恢复副本", ["restored"], {})
    first = next(iter(files))
    t.fault("远端漏件", ["remote"], {k: v for k, v in files.items() if k != first})
    old = files[first]["sha256"]
    if files == x["remote"]:
        t.fault("同大小不同内容", ["remote", first, "sha256"], ("0" if old[0] != "0" else "1") + old[1:])


def game(t, e, x):
    shape(e, "initial cap events")
    shape(x, "events", "save")
    cap = integer(e["cap"], 1)
    cash = integer(e["initial"], 0, cap)
    plan = seq(e["events"])
    for event in plan:
        shape(event, "id delta")
        name(event["id"])
        integer(event["delta"], -cap, cap)
    need(len({a["id"] for a in plan}) == len(plan), "设计事件编号重复")
    events = seq(x["events"])
    expected_cash = cash
    for event in plan:
        expected_cash += event["delta"]
        need(0 <= expected_cash <= cap, "设计事件自身越界")
    actual = []
    last = -1
    for i, event in enumerate(events):
        shape(event, "id delta tick balance")
        tick = integer(event["tick"])
        t.test("时间顺序 " + str(i), tick >= last, last, tick)
        last = tick
        cash += integer(event["delta"], -(10**16), 10**16)
        actual.append(dict(id=event["id"], delta=event["delta"]))
        t.eq("重放余额 " + str(i), cash, event["balance"], level=3, method="逐事件重放")
        t.test("经济上下限 " + str(i), 0 <= cash <= cap, [0, cap], cash)
    t.eq("事件编号、顺序与数值", plan, actual)
    if "save" not in x:
        t.more("存档", "存档再次加载后的余额")
    else:
        end = e["initial"] + sum(a["delta"] for a in plan)
        t.cross("读档结果", end, x["save"], "设计清单直接求和与存档回读")
        t.fault("读档回退", ["save"], end + 1)
    t.fault("重复奖励", ["events"], events + events[:1])
    t.fault("篡改余额", ["events", 0, "balance"], e["initial"] + events[0]["delta"] + 1)


def manufacture(t, e, x):
    shape(e, "size_um tolerance_um min_wall_um", "probes unit")
    shape(x, "size_um walls_um", "triangles")
    size = seq(e["size_um"], 3, 3)
    tol = integer(e["tolerance_um"])
    minimum = integer(e["min_wall_um"], 1)
    for i, v in enumerate(seq(x["size_um"], 3, 3)):
        target = integer(size[i], 1)
        need(tol < target and minimum <= max(size), "公差或壁厚与尺寸冲突")
        t.test("XYZ"[i] + " 轴尺寸 μm", abs(integer(v) - target) <= tol, [target - tol, target + tol], v)
    need(("unit" in e) == ("probes" in e), "探针和模型单位必须同时声明")
    if "probes" in e:
        for pair in seq(e["probes"], 1, 32):
            for v in seq(pair, 2, 2):
                integer(v, -(10**12), 10**12)
        need(e.get("unit") == "mm", "截线检测需确认原模型以mm为单位")
        t.eq("截线数", len(e["probes"]), len(x["walls_um"]))
    walls = [integer(v) for v in seq(x["walls_um"], 1, 256)]
    t.test("抽测最薄处 μm", min(walls) >= minimum, minimum, min(walls))
    t.fault("壁厚低于下限1μm", ["walls_um", 0], minimum - 1)
    t.fault("X轴超公差1μm", ["size_um", 0], size[0] + tol + 1)


def media(t, e, x):
    shape(
        e,
        "duration_ms tolerance_ms",
        "max_black_ms max_silence_ms max_clip_samples max_sync_ms subtitles",
    )
    shape(x, "duration_ms", "black_ms silence_ms clip_samples sync_ms subtitles")
    duration = integer(e["duration_ms"], 1)
    tol = integer(e["tolerance_ms"], 0, duration - 1)
    actual = integer(x["duration_ms"])
    need(len(e) > 2, "请给出至少一项音视频质量要求")
    t.test("时长 ms", abs(actual - duration) <= tol, [duration - tol, duration + tol], actual)
    t.fault("时长超限", ["duration_ms"], duration + tol + 1)
    for field in ("black_ms", "silence_ms", "clip_samples", "sync_ms"):
        if "max_" + field not in e:
            continue
        limit = integer(e["max_" + field])
        if field not in x:
            t.more(field, "需要测量值")
        else:
            n = integer(x[field])
            t.test(field, n <= limit, limit, n)
            t.fault(field + " 超限", [field], limit + 1)
    if "subtitles" in e:
        need(e["subtitles"] is True)
        if "subtitles" not in x:
            t.more("字幕", "字幕起止毫秒对")
        else:
            end = 0
            for i, pair in enumerate(seq(x["subtitles"])):
                start, stop = seq(pair, 2, 2)
                ok = end <= integer(start) < integer(stop) <= actual
                t.test("字幕 " + str(i + 1), ok, [end, actual], pair)
                end = stop
            t.fault("字幕超出片尾", ["subtitles", -1, 1], actual + 1)


def knowledge(t, e, x):
    shape(e, "sources claims earliest")
    shape(x, "sources claims")
    since = date.fromisoformat(e["earliest"])
    sources = mapping(e["sources"])
    for key, val in sources.items():
        shape(val, "sha256 date")
        digest(val["sha256"])
        t.test(key + " 日期", date.fromisoformat(val["date"]) >= since, e["earliest"], val["date"])
    claims = mapping(e["claims"])
    for idx, key in claims.items():
        need(type(key) is str and key in sources, "需求引用未知来源")
    found = mapping(x["sources"])
    for key, content in found.items():
        need(type(content) is str and content.strip())
    t.identities("来源清单", list(sources), list(found))
    for key in sorted(sources.keys() & found.keys()):
        t.cross(
            key + " 原文指纹", sources[key]["sha256"], sha(found[key].encode()), "独立登记指纹与附件重算"
        )
    quotes = seq(x["claims"], 0)
    for row in quotes:
        shape(row, "id source quote start")
        ident = name(row["id"])
        key = name(row["source"])
        offset = integer(row["start"])
        quote = row["quote"]
        need(type(quote) is str and quote.strip())
        t.eq("观点与出处 " + ident, claims.get(ident), key)
        t.test(
            "逐字引文 " + ident,
            key in found and found[key].startswith(quote, offset),
            "指定偏移处与原文相符",
            dict(source=key, start=offset),
        )
    t.identities("观点覆盖", list(claims), [r["id"] for r in quotes])
    if quotes:
        t.fault("引文错位", ["claims", 0, "start"], len(found.get(quotes[0]["source"], "")) + 1)
        t.fault("遗漏观点", ["claims"], quotes[:-1])


def release(t, e, x):
    shape(e, "version files", "manifest launch dependencies")
    shape(x, "version files", "launch dependencies")
    name(e["version"])
    if "manifest" in e:
        name(e["manifest"])
    for h in mapping(e["files"]).values():
        digest(h)
    t.eq("软件版本", e["version"], x["version"])
    t.identities("包内相对路径", list(e["files"]), list(mapping(x["files"])))
    for k, h in e["files"].items():
        t.cross("归档内容 " + k, h, x["files"].get(k), "批准的编译产物摘要与归档逐件重算")
    if "dependencies" in e:
        t.eq("依赖及版本", mapping(e["dependencies"]), x.get("dependencies"))
    if "launch" in e:
        need(e["launch"] is True)
        if "launch" not in x:
            t.more("安装及启动", "另附隔离试装实测回执")
        else:
            t.eq(
                "试装后启动",
                dict(version=e["version"], exit=0),
                x["launch"],
                level=3,
                method="比对提交的试装记录",
            )
            t.fault("启动失败", ["launch", "exit"], 1)
    t.fault("版本回退", ["version"], e["version"] + "-old")
    if e["files"].keys() == x["files"].keys():
        t.fault("内容遭替换", ["files", next(iter(e["files"]))], sha(b"replacement"))


CHECKS = {
    "ui": ui,
    "flow": flow,
    "database": database,
    "ledger": ledger,
    "api": api,
    "automation": automation,
    "backup": backup,
    "game": game,
    "manufacture": manufacture,
    "media": media,
    "knowledge": knowledge,
    "release": release,
}
