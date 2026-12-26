"""Proof soundness tests, including differences that probes alone cannot resolve."""

from itertools import product
from random import Random
from unittest import TestCase

from test_quality import check, example
from cv_checks import arithmetic as ar, equivalence
from cv_checks.affine_bounds import Box, Split, sub


def compare(a, b, variables, budget=256, tests=()):
    return equivalence.check_pair(ar.parse(a, variables), ar.parse(b, variables), variables, tests, budget)


def random_term(r, depth):
    if depth == 0 or not r.randrange(5):
        return r.choice(("x", "y", r.randrange(-21, 22)))
    op = r.choice(["+", "-", "*", "*", "//", "%", "ceildiv", "rounddiv", "neg", "abs", "min", "max", "if"])
    x = random_term(r, depth - 1)
    if op in ("neg", "abs"):
        return (op, x)
    y = random_term(r, depth - 1)
    if op in ("//", "%", "ceildiv", "rounddiv") and r.randrange(5):
        y = r.randint(1, 9)
    if op == "if":
        cond = (r.choice(sorted(ar.COMPARE.values())), random_term(r, depth - 1), r.randrange(-5, 5))
        return op, cond, x, y
    return (op, x, y)


def verify_bounds(left, right, variables):
    keys = sorted(variables)
    samples = [
        dict(zip(keys, pt)) for pt in product(*(range(variables[k][0], variables[k][1] + 1) for k in keys))
    ]
    actual = [(ar.attempt(left, p), ar.attempt(right, p)) for p in samples]
    ctx = Box(variables)
    abstract = []
    for i, node in enumerate((left, right)):
        try:
            form = ctx.eval(node)
        except Split:
            abstract.append(None)
            continue
        a, b = ctx.bounds(form)
        assert all(x[i] is not None and a <= x[i] <= b for x in actual), (node, a, b, variables)
        abstract.append(form)
    if None not in abstract:
        a, b = ctx.bounds(sub(*abstract))
        assert all(a <= x - y <= b for x, y in actual), (left, right, a, b, variables)
    # Force branch proof, with no help from concrete probes or approved anchors.
    r = equivalence.check_pair(left, right, variables, (), 2 * len(samples))
    if r["status"] == "pass":
        assert all(x is not None and x == y for x, y in actual), (variables, left, right)
        assert r["proved_inputs"] == r["total_inputs"] == str(len(samples))
    if r["status"] == "review":
        assert any(x is None for x, y in actual), (left, right, variables, r)
    if r["status"] == "fail":
        (w,) = r["errors"]
        assert w["input"] in samples
        assert (w["expected"], w["actual"]) == actual[samples.index(w["input"])]
        assert w["expected"] is not None and w["expected"] != w["actual"]
    return r["status"]


class TranslationTests(TestCase):
    def test_single_shifted_offer(self):
        r = check(example("equivalence"))
        self.assertIn("18731", r["report"]["card"])
        self.assertIn("46780", r["report"]["card"])
        t = r["items"][0]["details"]["enhancement"]
        self.assertEqual(t["original_status"], "fail")
        self.assertEqual(t["proposal_status"], "pass")
        self.assertEqual(t["assessments"]["revised"]["proved_inputs"], "1000000000")
        self.assertGreater(t["assessments"]["revised"]["splits"], 0)
        self.assertEqual(t["selected_id"], "revised")
        self.assertFalse(t["applied"])

    def test_signed_rounding_on_large_domains(self):
        for d in range(1, 18):
            vars = {"n": [-(10**12), 10**12]}
            forms = [
                (f"ceildiv(n,{d})", f"(n+{d}-1)//{d}"),
                (f"n%{d}", f"n-{d}*(n//{d})"),
                (f"(n*{d}+1)//{d}", f"n+1//{d}"),
                (f"rounddiv(n,{d})", f"(n+{d // 2})//{d} if n>=0 else (n+{(d - 1) // 2})//{d}"),
            ]
            for a, b in forms:
                row = compare(a, b, vars)
                self.assertEqual(row["status"], "pass", (a, b, row))
        self.assertEqual(compare("rounddiv(n,2)", "(n+1)//2", vars)["status"], "fail")

    def test_missing_samples_never_used_as_truth(self):
        packet = example("equivalence")
        packet["spec"]["cases"][0]["output"] += 1
        r = check(packet)
        rec = r["items"][0]["details"]["enhancement"]
        self.assertEqual((r["status"], rec["proposal_status"]), ("review", "review"))
        self.assertNotIn("proposal", rec)
        self.assertEqual(rec["assessments"]["initial"]["errors"][0]["kind"], "reference_conflict")

    def test_undefined_reference_and_intermediate_overflow(self):
        domain = {"x": [-(10**12), 10**12]}
        for a, b in [("x//x", "x//x"), ("x*x-x*x", "0"), ("0*(x*x)", "0"), ("x%0", "0")]:
            self.assertEqual(compare(a, b, domain)["status"], "review")
        result = compare("0", "x*x-x*x", domain)
        self.assertEqual(result["status"], "fail")
        self.assertEqual(result["errors"][0]["kind"], "undefined_candidate")

    def test_guarded_arithmetic_and_boolean_short_circuit(self):
        cases = [
            ("0 if x<=0 else x//x", "0 if x<1 else 1", {"x": [-4, 4]}),
            ("1 if x<=0 or 0//x==0 else 0", "1", {"x": [-15, 21]}),
            ("0 if x>0 and 1//x<0 else 1", "1", {"x": [-12, 12]}),
            ("min(max(x,1),10)", "10 if x>10 else 1 if x<1 else x", {"x": [-(10**9), 10**9]}),
            ("abs(x)", "-x if x < 0 else x", {"x": [-(10**10), 10**10]}),
            ("x*y-y*x", "0", {"x": [-(10**5), 98330], "y": [-918, 1299]}),
            ("0 if not (x != 428) else 2", "2 if x!=428 else 0", {"x": [0, 10**11]}),
        ]
        for a, b, domain in cases:
            self.assertEqual(compare(a, b, domain)["status"], "pass", (a, b))

    def test_exhausted_never_passes(self):
        a = "1 if x*y>=27079 else 0"
        dom = {"x": [-60000, 1222333], "y": [-552, 5567]}
        r = compare(a, a, dom, 1)
        self.assertEqual(r["status"], "review")
        self.assertTrue(r["exhausted"])
        self.assertGreater(r["open_boxes"], 0)
        self.assertLess(int(r["proved_inputs"]), int(r["total_inputs"]))

    def test_binding_and_syntax(self):
        q = example("equivalence")
        q["candidates"] = {"initial": "qty.real"}
        self.assertEqual(check(q)["status"], "fail")
        q["spec"]["reference"] = "3.14"
        self.assertEqual(check(q)["status"], "unsupported")

    def test_counterexample_between_sparse_samples(self):
        a = "0"
        b = "1 if x==229813 and y==-27403 else 0"
        domain = {"x": [-(10**10), 10**10], "y": [-(10**8), 10**8]}
        r = compare(a, b, domain)
        self.assertEqual(r["status"], "fail")
        self.assertEqual(r["errors"][0]["input"], {"x": 229813, "y": -27403})

    def test_exhaustive_domains(self):
        r = Random(754321)
        for i in range(330):
            a = random_term(r, 4)
            b = r.choice((a, ("+", a, 0), random_term(r, 4), 0))
            verify_bounds(a, b, {"x": [-3, 3], "y": [-2, 2]})
