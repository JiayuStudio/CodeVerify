"""Regression tests for evidence-preserving summaries and offline timelines."""

import io
import json
import os
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

import portable as cv
from cv_checks import report, timeline


class Reports(unittest.TestCase):
    def test_list_delta_retains_identity_and_private_values(self):
        rules = dict(requirements=dict(source={"M":"编号和重数"},
                                      checks={"M":dict(op="unordered", value=["A","B"])}))
        def run(items):
            self.file.write_text(json.dumps(items))
            return cv.run([self.file.name], rules, history=self.history)
        first = run(["A","private data"])
        self.assertIn("清单缺1项，多1项", first["report"]["card"])
        self.assertNotIn("private data", json.dumps(first))
        self.assertEqual(cv.assurance.brief(first)["items"][0]["issues"][0]["list_difference"]["missing_positions"], [2])
        fixed = run(["B","A"])
        self.assertEqual(fixed["report"]["changes"]["fixed"], 1)
        self.assertEqual(run(["B","A"])["report"]["changes"]["fixed"], 0)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=Path.home() if os.name == "nt" else None)
        self.addCleanup(tmp.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(tmp.name)
        self.file = Path("round.json")
        self.history = report.History()
        sample = cv.samples.example("game")
        self.data = sample["input"]
        self.rules = sample["rules"]

    def probe(self, save=6, first=8, **opts):
        x = deepcopy(self.data)
        if save is None:
            del x["save"]
        else:
            x["save"] = save
        x["events"][0]["balance"] = first
        contents = json.dumps(x).encode()
        self.file.write_bytes(contents)
        r = cv.run([str(self.file)], self.rules, history=self.history, **opts)
        self.assertEqual(self.file.read_bytes(), contents)
        return r

    def test_large_reports_keep_late_findings_without_history(self):
        def make(states):
            rows = [dict(check="校验 " + str(i), status=v) for i, v in enumerate(states)]
            item = dict(name=self.file.name, status="fail" if "fail" in states else "review",
                        details=dict(domain="game", records=rows))
            return report.attach(dict(items=[item], rules=self.rules, status=item["status"]),
                                 paths=[self.file], history=self.history)["report"]

        edge = make(["pass"] * (report.MAX_ROWS - 1) + ["fail"])
        self.assertIsNotNone(edge["snapshot"])
        self.assertEqual(edge["changes"]["failed"], 1)
        late = make(["pass"] * report.MAX_ROWS + ["fail", "review"])
        self.assertEqual((late["comparison"], late["snapshot"]), ("large", None))
        self.assertEqual((late["changes"]["failed"], late["changes"]["pending"]), (1, 1))
        self.assertIn("校验 2048", late["card"])
        self.assertIn("校验 2049", late["card"])
        many = make(["fail"] * 4000 + ["review"] * 7)
        self.assertEqual((many["changes"]["failed"], many["changes"]["pending"]), (4000, 7))
        self.assertLessEqual(len(many["events"]), 6)
        self.assertIn("另有 4004 项", many["card"])
        self.assertIn("校验 4000", many["card"])
        self.assertEqual(make(["review"])["comparison"], "first")

    def test_recovered_controls_and_subtitles_keep_their_identity(self):
        def check(kind, field, empty, present):
            demo = cv.samples.example(kind)
            intact = demo["input"]
            if kind == "database":
                approved = demo["rules"]["audit"]["expect"]
                approved[field] = True
                intact[field] = (deepcopy(intact["tables"]) if field == "retry" else
                                 {k: v["before"] for k, v in approved["tables"].items()})
            first = deepcopy(intact)
            if empty is None:
                del first[field]
            else:
                first[field] = empty
            history = report.History()
            def call(x):
                self.file.write_text(json.dumps(x))
                return cv.run([self.file.name], demo["rules"], history=history)["report"]
            self.assertEqual(call(first)["status"], "review" if empty is None else "fail")
            fixed = call(intact)
            self.assertEqual(fixed["changes"][present], 1)
            self.assertEqual(fixed["warnings"], [])
            self.assertFalse(call(intact)["events"])
        check("ui", "nodes", {}, "fixed")
        check("media", "subtitles", [], "fixed")
        check("media", "subtitles", None, "confirmed")
        for phase in ("retry", "rollback"):
            check("database", phase, None, "confirmed")

    def test_fix_with_simultaneous_regression(self):
        a = self.probe(5)["report"]
        self.assertEqual((a["round"], a["comparison"], a["changes"]["fixed"]), (1, "first", 0))
        b = self.probe(first=7)["report"]
        self.assertEqual((b["counts"]["passed"], b["previous_passed"]), (7, 7))
        self.assertEqual((b["changes"]["fixed"], b["changes"]["new"]), (1, 1))
        for phrase in ("读档结果", "5 → 6", "新增问题", "第1步重放余额"):
            self.assertIn(phrase, b["card"])
        c = self.probe()["report"]
        self.assertEqual(c["changes"]["fixed"], 1)
        d = self.probe()["report"]
        self.assertEqual((d["comparison"], d["changes"]["fixed"]), ("same", 0))
        self.assertNotIn("已修复", d["card"])
        self.assertEqual(list(Path.cwd().iterdir()), [self.file.absolute()])

    def test_retry_timings_tracked_per_request(self):
        case = cv.samples.example("api")
        case["rules"]["audit"]["expect"]["max_ms"] = 500
        def call(*times):
            for row, t in zip(case["input"]["requests"], times):
                if t is None:
                    row.pop("ms")
                else:
                    row["ms"] = t
            self.file.write_text(json.dumps(case["input"]))
            return cv.run([str(self.file)], case["rules"], history=self.history)["report"]

        call(110, 633)
        changed = call(630, 480)
        self.assertEqual((changed["changes"]["fixed"], changed["changes"]["new"]), (1, 1))
        self.assertIn("第2次请求耗时 ms", changed["card"])
        self.assertIn("633 → 480", changed["card"])
        self.assertIn("第1次请求耗时 ms", changed["card"])
        self.assertEqual(call(None, 480)["changes"]["fixed"], 0)
        self.assertEqual(call(320, 480)["changes"]["confirmed"], 1)

    def test_missing_proof_is_not_a_fix(self):
        self.probe(4)
        self.assertEqual(self.probe(None)["status"], "review")
        r = self.probe()["report"]
        self.assertEqual((r["changes"]["fixed"], r["changes"]["confirmed"]), (0, 1))
        self.assertIn("已核实", r["card"])
        self.assertNotIn("已修复", r["card"])

    def test_other_files_changed_rules_and_bad_receipts(self):
        a = self.probe(4)
        self.file = Path("elsewhere.json")
        b = self.probe(previous=a)["report"]
        self.assertEqual((b["round"], b["comparison"]), (1, "changed"))
        self.file = Path("round.json")
        self.rules["audit"]["expect"]["cap"] += 1
        self.assertEqual(self.probe()["report"]["comparison"], "changed")
        for value in ("bad", {}, [1], dict(snapshot=None), {"report": {"round": 9}}):
            out = self.probe(previous=value)
            self.assertEqual((out["status"], out["report"]["comparison"]), ("pass", "invalid"))
        corrupt = self.probe(5)
        corrupt["report"]["snapshot"]["round"] = 12
        self.assertEqual(self.probe(previous=corrupt)["report"]["comparison"], "invalid")

    def test_explicit_and_brief(self):
        a = cv.assurance.brief(self.probe(4))
        wire = io.BytesIO(json.dumps(a).encode() + b"\nnext\n")
        self.history = report.History()
        b = self.probe(previous=report.read_previous(wire))
        self.assertEqual(wire.read(), b"next\n")
        self.assertEqual(b["report"]["source"], "provided")
        self.assertEqual(b["report"]["changes"]["fixed"], 1)
        self.assertEqual(cv.assurance.brief(b)["report"], b["report"])
        self.assertNotIn(str(Path.cwd()), json.dumps(b["report"]))

    def test_conflict_does_not_override_initial_verdict(self):
        self.probe(5, reviewer="step-5", independent="pass")
        b = self.probe(reviewer="step-5", independent="fail")
        self.assertEqual((b["independent"], b["supplemental"], b["status"]), ("fail", "pass", "fail"))
        self.assertIn("原判未通过", b["report"]["card"])
        self.assertEqual(b["report"]["changes"]["fixed"], 0)

    def test_history_isolation_and_partial_inspection(self):
        r = self.probe(3)["report"]
        r["snapshot"]["rows"].clear()
        self.assertEqual(self.probe()["report"]["changes"]["fixed"], 1)
        self.history = report.History()
        self.assertEqual(self.probe()["report"]["round"], 1)
        for size in (23, 20):
            f = Path("stand.stl")
            cv.write_box(f, (40, 30, size))
            out = cv.run([str(f)], cv.BOX_RULES, history=self.history)
        self.assertEqual(out["status"], "review")
        self.assertIn("外观和实际装配", out["report"]["card"])
        self.assertIn("已修复", out["report"]["card"])
        self.assertEqual(out["report"]["counts"]["pending"], 1)

    def test_project_groups_and_missing(self):
        plan = dict(files={"A": dict(name=self.file.name, rules=self.rules)}, groups={"Delivery": ["A"]})

        def run():
            return cv.project(io.BytesIO(json.dumps(plan).encode()), history=self.history)

        self.file.write_text(json.dumps(dict(self.data, save=5)))
        self.assertEqual(run()["status"], "fail")
        self.file.write_text(json.dumps(self.data))
        b = run()
        self.assertEqual(b["report"]["changes"]["fixed"], 1)
        self.assertIn("A / 读档结果", b["report"]["card"])
        self.assertIn("分组通过 1/1", b["report"]["card"])
        self.file.unlink()
        self.assertEqual(run()["report"]["status"], "unsupported")

    def test_timeline_escaping_and_omissions(self):
        a, b, c = self.probe(5), self.probe(first=7), self.probe()

        def html(*parts):
            return timeline.timeline(io.BytesIO(b"\n".join(json.dumps(p).encode() for p in parts)))

        out = html(a, b, c)
        self.assertIn("7/8 → 8/8", out)
        self.assertEqual(out.count("<details"), 3)
        self.assertNotIn("artifact_sha256", out)
        for bad in ((c, a), (a, c), (a, a), ()):
            with self.assertRaises(ValueError):
                html(*bad)
        a["report"]["title"] = "<script>bad()</script>"
        with self.assertRaises(ValueError):
            html(a)
        a["report"]["receipt"] = report.digest({k: v for k, v in a["report"].items() if k != "receipt"})
        self.assertNotIn("<script>", html(a))
        self.assertIn("&lt;script&gt;", html(a))

    def test_legacy_and_unauthorized(self):
        f = Path("copy.txt")
        for text in ("199", "99"):
            f.write_text(text)
            b = cv.run([str(f)], {"copy": {"numbers": ["99"]}}, history=self.history)
        self.assertIn("数字清单", b["report"]["card"])
        invalid = cv.run([], self.rules)
        self.assertEqual(invalid["report"]["status"], "unsupported")
        self.assertNotIn("已修复", invalid["report"]["card"])

    def test_sensitive_free_text_is_not_repeated(self):
        template = cv.samples.example("flow")
        data = template["input"]
        data["reopened"]["name"] = "private_business_value"
        self.file.write_text(json.dumps(data))
        out = cv.run([self.file.name], template["rules"])
        self.assertIn("private_business_value", json.dumps(out["items"]))
        self.assertNotIn("private_business_value", json.dumps(out["report"]))


if __name__ == "__main__":
    unittest.main()
