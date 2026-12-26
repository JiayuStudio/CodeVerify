"""Bounded counterexample-driven search, separate from the submitted verdict."""

from collections import Counter
from itertools import islice

from . import arithmetic as ar
from . import boundaries
from .audit_core import need

# Width, edit depth, total candidates executed. Budget includes unsuccessful proposals.
BUDGETS = {"check": (0, 0, 0), "standard": (3, 1, 280), "deep": (6, 2, 2200)}
SUBSTITUTIONS = {
    "+": ("-",),
    "-": ("+",),
    "min": ("max",),
    "max": ("min",),
    "<": ("<=", ">", ">="),
    "<=": ("<", ">=", ">"),
    ">": (">=", "<", "<="),
    ">=": (">", "<=", "<"),
    "==": ("!=",),
    "!=": ("==",),
    "and": ("or",),
    "or": ("and",),
    "//": ("ceildiv", "rounddiv", "%"),
    "%": ("//",),
    "ceildiv": ("//", "rounddiv"),
    "rounddiv": ("//", "ceildiv"),
}


def walk(t, path=()):
    yield path, t
    if type(t) is tuple:
        for i, child in enumerate(t[1:], 1):
            yield from walk(child, path + (i,))


def change(t, path, value):
    if not path:
        return value
    i = path[0]
    return (*t[:i], change(t[i], path[1:], value), *t[i + 1 :])


def predicate(t):
    return type(t) is tuple and t[0] in ar.PREDICATES


def neighbors(t, spec, donors):
    """Only change operators, declared fields/constants, or typed subtrees from other drafts."""
    nodes = list(walk(t))
    for path, a in nodes:
        if type(a) is tuple:
            for op in SUBSTITUTIONS.get(a[0], ()):
                yield change(t, path, (op, *a[1:])), "operator"
            if a[0] == "if":
                yield change(t, path, ("if", a[1], a[3], a[2])), "branches"
            elif a[0] == "-":
                yield change(t, path, ("max", 0, a)), "floor_zero"
                yield change(t, path, ("-", a[2], a[1])), "operands"
    for donor in donors:
        if donor == t:
            continue
        bank = dict(walk(donor))
        for path, a in nodes:
            b = bank.get(path)
            if path and b is not None and b != a and predicate(a) == predicate(b):
                yield change(t, path, b), "subtree"
    for path, a in nodes:
        if type(a) is str:
            for x in sorted(spec["variables"]):
                if x != a:
                    yield change(t, path, x), "variable"
    constants = sorted(set([0, 1, *spec.get("constants", [])]))
    for path, a in nodes:
        if type(a) is int:
            for b in sorted(constants, key=lambda b: abs(b - a)):
                if b != a:
                    yield change(t, path, b), "constant"


def hypothesis(term, rows):
    outputs, bad = ar.check(term, rows)
    distance = sum(ar.LIMIT * 2 if outputs[i] is None else abs(outputs[i] - rows[i]["output"]) for i in bad)
    return (len(bad), distance), tuple(outputs)


def interleave(generators):
    current = list(generators)
    while current:
        pending = []
        for g in current:
            value = next(g, None)
            if value is not None:
                yield value
                pending.append(g)
        current = pending


