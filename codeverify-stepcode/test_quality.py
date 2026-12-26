"""Quality mode must keep originals, respect independent evidence and stop on uncertainty."""

from copy import deepcopy
from itertools import product
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
import io
import os
import unittest

import portable as cv
from cv_checks import allocation, arithmetic, samples
from cv_checks.trace import fingerprint
from cv_checks.audit_core import canon


def example(kind):
    return deepcopy(samples.example("quality-" + kind)["input"])


def check(packet, *, rule=None, budget="standard", **opts):
    if rule is None:
        rule = {"quality": {"spec_sha256": fingerprint(packet["spec"]), "budget": budget}}
    with TemporaryDirectory() as folder:
        path = Path(folder) / "sample.json"
        data = canon(packet).encode()
        path.write_bytes(data)
        item = cv.run([str(path)], rule, **opts)
        assert path.read_bytes() == data
    return item


def detail(result):
    return result["items"][0]["details"]["enhancement"]


class Protocol(unittest.TestCase):
    def test_help_and_measurable_suggestions(self):
        for kind,excerpt in [("allocation","110 → 80"),("boundary","12933 → 12934"),
                             ("decisions","缺少 1，多出 1"),("expression","原稿 3/7，建议稿 7/7")]:
            r=check(example(kind))
            self.assertIn(excerpt,r["report"]["card"])
            self.assertIn("未写入",r["report"]["card"])
            self.assertNotIn("已修复",r["report"]["card"])
        state=detail(check(example("allocation")))["assessments"]["initial"]
        self.assertEqual(state["error_count"],1)
        missing=cv.run(["test.json"],reviewer="step-5")
        self.assertEqual(missing["status"],"unsupported")
        self.assertIn("independent",missing["summary"])

    def test_examples_and_caps(self):
        self.assertEqual(cv.capabilities()["quality"]["max_candidates"], 12)
        for key in samples.QUALITY:
            fixture = samples.example(key)
            r = check(fixture["input"], rule=fixture["rules"])
            q = detail(r)
            expected = "review" if key == "quality-boundary" else "pass"
            self.assertEqual(
                (r["status"], q["original_status"], q["proposal_status"]), ("fail", "fail", expected)
            )
            self.assertTrue(q["rechecked"] and q["original_sealed"])
            self.assertFalse(q["applied"])
            self.assertIn("未写入", r["report"]["card"])
            self.assertEqual(cv.assurance.brief(r)["items"][0]["enhancement"], q)
            self.assertEqual(r["report"]["choices"]["proposed"], 1)

    def test_cannot_change_approved_spec_or_draft(self):
        orig = samples.example("quality-allocation")
        for part in ("spec", "candidates"):
            packet = deepcopy(orig["input"])
            if part == "spec":
                packet[part]["description"] = "different"
            else:
                packet[part]["initial"]["cost"] = 444
            result = check(packet, rule=orig["rules"])
            self.assertEqual(result["status"], "fail")
            self.assertNotIn("enhancement", result["items"][0]["details"])

    def test_invalid_transport(self):
        q = example("allocation")
        self.assertEqual(check(q, budget="unlimited")["status"], "unsupported")
        self.assertEqual(check(q, rule={"quality": {}, "audit": {}})["status"], "unsupported")
        for value in (
            {},
            {"a": "b"},
            {"initial": 1, "hidden/other": {}},
            {"initial": 1, **{f"t{k}": {} for k in range(12)}},
        ):
            self.assertEqual(check(dict(q, candidates=value))["status"], "unsupported")
        with TemporaryDirectory() as folder:
            p = Path(folder) / "draft.json"
            p.write_text('{"spec":1,"spec":2,"candidates":{"initial":"1"}}')
            self.assertEqual(
                cv.run([str(p)], {"quality": {"spec_sha256": "0" * 64}})["status"], "unsupported"
            )

    def test_both_reviewers_keep_their_verdict_and_reproduce_real_conflicts(self):
        for reviewer in ("step-5", "deepseek-v4.1-flash", "unknown"):
            r = check(example("allocation"), independent="pass", reviewer=reviewer)
            self.assertEqual(r["independent"], "pass")
            self.assertEqual(r["supplemental"], "fail")
            self.assertEqual("secondary" in r, reviewer != "unknown")
            self.assertEqual(r["reviewer_source"], "self_reported")
            if reviewer != "unknown":
                self.assertEqual(r["secondary"]["method"], "snapshot")

    def test_project_includes_advice(self):
        start = Path.cwd()
        f = samples.example("quality-expression")
        with TemporaryDirectory(dir=Path.home() if os.name == "nt" else None) as d:
            try:
                os.chdir(d)
                Path("a.json").write_text(canon(f["input"]))
                plan = {
                    "files": {"calc": {"name": "a.json", "rules": f["rules"], "independent": "pass"}},
                    "groups": {"job": ["calc"]},
                    "reviewer": "deepseek-v4.1-flash",
                }
                r = cv.project(io.BytesIO(canon(plan).encode()))
            finally:
                os.chdir(start)
        self.assertEqual(r["status"], "fail", r.get("summary"))
        self.assertEqual(r["files"]["calc"]["audit"]["enhancement"]["action"], "suggest")
        self.assertEqual(r["report"]["choices"]["proposed"], 1)

    def test_thirty_domains_keep_good_initial(self):
        for key, expect, value in samples.examples():
            with self.subTest(key=key):
                pack = dict(
                    spec={"kind": "audit", "rule": {"domain": key, "expect": expect}},
                    candidates={"initial": value, "copy": deepcopy(value)},
                )
                q = detail(check(pack))
                self.assertEqual((q["action"], q["selected_id"]), ("retain", "initial"))
                self.assertEqual(q["proposal_sha256"], fingerprint(value))

    def test_unresolved_evidence_not_a_replacement(self):
        p = example("audit")
        p["candidates"]["second"] = {}
        row = detail(check(p))
        self.assertNotIn("selected_id", row)
        self.assertEqual(row["action"], "clarify")

    def test_confirmed_failure_survives_missing_evidence(self):
        x = samples.example("performance")
        data = x["input"]["samples"][:1]
        r = x["rules"]["audit"]
        # This fixture isolates latency and sample count. A one-point interval
        # would separately violate the duration constraint in the full example.
        del r["expect"]["min_duration_ms"]
        r["expect"].update(min_samples=10, max_ms=400, p95_ms=400)
        data[0].update(ms=500)
        manifest = {"slot": r}
        keys = {"audit_set": {"manifest_sha256": fingerprint(manifest), "independent": {"slot": "pass"}}}
        packet = {"manifest": manifest, "records": {"slot": {"samples": data}}}
        d = check(packet, rule=keys)["items"][0]["details"]
        self.assertEqual(d["verdicts"]["slot"]["basis"]["kind"], "contradiction")
        self.assertEqual(d["verdicts"]["slot"]["observations"][0]["state"], "fail")
        data[0].update(ms=15)
        d = check(packet, rule=keys)["items"][0]["details"]
        self.assertEqual(d["case_index"]["recheck"]["slot"]["basis"]["kind"], "open")
        self.assertEqual(d["verdicts"]["slot"]["basis"]["confirmed_failures"], 0)


