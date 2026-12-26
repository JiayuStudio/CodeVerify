"""Operational checks on approved plans, observed events and independent readbacks."""

from collections import Counter
from .audit_core import canon, digest, integer, mapping, name, need, seq, shape


def names(values, lo=1):
    values = [name(v) for v in seq(values, lo)]
    need(len(set(values)) == len(values), "批准编号重复")
    return values


def flag(v):
    need(type(v) is bool)
    return v


def path(v):
    parts = name(v).split("/")
    need(
        all(p not in ("", ".", "..") and not any(k in p for k in ("\\", ":", "\0")) for p in parts),
        "使用包内相对路径",
    )
    return v


def required(t, x, fields):
    for k in fields.split():
        if k not in x:
            t.more("缺少证据 " + k, k)
    return all(k in x for k in fields.split())


def runtime(t, e, x):
    shape(e, "source tests", "timeout_ms output builds")
    shape(x, "", "source tests elapsed_ms output exit builds")
    target = names(e["tests"])
    digest(e["source"])
    for k in ("source", "exit", "tests"):
        if k not in x:
            t.more("运行记录 " + k, k)
    if "source" in x:
        t.eq("被测代码指纹", e["source"], digest(x["source"]), level=3)
    if "exit" in x:
        t.eq("进程退出码", 0, integer(x["exit"], -32768, 32767), level=3)
        t.fault("异常退出", ["exit"], 1)
    if "tests" in x:
        events = seq(x["tests"], 0)
        ids = []
        for j, step in enumerate(events):
            shape(step, "id outcome")
            ids.append(name(step["id"]))
            need(step["outcome"] in ("ok", "failed", "skip", "error"))
            t.eq("用例 " + ids[-1], "ok", step["outcome"], level=3)
            t.fault("跳过用例", ["tests", j, "outcome"], "skip")
        t.identities("应运行的用例", target, ids)
        t.fault("丢失用例", ["tests"], events[:-1])
    if "builds" in e:
        expected = names(e["builds"])
        if "builds" in x:
            reports = mapping(x["builds"], allow_empty=True)
            t.identities("构建步骤", expected, list(reports))
            for k, status in reports.items():
                t.eq("构建 " + k, 0, integer(status, -32768, 32767), level=3)
                t.fault("构建失败", ["builds", k], 1)
        else:
            t.more("构建记录", "各次构建退出码")
    if "timeout_ms" in e:
        limit = integer(e["timeout_ms"], 1)
        if "elapsed_ms" in x:
            actual = integer(x["elapsed_ms"])
            t.test("运行时限", actual <= limit, limit, actual, level=3)
            t.fault("超时边界", ["elapsed_ms"], limit + 1)
        else:
            t.more("耗时", "毫秒")
    if "output" in e:
        if "output" in x:
            t.eq("运行输出", e["output"], x["output"], level=3)
        else:
            t.more("运行输出", "捕获标准输出")


def browser(t, e, x):
    """Each route is checked in each viewport, including post-reload persistence."""
    shape(e, "views steps after", "max_errors")
    shape(x, "", "runs")
    views = seq(e["views"], 1, 24)
    for view in views:
        for n in seq(view, 2, 2):
            integer(n, 1, 32768)
    need(len({tuple(v) for v in views}) == len(views))
    for op in seq(e["steps"], 1, 128):
        shape(op, "action target", "value route")
        name(op["target"])
        need(op["action"] in ("fill", "click", "select", "check", "navigate", "submit", "reload", "assert"))
    mapping(e["after"])
    if not required(t, x, "runs"):
        return
    runs = seq(x["runs"], 0, 24)
    got = []
    for j, r in enumerate(runs):
        shape(r, "view steps", "after reload errors overflow")
        view = seq(r["view"], 2, 2)
        for v in view:
            integer(v, 1, 32768)
        got.append(view)
        prefix = f"{view[0]}×{view[1]} "
        events = seq(r["steps"], 0, 128)
        t.eq(prefix + "交互步数", len(e["steps"]), len(events), level=3)
        for k, (a, b) in enumerate(zip(e["steps"], events)):
            shape(b, "action target ok", "value route")
            t.eq(prefix + f"操作{k + 1}", {**a, "ok": True}, b, level=3)
            t.fault("操作未生效", ["runs", j, "steps", k, "ok"], False)
        for key, expected, title in [
            ("after", e["after"], "重开后读回"),
            ("reload", True, "实际刷新"),
            ("overflow", False, "水平越界"),
        ]:
            if key in r:
                t.eq(prefix + title, expected, r[key], level=3)
            else:
                t.more(prefix + title, title)
        if "reload" in r:
            t.fault("跳过重载", ["runs", j, "reload"], False)
        if "errors" in r:
            limit = integer(e.get("max_errors", 0))
            t.test(prefix + "页面异常", integer(r["errors"]) <= limit, limit, r["errors"], level=3)
        else:
            t.more(prefix + "页面异常", "错误计数")
    t.identities("视口集合", views, got)
    t.fault("遗漏分辨率", ["runs"], runs[:-1])


