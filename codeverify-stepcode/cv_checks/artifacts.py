"""Decode only bounded, approved file snapshots, never commands or external references."""

import math
import re
import stat
import struct
import wave
import xml.etree.ElementTree as ET
import zipfile
from collections import Counter
from io import BytesIO
from pathlib import PurePosixPath

from . import db_audit, office_readback
from .audit_core import integer, mapping, need, read, seq, sha


class Defect(ValueError):
    pass


def release(data, e):
    manifest = e.get("manifest", "package.json")
    files = {}
    with zipfile.ZipFile(BytesIO(data)) as z:
        folded = set()
        for m in z.infolist():
            path = m.filename
            parts = path.rstrip("/").split("/")
            kind = stat.S_IFMT(m.external_attr >> 16)
            if (
                kind not in (0, stat.S_IFREG, stat.S_IFDIR)
                or "\\" in path
                or ":" in path
                or not path
                or any(k in (".", "..", "") for k in parts)
                or PurePosixPath(path).is_absolute()
                or path.casefold() in folded
            ):
                raise Defect("包内存在重复、越界或特殊成员")
            folded.add(path.casefold())
            if not m.is_dir():
                files[path] = sha(z.read(m))
        if manifest not in files:
            raise Defect("找不到包内版本清单")
        meta = read(z.read(manifest))
        need(type(meta) is dict)
        return dict(version=meta.get("version"), files=files, dependencies=meta.get("dependencies", {}))


def ledger(data, e, xml, target_name):
    # Restricted ledger format, no Excel evaluation or external references.
    with zipfile.ZipFile(BytesIO(data)) as z:
        counts = Counter(z.namelist())
        need(max(counts.values()) == 1)

        def page(n):
            need(n in counts, "缺少工作簿部件")
            return ET.parse(xml(z, n)).getroot()

        sheets = page("xl/workbook.xml").findall("./{*}sheets/{*}sheet")
        sheet = e.get("sheet")
        candidates = [s for s in sheets if sheet is None or s.get("name") == sheet]
        need(len(candidates) == 1, "请指定唯一的工作表名称")
        ids = [v for k, v in candidates[0].attrib.items() if k.endswith("}id")]
        need(len(ids) == 1)
        rel = [r for r in page("xl/_rels/workbook.xml.rels") if r.get("Id") == ids[0]]
        need(len(rel) == 1 and rel[0].get("Type", "").endswith("/worksheet"))
        tab = page(target_name(rel[0], "xl", counts))
        def visible(node):
            # Phonetic annotations contain extra text which is not part of an ID.
            direct = node.findall("{*}t")
            runs = node.findall("./{*}r/{*}t")
            need(not (direct and runs) and len(direct) <= 1, "单元格文本含混")
            return "".join(n.text or "" for n in direct or runs)

        def identifier(value, kind):
            if kind == "n":
                return bool(re.fullmatch(r"-?[0-9]+(?:[.][0-9]+)?(?:[eE][+-]?[0-9]+)?", value))
            return kind in ("s", "inlineStr", "str") and bool(value.strip())

        shared = []
        if "xl/sharedStrings.xml" in counts:
            shared = [
                visible(i)
                for i in page("xl/sharedStrings.xml").findall("{*}si")
            ]
        cells = {}
        for c in tab.findall("./{*}sheetData/{*}row/{*}c"):
            ref = c.get("r", "")
            if not re.fullmatch("[AB][1-9][0-9]{0,4}", ref):
                need(not list(c), "只支持A、B两列的独立明细表")
                continue
            need(ref not in cells and len(cells) <= 4100)
            need(all(len(c.findall("{*}" + tag)) <= 1 for tag in ("v", "is", "f")), "单元格内容重复")
            v = c.findtext("{*}v", "")
            if c.get("t") == "s":
                v = shared[integer(int(v), 0, len(shared) - 1)]
            if c.get("t") == "inlineStr":
                text = c.find("{*}is")
                need(text is not None and not v, "内联字符串缺失或与缓存冲突")
                v = visible(text)
            cells[ref] = (v, c.findtext("{*}f"), c.get("t", "n"))
        for ref in ("A1", "B1"):
            title, expr, kind = cells.get(ref, ("", None, None))
            if not identifier(title, kind):
                raise Defect("首行需要两个非空表头")
            need(expr is None, "表头需为常量")
        last = max(int(k[1:]) for k in cells)
        need(3 <= last <= 2050 and "B" + str(last) in cells)
        rows = []
        for i in range(2, last):
            a, f, id_kind = cells.get("A" + str(i), ("", None, None))
            if not identifier(a, id_kind):
                raise Defect(f"第{i}行凭证编号须为非空文本或数字")
            b, g, kind = cells.get("B" + str(i), ("", None, None))
            need(
                a and f is None and g is None and kind == "n" and re.fullmatch(r"-?\d+", b),
                "明细需连续，编号非空、金额为整数分常量",
            )
            rows.append(dict(id=a, cents=int(b)))
        value, formula, kind = cells["B" + str(last)]
        need(kind == "n" and re.fullmatch(r"-?\d+", value), "需用表格软件重算并保存合计数值")
        return dict(rows=rows, total=int(value), formula=(formula or "").upper())


