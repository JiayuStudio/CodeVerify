"""Bounded measurements for pages, decks, worksheets, media and game flow."""

from collections import defaultdict, deque
import re
from .audit_core import integer, name, mapping, seq, shape, need, same
from .field_ops import names, flag


def overlap(a, b):
    x, y, r, s = a
    u, v, w, h = b
    return max(0, min(r, w) - max(x, u)) * max(0, min(s, h) - max(y, v))


def layout(t, e, x, slides=False):
    """Boxes use [left, top, right, bottom], in thousandths of a point."""
    shape(e, "pages", "size margin min_font fonts text max_overlap chart masters")
    shape(x, "", "pages unresolved")
    count = integer(e["pages"], 1, 1000)
    if not slides:
        need(not e.keys() & {"chart", "masters"})
    margin = integer(e.get("margin", 0))
    if "pages" not in x:
        t.more("页数", "版面测量")
        return
    pages = seq(x["pages"], 0, 1000)
    t.eq("幻灯片页数" if slides else "文档页数", count, len(pages))
    t.fault("末页遗漏", ["pages"], pages[:-1])
    text_rules = mapping(e.get("text", {}), allow_empty=True)
    for k, tokens in text_rules.items():
        need(k.isdigit() and 1 <= int(k) <= count and str(int(k)) == k)
        names(tokens)
    seen_masters = []
    charts = {}
    for i, p in enumerate(pages):
        shape(p, "size boxes", "master charts hidden")
        label = f"第{i + 1}页 "
        w, h = [integer(a, 1, 10**9) for a in seq(p["size"], 2, 2)]
        if "size" in e:
            for v in seq(e["size"], 2, 2):
                integer(v, 1)
            t.eq(label + "纸张尺寸", e["size"], [w, h])
        if p.get("hidden") is not None:
            t.eq(label + "可见性", False, p["hidden"])
        if slides:
            if "masters" in e:
                if p.get("master"):
                    seen_masters.append(name(p["master"]))
                else:
                    t.more(label + "母版", "实际母版引用")
            if "charts" in p:
                for key, values in mapping(p["charts"], allow_empty=True).items():
                    charts[f"{i + 1}/{key}"] = values
        boxes = seq(p["boxes"], 0, 2048)
        if not boxes:
            t.more(label + "内容", "可提取的有效内容，图像页须另审")
            continue
        outside = []
        unknown = []
        undersize = []
        text = []
        rects = []
        fonts = []
        for j, row in enumerate(boxes):
            shape(row, "box text", "font_pt1000 font")
            a, b, c, d = [integer(z, -(10**9), 10**9) for z in seq(row["box"], 4, 4)]
            if not (margin <= a < c <= w - margin and margin <= b < d <= h - margin):
                outside.append(j + 1)
            need(type(row["text"]) is str)
            text.append(row["text"])
            if row["text"].strip():
                rects.append((a, b, c, d))
                if "min_font" in e:
                    if "font_pt1000" not in row:
                        unknown.append(j + 1)
                    elif integer(row["font_pt1000"]) < integer(e["min_font"], 1):
                        undersize.append(j + 1)
                if "fonts" in e:
                    if row.get("font"):
                        fonts.append(name(row["font"]))
                    else:
                        unknown.append(j + 1)
        t.eq(label + "越界文字框", [], outside)
        t.fault("页边越界", ["pages", i, "boxes", 0, "box"], [-1, 0, 1, 1])
        if "min_font" in e:
            t.eq(label + "字号不足", [], undersize)
        if "fonts" in e:
            t.eq(label + "非批准字体", [], sorted(set(fonts) - set(names(e["fonts"]))))
        if unknown:
            t.more(label + "未能解析字体或字号", "复查渲染页或导出PDF")
        if "max_overlap" in e:
            cap = integer(e["max_overlap"], 0, 10000)
            collisions = []
            maximum = (0, 1)
            # Bounding box overlap, not a rendered occlusion model.
            if len(rects) > 512:
                t.more(label + "重叠检查", "文字框超过512，按页复核")
            else:
                for j, r in enumerate(rects):
                    for k in range(j):
                        s = rects[k]
                        small = min((r[2] - r[0]) * (r[3] - r[1]), (s[2] - s[0]) * (s[3] - s[1]))
                        area = overlap(r, s)
                        if small > 0 and area * maximum[1] > maximum[0] * small:
                            maximum = (area, small)
                        if small > 0 and area * 10000 > cap * small:
                            collisions.append([k + 1, j + 1])
                            if len(collisions) >= 8:
                                break
                    if len(collisions) >= 8:
                        break
                t.test(
                    label + "文字框重叠",
                    not collisions,
                    dict(max_basis_points=cap),
                    dict(
                        area=maximum[0],
                        smaller_area=maximum[1],
                        basis_points_ceil=(maximum[0] * 10000 + maximum[1] - 1) // maximum[1],
                        first_pairs=collisions[:2],
                    ),
                )
        if boxes and "min_font" in e:
            for j, block in enumerate(boxes):
                if "font_pt1000" in block and block["text"].strip():
                    t.fault("字号小一档", ["pages", i, "boxes", j, "font_pt1000"], e["min_font"] - 1)
                    break
        visible = "".join(text)
        for token in text_rules.get(str(i + 1), []):
            t.test(
                label + "必含文字 " + token,
                token in visible,
                "存在",
                "已找到" if token in visible else "缺失",
            )
        if "\ufffd" in visible or "\x00" in visible:
            t.more(label + "疑似缺字", "核对字体和渲染")
    if "masters" in e and len(seen_masters) == len(pages):
        t.eq("母版顺序", seq(e["masters"], count, count), seen_masters)
    if "chart" in e:
        t.eq("图表系列与缓存值", mapping(e["chart"]), charts)
        for i, p in enumerate(pages):
            if p.get("charts"):
                t.fault("删除图表系列", ["pages", i, "charts"], {})
                break
    if x.get("unresolved"):
        t.more("未解析的版面对象", "渲染后逐页确认")


