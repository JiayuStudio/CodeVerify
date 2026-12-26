"""Read selected fields from this fixed synthetic fixture only, without evaluating its rules."""

import json
import re
import zipfile
from xml.etree import ElementTree as ET
from posixpath import normpath, dirname, join


def xml(z, name):
    return ET.fromstring(z.read(name))


def links(z, name):
    parent = dirname(name)
    part = join(parent, "_rels", name.split("/")[-1] + ".rels")
    return {
        v.get("Id"): (v.get("Type").split("/")[-1], normpath(join(parent, v.get("Target"))))
        for v in xml(z, part)
    }


def text(e):
    return "".join((x.text or "") for x in e.iter() if x.tag.split("}")[-1] == "t")


def word(z):
    return [text(p) for p in xml(z, "word/document.xml").findall(".//{*}p")]


def ref(e):
    return e.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id")


def book(z):
    h = "xl/workbook.xml"
    l = links(z, h)
    tables = {}
    for x in xml(z, h).findall("./{*}sheets/{*}sheet"):
        name = x.get("name")
        data = xml(z, l[ref(x)][1])
        d = tables[name] = {"state": x.get("state", "visible"), "hiddenRows": [], "hiddenColumns": []}
        for col in data.findall(".//{*}col"):
            if col.get("hidden") == "1" or col.get("width") == "0":
                d["hiddenColumns"].append([col.get("min"), col.get("max")])
        values = {}
        for row in data.findall(".//{*}row"):
            if row.get("hidden") == "1" or row.get("ht") == "0":
                d["hiddenRows"].append(int(row.get("r")))
            for cell in row.findall("{*}c"):
                addr = cell.get("r")
                if not addr.startswith("B") or addr == "B1":
                    continue
                f = cell.findtext("{*}f")
                v = cell.findtext("{*}v")
                val = int(v) if v else None
                values[addr] = ["=" + f, val] if f else val
        if name in ("Sales", "Returns", "Access"):
            if list(values) != [f"B{i}" for i in range(2, 34)]:
                raise ValueError("Unexpected sheet layout")
            d["B2:B33"] = list(values.values())
        else:
            d["cells"] = values
    return dict(sheets=tables, pivot_sources=[p for p in z.namelist() if p.startswith("xl/pivotCache/")])


def deck(z):
    h = "ppt/presentation.xml"
    index = xml(z, h)
    rels = links(z, h)

    def get(tag, keys):
        return [(int(tag.get(k)) * 10 + 63) // 127 for k in keys]

    slides = []
    for v in index.findall("./{*}sldIdLst/{*}sldId"):
        page = rels[ref(v)][1]
        f = xml(z, page)
        lst = links(z, page)
        layout = next(path for r, path in lst.values() if r == "slideLayout")
        master = next(path for r, path in links(z, layout).values() if r == "slideMaster")
        d = dict(show=f.get("show", "1"), master=master.split("/")[-1], boxes=[], charts={})
        for obj in f.findall(".//{*}spTree/*"):
            tx = obj.find("./{*}spPr/{*}xfrm")
            if tx is None:
                tx = obj.find("{*}xfrm")
            if tx is None:
                continue
            off = get(tx.find("{*}off"), ("x", "y"))
            size = get(tx.find("{*}ext"), ("cx", "cy"))
            font = [int(a.get("sz")) * 10 for a in obj.findall(".//{*}rPr") if a.get("sz")]
            d["boxes"].append([text(obj), *off, *size, min(font) if font else None])
        for r, path in lst.values():
            if r == "chart":
                d["charts"][path.split("/")[-1]] = [
                    [int(x.text) for x in seq.findall(".//{*}val/{*}numRef/{*}numCache/{*}pt/{*}v")]
                    for seq in xml(z, path).findall(".//{*}ser")
                ]
        slides.append(d)
    return dict(size=get(index.find("{*}sldSz"), ("cx", "cy")), slides=slides)


def unpack(src):
    p = json.loads((src / "plan.json").read_bytes())
    obs = {}
    for k, f in p["files"].items():
        target = src / f["name"]
        if not re.fullmatch(r"S0[1-8]-M[0-2][0-9]\.(xlsx|docx|pptx)", target.name) or target.parent != src:
            raise ValueError("Unexpected fixture name")
        with zipfile.ZipFile(target) as z:
            obs[k] = {".xlsx": book, ".docx": word, ".pptx": deck}[target.suffix](z)
    return dict(plan=p, readings=obs)
