"""Direct readback of approved local OOXML snapshots. No links or macros are executed."""

import posixpath
import re
import zipfile
import xml.etree.ElementTree as ET
from collections import Counter
from io import BytesIO

from .audit_core import integer, name, need
from . import writing
from .field_assets import reference


def boolean(value):
    need(value in ("0", "1", "false", "true", "on", "off"))
    return value in ("1", "true", "on")


def number(value):
    need(type(value) is str)
    if re.fullmatch(r"-?\d{1,16}(?:\.0+)?", value):
        return integer(int(value.partition(".")[0]), -(10**15))
    # Never round a decimal or treat it as an integer quantity.
    raise ValueError("金额请使用分，数值请先导出为整数单位")


def attr_ref(node):
    ids = [v for k, v in node.attrib.items() if k.endswith("}id") and "relationships" in k]
    need(len(ids) == 1)
    return ids[0]


class Parts:
    def __init__(self, z, xml, target):
        self.z, self.xml, self.target = z, xml, target
        self.counts = Counter(z.namelist())
        need(all(v == 1 for v in self.counts.values()), "文档部件名重复")
        self.unclear = any(n.endswith("vbaProject.bin") or "/externalLinks/" in n for n in self.counts)
        self.limits = 0
        self.loaded = {}
        self.links = {}

    def get(self, key):
        if key not in self.loaded:
            need(self.counts[key] == 1, "未找到唯一的Office部件")
            self.limits += self.z.getinfo(key).file_size
            need(self.limits <= 16 * 1024**2, "专项展开总量超过16MiB")
            with self.xml(self.z, key) as fp:
                self.loaded[key] = ET.parse(fp).getroot()
        return self.loaded[key]

    def relations(self, part):
        if part in self.links:
            return self.links[part]
        base, file = posixpath.split(part)
        key = posixpath.join(base, "_rels", file + ".rels")
        links = {}
        if self.counts[key]:
            for r in self.get(key).findall("{*}Relationship"):
                rid = name(r.get("Id"))
                kind = name(r.get("Type")).rsplit("/", 1)[-1]
                need(rid not in links, "关系编号重复")
                if r.get("TargetMode", "Internal") != "Internal":
                    # A visible hyperlink is not opened. External content is not trusted.
                    if kind != "hyperlink":
                        self.unclear = True
                    continue
                path = self.target(r, base, self.counts)
                need(not path.startswith("../") and not path.startswith("/") and "\\" not in path)
                links[rid] = (kind, path)
        self.links[part] = links
        return links

    def child(self, part, kind, rid=None, optional=False):
        found = [
            path
            for ident, (k, path) in self.relations(part).items()
            if k == kind and (rid is None or rid == ident)
        ]
        if optional and not found:
            return None
        need(len(found) == 1 and self.counts[found[0]] == 1, "缺少唯一的" + kind + "部件")
        return found[0]


def text_contents(root):
    return "".join(t.text or "" for t in root.iter() if t.tag.rsplit("}", 1)[-1] == "t")


def spreadsheet(p):
    main = p.child("", "officeDocument")
    body = p.get(main)
    text_file = p.child(main, "sharedStrings", optional=True)
    strings = [text_contents(s) for s in p.get(text_file).findall("{*}si")] if text_file else []
    sheets, folded = {}, set()
    for record in body.findall("./{*}sheets/{*}sheet"):
        title = name(record.get("name"))
        need(title.casefold() not in folded, "表名冲突")
        folded.add(title.casefold())
        rel = p.child(main, "worksheet", attr_ref(record))
        sheet = p.get(rel)
        p.relations(rel)
        rows, cols, cells = [], [], {}
        state = record.get("state", "visible")
        need(state in ("hidden", "visible", "veryHidden"))
        for col in sheet.findall("./{*}cols/{*}col"):
            if boolean(col.get("hidden", "0")) or col.get("width") == "0":
                cols.append([int(col.get("min")), int(col.get("max"))])
        for row in sheet.findall("./{*}sheetData/{*}row"):
            if boolean(row.get("hidden", "0")) or row.get("ht") == "0":
                rows.append(int(row.get("r")))
            for c in row.findall("{*}c"):
                address = name(c.get("r"))
                reference(title + "!" + address)
                need(address not in cells and len(cells) < 100000, "单元格重复或过多")
                if row.get("r"):
                    need(address.lstrip("ABCDEFGHIJKLMNOPQRSTUVWXYZ") == row.get("r"), "单元格与行号不一致")
                data = {}
                typ = c.get("t", "n")
                v = c.findtext("{*}v")
                f = c.find("{*}f")
                need(len(c.findall("{*}v")) <= 1 and len(c.findall("{*}f")) <= 1)
                if f is not None:
                    if f.get("t", "normal") != "normal" or not f.text or "[" in f.text:
                        p.unclear = True
                    data["formula"] = "=" + (f.text or "")
                if typ == "inlineStr":
                    data["value"] = text_contents(c)
                elif v is not None and v != "":
                    if typ == "s":
                        data["value"] = strings[integer(int(v), 0, len(strings) - 1)]
                    elif typ == "n":
                        try:
                            data["value"] = number(v)
                        except ValueError:
                            data["decimal"] = v
                    elif typ == "b":
                        data["value"] = boolean(v)
                    elif typ == "e":
                        data["error"] = v
                    elif typ in ("str", "d"):
                        data["value"] = v
                    else:
                        p.unclear = True
                cells[address] = data
        sheets[title] = dict(cells=cells, hidden=state != "visible", rows=rows, cols=cols)
    pivots = []
    for cache in body.findall("./{*}pivotCaches/{*}pivotCache"):
        target = p.child(main, "pivotCacheDefinition", attr_ref(cache))
        doc = p.get(target)
        src = doc.find("./{*}cacheSource/{*}worksheetSource")
        if src is None or src.get("sheet") not in sheets or not src.get("ref"):
            p.unclear = True
            continue
        pivots.append(src.get("sheet") + "!" + src.get("ref").replace("$", ""))
    return dict(sheets=sheets, pivot_sources=pivots, unresolved=p.unclear)


