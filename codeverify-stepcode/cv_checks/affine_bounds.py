"""Integer affine forms with interval enclosures. All symbols are local to one box.

Unsupported precision triggers a split, never a proof by sampling. Every actual
intermediate must stay inside the interpreter's envelope, even when a later operation
would algebraically cancel it. Expressions are the parsed tuples from arithmetic.py.
"""

from math import gcd

from .arithmetic import LIMIT, OPS, ratio


def const(n):
    return n, ()


def mul(x, m):
    if m == 0:
        return const(0)
    return x[0] * m, tuple((k, v * m) for k, v in x[1])


def add(x, y):
    terms = dict(x[1])
    for k, v in y[1]:
        terms[k] = terms.get(k, 0) + v
    return x[0] + y[0], tuple(sorted((k, v) for k, v in terms.items() if v))


def sub(x, y):
    return add(x, mul(y, -1))


class Split(Exception):
    """A proof needs smaller subdomains or more precision."""

    def __init__(self, form=None, relation=None):
        super().__init__("当前区间无法证明，需再细分")
        self.form = form
        self.relation = relation


class Box:
    def __init__(self, ranges):
        self.ranges = ranges
        self.atoms = {}
        self.intervals = []
        self.dependencies = []
        self.variable = {}
        self.hints = {}
        self.values = {}
        for k, (lo, hi) in sorted(ranges.items()):
            self.variable[k] = self.symbol(("var", k), lo, hi, {k})
        self.by_index = {v[1][0][0]: k for k, v in self.variable.items() if v[1]}

    def symbol(self, key, low, high, support):
        if low == high:
            return const(low)
        # Two syntactically identical operations on the same exact forms have one value.
        if key not in self.atoms:
            self.atoms[key] = len(self.intervals)
            self.intervals.append((low, high))
            self.dependencies.append(support)
        return 0, ((self.atoms[key], 1),)

    def support(self, *args):
        return {name for arg in args for k, _ in arg[1] for name in self.dependencies[k]}

    def bounds(self, x):
        low = high = x[0]
        for i, v in x[1]:
            a, b = self.intervals[i]
            low += v * (a if v > 0 else b)
            high += v * (b if v > 0 else a)
        if x in self.hints:
            a, b = self.hints[x]
            low = max(a, low)
            high = min(b, high)
        if low > high:
            raise Split(x)
        return low, high

    def refine(self, form, low, high):
        a, b = self.bounds(form)
        lo, hi = max(a, low), min(b, high)
        if lo > hi:
            raise Split(form)
        self.hints[form] = (lo, hi)
        return const(lo) if lo == hi else form

    def floor(self, x, d):
        # Pull integral multiples out of the floor, including negative coefficients.
        q, c = divmod(x[0], d)
        whole = []
        rem = []
        g = d
        for k, v in x[1]:
            a, b = divmod(v, d)
            if a:
                whole.append((k, a))
            if b:
                rem.append((k, b))
                g = gcd(g, b)
        base = (q, tuple(whole))
        if not rem:
            return base
        residual = (c // g, tuple((k, b // g) for k, b in rem))
        divisor = d // g
        lo, hi = self.bounds(residual)
        r = self.symbol(("floor", residual, divisor), lo // divisor, hi // divisor, self.support(residual))
        return add(base, r)

    def divide(self, op, x, y):
        a, b = self.bounds(x)
        lo, hi = self.bounds(y)
        if lo <= 0:
            raise Split(y, "<=")
        if op == "%":
            if lo == hi:
                return self.refine(sub(x, mul(self.floor(x, lo), lo)), 0, lo - 1)
            return self.symbol((op, x, y), 0, hi - 1, self.support(x, y))
        f = ratio if op == "rounddiv" else OPS[op]
        corners = [f(n, d) for n in (a, b) for d in (lo, hi)]
        if lo != hi:
            return self.symbol((op, x, y), min(corners), max(corners), self.support(x, y))
        d = lo
        offset = 0
        if op == "ceildiv":
            offset = d - 1
        if op == "rounddiv":
            if a < 0 <= b and d % 2 == 0:
                raise Split(x, "<")
            offset = d // 2 if a >= 0 else (d - 1) // 2
        expression = self.floor(add(x, const(offset)), d)
        return self.refine(expression, min(corners), max(corners))

    def compare(self, op, x, y):
        diff = sub(x, y)
        lo, hi = self.bounds(diff)
        if op in ("==", "!="):
            if lo > 0 or hi < 0:
                return op == "!="
            if lo == hi == 0:
                return op == "=="
        elif OPS[op](lo, 0) == OPS[op](hi, 0):
            return OPS[op](lo, 0)
        raise Split(diff, op)

    def condition(self, t):
        op = t[0]
        if op == "not":
            return not self.condition(t[1])
        if op == "and":
            return all(self.condition(a) for a in t[1:])
        if op == "or":
            return any(self.condition(a) for a in t[1:])
        return self.compare(op, self.eval(t[1]), self.eval(t[2]))

    def compute(self, t):
        if type(t) is int:
            return const(t)
        if type(t) is str:
            return self.variable[t]
        op = t[0]
        if op == "if":
            return self.eval(t[2] if self.condition(t[1]) else t[3])
        xs = [self.eval(a) for a in t[1:]]
        x = xs[0]
        a, b = self.bounds(x)
        if op == "neg":
            return mul(x, -1)
        if op == "abs":
            if a < 0 < b:
                raise Split(x, "<")
            return mul(x, -1) if b <= 0 else x
        if op in ("min", "max"):
            for v in xs[1:]:
                if not self.compare("<=" if op == "min" else ">=", x, v):
                    x = v
            return x
        y = xs[1]
        c, d = self.bounds(y)
        if op == "+":
            return self.refine(add(x, y), a + c, b + d)
        if op == "-":
            return self.refine(sub(x, y), a - d, b - c)
        if op == "*":
            if a == b:
                return mul(y, a)
            if c == d:
                return mul(x, c)
            vals = (a * c, a * d, b * c, b * d)
            return self.symbol(("*", min(x, y), max(x, y)), min(vals), max(vals), self.support(x, y))
        return self.divide(op, x, y)

    def eval(self, t):
        if t in self.values:
            return self.values[t]
        x = self.compute(t)
        a, b = self.bounds(x)
        if a < -LIMIT or b > LIMIT:
            raise Split(x)
        self.values[t] = const(a) if a == b else x
        return self.values[t]

    def bisect(self, reason):
        # A lone integer threshold can often be isolated in one or two cuts.
        diff = reason.form
        if diff is not None and len(diff[1]) == 1 and reason.relation is not None:
            atom, coeff = diff[1][0]
            if atom in self.by_index:
                k = self.by_index[atom]
                a, b = self.ranges[k]
                pivot = (-diff[0]) // coeff
                for cut in (pivot - 1, pivot):
                    if a <= cut < b:
                        l = OPS[reason.relation](diff[0] + cut * coeff, 0)
                        r = OPS[reason.relation](diff[0] + (cut + 1) * coeff, 0)
                        if l != r:
                            return k, cut
        preferred = self.support(diff) if diff is not None else set()
        names = [k for k, (a, b) in self.ranges.items() if a < b]
        if not names:
            return None
        k = max(names, key=lambda v: (v in preferred, self.ranges[v][1] - self.ranges[v][0], v))
        a, b = self.ranges[k]
        return k, (a + b) // 2