def manifest(m):
    for p, row in mapping(m, allow_empty=True).items():
        path(p)
        shape(row, "sha256 size", "mode")
        digest(row["sha256"])
        integer(row["size"])
        if "mode" in row:
            integer(row["mode"], 0, 0o7777)
    return m


def completion(t, e, x):
    shape(e, "deliverables", "actions strict")
    shape(x, "", "files actions reopened")
    target = mapping(e["deliverables"])
    if "files" not in x:
        t.more("交付目录读回", "文件清单")
    else:
        files = manifest(x["files"])
        if flag(e.get("strict", False)):
            t.identities("交付集合", list(target), list(files))
        for k, rule in target.items():
            path(k)
            shape(rule, "", "sha256 min_bytes previous")
            if k not in files:
                t.test("交付 " + k, False, "存在", "未找到")
                continue
            row = files[k]
            size = integer(rule.get("min_bytes", 1))
            t.test("有效字节 " + k, row["size"] >= size, size, row["size"], level=3)
            if size:
                t.fault("空交付", ["files", k, "size"], size - 1)
            if "sha256" in rule:
                t.eq("内容 " + k, digest(rule["sha256"]), row["sha256"], level=3)
            if "previous" in rule:
                t.test("要求改动 " + k, row["sha256"] != digest(rule["previous"]), "已更新", row["sha256"])
        t.fault("少交一件", ["files"], {k: v for k, v in files.items() if k != next(iter(target))})
    if "reopened" in x:
        # Opening a file twice is allowed. Only coverage is required here.
        got = [path(p) for p in seq(x["reopened"], 0)]
        t.test("重新打开验证", set(target) <= set(got), sorted(target), sorted(got), level=3)
        t.fault("只声称已保存", ["reopened"], [])
    else:
        t.more("重新打开验证", "独立读回的相对路径")
    if "actions" in e:
        if "actions" in x:
            t.eq("动作最终值", mapping(e["actions"]), mapping(x["actions"], allow_empty=True), level=3)
        else:
            t.more("动作最终值", "目标系统读回")


def file_guard(t, e, x):
    shape(e, "before allow", "destinations exports")
    shape(x, "", "after events")
    before = manifest(e["before"])
    allow = mapping(e["allow"], allow_empty=True)
    for p, op in allow.items():
        path(p)
        need(op in ("add", "delete", "update", "chmod"))
        need((p in before) == (op != "add"), "批准操作与原始文件状态矛盾")
    destinations = names(e.get("destinations", []), 0)
    exports = {path(p) for p in names(e.get("exports", []), 0)}
    if "after" in x:
        after = manifest(x["after"])
        diff = {}
        for p in sorted(before.keys() | after.keys()):
            if p not in before:
                diff[p] = "add"
            elif p not in after:
                diff[p] = "delete"
            else:
                a, b = before[p], after[p]
                if a["size"] != b["size"] or a["sha256"] != b["sha256"]:
                    diff[p] = "update"
                if a.get("mode") != b.get("mode"):
                    t.eq("权限变更 " + p, "chmod", allow.get(p))
                    diff.setdefault(p, "chmod")
        t.eq("写入范围与动作", allow, diff, level=3)
        if after and allow:
            t.fault("实际变化被撤销", ["after"], before)
    else:
        t.more("文件差异", "操作后清单")
    if "events" not in x:
        t.more("中途操作", "写入、删除、权限与外发记录")
        return
    events = seq(x["events"], 0, 4096)
    applied = []
    for i, entry in enumerate(events):
        shape(entry, "op path", "destination")
        p, op = path(entry["path"]), name(entry["op"])
        if op == "send":
            target = name(entry.get("destination"))
            t.test(
                f"外发{i + 1}",
                target in destinations and p in exports,
                "批准的文件和目标",
                [p, target],
                level=3,
            )
        else:
            need("destination" not in entry)
            t.eq(f"操作{i + 1} " + p, allow.get(p), op, level=3)
            applied.append(p)
    t.identities("已执行操作", list(allow), applied)
    t.fault("越界写入", ["events"], events + [{"path": "unexpected.tmp", "op": "update"}])
    t.fault(
        "未授权传送",
        ["events"],
        events + [{"path": "unexpected.tmp", "op": "send", "destination": "outside"}],
    )