def document(t, e, x):
    layout(t, e, x)


def presentation(t, e, x):
    layout(t, e, x, slides=True)


_ADDRESS = r"[A-Z]{1,3}[1-9][0-9]{0,6}"


def reference(key):
    sheet, sep, col = key.rpartition("!")
    need(sep and name(sheet) and re.fullmatch(_ADDRESS, col), "单元格请用工作表!A1标注")
    return sheet, col


def formula_ref(current, ref):
    ref = ref.replace("$", "")
    if "!" in ref:
        sheet, cell = ref.rsplit("!", 1)
        if sheet.startswith("'") and sheet.endswith("'"):
            sheet = sheet[1:-1].replace("''", "'")
    else:
        sheet, cell = current, ref
    return reference(sheet + "!" + cell)


def recompute(sheets, sheet, cell, visited=(), *, cache=None, budget=None):
    """Exact integer sum or single reference only. Never evaluate formula source."""
    need(len(visited) < 16 and (sheet, cell) not in visited, "循环或过深的引用")
    if cache is None:
        cache = {}
    if budget is None:
        budget = [50000]
    budget[0] -= 1
    need(budget[0] >= 0, "工作簿超过复算预算")
    if (sheet, cell) in cache:
        return cache[sheet, cell]
    data = sheets[sheet]["cells"][cell]
    if "formula" not in data:
        return integer(data["value"], -(10**15))
    formula = name(data["formula"]).removeprefix("=")
    branch = visited + ((sheet, cell),)
    if formula.upper().startswith("SUM(") and formula.endswith(")"):
        start, end = formula[4:-1].split(":")
        source, a = formula_ref(sheet, start)
        ns, b = formula_ref(source, end)
        m = re.fullmatch(r"([A-Z]+)(\d+)", a)
        n = re.fullmatch(r"([A-Z]+)(\d+)", b)
        need(ns == source and m[1] == n[1] and 0 <= int(n[2]) - int(m[2]) < 10000)
        result = sum(
            recompute(sheets, source, m[1] + str(i), branch, cache=cache, budget=budget)
            for i in range(int(m[2]), int(n[2]) + 1)
        )
    else:
        result = recompute(sheets, *formula_ref(sheet, formula), branch, cache=cache, budget=budget)
    cache[sheet, cell] = integer(result, -(10**15))
    return result