def sqlite(data, e):
    tables, plans = {}, {}
    need(len(mapping(e["tables"])) <= 16)
    for key, rule in e["tables"].items():
        db_audit.table_name({"table": key})
        _, before, after, _ = db_audit.plan(rule, False)
        plans[key] = before, after
    error = db_audit.read_tables(data, plans, tables)
    if error:
        if error["status"] == "fail":
            raise Defect(error["summary"])
        raise ValueError(error["summary"])
    return dict(tables=tables)


def wav(data):
    try:
        with wave.open(BytesIO(data), "rb") as w:
            channels, width, rate, n, codec, _ = w.getparams()
            need(codec == "NONE" and width in (1, 2, 3, 4) and 1 <= channels <= 32 and n > 0 and rate > 0)
            need(n * width * channels <= len(data) and n * channels <= 6000000, "音频大小超出抽检范围")
            pcm = w.readframes(n)
            if len(pcm) != n * width * channels:
                raise Defect("音频采样被截断")
    except (EOFError, wave.Error) as exc:
        raise Defect("WAV无法解码") from exc
    longest = run = clip = 0
    peak = 1 << (width * 8 - 1)
    for frame in range(0, len(pcm), width * channels):
        silent = True
        for pos in range(frame, frame + width * channels, width):
            v = (
                pcm[pos] - 128
                if width == 1
                else int.from_bytes(pcm[pos : pos + width], "little", signed=True)
            )
            silent &= v == 0
            clip += v in (-peak, peak - 1)
        run = run + 1 if silent else 0
        longest = max(longest, run)
    return dict(
        duration_ms=(n * 1000 + rate // 2) // rate,
        clip_samples=clip,
        silence_ms=(longest * 1000 + rate - 1) // rate,
    )


def stl(data, e):
    """Thickness on approved vertical scanlines through a closed two-manifold in mm."""
    need(e.get("unit") == "mm" and "probes" in e, "需要以μm指定穿过模型的XY坐标，并确认模型单位为mm")
    probes = [seq(pair, 2, 2) for pair in seq(e["probes"], 1, 32)]
    for pair in probes:
        for v in pair:
            integer(v, -(10**12), 10**12)
    need(len(data) >= 84)
    n = struct.unpack_from("<I", data, 80)[0]
    need(
        4 <= n <= 100000 and len(data) == 84 + n * 50 and n * len(probes) <= 1500000,
        "需要受支持的二进制STL",
    )
    hits = [[] for _ in probes]
    lo = [math.inf] * 3
    hi = [-math.inf] * 3
    edges = Counter()
    for tri in struct.iter_unpack("<12fH", data[84:]):
        a, b, c = tri[3:6], tri[6:9], tri[9:12]
        need(all(math.isfinite(v) and abs(v) <= 1e8 for v in tri[3:12]))
        for i in range(3):
            lo[i] = min(lo[i], a[i], b[i], c[i])
            hi[i] = max(hi[i], a[i], b[i], c[i])
        for p, q in ((a, b), (b, c), (c, a)):
            edges[p, q] += 1
        u, v = b[0] - a[0], b[1] - a[1]
        s, w = c[0] - a[0], c[1] - a[1]
        det = u * w - v * s
        if abs(det) < 1e-14:
            continue
        for j, (x, y) in enumerate(probes):
            dx = x / 1000 - a[0]
            dy = y / 1000 - a[1]
            p = (dx * w - dy * s) / det
            q = (dy * u - dx * v) / det
            if min(p, q, 1 - p - q) < -1e-9:
                continue
            need(min(p, q, 1 - p - q) > 1e-9, "截线贴边或经过顶点，请移动探针复测")
            hits[j].append(a[2] + p * (b[2] - a[2]) + q * (c[2] - a[2]))
    if any(count != 1 or edges.get((q, p)) != 1 for (p, q), count in edges.items()):
        raise Defect("STL有开放边、重边或朝向冲突")
    walls = []
    for z in hits:
        z.sort()
        need(
            z and len(z) % 2 == 0 and all(b - a > 1e-8 for a, b in zip(z, z[1:])),
            "截线无有效成对交点，请换位置",
        )
        walls.append(round(1000 * min(b - a for a, b in zip(z[::2], z[1::2]))))
    return dict(size_um=[round(1000 * (b - a)) for a, b in zip(lo, hi)], walls_um=walls, triangles=n)


FORMATS = {
    "terms": (".md",".txt",".docx"),
    "spreadsheet": (".xlsx",),
    "presentation": (".pptx",),
    "release": (".zip",),
    "manufacture": (".stl",),
    "media": (".wav", ".wave"),
    "ledger": (".xlsx",),
    "database": (".sqlite", ".sqlite3", ".db"),
}


def extract(sample, domain, e, archive, xml, target):
    if sample.suffix == ".json":
        return read(sample.data)
    need(sample.suffix in FORMATS.get(domain, ()), "领域与附件格式不匹配")
    if domain in ("release", "ledger","spreadsheet","presentation") or sample.suffix==".docx":
        archive(sample)
    if domain in ("spreadsheet","presentation"):
        return office_readback.read(sample,xml,target)
    if domain=="terms":
        return office_readback.labelled_terms(sample,e)
    if domain == "ledger":
        return ledger(sample.data, e, xml, target)
    if domain == "release":
        return release(sample.data, e)
    if domain == "database":
        return sqlite(sample.data, e)
    if domain == "media":
        return wav(sample.data)
    return stl(sample.data, e)