class Arithmetic(unittest.TestCase):
    def test_finite_examples_and_repairs(self):
        x = example("expression")
        del x["candidates"]["second"]
        q = detail(check(x))
        self.assertEqual(q["proposal"], "ceildiv(n, 3)")
        self.assertEqual(q["source"], "repair")
        self.assertEqual(q["proposal_status"], "pass")
        self.assertEqual(q["assessments"]["initial"]["matched"], 3)
        q = detail(check(x, budget="check"))
        self.assertEqual(q["work"]["executed"], 0)
        self.assertNotIn("proposal", q)

    def test_host_statements_rejected(self):
        for expr in [
            "print(1)",
            "a(2)",
            "x.__class__",
            "open('file')",
            "0x1",
            "1_000",
            "True",
            "1/2",
            "1.0",
            "2**3",
            "n > 1",
            "(-1,0)",
            "a=b",
            "(n:=4)",
            "n if n else 2",
            "not n",
            "n if n>0>1 else 1",
            "1 if True else 0",
            "(lambda:1)()",
            "1<<1",
            "n[0]",
            "min(n)",
            "1000000000001",
            "1+" * 150 + "2",
        ]:
            with self.subTest(expr=expr):
                with self.assertRaises(ValueError):
                    arithmetic.parse(expr, {"n": (1, 7)})

    def test_rounding_signs_and_lazy_conditions(self):
        calc = lambda text: arithmetic.attempt(arithmetic.parse(text, {}), {})
        for n in range(-33, 34):
            self.assertEqual(calc(f"ceildiv({n},4)"), (n + 3) // 4)
            self.assertEqual(calc(f"rounddiv({n},4)"), (-1 if n < 0 else 1) * ((abs(n) + 2) // 4))
        self.assertEqual(calc("3 if 1==1 or 1//0 > 0 else 2//0"), 3)
        for invalid in ["1//0", "ceildiv(1,-2)", "1%0", "1000000000000*1000000000000"]:
            self.assertIsNone(calc(invalid))

    def test_hidden_boundary_questions_never_resolved_by_duplicate_votes(self):
        x = example("expression")
        x["spec"]["cases"] = x["spec"]["cases"][::3]
        x["candidates"]["repeat"] = "n//3"
        x["candidates"]["another"] = "(n + 0)//3"
        q = detail(check(x))
        self.assertEqual(q["action"], "clarify")
        self.assertEqual(q["work"]["distinct_behaviors"], 2)
        self.assertIsNone(q["question"]["expected"])
        self.assertNotIn("proposal", q)
        self.assertEqual(len(set(q["question"]["predictions"].values())), 2)
        z = q["question"]["input"]
        x["spec"]["cases"].append({"input": z, "output": (z["n"] + 2) // 3})
        q = detail(check(x))
        self.assertEqual(q["selected_id"], "second")
        self.assertEqual(q["proposal_status"], "review")

    def test_only_approved_labels_prove_all(self):
        q = example("expression")
        q["candidates"]["initial"] = q["candidates"]["second"]
        q["spec"]["cases"].pop()
        row = detail(check(q))
        self.assertEqual((row["original_status"], row["proposal_status"]), ("review", "review"))
        self.assertTrue(row["work"]["unlabelled_points"])
        self.assertEqual(row["action"], "retain")

    def test_probe_can_disprove_totality(self):
        x = example("expression")
        x["spec"]["cases"] = x["spec"]["cases"][1:]
        x["candidates"]["initial"] = "ceildiv(n,3)+0//n"
        row = detail(check(x))
        self.assertEqual(row["original_status"], "fail")
        self.assertEqual(row["assessments"]["initial"]["errors"][0]["input"], {"n": 0})

    def test_reject_conflicting_or_out_of_range_labels(self):
        for update in [
            dict(input={"n": 0}, output=2),
            dict(input={"n": -1}, output=0),
            dict(input={"n": 9}, output=True),
        ]:
            p = example("expression")
            p["spec"]["cases"].append(update)
            self.assertEqual(check(p)["status"], "unsupported")

    def test_preserve_passing_version(self):
        x = example("expression")
        x["candidates"]["initial"] = "(n+2)//3"
        r = check(x, independent="fail", reviewer="step-5")
        self.assertEqual(r["status"], "fail")
        q = detail(r)
        self.assertEqual(q["original_status"], "pass")
        self.assertEqual(q["selected_id"], "initial")
        self.assertEqual(q["work"]["executed"], 0)

    def test_probe_generation_order_and_range(self):
        spec = dict(
            kind="expression",
            variables={"a": [-100, 100], "b": [2, 200000]},
            constants=[11, 21],
            cases=[dict(input={"a": 0, "b": 15}, output=1)],
            probes=[dict(a=9, b=99)],
        )
        arithmetic.validate(spec)
        rows, all_inputs = arithmetic.probes(spec)
        self.assertEqual(rows[0], spec["probes"][0])
        self.assertFalse(all_inputs)
        self.assertEqual(len({canon(i) for i in rows}), 64)
        self.assertNotIn(spec["cases"][0]["input"], rows)
        self.assertTrue(all(-100 <= x["a"] <= 100 and 2 <= x["b"] <= 200000 for x in rows))
        self.assertEqual(
            rows,
            arithmetic.probes(dict(spec, variables=dict(reversed(list(spec["variables"].items())))))[0],
        )


class Planning(unittest.TestCase):
    def test_original_totals_and_feasibility(self):
        p = example("allocation")
        q = detail(check(p))
        self.assertEqual(q["cost_reduction"], 30)
        self.assertEqual(q["proposal"]["assignment"], {"A": "guest", "B": "house"})
        self.assertEqual(q["solver"]["usage"], {"crew": 1})
        p["candidates"]["initial"]["assignment"]["B"] = "house"
        q = detail(check(p))
        self.assertNotIn("cost_reduction", q)
        self.assertEqual(q["assessments"]["initial"]["error_count"], 2)
        self.assertEqual(q["proposal_status"], "pass")

    def test_check_mode_never_concludes_optimality(self):
        p = example("allocation")
        r = detail(check(p, budget="check"))
        self.assertEqual(r["solver"]["state"], "unchecked")
        self.assertEqual(r["proposal_status"], "review")
        p["candidates"]["low"] = {"assignment": {"A": "guest", "B": "house"}, "cost": 80}
        r = detail(check(p, budget="check"))
        self.assertEqual(r["original_status"], "fail")
        self.assertEqual(r["proposal_status"], "review")

    def test_lexicographic_ties_and_negative_cost(self):
        p = example("allocation")
        p["spec"]["jobs"]["A"].update(
            house=dict(cost=-30, penalty=0, use={"crew": 1}), guest=dict(cost=15, penalty=12, use={})
        )
        p["candidates"]["initial"]["cost"] = 40
        q = detail(check(p))
        self.assertEqual(q["action"], "retain")
        p["spec"]["jobs"]["A"]["guest"]["cost"] = 14
        q = detail(check(p))
        self.assertEqual(q["proposal"]["cost"], 39)
        self.assertEqual(q["proposal"]["penalty"], 12)
        p["spec"]["jobs"]["A"]["guest"]["cost"] = -80
        q = detail(check(p))
        self.assertEqual(q["proposal"]["cost"], -55)
        self.assertEqual(q["proposal"]["penalty"], 12)

    def test_exact_demand_and_incompatible_pairs(self):
        p = example("allocation")
        p["spec"].update(resources={"crew": [1, 1]}, exclude=[["A", "guest", "B", "house"]])
        r = detail(check(p))
        self.assertEqual(r["original_status"], "pass")
        self.assertEqual(r["proposal"]["cost"], 110)
        p["spec"]["exclude"].append(["A", "house", "B", "guest"])
        q = detail(check(p))
        self.assertEqual(q["solver"]["state"], "infeasible")
        self.assertEqual(q["proposal"], {"infeasible": True})
        p["candidates"]["initial"] = q["proposal"]
        self.assertEqual(detail(check(p))["action"], "retain")

    def test_joint_shortage_witness(self):
        p = example("allocation")
        jobs = {k: dict(a=dict(use={"a": 1}, cost=1), b=dict(use={"b": 1}, cost=2)) for k in "ABC"}
        p["spec"].update(resources={"a": [0, 1], "b": [0, 1]}, jobs=jobs)
        row = detail(check(p))
        self.assertEqual(
            row["solver"]["shortage"],
            {"resources": ["a", "b"], "required_bounds": [0, 2], "attainable_bounds": [3, 3], "gap": 1},
        )

    def test_no_unproved_impossibility(self):
        p = example("allocation")
        p["candidates"]["initial"] = {"infeasible": True}
        self.assertEqual(detail(check(p, budget="check"))["original_status"], "review")
        self.assertEqual(detail(check(p))["original_status"], "fail")

    def test_ill_formed_plan_claims(self):
        for row in [
            None,
            {},
            {"assignment": [], "cost": 1},
            {"infeasible": 1},
            {"assignment": {"A": "guest", "B": "house"}, "cost": True},
            {"assignment": {"A": "guest", "B": "house"}, "cost": 80, "note": "ok"},
            {"assignment": {"A": "guest", "B": []}, "cost": 80},
        ]:
            p = example("allocation")
            p["candidates"]["initial"] = row
            q = detail(check(p))
            self.assertEqual(q["original_status"], "fail")
            self.assertEqual(q["proposal_status"], "pass")

    def test_malformed_constraint_refused(self):
        for change in [
            {"resources": {"crew": [1, 0]}},
            {"resources": {"crew": [False, 1]}},
            {"resources": {}},
            {"exclude": [["A", "guest", "B", "no"]]},
            {"exclude": [["A", "guest", "A", "house"]]},
            {"exclude": [["A", "guest", "B", "house"], ["B", "house", "A", "guest"]]},
        ]:
            p = example("allocation")
            p["spec"].update(change)
            self.assertEqual(check(p)["status"], "unsupported")

    def test_small_cases_against_independent_exhaustion(self):
        gen = Random(740212)
        ncut = 0
        for trial in range(80):
            n = gen.randint(4, 7)
            s = dict(
                kind="allocation",
                resources={"x": [trial % 4, 5], "y": [5, 5], "z": [2, 8]},
                jobs={
                    str(i): {
                        code: dict(
                            cost=gen.randint(-4, 8),
                            penalty=gen.randrange(7),
                            use={k: gen.randrange(3) for k in "xyz"},
                        )
                        for code in "abc"
                    }
                    for i in range(n)
                },
                exclude=[["0", "a", "1", "a"]],
            )
            allocation.validate(s)

            def score(ch):
                if ch[:2] == ("a", "a"):
                    return None
                items = [s["jobs"][str(i)][v] for i, v in enumerate(ch)]
                for name, (lo, hi) in s["resources"].items():
                    if not lo <= sum(v["use"][name] for v in items) <= hi:
                        return None
                return sum(o["cost"] for o in items), sum(o["penalty"] for o in items)

            gold = min((v for ch in product("abc", repeat=n) if (v := score(ch)) is not None), default=None)
            full = allocation.solve(s)
            self.assertEqual(full["state"], "infeasible" if gold is None else "optimal")
            if gold:
                p = full["proposal"]
                self.assertEqual((p["cost"], p["penalty"]), gold)
                self.assertEqual(score(tuple(p["assignment"][str(k)] for k in range(n))), gold)
            short = allocation.solve(s, max_tests=0)
            if short["state"] == "incomplete":
                ncut += 1
                self.assertNotEqual(short.get("proposal"), {"infeasible": True})
        self.assertGreater(ncut, 0)


if __name__ == "__main__":
    unittest.main()
