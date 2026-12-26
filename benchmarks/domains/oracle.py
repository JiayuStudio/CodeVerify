"""Separate grading logic. Only the public paired inputs are used here. No plugin or injection log."""

import ast, json, re
from itertools import combinations, permutations
from collections import Counter
from datetime import date


def needs(cond, why):
    if not cond:
        raise ValueError(why)


def canonical(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True, allow_nan=False)


def frame_ok(name, rate, body):
    # This locked corpus contains only integer quotients of affine expressions in ms*rate.
    # Parse the restricted expression to (slope, offset, denominator), never run supplied Python.
    tree = ast.parse(body)
    if len(tree.body) != 1 or not isinstance(tree.body[0], ast.FunctionDef):
        return False
    func = tree.body[0]
    a = func.args
    if (
        func.name != name
        or a.posonlyargs
        or a.defaults
        or a.kwarg
        or a.vararg
        or a.kw_defaults != [None]
        or [v.arg for v in a.args] != ["ms"]
        or [v.arg for v in a.kwonlyargs] != ["rate"]
    ):
        return False
    needs(
        not func.decorator_list and len(func.body) == 1 and isinstance(func.body[0], ast.Return),
        "outside code corpus",
    )
    v = func.body[0].value
    if isinstance(v, ast.Subscript):
        needs(
            isinstance(v.slice, ast.Constant)
            and v.slice.value == 0
            and isinstance(v.value, ast.Call)
            and isinstance(v.value.func, ast.Name)
            and v.value.func.id == "divmod"
            and not v.value.keywords,
            "outside quotient corpus",
        )
        top, divisor = v.value.args
    else:
        needs(isinstance(v, ast.BinOp) and isinstance(v.op, ast.FloorDiv), "outside quotient corpus")
        top, divisor = v.left, v.right

    def term(f):
        if isinstance(f, ast.Name):
            return {"ms": (1, 0), "rate": (0, rate)}[f.id]
        if isinstance(f, ast.Constant):
            needs(type(f.value) is int and 0 <= f.value <= 100000, "constant")
            return 0, f.value
        if isinstance(f, ast.BinOp):
            a, b = term(f.left)
            c, d = term(f.right)
            if isinstance(f.op, ast.Add):
                return a + c, b + d
            if isinstance(f.op, ast.Mult) and not a * c:
                return a * d + b * c, b * d
        raise ValueError("outside linear corpus")

    m, n = term(top)
    q, div = term(divisor)
    needs(not q and div > 0, "divisor")
    # On each residue ms mod 1000 the target is linear in the block index. Membership in
    # the corresponding integer quotient interval is two linear inequalities. Endpoints suffice.
    for r in range(1000):
        for ms in (r, 600000 - (600000 - r) % 1000):
            value, rem = divmod(ms * rate, 1000)
            target = value + int(rem >= 500)
            if not target * div <= ms * m + n < (target + 1) * div:
                return False
    return True


