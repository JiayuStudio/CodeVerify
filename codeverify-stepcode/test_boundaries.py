"""Directed probes carry executable witnesses. Unlabelled data never promote a draft."""

from copy import deepcopy
from random import Random
from unittest import TestCase
from cv_checks import arithmetic as ar, boundaries, search
from test_quality import check, example


def basic(rule, hi=10**8):
    return dict(
        kind="expression",
        variables={"x": [0, hi]},
        cases=[dict(input={"x": x}, output=rule(x)) for x in [0, 1, 19]],
    )


def inspect(spec, text, **extra):
    return search.compare(spec, dict(initial=text, **extra), "deep")


class Directed(TestCase):
    def test_joint_conditions_before_unrelated_rounding(self):
        expr = (
            "21*x+ceildiv(8*x+5*z,245)*4+min(65000,max(0,x-1050))*4"
            "-(300 if z>=1720 and z<=1721 and 35*x+9*z>=38517771 else 0)"
        )
        spec = dict(
            kind="expression",
            variables={"x": [0, 2000000], "z": [0, 5021]},
            cases=[dict(input={"x": 0, "z": 0}, output=0)],
            relations={"x": dict(step=9, min_change=0)},
        )
        for budget in ("standard", "deep"):
            row = search.compare(spec, {"initial": expr}, budget)["assessments"]["initial"]
            self.assertEqual(row["status"], "fail")
            w = row["errors"][0]
            self.assertIn(w["input"]["z"], (1720, 1721))
            self.assertEqual(w["input"]["z"], w["other_input"]["z"])
            self.assertEqual(w["other_input"]["x"] - w["input"]["x"], 9)
            self.assertLess(w["actual_change"], 0)

    def test_conjunction_and_rounding_band_witnesses(self):
        s = dict(
            kind="expression",
            variables={"x": [0, 2000000], "zone": [0, 4000]},
            cases=[dict(input={"x": 3, "zone": 2}, output=1)],
            output_range=[1, 10],
        )
        for condition in (
            "(3*x+7)//11==75683",
            "ceildiv(3*x+7,11)==75683",
            "rounddiv(3*x+7,11)==75683",
            "abs(5*x-1234551)<=2",
            "max(0,x-450000)==23471",
        ):
            term = "0 if zone==3289 and " + condition + " else 1"
            r = inspect(s, term, alt="1")
            w = r["assessments"]["initial"]["errors"][0]
            self.assertEqual(w["input"]["zone"], 3289)
            self.assertEqual(ar.attempt(ar.parse(term, s["variables"]), w["input"]), 0)

    def test_interior_price_drop(self):
        p = example("boundary")
        original = deepcopy(p)
        r = check(p)
        q = r["items"][0]["details"]["enhancement"]
        self.assertEqual((r["status"], q["proposal_status"]), ("fail", "review"))
        self.assertEqual(p, original)
        t = q["assessments"]["initial"]
        self.assertEqual(t["matched"], 3)
        w = t["errors"][0]
        self.assertEqual(w["input"], {"qty": 12933})
        self.assertEqual(w["other_input"], {"qty": 12934})
        self.assertEqual(w["actual_change"], -38772)
        self.assertEqual(q["selected_id"], "second")
        self.assertGreater(q["work"]["relation_pairs"], 0)

    def test_no_unapproved_constraint_is_inferred(self):
        p = example("boundary")
        del p["spec"]["relations"]
        q = check(p)["items"][0]["details"]["enhancement"]
        self.assertEqual(q["original_status"], "review")
        self.assertEqual(q["action"], "clarify")
        self.assertIsNone(q["question"]["expected"])

    def test_isolated_interior_difference(self):
        s = basic(lambda x: 7)
        q = inspect(s, "7", alt="13 if (3*x+7)==6296314 else 7")
        self.assertEqual(q["question"]["input"], {"x": 2098769})
        self.assertEqual(q["question"]["source"], "unlabelled")
        self.assertEqual(q["action"], "clarify")

    def test_second_variable_projection(self):
        s = dict(
            kind="expression",
            variables={"x": [0, 100], "y": [1, 900000]},
            cases=[{"input": {"x": 0, "y": 1}, "output": 9}],
        )
        q = inspect(s, "9", alt="0 if (x+2*y)==1560000 else 9")
        p = q["question"]["input"]
        self.assertEqual(p["x"] + 2 * p["y"], 1560000)
        self.assertTrue(1 <= p["y"] <= 900000)

    def test_modular_guard_and_divisor_pole(self):
        s = basic(lambda x: 0)
        q = inspect(s, "0", alt="1 if x % 71993 == 13313 else 0")
        self.assertEqual(q["question"]["input"]["x"] % 71993, 13313)
        q = inspect(s, "0 // abs(x-1234579)", alt="0")
        f = q["assessments"]["initial"]["errors"][0]
        self.assertEqual((f["input"]["x"], f["actual"]), (1234579, None))

    def test_upper_step_and_output_range(self):
        s = basic(lambda x: x)
        s["relations"] = {"x": {"step": 2, "max_change": 2}}
        q = inspect(s, "x+1 if x>=793079 else x", alt="x")
        self.assertEqual(q["assessments"]["initial"]["errors"][0]["actual_change"], 3)
        del s["relations"]
        s["output_range"] = [0, 100000000]
        q = inspect(s, "-1 if x==9324979 else x", alt="x")
        self.assertEqual(q["assessments"]["initial"]["errors"][0]["rule"], "output_range")

    def test_approved_examples_have_priority(self):
        s = basic(lambda x: x)
        for opt in (
            dict(relations={"x": {"step": 1, "min_change": 2}}),
            dict(output_range=[1, 10]),
            dict(relations={"x": {"step": 0, "min_change": 0}}),
            dict(relations={"x": {"step": 1}}),
            dict(relations={"x": {"step": 1, "min_change": 5, "max_change": 4}}),
            dict(relations={"other": {"step": 1, "max_change": 2}}),
            dict(relations={"x": {"step": True, "min_change": 0}}),
        ):
            with self.assertRaises(ValueError):
                inspect({**s, **opt}, "x")

    def test_proposal_never_promoted_by_satisfying_a_property(self):
        s = basic(lambda x: x, hi=22)
        s["relations"] = {"x": {"step": 1, "min_change": 1, "max_change": 1}}
        q = inspect(s, "x")
        self.assertEqual(q["proposal_status"], "review")
        self.assertFalse(q["work"]["exhaustive"])

    def test_signed_coefficients_replay(self):
        rng = Random(11579)
        s = basic(lambda x: 3)
        for _ in range(80):
            x = rng.randrange(7300, 99999999)
            n = rng.randint(1, 9127)
            c = rng.randint(3, 970)
            text = f"-1 if {n * x + c} - {n}*x == {c} else 3"
            q = inspect({**s, "output_range": [0, 12]}, text, alt="3")
            w = q["assessments"]["initial"]["errors"][0]
            self.assertEqual(w["input"], {"x": x})
            self.assertEqual(ar.attempt(ar.parse(text, ["x"]), w["input"]), -1)

    def test_repeatable_finite_budget(self):
        s = basic(lambda x: x)
        terms = [ar.parse("max(1,x-1379)", ["x"]), ar.parse("x*2//7", ["x"])]
        first = boundaries.directed(s, terms, [], 8)
        self.assertLessEqual(len(first), 8)
        self.assertEqual(first, boundaries.directed(s, terms, [], 8))
        self.assertEqual(len(first), len({o["x"] for o in first}))
        self.assertEqual(boundaries.directed(s, terms, [], 0), [])