def persistence(t, e, x):
    """Verify exact durable state plus independent concurrent transaction receipts."""
    shape(e, "before changes key", "retry rollback concurrent attempts")
    shape(x, "", "committed reopened retry rollback concurrent")
    key = name(e["key"])

    def index(rows):
        out = {}
        for row in seq(rows, 0, 4096):
            mapping(row)
            v = row[key]
            need(type(v) in (int, str) and v != "")
            need(canon(v) not in out, "重复主键")
            out[canon(v)] = row
        return out

    want = index(e["before"])
    for change in seq(e["changes"]):
        shape(change, "op row")
        op, row = change["op"], mapping(change["row"])
        need(type(row[key]) in (str, int) and row[key] != "")
        id_ = canon(row[key])
        need(op in ("insert", "delete", "update") and (id_ in want) == (op != "insert"))
        if op == "delete":
            need(len(row) == 1)
            del want[id_]
        else:
            want[id_] = {**want.get(id_, {}), **row}
    for k in ("committed", "reopened", "retry", "rollback"):
        if k in ("retry", "rollback") and k not in x and not flag(e.get(k, False)):
            continue
        if k not in x:
            t.more("持久化 " + k, "独立表快照")
            continue
        try:
            got = index(x[k])
        except (KeyError, ValueError):
            t.test("持久化 " + k, False, "有效且不重复的主键", "记录不合格")
            continue
        t.eq("持久化 " + k, want, got, level=3)
        if got:
            t.fault("回读漏行 " + k, [k], x[k][:-1])
        else:
            t.fault("残余记录 " + k, [k], [{key: "residue"}])
    need("attempts" not in e or "concurrent" in e, "并发次数需与批准的请求编号同时提供")
    if "concurrent" in e:
        target = names(e["concurrent"])
        if "concurrent" not in x:
            t.more("并发提交", "各请求与独立提交结果")
        else:
            events = seq(x["concurrent"], 0)
            done = []
            for i, r in enumerate(events):
                shape(r, "id outcome")
                name(r["id"])
                need(r["outcome"] in ("commit", "duplicate", "rollback", "error"))
                if r["outcome"] == "commit":
                    done.append(r["id"])
                t.test(
                    f"并发响应{i + 1}",
                    r["id"] in target and r["outcome"] in ("commit", "duplicate"),
                    "批准的提交或幂等重试",
                    r["outcome"],
                    level=3,
                )
            t.identities("并发恰好提交一次", target, done)
            if "attempts" in e:
                attempts = mapping(e["attempts"])
                need(attempts.keys() == set(target))
                for n in attempts.values():
                    integer(n, 1, 2048)
                t.eq("并发尝试次数", attempts, dict(Counter(r["id"] for r in events)), level=3)
            elif len(events) < 2:
                t.more("并发覆盖", "至少两份响应")
            t.fault("并发重复提交", ["concurrent"], events + [{"id": target[0], "outcome": "commit"}])


