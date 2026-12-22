"""Read a single snapshot in a bounded child process. CAD rules are opt-in."""
from collections import Counter
from pathlib import Path
import json
import math
import os
import signal
import subprocess
import sys
import tempfile

FORMATS = {".dxf", ".dwg", ".step", ".stp"}
DRAW = {"blocks", "entities", "no_text", "lines", "circles", "arcs", "tolerance_mm"}
SOLID = {"solids", "volume_mm3", "volume_tolerance_mm3", "min_clearance_mm",
         "no_interference", "size_mm", "tolerance_mm"}
SPEC = {"drawing": sorted(DRAW), "step": sorted(SOLID)}
CONVERTERS = ("/opt/homebrew/bin/dwg2dxf", "/usr/local/bin/dwg2dxf", "/usr/bin/dwg2dxf")
MAX = 16 * 1024**2


class Unavailable(ValueError):
    pass


def require(ok, reason="CAD 条件、单位或数值无效"):
    if not ok:
        raise Unavailable(reason)


def numeric(x):
    return type(x) in (int, float) and -1e12 <= x <= 1e12


def validate(suffix, rules):
    require(suffix in FORMATS and isinstance(rules, dict) and set(rules) <= {"cad"})
    r = rules.get("cad", {})
    drawing = suffix in (".dxf", ".dwg")
    require(type(r) is dict and set(r) <= (DRAW if drawing else SOLID))
    for field, value in r.items():
        if field in ("no_text", "no_interference"):
            require(value is True)
        elif field in ("entities", "blocks"):
            require(type(value) is dict and len(value) <= 128 and all(
                type(k) is str and 0 < len(k) <= 128 and k == k.strip() and
                type(v) is int and 0 < v <= 50000 for k, v in value.items()))
            require(len(set(k.upper() for k in value)) == len(value))
        elif field in ("lines", "circles", "arcs"):
            width = {"lines": 4, "circles": 3, "arcs": 5}[field]
            require(type(value) is list and len(value) <= 128)
            for row in value:
                require(type(row) is list and len(row) == width and all(map(numeric, row)))
                if field != "lines":
                    require(row[2] > 0)
        elif field == "size_mm":
            require(type(value) is list and len(value) == 3 and all(numeric(v) and v > 0 for v in value))
        elif field == "solids":
            require(type(value) is int and 0 < value <= 128)
        else:
            require(numeric(value) and value >= 0)
    require(("volume_mm3" in r) == ("volume_tolerance_mm3" in r), "体积与绝对体积公差须同时指定")
    require(("tolerance_mm" in r) == bool(set(r) & {"lines", "circles", "arcs", "size_mm"}),
            "几何坐标或外形尺寸与 tolerance_mm 须同时指定")
    return r


def report(state, summary, details=None, issues=None):
    d = details or {}
    d.update(check="cad", technical_pass=state == "pass")
    return dict(status=state, summary=summary, details=d, issues=issues or [])