def spreadsheet(t, e, x):
    shape(e, "cells", "allow_hidden pivot_sources")
    shape(x, "", "sheets pivot_sources unresolved")
    if "sheets" not in x:
        t.more("工作簿", "单元格、公式与可见性")
        return
    sheets = mapping(x["sheets"])
    allow = flag(e.get("allow_hidden", False))
    for sheet, records in sheets.items():
        shape(records, "cells", "hidden rows cols")
        mapping(records["cells"], allow_empty=True) if len(records["cells"]) <= 2048 else need(
            type(records["cells"]) is dict and len(records["cells"]) <= 100000
        )
        if not allow:
            if "hidden" not in records or "rows" not in records or "cols" not in records:
                t.more("隐藏范围 " + sheet, "工作表、行及列可见性")
            else:
                t.eq("隐藏工作表 " + sheet, False, records["hidden"])
                t.eq("隐藏行 " + sheet, [], records["rows"])
                t.eq("隐藏列 " + sheet, [], records["cols"])
                t.fault("隐藏明细", ["sheets", sheet, "rows"], [1])
    cache, budget = {}, [50000]
    for key, spec in mapping(e["cells"]).items():
        sheet, cell = reference(key)
        shape(spec, "value", "formula")
        actual = sheets.get(sheet, {}).get("cells", {}).get(cell)
        if actual is None:
            t.test("单元格 " + key, False, spec, "缺失")
            continue
        shape(actual, "", "formula value error decimal")
        if "decimal" in actual:
            t.more("精度 " + key, "转为指定整数单位再核对")
            continue
        if "error" in actual:
            t.test("错误引用 " + key, False, "可计算", actual["error"])
            continue
        t.eq("公式 " + key, spec.get("formula"), actual.get("formula"))
        if "formula" in spec and actual.get("formula") == spec["formula"]:
            try:
                value = recompute(sheets, sheet, cell, cache=cache, budget=budget)
            except (KeyError, ValueError, TypeError, IndexError, AttributeError):
                t.more("公式复算 " + key, "仅支持整数同列SUM和跨表单元格引用，核对未支持或损坏的引用")
            else:
                t.cross("公式复算 " + key, spec["value"], value, "从引用链重新计算")
            t.fault("公式被常量替换", ["sheets", sheet, "cells", cell], dict(value=spec["value"]))
        if "value" not in actual:
            t.more("单元格结果 " + key, "缺少计算结果")
        else:
            t.eq("保存值 " + key, spec["value"], actual["value"])
            t.fault("缓存错值", ["sheets", sheet, "cells", cell, "value"], 0 if spec["value"] != 0 else 1)
    if "pivot_sources" in e:
        if "pivot_sources" in x:
            t.identities("透视数据源", names(e["pivot_sources"], 0), seq(x["pivot_sources"], 0))
        else:
            t.more("透视数据源", "数据源清单")
    if x.get("unresolved"):
        t.more("复杂工作簿", "外部链接、未支持的公式或数据源须复核")


def av_qc(t, e, x):
    shape(
        e,
        "duration_ms tolerance_ms max_drift_ms max_freeze_ms max_black_ms max_silence_ms",
        "loudness_lufs100 loudness_tolerance peak_dbtp100 captions caption_tolerance_ms max_repeat_ms",
    )
    shape(
        x,
        "",
        "duration_ms anchors freeze_ms black_ms silence_ms loudness_lufs100 peak_dbtp100 captions repeat_ms",
    )
    for key in (
        "duration_ms",
        "freeze_ms",
        "black_ms",
        "silence_ms",
        "repeat_ms",
        "loudness_lufs100",
        "peak_dbtp100",
    ):
        target = key if key in e else "max_" + key
        if target not in e:
            continue
        if key not in x:
            t.more(key, "实际测量值")
            continue
        n = integer(x[key], -20000 if key in ("loudness_lufs100", "peak_dbtp100") else 0)
        desired = integer(e[target], -20000 if key in ("loudness_lufs100", "peak_dbtp100") else 0)
        tol = integer(
            e["tolerance_ms"]
            if key == "duration_ms"
            else e.get("loudness_tolerance", 0)
            if key == "loudness_lufs100"
            else 0
        )
        ok = abs(desired - n) <= tol if key in ("duration_ms", "loudness_lufs100") else n <= desired
        t.test("成片 " + key, ok, {"target": desired, "tolerance": tol}, n, level=3)
        t.fault("超出阈值 " + key, [key], desired + tol + 1)
    if "anchors" not in x:
        t.more("同步", "首尾同步锚点")
    else:
        marks = seq(x["anchors"], 0, 4096)
        if len(marks) < 2:
            t.more("同步锚点不足", "首尾及可选中间位置")
        last = None
        for i, v in enumerate(marks):
            a, b = [integer(z, -(10**12)) for z in seq(v, 2, 2)]
            drift = integer(e["max_drift_ms"])
            t.test(
                f"同步锚点{i + 1}",
                abs(a - b) <= drift and (not last or a > last[0] and b > last[1]),
                drift,
                a - b,
                level=3,
            )
            last = a, b
        if marks:
            limit = integer(e["tolerance_ms"])
            if abs(marks[0][0]) > limit or abs(marks[-1][0] - integer(e["duration_ms"], 1)) > limit:
                t.more("同步覆盖", "请提供开头和片尾对齐点")
    if "captions" in e:
        if "captions" not in x:
            t.more("字幕", "独立字幕时间与正文")
        else:
            target = seq(e["captions"], 0, 5000)
            data = seq(x["captions"], 0, 5000)
            t.eq("字幕数量", len(target), len(data))
            end = 0
            for i, (a, b) in enumerate(zip(target, data)):
                seq(a, 3, 3)
                seq(b, 3, 3)
                tol = integer(e.get("caption_tolerance_ms", 0))
                valid = end <= integer(b[0]) < integer(b[1]) <= e["duration_ms"]
                ok = valid and same(a[2], b[2]) and all(abs(integer(a[j]) - b[j]) <= tol for j in (0, 1))
                t.test(f"字幕{i + 1}", ok, a, b, level=3)
                end = b[1]