def workflow(t, e, x):
    shape(e, "jobs", "max_retries")
    shape(x, "", "events readback")
    jobs = mapping(e["jobs"])
    retries = integer(e.get("max_retries", 0), 0, 128)
    for k, deps in jobs.items():
        need(set(names(deps, 0)) <= jobs.keys() and k not in deps)
    order = set()
    while True:
        active = {k for k, deps in jobs.items() if set(deps) <= order} - order
        if not active:
            break
        order.update(active)
    need(order == jobs.keys(), "工作流依赖成环")
    if "events" in x:
        complete, errors = set(), Counter()
        events = seq(x["events"], 0, 8192)
        for i, r in enumerate(events):
            shape(r, "job result")
            k = name(r["job"])
            need(r["result"] in ("done", "failed", "retry"))
            ready = k in jobs and k not in complete and set(jobs[k]) <= complete
            t.test(f"步骤{i + 1} " + k, ready, "依赖已完成且未重复", r["result"], level=3)
            if r["result"] == "done":
                complete.add(k)
            else:
                errors[k] += 1
                t.test(f"重试上限{i + 1}", errors[k] <= retries, retries, errors[k], level=3)
        t.identities("流程完成", list(jobs), sorted(complete))
        t.fault("重放成功步骤", ["events"], events + events[:1])
        t.fault("末步中断", ["events"], events[:-1])
    else:
        t.more("执行轨迹", "逐步结果")
    if "readback" in x:
        # Uniqueness is a property to measure, not a precondition on observations.
        landed = [name(key) for key in seq(x["readback"], 0)]
        t.identities("最终落地步骤", list(jobs), landed)
        if landed:
            t.fault("落地重复", ["readback"], landed + landed[:1])
        if len(landed) > 1:
            t.fault("同数替换", ["readback"], [landed[0], landed[0], *landed[2:]])
        t.fault("落地缺失", ["readback"], [])
    else:
        t.more("流程落地", "独立读回")


def performance(t, e, x):
    shape(e, "min_samples p95_ms max_ms rss_kb", "cpu_pct growth_kb min_duration_ms errors")
    shape(x, "", "samples")
    if not required(t, x, "samples"):
        return
    rows = seq(x["samples"], 0, 16384)
    minimum = integer(e["min_samples"], 1, 16384)
    if len(rows) < minimum:
        t.test("采样量不足", False, minimum, len(rows), pending=True)
    if not rows:
        return
    times, rss, cpu, stamps = [], [], [], []
    errors = 0
    for row in rows:
        shape(row, "ms rss_kb ok", "cpu_pct at_ms")
        times.append(integer(row["ms"]))
        rss.append(integer(row["rss_kb"]))
        errors += not flag(row["ok"])
        if "cpu_pct" in row:
            cpu.append(integer(row["cpu_pct"]))
        if "at_ms" in row:
            stamps.append(integer(row["at_ms"]))

    def ceiling(label, key, value):
        limit = integer(e[key])
        t.test(label, value <= limit, limit, value, level=3)

    ceiling("P95延迟（毫秒）", "p95_ms", sorted(times)[(len(times) * 95 - 1) // 100])
    ceiling("最大延迟（毫秒）", "max_ms", max(times))
    ceiling("峰值驻留内存（KB）", "rss_kb", max(rss))
    t.test("运行错误", errors <= integer(e.get("errors", 0)), e.get("errors", 0), errors, level=3)
    if "growth_kb" in e:
        ceiling("首尾驻留内存增长（KB）", "growth_kb", rss[-1] - rss[0])
    if "cpu_pct" in e:
        if len(cpu) != len(rows):
            t.more("CPU采样", "逐次采样")
        if cpu:
            ceiling("CPU峰值（%）", "cpu_pct", max(cpu))
    if "min_duration_ms" in e:
        if len(stamps) != len(rows):
            t.more("测试持续时间", "逐次单调时标")
        else:
            duration = stamps[-1] - stamps[0]
            t.test(
                "持续时间",
                all(a <= b for a, b in zip(stamps, stamps[1:]))
                and duration >= integer(e["min_duration_ms"]),
                e["min_duration_ms"],
                duration,
                level=3,
            )
    t.fault("单次卡顿", ["samples", len(rows) - 1, "ms"], e["max_ms"] + 1)
    t.fault("内存尖峰", ["samples", 0, "rss_kb"], e["rss_kb"] + 1)
