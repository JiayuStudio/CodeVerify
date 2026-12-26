"""Restricted, pure integer calculations on bounded fields. No Python execution."""

import ast
import keyword
import operator
import re
from itertools import product
from math import prod

from .audit_core import need, integer, shape

LIMIT = 10**21
MAX_TEXT = 768
MAX_NODES = 96
MAX_DEPTH = 18
SYMBOL = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,31}")
ALLOWED = re.compile(r"[A-Za-z0-9_ +*/%<>()!=,\t\n-]+")
BINARY = {ast.Add: "+", ast.Sub: "-", ast.Mult: "*", ast.FloorDiv: "//", ast.Mod: "%"}
COMPARE = {ast.Lt: "<", ast.Gt: ">", ast.GtE: ">=", ast.LtE: "<=", ast.Eq: "==", ast.NotEq: "!="}
FUNCTIONS = {"abs": (1, 1), "min": (2, 5), "max": (2, 5), "ceildiv": (2, 2), "rounddiv": (2, 2)}
PREDICATES = ("and", "or", "not", *COMPARE.values())


def ratio(n, d):
    return (1 if n >= 0 else -1) * ((2 * abs(n) + d) // (2 * d))


OPS = {
    "+": operator.add,
    "-": operator.sub,
    "*": operator.mul,
    "//": operator.floordiv,
    "%": operator.mod,
    "<": operator.lt,
    ">": operator.gt,
    "<=": operator.le,
    ">=": operator.ge,
    "==": operator.eq,
    "!=": operator.ne,
    "neg": operator.neg,
    "abs": abs,
    "min": min,
    "max": max,
    "ceildiv": lambda n, d: -((-n) // d),
    "rounddiv": ratio,
}


def parse(text, variables):
    need(
        type(text) is str and 1 <= len(text) <= MAX_TEXT and ALLOWED.fullmatch(text),
        "只接受受限整数表达式，不能运行脚本或小数运算",
    )
    try:
        root = ast.parse(text.strip(), mode="eval").body
    except (SyntaxError, ValueError, RecursionError, OverflowError):
        raise ValueError("表达式无法解析") from None
    used = 0

    def visit(obj, depth=1, predicate=False):
        nonlocal used
        used += 1
        need(used <= MAX_NODES and depth <= MAX_DEPTH, "表达式过长或嵌套过深")

        def child(o, boolean=False):
            return visit(o, depth + 1, boolean)

        if predicate:
            if isinstance(obj, ast.Compare):
                need(len(obj.ops) == 1 and type(obj.ops[0]) in COMPARE, "请用and连接两个比较")
                return (COMPARE[type(obj.ops[0])], child(obj.left), child(obj.comparators[0]))
            if isinstance(obj, ast.BoolOp):
                return (
                    "and" if isinstance(obj.op, ast.And) else "or",
                    *(child(w, True) for w in obj.values),
                )
            if isinstance(obj, ast.UnaryOp) and isinstance(obj.op, ast.Not):
                return ("not", child(obj.operand, True))
            raise ValueError("条件必须使用显式整数比较")
        if isinstance(obj, ast.Constant):
            value = integer(obj.value, 0, 10**12)
            literal = ast.get_source_segment(text.strip(), obj)
            need(literal is not None and literal.isascii() and literal.isdecimal(), "只接受十进制整数常量")
            return value
        if isinstance(obj, ast.Name):
            need(obj.id in variables, "引用了未批准的变量")
            return obj.id
        if isinstance(obj, ast.UnaryOp) and isinstance(obj.op, (ast.UAdd, ast.USub)):
            a = child(obj.operand)
            if isinstance(obj.op, ast.UAdd):
                return a
            return -a if type(a) is int else ("neg", a)
        if isinstance(obj, ast.IfExp):
            return ("if", child(obj.test, True), child(obj.body), child(obj.orelse))
        if isinstance(obj, ast.BinOp) and type(obj.op) in BINARY:
            return (BINARY[type(obj.op)], child(obj.left), child(obj.right))
        if isinstance(obj, ast.Call) and isinstance(obj.func, ast.Name) and obj.func.id in FUNCTIONS:
            key = obj.func.id
            lo, hi = FUNCTIONS[key]
            need(not obj.keywords and lo <= len(obj.args) <= hi, "参数个数不正确或使用了命名参数")
            return (key, *(child(w) for w in obj.args))
        raise ValueError("不支持该操作，使用整数算术、明确比较和分支")

    return visit(root)


def show(t):
    if type(t) is not tuple:
        return str(t)
    op, *args = t
    a = [show(v) for v in args]
    if op in FUNCTIONS:
        return op + "(" + ", ".join(a) + ")"
    if op == "neg":
        return "(-" + a[0] + ")"
    if op == "not":
        return "(not " + a[0] + ")"
    if op == "if":
        return "(" + a[1] + " if " + a[0] + " else " + a[2] + ")"
    return "(" + (" " + op + " ").join(a) + ")"


def operate(op, values):
    if op in ("//", "%", "ceildiv", "rounddiv") and values[1] <= 0:
        raise ArithmeticError("除数须为正")
    val = OPS[op](*values)
    if not -LIMIT <= val <= LIMIT:
        raise ArithmeticError("中间值超出范围")
    return val


def evaluate(t, row):
    if type(t) is int:
        return t
    if type(t) is str:
        return row[t]
    op = t[0]
    if op == "if":
        return evaluate(t[2] if evaluate(t[1], row) else t[3], row)
    if op == "and":
        return all(evaluate(v, row) for v in t[1:])
    if op == "or":
        return any(evaluate(v, row) for v in t[1:])
    if op == "not":
        return not evaluate(t[1], row)
    return operate(op, [evaluate(v, row) for v in t[1:]])


def attempt(t, row):
    try:
        return evaluate(t, row)
    except ArithmeticError:
        return None


def validate(spec):
    shape(spec, "kind variables cases", "constants description probes relations output_range")
    cols = spec["variables"]
    need(type(cols) is dict and 1 <= len(cols) <= 10, "变量数须在1至10之间")
    for k, limits in cols.items():
        need(SYMBOL.fullmatch(k) and k not in FUNCTIONS and not keyword.iskeyword(k), "无效变量名")
        need(type(limits) is list and len(limits) == 2, "需给出变量闭区间")
        integer(limits[1], integer(limits[0], -(10**12), 10**12), 10**12)
    constants = spec.get("constants", [])
    need(type(constants) is list and len(constants) <= 20, "常量表过长")
    for n in constants:
        integer(n, -(10**12), 10**12)
    desc = spec.get("description", "")
    need(type(desc) is str and len(desc) <= 4096, "业务说明过长")
    rows = spec["cases"]
    need(type(rows) is list and 1 <= len(rows) <= 64, "需1至64条批准样本")

    def point(x):
        need(type(x) is dict and x.keys() == cols.keys(), "输入字段不符")
        return tuple(integer(x[k], *cols[k]) for k in sorted(cols))

    book = set()
    for row in rows:
        shape(row, "input output")
        key = point(row["input"])
        need(key not in book, "批准记录含相同输入，先合并或消除冲突")
        integer(row["output"], -LIMIT, LIMIT)
        book.add(key)
    extras = spec.get("probes", [])
    need(type(extras) is list and len(extras) <= 64, "探针最多64条")
    for row in extras:
        key = point(row)
        need(key not in book, "探针不能重复或作为批准记录")
        book.add(key)
    return cols, rows


def probes(spec, count=64):
    """Generate deterministic unlabeled points. These are questions, never inferred answers."""
    variables = spec["variables"]
    keys = sorted(variables)
    bounds = [variables[k] for k in keys]

    def flat(d):
        return tuple(d[k] for k in keys)

    known = {flat(c["input"]) for c in spec["cases"]}
    added = {}

    def put(pt):
        if pt not in known and len(added) < count:
            added.setdefault(pt, dict(zip(keys, pt)))

    for pt in spec.get("probes", []):
        put(flat(pt))
    size = prod(b - a + 1 for a, b in bounds)
    if size <= count + len(known):
        for point in product(*(range(a, b + 1) for a, b in bounds)):
            put(point)
    else:
        mid = tuple((a + b) // 2 for a, b in bounds)
        for pt in [mid, tuple(a for a, b in bounds), tuple(b for a, b in bounds)]:
            put(pt)

        # Split the budget between coordinate boundaries and interactions.
        def clipped(t):
            return tuple(max(a, min(b, v)) for v, (a, b) in zip(t, bounds))

        for margin in (0, 1):
            for i, (a, b) in enumerate(bounds):
                for v in (a + margin, b - margin):
                    put(clipped(mid[:i] + (v,) + mid[i + 1 :]))
        for anchor in [0, 1, *spec.get("constants", [])]:
            if len(added) >= count * 3 // 4:
                break
            for delta in (0, -1, 1):
                put(clipped([anchor + delta] * len(keys)))
                for i in range(len(keys)):
                    put(clipped(mid[:i] + (anchor + delta,) + mid[i + 1 :]))
        # A local deterministic sequence keeps display and replay identical on all clients.
        state = 73
        for _ in range(count * 4):
            if len(added) >= count:
                break
            pt = []
            for a, b in bounds:
                state = (state * 48271) % 2147483647
                pt.append(a + state % (b - a + 1))
            put(tuple(pt))
    return list(added.values()), size == len(known)


def check(term, rows):
    out = [attempt(term, t["input"]) for t in rows]
    return out, [i for i, (y, t) in enumerate(zip(out, rows)) if y != t["output"]]