def search(pool, spec, budget, work, points, checks):
    width, depth, limit = BUDGETS[budget]
    if not depth or not pool:
        return []
    rows = spec["cases"]
    cap = min(limit, 70000 // len(rows))
    work.update(search_limit=cap, depth=0)
    seen_rows = 0
    tried = set(pool)
    donors = sorted(pool, key=pool.get)[:width]
    frontier = [(t, ()) for t in donors]
    solved = []
    for level in range(1, depth + 1):
        work["depth"] = level
        distinct = {}

        def step(t, history):
            for u, why in neighbors(t, spec, donors):
                yield u, history + (why,)

        batch = interleave(step(t, h) for t, h in frontier)
        for u, history in islice(batch, cap * 12):
            if work["executed"] >= cap or len(solved) >= 16:
                break
            if u in tried:
                continue
            tried.add(u)
            work["executed"] += 1
            score, signature = hypothesis(u, rows)
            if score[0] == 0:
                text = ar.show(u)
                try:
                    # Always reparse the exact proposed text; edits cannot escape the grammar.
                    if ar.parse(text, spec["variables"]) != u:
                        continue
                except ValueError:
                    continue
                seen_rows += checks.rows_per_trial
                if seen_rows > 90000:
                    work["probe_limit_reached"] = True
                    return solved
                values = tuple(ar.attempt(u, row) for row in points)
                if checks.witness(u, values) is None:
                    solved.append((text, history, values))
            elif score[0] <= pool[donors[0]][0]:
                # One representative per observed behavior. Multiplicity does not confer truth.
                distinct.setdefault(signature, (score, u, history))
        if solved or not distinct or work["executed"] >= cap:
            break
        frontier = [(t, h) for _, t, h in sorted(distinct.values(), key=lambda x: x[0])[:width]]
    return solved


def question(answers, points):
    """Maximize separated pairs of distinct behaviors, avoiding a text-vote tie breaker."""
    representatives = {}
    for key, values in answers.items():
        representatives.setdefault(values, key)
    if len(representatives) <= 1:
        return None

    def merit(i):
        counts = Counter(v[i] for v in representatives)
        return -sum(x * x for x in counts.values())

    i = max(range(len(points)), key=merit)
    return dict(
        input=points[i],
        predictions={k: v[i] for v, k in representatives.items()},
        expected=None,
        source="unlabelled",
    )


def compare(spec, candidates, budget):
    variables, rows = ar.validate(spec)
    points, complete = ar.probes(spec, 128 if budget == "deep" else 64)
    results = {}
    pool = {}
    eligible = {}
    work = dict(executed=0, approved_rows=len(rows), exhaustive=complete)
    terms = {}
    for key, text in candidates.items():
        try:
            term = ar.parse(text, variables)
        except ValueError as exc:
            results[key] = dict(status="fail", errors=[str(exc)], matched=0)
            continue
        terms[key] = term
    locations = boundaries.directed(
        spec, dict.fromkeys(terms.values()), points, 128 if budget == "deep" else 48
    )
    points.extend(locations)
    checks = boundaries.Checks(spec, points)
    work.update(
        unlabelled_points=len(points),
        directed_points=len(locations),
        additional_inputs=len(checks.extra),
        relation_pairs=len(checks.pairs),
    )
    for key, term in terms.items():
        score, values = hypothesis(term, rows)
        bad = [
            dict(input=row["input"], expected=row["output"], actual=v)
            for row, v in zip(rows, values)
            if row["output"] != v
        ]
        pool.setdefault(term, score)
        count = len(rows) - len(bad)
        if not bad:
            ext = tuple(ar.attempt(term, r) for r in points)
            witness = checks.witness(term, ext)
            if witness:
                bad.append(witness)
            else:
                eligible[key] = ext
        results[key] = dict(
            status="fail" if bad else "pass" if complete else "review",
            matched=count,
            errors=bad[:3],
            error_count=len(bad),
        )
    work.update(distinct_terms=len(pool), qualified_inputs=len(eligible))
    proposals = dict(candidates)
    edits = {}
    if not eligible:
        for i, (text, steps, ext) in enumerate(search(pool, spec, budget, work, points, checks), 1):
            key = f"#{i}"
            eligible[key] = ext
            edits[key] = list(steps)
            proposals[key] = text
    if edits:
        # An edit can move a boundary. Replay every surviving patch on the same enlarged set.
        patch_terms = {k: ar.parse(proposals[k], variables) for k in edits}
        fresh = boundaries.directed(spec, patch_terms.values(), points, 96 if budget == "deep" else 32)
        if fresh:
            points.extend(fresh)
            checks = boundaries.Checks(spec, points)
            for k, t in patch_terms.items():
                values = tuple(ar.attempt(t, x) for x in points)
                if checks.witness(t, values):
                    del eligible[k], edits[k]
                else:
                    eligible[k] = values
            work.update(
                unlabelled_points=len(points),
                directed_points=len(locations) + len(fresh),
                additional_inputs=len(checks.extra),
                relation_pairs=len(checks.pairs),
                rejected_edits=len(patch_terms) - len(edits),
            )
    # A difference at a follow-up input is just as informative as one at a seed.
    signatures = dict(eligible)
    if checks.extra:
        for k, values in eligible.items():
            t = ar.parse(proposals[k], variables)
            signatures[k] = values + tuple(ar.attempt(t, x) for x in checks.extra)
    work.update(qualified_edits=len(edits), distinct_behaviors=len(set(signatures.values())))
    rec = dict(
        action="retry",
        proposal_status="review",
        assessments=results,
        work=work,
        scope="按批准样本、输出范围及增量条件核对。未标注输入只查运算、约束和分歧。有限样本不能担保整个区间。",
        next="依据具体反例另写一份独立表达式，并保留原稿。",
    )
    if not eligible:
        return rec
    probe = question(signatures, points + checks.extra)
    if probe:
        rec.update(
            action="clarify",
            question=probe,
            next="多种行为符合批准样本，请从原需求或独立参考取得此输入的期望值后再选。",
        )
        return rec
    key = next(iter(eligible))
    selected = proposals[key]
    term = ar.parse(selected, variables)
    need(
        not ar.check(term, rows)[1]
        and tuple(ar.attempt(term, r) for r in points) == eligible[key]
        and checks.witness(term, eligible[key]) is None,
        "回读不一致，暂停建议",
    )
    rec.update(
        source="repair" if key in edits else "submitted",
        selected_id=None if key in edits else key,
        edits=edits.get(key, []),
        proposal=selected,
        proposal_status="pass" if complete else "review",
        action="retain" if key == "initial" else "suggest",
        rechecked=True,
        next="给定定义域的批准样本已穷尽。"
        if complete
        else "已通过现有样本，请用独立的留出样本确认再采用。",
    )
    return rec
