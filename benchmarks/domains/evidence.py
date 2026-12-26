"""Translate a neutral handover to CodeVerify's native inputs. Does not read labels or model decisions."""

from pathlib import Path
from datetime import date, timedelta
import hashlib, json, tempfile


def audit(domain, expect, observed):
    return ".json", observed, {"audit": {"domain": domain, "expect": expect}}


def make(d, row, root):
    if d == 1:
        import ezdxf

        holes, tol, (tx, ty, angle, scale), given, labels = row
        doc = ezdxf.new("R2010", units=4)
        b = doc.blocks.new(name="FLANGE")
        for x, y, r in given:
            b.add_circle((x / 100, y / 100), r / 100)
        if labels:
            b.add_text("SPARE")
        doc.modelspace().add_blockref(
            "FLANGE", (tx / 100, ty / 100), dxfattribs=dict(rotation=angle, xscale=scale, yscale=scale)
        )
        doc.saveas(root / "object.dxf")
        rule = dict(
            no_text=True,
            blocks={"FLANGE": 1},
            circles=[[u / 100 for u in circle] for circle in holes],
            tolerance_mm=tol / 100,
        )
        return ".dxf", None, {"cad": rule}
    if d == 2:
        unit, (x, y, z), (a, b, c), size, tol = row
        points = [(x, y, z), (a, y, z), (a, b, z), (x, b, z), (x, y, c), (a, y, c), (a, b, c), (x, b, c)]
        body = "".join(f"v {u / 1000} {v / 1000} {w / 1000}\n" for u, v, w in points)
        body += "f 1 4 3 2\nf 5 6 7 8\nf 1 2 6 5\nf 2 3 7 6\nf 3 4 8 7\nf 4 1 5 8\n"
        return ".obj", body, dict(unit=unit, size_mm=[v / 1000 for v in size], tolerance_mm=tol / 1000)
    if d == 3:
        source, target = row
        approved = [dict(store=a, ref=b, cents=c * p) for a, b, c, p in source]
        items = [dict(channel=k, doc=i, amount=v) for k, i, v in target]
        rule = dict(keys={"store": "channel", "ref": "doc"}, fields={"cents": "amount"}, expect=approved)
        return ".json", items, {"reconcile": rule}
    if d == 4:
        rounds, out = row
        turns = []
        for events in rounds:
            items = []
            for num, field, arg, *before in events:
                path = {"qty": "qty", "allow": "allow", "token": "note", "omit": "note"}[field]
                phrase = {
                    "qty": f"数量必须为{arg}份",
                    "allow": "必须为真" if arg else "必须为假",
                    "token": f"「{arg}」出现1次",
                    "omit": f"不得包含「{arg}」",
                }[field]
                entry = dict(id=f"D{num}", path="/" + path, text=phrase)
                if before:
                    entry["replaces"] = f"D{before[0]}"
                items.append(entry)
            turns.append(items)
        return audit("directives", dict(turns=turns), dict(result=out))
    if d == 5:
        initial, remove, (key, value), extra, *states = row
        users = [{"id": 1}, {"id": 2}]

        def expand(rows):
            return [dict(id=i, user=u, cents=v) for i, u, v in rows]

        before = dict(
            orders=dict(
                key="id",
                before=expand(initial),
                delete=[remove],
                update=[dict(id=key, cents=value)],
                insert=expand([extra]),
            ),
            users=dict(key="id", before=users),
        )
        actual = {
            phase: dict(users=users, orders=expand(rows))
            for phase, rows in zip(("tables", "retry", "rollback"), states)
        }
        return audit(
            "database",
            dict(tables=before, links=[["orders", "user", "users"]], retry=True, rollback=True),
            actual,
        )
    if d == 6:
        screen, tol, cards = row
        expected = {}
        found = {}
        for k, (a, b, c, u, v, w, t) in zip(("search", "seat", "pay"), cards):
            expected[k] = dict(box=a, font=b, color=c)
            found[k] = dict(box=u, font=v, color=w, top=t)
        return audit(
            "ui", dict(viewport=screen, nodes=expected, tolerance=tol), dict(viewport=screen, nodes=found)
        )
    if d == 7:
        steps, log, reopened = row

        def fields(rows):
            return [dict(action=a, target=b, result=c) for a, b, c in rows]

        saved = dict(seat=steps[4][2], zone=steps[1][2], revision=steps[5][2])
        return audit(
            "flow", dict(steps=fields(steps), saved=saved), dict(events=fields(log), reopened=reopened)
        )
    if d == 8:
        deadline, orders, observed, saved = row

        def call(k, v, status):
            return dict(method="POST", path="/order", key=k, body=dict(id=v), status=status)

        want = dict(
            requests=[call(*s) for s in orders],
            effects=list(dict.fromkeys(s[1] for s in orders)),
            max_ms=deadline,
        )
        return audit(
            "api",
            want,
            dict(requests=[dict(**call(a, b, c), ms=m) for a, b, c, m in observed], readback=saved),
        )
    if d == 9:
        base, queue, receipts, readback = row
        targets = {k: (date.fromisoformat(base) + timedelta(days=n)).isoformat() for k, n in queue}
        return audit(
            "automation",
            dict(targets=targets),
            dict(receipts=[dict(id=k, result=v) for k, v in receipts], readback=readback),
        )
    if d == 10:
        initial, cap, plan, events, saved = row
        return audit(
            "game",
            dict(initial=initial, cap=cap, events=[dict(id=k, delta=v) for k, v in plan]),
            dict(events=[dict(id=k, delta=v, tick=t, balance=m) for k, v, t, m in events], save=saved),
        )
    if d == 11:
        actors, base, approved, actual, body = row
        roles = dict(zip(("甲方", "乙方"), actors))
        names = list(roles)
        conditions = {
            f"P{i}": dict(payer=names[p], payee=names[1 - p], cents=c, from_date=base, within_days=n)
            for i, (p, c, n) in enumerate(approved)
        }
        bills = {f"P{i}": dict(payer=p, payee=q, cents=c, due=m) for i, (p, q, c, m) in enumerate(actual)}
        return audit(
            "terms",
            dict(
                roles=roles,
                obligations=conditions,
                prohibited=["自动续期"],
                conflicts=[["含运费", "运费另付"]],
            ),
            dict(roles=roles, obligations=bills, text=body),
        )
    if d == 12:
        name, nums, cap, body = row
        return (
            ".txt",
            body,
            dict(
                copy=dict(
                    required=[name], numbers=nums, counts={"预约": 1}, max_chars=cap, forbidden=["最低价"]
                )
            ),
        )
    if d == 13:
        total, detail, formula, value, pivot = row
        end = len(detail) + 1
        expected = dict(
            cells={"Report!A1": dict(value=total, formula=f"=SUM(Detail!B2:B{end})")},
            pivot_sources=[f"Detail!A1:B{end}"],
        )

        def sheet(cells):
            return dict(hidden=False, rows=[], cols=[], cells=cells)

        result = dict(value=value)
        if formula is not None:
            result.update(formula=formula)
        actual = dict(
            sheets=dict(
                Report=sheet(dict(A1=result)),
                Detail=sheet({f"B{i}": dict(value=v) for i, v in enumerate(detail, 2)}),
            ),
            pivot_sources=[pivot],
        )
        return audit("spreadsheet", expected, actual)
    if d == 14:
        from PIL import Image, ImageDraw

        (w, h), safe, got, boxes = row
        img = Image.new("RGBA", tuple(got), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        for left, top, width, height, alpha in sorted(boxes, key=lambda b: b[-1]):
            if not alpha:
                continue
            draw.rectangle((left, top, left + width - 1, top + height - 1), (24, 67, 180, alpha))
            if width > 20:
                for x in range(left, left + width, 12):
                    draw.line((x, top, x, top + height - 1), (213, 225, 241, alpha), width=1)
        img.save(root / "object.png")
        return ".png", None, dict(width=w, height=h, alpha_bounds=safe)
    if d == 15:
        (
            (dur, tol, skew, cc, black, silence, freeze, level, loudtol, peak),
            (ms, b, s, f, l, p),
            anchors,
            cues,
            observed,
        ) = row

        def periods(pairs):
            return [[a, b, str(i)] for i, (a, b) in enumerate(pairs)]

        desired = dict(
            duration_ms=dur,
            tolerance_ms=tol,
            max_drift_ms=skew,
            max_black_ms=black,
            max_silence_ms=silence,
            max_freeze_ms=freeze,
            loudness_lufs100=level,
            loudness_tolerance=loudtol,
            peak_dbtp100=peak,
            captions=periods(cues),
            caption_tolerance_ms=cc,
        )
        values = dict(
            duration_ms=ms,
            black_ms=b,
            silence_ms=s,
            freeze_ms=f,
            loudness_lufs100=l,
            peak_dbtp100=p,
            anchors=anchors,
            captions=periods(observed),
        )
        return audit("av_qc", desired, values)
    if d == 16:

        def manifest(records):
            return {name: dict(bytes=n, sha256=digest) for name, n, digest in records}

        approved, remote, restored = map(manifest, row)
        return audit("backup", dict(files=approved), dict(remote=remote, restored=restored))
    if d == 17:
        notes, quotes = row
        sources = {
            k: dict(sha256=hashlib.sha256(v.encode()).hexdigest(), date="2026-11-10")
            for k, v in notes.items()
        }
        actual = [dict(id=i, source=k, start=j, quote=t) for i, k, j, t in quotes]
        return audit(
            "knowledge",
            dict(sources=sources, earliest="2026-11-01", claims={k: k for k in notes}),
            dict(sources=notes, claims=actual),
        )
    if d == 18:
        return audit("release", *row)
    if d == 19:
        name, rate, body = row
        return (
            ".py",
            body,
            dict(python_signature=dict(name=name, args=["ms"], kwonly=["rate"], half_up_rates=[rate])),
        )
    if d == 20:
        (w, h, pad, font, cap), boxes, goal, got, hidden = row
        layout = [
            dict(text=f"Section{i}", box=b[:4], font_pt1000=b[4], font="Liberation Sans")
            for i, b in enumerate(boxes)
        ]
        want = dict(
            pages=1, size=[w, h], margin=pad, min_font=font, max_overlap=cap, chart={"1/chart1.xml": [goal]}
        )
        slide = dict(size=[w, h], boxes=layout, charts={"chart1.xml": [got]}, hidden=hidden)
        return audit("presentation", want, dict(pages=[slide]))
    raise ValueError("unknown domain")


def check_one(cv, d, row, root):
    ext, value, rules = make(d, row, root)
    path = root / ("object" + ext)
    if value is not None:
        path.write_bytes(
            (
                json.dumps(value, ensure_ascii=False, separators=(",", ":")) if ext == ".json" else value
            ).encode()
        )
    payload = path.read_bytes()
    res = cv.run([str(path)], rules)
    if res.get("version") != "1.0.0" or path.read_bytes() != payload:
        raise ValueError("version or input changed")
    item = res["items"][0]
    if res["status"] == "fail":
        state = "fail"
    elif res["status"] == "pass":
        state = "pass"
    elif res["status"] == "review" and item.get("details", {}).get("technical_pass") is True:
        state = "technical"
    else:
        state = "unresolved"
    return state, res


def measure(cv, d, batch):
    states = []
    with tempfile.TemporaryDirectory() as temp:
        p = Path(temp).resolve()
        for cases in batch:
            states.append([check_one(cv, d, item, p)[0] for item in cases])
    return states