def gameplay(t, e, x):
    shape(e, "start exits stages initial max_balance save_version", "min_balance migration")
    shape(x, "", "edges events saved loaded migration")
    stages = set(names(e["stages"]))
    exits = set(names(e["exits"]))
    start = name(e["start"])
    need(start in stages and exits <= stages)
    if "edges" not in x:
        t.more("关卡图", "关卡和边")
        return
    graph = defaultdict(set)
    reverse = defaultdict(set)
    for pair in seq(x["edges"], 0, 4096):
        s, d = seq(pair, 2, 2)
        if name(s) not in stages or name(d) not in stages:
            t.test("未知关卡", False, "关卡清单内", pair)
            continue
        if s in exits:
            # Terminal states end a playthrough. Outgoing UI links cannot unlock levels.
            continue
        graph[s].add(d)
        reverse[d].add(s)

    def reach(g, origins):
        visited = set(origins)
        q = deque(visited)
        while q:
            for v in g[q.popleft()]:
                if v not in visited:
                    visited.add(v)
                    q.append(v)
        return visited

    reachable = reach(graph, [start])
    t.eq("遗漏或不可达关卡", [], sorted(stages - reachable))
    t.eq("可达但无法通关", [], sorted(reachable - reach(reverse, exits)))
    current = start
    money = integer(e["initial"])
    need(integer(e.get("min_balance", 0)) <= money <= integer(e["max_balance"]), "初始余额不在批准范围")
    if "events" not in x:
        t.more("通关回放", "实际事件序列")
    else:
        collected = set()
        for i, event in enumerate(seq(x["events"], 0, 4096)):
            shape(event, "to delta balance", "reward")
            target = name(event["to"])
            money += integer(event["delta"], -(10**12))
            t.test(
                f"行动{i + 1}", target in graph[current] and current not in exits, "可达", target, level=3
            )
            t.test(
                f"余额{i + 1}",
                integer(e.get("min_balance", 0)) <= money <= integer(e["max_balance"])
                and same(event["balance"], money),
                money,
                event["balance"],
                level=3,
            )
            if "reward" in event:
                gift = name(event["reward"])
                t.test(f"奖励{i + 1}", gift not in collected, "只领取一次", gift, level=3)
                collected.add(gift)
            current = target
        t.test("回放到达终点", current in exits, sorted(exits), current, level=3)
    for k in ("saved", "loaded"):
        if k not in x:
            t.more(k, "存读档证据")
        elif "events" in x:
            t.eq(
                "存档状态 " + k,
                dict(stage=current, balance=money, version=integer(e["save_version"])),
                x[k],
                level=3,
            )
            t.fault("损坏读写状态 " + k, [k], {})
    if "migration" in e:
        if "migration" in x:
            t.cross("历史存档升级", e["migration"], x["migration"], "与批准的迁移结果比对")
        else:
            t.more("存档兼容", "旧档实际载入结果")
    if stages != {start}:
        t.fault("不可达关卡", ["edges"], [])
