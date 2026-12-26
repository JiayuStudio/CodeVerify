"""Target branch transitions and check only relations explicitly provided by the caller.

Locations come from an integer affine approximation of the parsed term. They
are inputs to replay, never evidence of a value on their own. The original
interpreter always computes both sides of any reported witness.
"""

from itertools import combinations, islice
from . import arithmetic as ar
from .audit_core import integer, need, shape

DIV = ("//", "%", "ceildiv", "rounddiv")


def affine(t):
    if type(t) is int:
        return t, {}
    if type(t) is str:
        return 0, {t: 1}
    op = t[0]
    if op not in ("neg", "+", "-", "*"):
        return
    left = affine(t[1])
    if left is None:
        return
    a, u = left
    if op == "neg":
        return -a, {k: -v for k, v in u.items()}
    right = affine(t[2])
    if right is None:
        return
    b, v = right
    if op == "*":
        if u and v:
            return
        if v:
            a, b, u = b, a, v
        return a * b, {k: n * b for k, n in u.items() if n * b}
    sign = 1 if op == "+" else -1
    c = {k: u.get(k, 0) + sign * v.get(k, 0) for k in sorted(u.keys() | v.keys())}
    return a + sign * b, {k: n for k, n in c.items() if n}


def distance(form, row):
    return form[0] + sum(v * row[k] for k, v in form[1].items())


def crossings(lhs, rhs, depth=0):
    """Propose inputs near either edge of a rounding band. Never infer truth from inversion."""
    yield ("-", lhs, rhs), None, 0
    if depth >= 4:
        return
    for a, b in ((lhs, rhs), (rhs, lhs)):
        if type(a) is not tuple:
            continue
        op = a[0]
        if op in ("min", "max", "if"):
            for x in a[2:] if op == "if" else a[1:]:
                yield from crossings(x, b, depth + 1)
        elif op == "abs":
            for target in (b, ("neg", b)):
                yield from crossings(a[1], target, depth + 1)
        elif op in DIV and type(a[2]) is int and a[2] > 0:
            numerator, divisor = a[1:]
            if op == "%" and type(b) is int:
                yield numerator, divisor, b
            elif op == "rounddiv":
                for sign in (-1, 1):
                    yield ("-", ("*", 2, numerator), ("*", divisor, ("+", ("*", 2, b), sign))), None, 0
            elif op in ("ceildiv", "//"):
                for adjustment in (0, -1 if op == "ceildiv" else 1):
                    yield from crossings(numerator, ("*", divisor, ("+", b, adjustment)), depth + 1)


def targets(t, guards):
    if type(t) is not tuple:
        return
    op = t[0]
    if guards:
        if op in ar.COMPARE.values():
            yield from crossings(t[1], t[2])
    elif op in ("min", "max"):
        for a, b in combinations(t[1:], 2):
            yield from crossings(a, b)
    elif op == "abs":
        yield t[1], None, 0
    elif op in DIV:
        yield t[2], None, 0
        if type(t[2]) is int and t[2] > 0:
            yield t[1], t[2], (t[2] + 1) // 2 if op == "rounddiv" else 0
    for child in t[1:]:
        yield from targets(child, guards)


def locations(term, variables, seeds):
    guides = []
    for guards in (True, False):
        for expr, mod, offset in islice(targets(term, guards), 64):
            form = affine(expr)
            if form and form[1] and (form, mod, offset) not in guides:
                guides.append((form, mod, offset))
        if guards:
            boundary_count = len(guides)

    def sweep(seed, selected):
        for form, mod, offset in selected:
            center = distance(form, seed)
            threshold = offset if mod is None else center - (center - offset) % mod
            point = seed.copy()
            for name, factor in sorted(form[1].items(), key=lambda p: (-abs(p[1]), p[0])):
                lo, hi = variables[name]
                anchor = point[name] + (threshold - distance(form, point)) // factor
                point[name] = max(lo, min(hi, anchor))
                for step in (0, 1, -1):
                    v = anchor + step
                    if lo <= v <= hi:
                        yield {**point, name: v}

    # A conjunction may only be reachable near a transition of a different field.
    # Reuse first-pass boundaries as seeds for a second coordinate, without labeling them.
    anchors = {}
    # Pair guards first. Rounding points from the price computation must not
    # consume the budget before a narrow eligibility window can be reached.
    predicates = guides[:boundary_count]
    for x in sweep(seeds[0], predicates):
        yield x
        if len(variables) > 1 and len(anchors) < 16:
            anchors.setdefault(tuple(sorted(x.items())), x)
    for seed in anchors.values():
        yield from sweep(seed, predicates)
    for seed in seeds:
        yield from sweep(seed, guides)
    for seed in anchors.values():
        yield from sweep(seed, guides[boundary_count:])