def conforms(d, item):
    if d == 1:
        want, tol, (u, v, angle, k), holes, labels = item
        if labels or len(want) != len(holes):
            return False
        pts = []
        for x, y, r in holes:
            p = complex(x, y) * (1j ** (angle // 90)) * k + complex(u, v)
            pts.append((p.real, p.imag, k * r))
        return any(
            all(abs(a - b) <= tol for w, q in zip(want, order) for a, b in zip(w, q))
            for order in permutations(pts)
        )
    if d == 2:
        unit, low, high, goal, tol = item
        factor = {"mm": 10, "cm": 100, "in": 254}[unit]
        return all(abs((h - l) * factor - g * 10) <= tol * 10 for l, h, g in zip(low, high, goal))
    if d == 3:
        source, got = item
        return sorted((shop, doc, qty * p) for shop, doc, qty, p in source) == sorted(map(tuple, got))
    if d == 4:
        rounds, answer = item
        rows = sum(rounds, [])
        old = {k[3] for k in rows if len(k) == 4}
        for i, k, v, *_ in rows:
            if i in old:
                continue
            if k in ("qty", "allow") and canonical(answer.get(k)) != canonical(v):
                return False
            if k == "omit" and v in answer["note"]:
                return False
            if k == "token" and answer["note"].count(v) != 1:
                return False
        return True
    if d == 5:
        first, deleted, (edited, amount), extra, done, retry, undo = item
        wanted = sorted(
            [[i, user, amount if i == edited else val] for i, user, val in first if i != deleted] + [extra]
        )
        return (
            all(v[1] in (1, 2) for v in wanted)
            and sorted(done) == sorted(retry) == wanted
            and sorted(first) == sorted(undo)
        )
    if d == 6:
        (width, height), tol, cards = item
        for ref, font, color, box, f, c, shown in cards:
            x, y, w, h = box
            if not (
                shown is True
                and f == font
                and c.casefold() == color.casefold()
                and 0 <= x < x + w <= width
                and 0 <= y < y + h <= height
                and max(abs(a - b) for a, b in zip(ref, box)) <= tol
            ):
                return False
        return True
    if d == 7:
        spec, run, readback = item
        expected = {("revision" if k == "save" else k): v for _, k, v in spec if k != "card"}
        return canonical(spec) == canonical(run) and canonical(expected) == canonical(readback)
    if d == 8:
        limit, expected, actual, writes = item
        return (
            max(v[-1] for v in actual) <= limit
            and [v[:3] for v in actual] == expected
            and sorted(writes) == sorted({v[1] for v in expected})
        )
    if d == 9:
        initial, offsets, receipts, observed = item
        differences = {
            k: (date.fromisoformat(v) - date.fromisoformat(initial)).days for k, v in observed.items()
        }
        return sorted(receipts) == sorted([[k, "done"] for k, n in offsets]) and differences == dict(
            offsets
        )
    if d == 10:
        start, limit, plan, log, saved = item
        if [x[:2] for x in log] != plan or log[-1][-1] != saved:
            return False
        previous = -1
        for i, (_, _, time, cash) in enumerate(log):
            if not (
                previous <= time and 0 <= cash <= limit and cash == start + sum(x[1] for x in plan[: i + 1])
            ):
                return False
            previous = time
        return True
    if d == 11:
        parties, epoch, plan, actual, text = item
        if len(plan) != len(actual) or "自动续期" in text or ("含运费" in text and "运费另付" in text):
            return False
        return all(
            (parties[idx], parties[idx ^ 1], amount, days)
            == (p, q, v, (date.fromisoformat(end) - date.fromisoformat(epoch)).days)
            for (idx, amount, days), (p, q, v, end) in zip(plan, actual)
        )
    if d == 12:
        name, nums, maxlen, body = item
        return (
            name in body
            and body.count("预约") == 1
            and "最低价" not in body
            and len("".join(body.split())) <= maxlen
            and Counter(re.findall(r"[0-9]+(?:\.[0-9]+)?", body)) == Counter(nums)
        )
    if d == 13:
        total, entries, formula, cached, pivot = item
        last = str(len(entries) + 1)
        return (
            sum(entries) == total == cached
            and formula == "=SUM(Detail!B2:B" + last + ")"
            and pivot == "Detail!A1:B" + last
        )
    if d == 14:
        dim, (l, t, r, b), found, boxes = item
        return dim == found and all(
            not alpha or l <= x < x + w <= r + 1 and t <= y < y + h <= b + 1 for x, y, w, h, alpha in boxes
        )
    if d == 15:
        (
            (dur, tol, sync, cc, maxb, maxs, maxf, loud, delta, peak),
            (ms, b, s, f, v, p),
            marks,
            plan,
            observed,
        ) = item
        return (
            abs(ms - dur) <= tol
            and b <= maxb
            and s <= maxs
            and f <= maxf
            and abs(v - loud) <= delta
            and p <= peak
            and all(abs(a - z) <= sync for a, z in marks)
            and all(l[0] < r[0] and l[1] < r[1] for l, r in zip(marks, marks[1:]))
            and abs(marks[0][0]) <= tol
            and abs(marks[-1][0] - dur) <= tol
            and len(plan) == len(observed)
            and all(
                0 <= x < y <= dur and abs(x - a) <= cc and abs(y - b) <= cc
                for (a, b), (x, y) in zip(plan, observed)
            )
            and all(a[1] <= b[0] for a, b in zip(observed, observed[1:]))
        )
    if d == 16:
        a, b, c = item
        return sorted(a) == sorted(b) == sorted(c)
    if d == 17:
        sources, quotes = item
        return sorted(q[0] for q in quotes) == sorted(sources) and all(
            source == claim and sources[source][i : i + len(v)] == v for claim, source, i, v in quotes
        )
    if d == 18:
        return canonical(item[0]) == canonical(item[1])
    if d == 19:
        return frame_ok(*item)
    if d == 20:
        (w, h, pad, font, cap), rows, goal, got, hidden = item
        if (
            hidden
            or goal != got
            or not all(
                pad <= a < c <= w - pad and pad <= b < e <= h - pad and f >= font for a, b, c, e, f in rows
            )
        ):
            return False
        for (a, b, c, e, _), (s, t, u, v, _) in combinations(rows, 2):
            share = max(0, min(c, u) - max(a, s)) * max(0, min(e, v) - max(b, t))
            if share * 10000 > cap * min((c - a) * (e - b), (u - s) * (v - t)):
                return False
        return True
    raise ValueError(d)


def keys(d, sheets):
    return [[j for j, x in enumerate(sheet, 1) if not conforms(d, x)] for sheet in sheets]


def grade(rows, count):
    if not isinstance(rows, list) or len(rows) != count:
        return [None] * count

    def normalize(row):
        if (
            isinstance(row, list)
            and all(type(x) is int and 1 <= x <= 12 for x in row)
            and len(set(row)) == len(row)
        ):
            return sorted(row)

    return [normalize(r) for r in rows]