def unit(x):
    return (int(x) * 10 + 63) // 127


def extent(x):
    return [unit(x.get(k)) for k in ("cx", "cy")]


def chart_values(p, target):
    doc = p.get(target)
    p.relations(target)
    values = []
    for ser in doc.findall(".//{*}ser"):
        cache = ser.find("./{*}val/{*}numRef/{*}numCache")
        if cache is None:
            cache = ser.find("./{*}val/{*}numLit")
        if cache is None:
            p.unclear = True
            continue
        series = []
        for pt in cache.findall("{*}pt"):
            need(int(pt.get("idx")) == len(series), "图表数据点有缺失或乱序")
            series.append(number(pt.findtext("{*}v")))
        count = cache.find("{*}ptCount")
        need(count is not None and len(series) == int(count.get("val")) and series, "图表缓存不完整")
        values.append(series)
    if not values:
        p.unclear = True
    return values


def presentation(p):
    main = p.child("", "officeDocument")
    body = p.get(main)
    size = extent(body.find("{*}sldSz"))
    pages = []
    for record in body.findall("./{*}sldIdLst/{*}sldId"):
        sid = p.child(main, "slide", attr_ref(record))
        slide = p.get(sid)
        lid = p.child(sid, "slideLayout", optional=True)
        master = p.child(lid, "slideMaster", optional=True) if lid else None
        if master:
            p.get(lid)
            p.get(master)
        boxes = []
        charts = {}
        tree = slide.find("./{*}cSld/{*}spTree")
        need(tree is not None)
        for obj in tree:
            kind = obj.tag.rsplit("}", 1)[-1]
            if kind in ("nvGrpSpPr", "grpSpPr"):
                continue
            if kind not in ("sp", "graphicFrame", "pic", "cxnSp"):
                p.unclear = True
                continue
            if any(boolean(el.get("hidden", "0")) for el in obj.findall(".//{*}cNvPr")):
                p.unclear = True
                continue
            tx = obj.find("./{*}spPr/{*}xfrm") if kind != "graphicFrame" else obj.find("{*}xfrm")
            if tx is None or tx.get("rot", "0") != "0":
                p.unclear = True
                continue
            off = tx.find("{*}off")
            a, b = unit(off.get("x")), unit(off.get("y"))
            w, h = extent(tx.find("{*}ext"))
            item = dict(box=[a, b, a + w, b + h], text=text_contents(obj))
            sizes = []
            fonts = []
            for r in obj.findall(".//{*}r"):
                if not text_contents(r).strip():
                    continue
                props = r.find("{*}rPr")
                sizes.append(int(props.get("sz")) * 10 if props is not None and props.get("sz") else None)
                face = props.find("{*}latin") if props is not None else None
                fonts.append(face.get("typeface") if face is not None else None)
            if sizes and None not in sizes:
                item["font_pt1000"] = min(sizes)
            if fonts and len(set(fonts)) == 1 and fonts[0] and not fonts[0].startswith("+"):
                item["font"] = fonts[0]
            boxes.append(item)
            for chart in obj.findall(".//{*}chart"):
                target = p.child(sid, "chart", attr_ref(chart))
                key = posixpath.basename(target)
                need(key not in charts, "图表部件名不唯一")
                charts[key] = chart_values(p, target)
        pages.append(
            dict(
                size=size,
                boxes=boxes,
                charts=charts,
                hidden=not boolean(slide.get("show", "1")),
                master=posixpath.basename(master) if master else None,
            )
        )
    return dict(pages=pages, unresolved=p.unclear)


def read(sample, xml, target):
    with zipfile.ZipFile(BytesIO(sample.data)) as z:
        p = Parts(z, xml, target)
        return spreadsheet(p) if sample.suffix == ".xlsx" else presentation(p)


def labelled_terms(sample, expected):
    if sample.suffix == ".docx":
        try:
            text = writing.docx(sample.data)
        except writing.Uncertain:
            return {"ambiguous": True}
    else:
        need(len(sample.data) <= 2 * 1024**2)
        text = sample.data.decode("utf-8-sig")
    roles, obligations = {}, {}
    pending = False
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        key, sep, value = line.replace(":", "：", 1).partition("：")
        if sep and key.strip() in expected["roles"]:
            if key.strip() in roles or not value.strip():
                pending = True
            else:
                roles[key.strip()] = value.strip()
            continue
        pattern = r"([\w.-]{1,64})[：:]\s*([^，；：:\s]{1,128})\s*向\s*([^，；：:\s]{1,128})\s*支付\s*(\d{1,12}(?:\.\d{1,2})?)元[，,]\s*(?:最迟|到期日)\s*(\d{4}-\d{2}-\d{2})[。]?"
        m = re.fullmatch(pattern, line)
        if m and m[1] not in obligations:
            obligations[m[1]] = dict(payer=m[2], payee=m[3], cents=writing.money(m[4]), due=m[5])
        else:
            pending = True
    for item in obligations.values():
        for k in ("payer", "payee"):
            item[k] = roles.get(item[k], item[k])
    result = dict(text=text, ambiguous=pending)
    if roles or not pending:
        result["roles"] = roles
    if obligations and (not pending or set(obligations) >= set(expected["obligations"])):
        result["obligations"] = obligations
    return result