def directed(spec, terms, points, limit):
    """Fair round robin across distinct supplied drafts, with a fixed global budget."""
    variables = spec["variables"]
    ordered = sorted(variables)
    seeds = [
        {k: (sum(v) // 2) for k, v in variables.items()},
        *[r["input"] for r in spec["cases"][:4]],
        *[{k: v[i] for k, v in variables.items()} for i in (0, 1)],
    ]
    known = {tuple(x[k] for k in ordered) for x in [*points, *(z["input"] for z in spec["cases"])]}
    queue = [iter(locations(t, variables, seeds)) for t in terms]
    picked = []
    fuel = limit * 16
    while queue and fuel:
        active = []
        for seq in queue:
            x = next(seq, None)
            fuel -= 1
            if x is not None:
                active.append(seq)
                key = tuple(x[k] for k in ordered)
                if key not in known:
                    known.add(key)
                    picked.append(x)
            if len(picked) >= limit or not fuel:
                return picked
        queue = active
    return picked


def _validate(spec):
    output = spec.get("output_range")
    if "output_range" in spec:
        need(type(output) is list and len(output) == 2, "输出范围使用两个整数")
        integer(output[1], integer(output[0], -ar.LIMIT, ar.LIMIT), ar.LIMIT)
        need(all(output[0] <= t["output"] <= output[1] for t in spec["cases"]), "批准样本与输出范围冲突")
    conf = spec.get("relations", {})
    need(type(conf) is dict and conf.keys() <= spec["variables"].keys(), "增量约束需绑定已登记变量")
    for k, z in conf.items():
        shape(z, "step", "min_change max_change")
        lo, hi = spec["variables"][k]
        integer(z["step"], 1, hi - lo)
        need("min_change" in z or "max_change" in z, "增量缺少上下限")
        lower = integer(z.get("min_change", -2 * ar.LIMIT), -2 * ar.LIMIT, 2 * ar.LIMIT)
        integer(z.get("max_change", 2 * ar.LIMIT), lower, 2 * ar.LIMIT)
    return conf, output


def _violation(t, diff):
    return ("min_change" in t and diff < t["min_change"]) or ("max_change" in t and diff > t["max_change"])


class Checks:
    """Precompute paired inputs once. No label is inferred for a new observation."""

    def __init__(self, spec, points):
        self.relations, self.output = _validate(spec)
        self.labels = [r["output"] for r in spec["cases"]]
        self.cases = [r["input"] for r in spec["cases"]]
        self.points = points
        self.extra = []
        self.pairs = []
        if not self.relations:
            return
        rows = self.cases + points
        cols = sorted(spec["variables"])

        def key(x):
            return tuple(x[k] for k in cols)

        ids = {key(x): i for i, x in enumerate(rows)}
        visited = set()
        for i, x in enumerate(rows):
            for name, s in sorted(self.relations.items()):
                lo, hi = spec["variables"][name]
                for sign in (1, -1):
                    v = x[name] + sign * s["step"]
                    if not lo <= v <= hi:
                        continue
                    other = {**x, name: v}
                    j = ids.get(key(other))
                    if j is None:
                        if len(self.extra) >= 512:
                            continue
                        j = len(rows) + len(self.extra)
                        ids[key(other)] = j
                        self.extra.append(other)
                    a, b = (i, j) if sign == 1 else (j, i)
                    if a < len(self.labels) and b < len(self.labels):
                        need(
                            not _violation(s, self.labels[b] - self.labels[a]), "增量约束与两条批准样本冲突"
                        )
                    if (name, a, b) not in visited:
                        self.pairs.append((name, a, b))
                        visited.add((name, a, b))

    @property
    def rows_per_trial(self):
        return len(self.points) + len(self.extra)

    def witness(self, term, behavior):
        values = self.labels + list(behavior) + [ar.attempt(term, x) for x in self.extra]
        rows = self.cases + self.points + self.extra
        for i, v in enumerate(values):
            if v is None:
                return dict(input=rows[i], actual=None, expected="定义域内应有整数输出")
            if self.output and not self.output[0] <= v <= self.output[1]:
                return dict(input=rows[i], actual=v, expected=self.output, rule="output_range")
        for name, a, b in self.pairs:
            diff = values[b] - values[a]
            if _violation(self.relations[name], diff):
                return dict(
                    rule="change",
                    variable=name,
                    expected=self.relations[name],
                    input=rows[a],
                    actual=values[a],
                    other_input=rows[b],
                    other_actual=values[b],
                    actual_change=diff,
                )
        return None