def inspect(sample, rules):
    suffix = sample.suffix.lower()
    if os.name == "nt" and suffix == ".dwg":
        return report("unsupported", "Windows 预览版暂不转换 DWG，请提供 DXF 并复核转换保真度")
    r = validate(suffix, rules)
    require(sample.stat().st_size <= MAX, "CAD 文件超过 16 MiB")
    with sample.open("rb") as stream:
        raw = stream.read(MAX + 1)
    require(0 < len(raw) <= MAX, "CAD 文件为空或超限")
    with tempfile.TemporaryDirectory(prefix="cv-cad-") as temp:
        root = Path(temp).resolve()
        (root / ("input" + suffix)).write_bytes(raw)
        (root / "rules.json").write_text(json.dumps(r, allow_nan=False))
        env = dict(HOME=str(root), TMPDIR=str(root), PATH="/usr/bin:/bin",
                   OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1")
        worker_path = root / "cad_worker.py"
        # The mobile CLI may be running directly from a Python ZIP application.
        source = Path(__file__)
        worker_path.write_bytes(source.read_bytes() if source.is_file() else __loader__.get_data(__file__))
        cmd = [sys.executable, "-IB", str(worker_path), suffix]
        if os.name == "nt":
            system = os.environ["SystemRoot"]
            env.update(SystemRoot=system, WINDIR=system, USERPROFILE=str(root),
                       TEMP=str(root), TMP=str(root), PATH=str(Path(system) / "System32"))
            cmd.insert(2, "-Xutf8")
        if sys.platform == "darwin":
            # Do not let a drawing reference other project files or remote content.
            allow = [root, Path(sys.prefix).resolve(), Path(sys.base_prefix).resolve(),
                     Path("/System"), Path("/usr"), Path("/Library"), Path("/opt/homebrew"),
                     Path("/private/etc"), Path("/dev"), Path("/private/var/db/timezone")]
            allowed = " ".join("(subpath " + json.dumps(str(p), ensure_ascii=False) + ")" for p in allow)
            profile = ('(version 1)(allow default)(deny network*)(deny file-write*)(deny file-read-data (subpath "/Users")(subpath "/Volumes")(subpath "/private/var/folders")(subpath "/private/tmp"))'
                       '(allow file-write* (subpath ' + json.dumps(str(root), ensure_ascii=False) + '))'
                       '(allow file-read-data ' + allowed + ')')
            cmd = ["/usr/bin/sandbox-exec", "-p", profile] + cmd
        try:
            with subprocess.Popen(cmd, env=env, cwd=root, start_new_session=os.name != "nt",
                                  stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL) as child:
                try:
                    code = child.wait(timeout=24)
                except subprocess.TimeoutExpired:
                    if os.name == "nt":
                        child.kill()
                    else:
                        os.killpg(child.pid, signal.SIGKILL)
                    return report("review", "CAD 解析超时，未完成验收")
            path = root / "result.json"
            if code or not path.is_file() or path.stat().st_size > 262144:
                return report("review", "CAD 解析进程未完成，不能放行")
            return json.loads(path.read_text())
        except (OSError, ValueError):
            return report("review", "CAD 解析环境或输出不可用")


def matched(expected, actual, field, tol):
    """One-to-one geometric match. Greedy pairing fails for overlapping tolerances."""
    if len(expected) != len(actual):
        return False

    def close(a, b):
        if field == "arcs":
            if any(abs((x-y+180) % 360 - 180) > 1e-7 for x, y in zip(a[3:], b[3:])):
                return False
            a, b = a[:3], b[:3]
        return all(abs(x-y) <= tol + 1e-9 for x, y in zip(a, b))

    edges = [[j for j, b in enumerate(actual)
              if close(a, b) or (field == "lines" and close(a, b[2:]+b[:2]))] for a in expected]
    owner = {}

    def assign(i, seen):
        for j in edges[i]:
            if j not in seen:
                seen.add(j)
                if j not in owner or assign(owner[j], seen):
                    owner[j] = i
                    return True
        return False
    return all(assign(i, set()) for i in range(len(edges)))


def drawing(path, r, details, check, pending):
    import ezdxf
    from ezdxf import units
    if path.suffix == ".dwg":
        converter = next((p for p in CONVERTERS if os.access(p, os.X_OK)), None)
        require(converter, "DWG 需要安装 LibreDWG 的 dwg2dxf")
        dest = Path("converted.dxf")
        rc = subprocess.run([converter, "-o", str(dest), str(path)], timeout=10).returncode
        require(rc == 0 and dest.is_file() and 0 < dest.stat().st_size <= 64*1024**2,
                "DWG 转换未成功或超限，未验收")
        path = dest
        details["converter"] = "LibreDWG"
        pending.append("DWG 只核对转换后的模型空间，须复核转换保真度")
    doc = ezdxf.readfile(path)
    audit = doc.audit()
    if audit.errors or audit.fixes:
        pending.append("DXF 有结构错误或读入修复")
    dim = doc.units
    scale = units.conversion_factor(dim, units.MM) if dim else None
    if scale is None:
        pending.append("图纸未声明单位，不能核对毫米坐标")
    blocks, counts = Counter(), Counter()
    geom = dict(lines=[], circles=[], arcs=[])
    unknown = set()
    visited = 0
    labels = 0

    def skip(e, reason):
        unknown.add(e.dxftype())

    def xy(p):
        if abs(p.z) > 1e-8:
            pending.append("含非平面图元")
        pair = [float(p.x*scale), float(p.y*scale)]
        require(all(map(numeric, pair)), "坐标超限")
        return pair

    def visit(ent, depth=0):
        nonlocal visited, labels
        visited += 1
        require(visited <= 50000 and depth <= 12, "展开图元数量或嵌套层数超限")
        kind, a = ent.dxftype(), ent.dxf
        if kind == "INSERT":
            block = ent.block()
            require(block is not None and not (block.block.dxf.flags & (4 | 8 | 16)), "外部或缺失图块不受支持")
            require(ent.mcount <= 5000, "阵列超限")
            if any(x.dxftype() == "ATTDEF" for x in block):
                pending.append("块属性定义须另核")
            for inst in ent.multi_insert() if ent.mcount > 1 else [ent]:
                if depth == 0:
                    blocks[a.name.upper()] += 1
                for attr in inst.attribs:
                    visit(attr, depth+1)
                for part in inst.virtual_entities(skipped_entity_callback=skip):
                    visit(part, depth+1)
            return
        counts[kind] += 1
        if kind in ("TEXT", "MTEXT", "ATTRIB", "ATTDEF"):
            labels += 1
        elif kind not in ("LINE","CIRCLE","ARC","LWPOLYLINE","POLYLINE","POINT","ELLIPSE","SPLINE"):
            unknown.add(kind)
        elif scale is not None:
            if kind == "LINE":
                geom["lines"].append(xy(a.start) + xy(a.end))
            elif kind in ("CIRCLE", "ARC"):
                normal = ent.ocs().uz
                if abs(abs(normal.z)-1) > 1e-9:
                    unknown.add(kind)
                    return
                row = xy(ent.ocs().to_wcs(a.center)) + [float(a.radius*scale)]
                require(numeric(row[2]) and row[2] > 0)
                if kind == "CIRCLE":
                    geom["circles"].append(row)
                else:
                    angles = [math.degrees(math.atan2(p.y-a0.y,p.x-a0.x)) % 360
                              for a0 in [ent.ocs().to_wcs(a.center)] for p in [ent.start_point,ent.end_point]]
                    geom["arcs"].append(row+(angles if normal.z > 0 else angles[::-1]))
    for e in doc.modelspace():
        visit(e)
    require(len(blocks) <= 512 and len(counts) <= 256, "图块种类超限")
    if unknown:
        pending.append("含未完整展开的图元")
    if not counts:
        pending.append("模型空间未读到可用图元")
    details.update(blocks=dict(blocks), entities=dict(counts), text_count=labels,
                   units_code=int(dim), unknown=sorted(unknown)[:15])
    if not pending and not set(counts) - {"LINE","CIRCLE","ARC"} and all(len(x)<=128 for x in geom.values()):
        # Reference geometry only. A tolerance must come from the user's specification.
        candidate = dict(blocks=dict(blocks), entities=dict(counts), no_text=True, **geom)
        if len(json.dumps(candidate)) <= 3900:
            details["geometry_reference"] = candidate
    if "blocks" in r:
        check("blocks", {k.upper():v for k,v in r["blocks"].items()}, dict(blocks))
    if "entities" in r and not unknown:
        check("entities", {k.upper():v for k,v in r["entities"].items()}, dict(counts))
    if r.get("no_text"):
        check("text_count", 0, labels)
    for field, values in geom.items():
        details[field] = values[:128]
        if len(values)>128:
            details["truncated"] = True
        if field in r and scale is not None and not unknown:
            check(field, dict(count=len(r[field]), geometry=r[field][:3]),
                  dict(count=len(values), geometry=values[:3]), matched(r[field], values, field, r["tolerance_mm"]))
    return f"模型空间 {sum(blocks.values())} 个顶层图块，{sum(counts.values())} 个图元，文字 {labels} 处"


def solid(path, r, details, check, pending):
    from OCP.STEPControl import STEPControl_Reader
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.TopAbs import TopAbs_SOLID, TopAbs_COMPOUND, TopAbs_COMPSOLID
    from OCP.TopoDS import TopoDS_Iterator
    from OCP.BRepCheck import BRepCheck_Analyzer
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps
    from OCP.Bnd import Bnd_Box
    from OCP.BRepBndLib import BRepBndLib
    from OCP.BRepExtrema import BRepExtrema_DistShapeShape
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Common

    def volume(shape):
        prop = GProp_GProps()
        BRepGProp.VolumeProperties_s(shape, prop, 1e-8, True, False)
        require(numeric(prop.Mass()), "实体体积超限")
        return prop.Mass()

    reader = STEPControl_Reader()
    require(reader.ReadFile(str(path)) == IFSelect_RetDone, "STEP 读取失败")
    roots = reader.NbRootsForTransfer()
    require(1 <= roots <= 256 and reader.TransferRoots() == roots, "STEP 根对象未完整传入")
    assembly = reader.OneShape()
    require(not assembly.IsNull(), "STEP 无可测形状")
    shapes = []
    def collect(shape):
        if shape.ShapeType() == TopAbs_SOLID:
            shapes.append(shape)
        elif shape.ShapeType() in (TopAbs_COMPOUND, TopAbs_COMPSOLID):
            it = TopoDS_Iterator(shape)
            while it.More():
                collect(it.Value())
                it.Next()
        else:
            pending.append("存在非实体几何，未纳入体积和干涉")
    collect(assembly)
    n = len(shapes)
    require(1 <= n <= 128, "需要 1 至 128 个 STEP 实体")
    valid = all(BRepCheck_Analyzer(s).IsValid() for s in shapes)
    details.update(solids=n, valid=valid)
    check("valid", True, valid)
    if not valid:
        return "STEP 实体拓扑无效"
    if "solids" in r:
        check("solids", r["solids"], n)
    box = Bnd_Box()
    volumes = []
    for s in shapes:
        BRepBndLib.AddOptimal_s(s, box, False, False)
        volumes.append(volume(s))
    require(min(volumes)>0, "实体方向、闭合性或体积异常")
    bounds = box.Get()
    size = [bounds[j+3]-bounds[j] for j in range(3)]
    total = math.fsum(volumes)
    details.update(size_mm=size, volume_mm3=total, volumes_mm3=volumes)
    if "size_mm" in r:
        check("size_mm", r["size_mm"], size, all(abs(x-y)<=r["tolerance_mm"]+1e-8 for x,y in zip(size,r["size_mm"])))
    if "volume_mm3" in r:
        check("volume_mm3", r["volume_mm3"], total, abs(total-r["volume_mm3"])<=r["volume_tolerance_mm3"]+1e-8)
    if "min_clearance_mm" in r or "no_interference" in r:
        require(2 <= n <= 12, "间隙或干涉需要 2 至 12 个实体")
        pairs = []
        for i, a in enumerate(shapes):
            for j in range(i+1,n):
                b=shapes[j]
                dist=BRepExtrema_DistShapeShape(a,b)
                require(dist.IsDone(), "距离计算未收敛")
                gap=dist.Value()
                require(numeric(gap) and gap>=0)
                common=BRepAlgoAPI_Common(a,b)
                require(common.IsDone() and not common.Shape().IsNull(), "交集计算未完成")
                overlap=volume(common.Shape())
                require(overlap >= 0, "交集体积异常")
                if 0 < overlap <= 1e-8:
                    pending.append("存在数值精度附近的微小交集")
                pairs.append(dict(pair=[i+1,j+1],clearance_mm=gap,overlap_mm3=overlap))
        gap=min(p["clearance_mm"] for p in pairs)
        overlap=max(p["overlap_mm3"] for p in pairs)
        details.update(pairs=pairs,min_clearance_mm=gap,max_overlap_mm3=overlap)
        if "min_clearance_mm" in r:
            check("min_clearance_mm",r["min_clearance_mm"],gap,gap+1e-8>=r["min_clearance_mm"])
        if r.get("no_interference"):
            check("max_overlap_mm3",0,overlap,overlap<=1e-8)
    return f"STEP {n} 个实体，合计 {total:.6g} mm³"


def worker(suffix):
    if os.name != "nt":
        import resource
        resource.setrlimit(resource.RLIMIT_CPU, (18,20))
        resource.setrlimit(resource.RLIMIT_FSIZE,(67108864,67108864))
    r=json.loads(Path("rules.json").read_text())
    details={"format":suffix[1:]}
    issues, pending = [], []
    def check(field, target, value, ok=None):
        if (value == target if ok is None else ok):
            return
        issues.append(dict(code=field,level="fail",expected=str(target)[:220],actual=str(value)[:220],
                           next="核对原始条件和 "+field+" 实测差异"))
    try:
        fn=drawing if suffix in (".dxf",".dwg") else solid
        summary=fn(Path("input"+suffix),r,details,check,pending)
        if not r:
            pending.append("未提供原始条件，仅测量")
        details["pending"]=list(dict.fromkeys(pending))
        state="fail" if issues else "review" if pending else "pass"
        if issues:
            summary+=" · 不符 "+", ".join(i["code"] for i in issues)
        if pending:
            summary+=" · "+"，".join(details["pending"])
        return report(state,summary,details,issues)
    except ImportError:
        return report("unsupported","CAD 依赖未就绪，请安装 ezdxf 或 cadquery-ocp")
    except Unavailable as error:
        return report("unsupported", str(error))
    except Exception:
        return report("review","CAD 解析或计算未完成，请检查图纸及依赖")


if __name__=="__main__":
    Path("result.json").write_text(json.dumps(worker(sys.argv[1]),allow_nan=False))
