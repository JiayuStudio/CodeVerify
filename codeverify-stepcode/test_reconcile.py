"""Exercise reconciliation via public entry points. Only synthetic data is used."""
import io
import json
import os
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

import portable as cv
from cv_checks import reconcile
from cv_checks.audit_core import sha, canon


def example():
    source = [dict(sale="A", line=2, cents=705, refunded=False),
              dict(sale="A", line=3, cents=-42, refunded=True),
              dict(sale="B", line=2, cents=705, refunded=False)]
    target = [{"order": r["sale"], "seq": r["line"], "net": r["cents"],
               "refund": r["refunded"]} for r in reversed(source)]
    return {"reconcile": dict(keys={"sale": "order", "line": "seq"},
                              fields={"cents": "net", "refunded": "refund"}, expect=source)}, target


class Reconcile(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=Path.home() if os.name == "nt" else None)
        self.addCleanup(tmp.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(tmp.name)
        self.path = Path("ledger.json")
        self.rules, self.rows = example()
        self.rule = self.rules["reconcile"]

    def check(self, data, state, **options):
        contents = json.dumps(data).encode()
        self.path.write_bytes(contents)
        original = deepcopy(self.rules)
        result = cv.run([self.path.name], self.rules, **options)
        self.assertEqual(result["status"], state, result["summary"])
        self.assertEqual(self.path.read_bytes(), contents)
        self.assertEqual(self.rules, original)
        return result

    def test_mapping_and_probes(self):
        self.rows[0]["comment"] = "not compared"
        r = self.check(self.rows, "pass")
        d = r["items"][0]["details"]
        self.assertEqual((d["mutations"]["generated"], d["mutations"]["caught"]), (5, 5))
        self.assertEqual(d["target_rows"], 3)
        self.assertNotIn("not compared", json.dumps(r))
        self.assertIn("明细对账", r["report"]["card"])

    def test_balanced_mutant_preserves_keys_and_sum(self):
        for fields in ({"refunded": "refund", "cents": "net"}, {"cents": "net", "refunded": "refund"}):
            self.rule["fields"] = fields
            rows = deepcopy(self.rows)
            altered, field, lines = reconcile.balanced_edit(rows, fields)
            self.assertEqual(field, "net")
            self.assertEqual(lines, [1, 2])
            self.assertEqual(sum(x[field] for x in rows), sum(x[field] for x in altered))
            self.assertEqual(rows, self.rows)
            self.assertEqual([(x["order"], x["seq"]) for x in rows], [(x["order"], x["seq"]) for x in altered])
            cases = self.check(rows, "pass")["items"][0]["details"]["mutations"]["cases"]
            pair, = [x for x in cases if x.get("target_rows")]
            self.assertEqual((pair["field"], pair["detected_by"]), ("net", ["逐列差异"]))
            self.assertTrue(all("before" not in x and "after" not in x for x in cases))
        self.assertIsNone(reconcile.balanced_edit(self.rows, {"refunded": "refund"}))
        self.assertIsNone(reconcile.balanced_edit(self.rows[:1], fields))

    def test_each_probe_matches_a_full_fresh_evaluation(self):
        from unittest.mock import patch
        original = reconcile.Report.challenge
        edits = []

        def intercept(report, data, evaluate, **options):
            def evaluate_and_capture(trial, packet):
                edits.append(deepcopy(packet["rows"]))
                return evaluate(trial, packet)
            return original(report, data, evaluate_and_capture, **options)

        del self.rule["expect"]
        for n in (1, 2, 31, 257):
            base = [dict(sale="A", line=i, cents=i - 13, refunded=i % 3 == 0) for i in range(n)]
            self.rule["expect_sha256"] = sha(canon(base).encode())
            rows = [dict(order="A", seq=i, net=i - 13, refund=i % 3 == 0) for i in reversed(range(n))]
            edits.clear()
            with patch.object(reconcile.Report, "challenge", intercept):
                result = self.check(dict(baseline=base, observed=rows), "pass")
            cases = result["items"][0]["details"]["mutations"]["cases"]
            self.assertEqual(len(edits), 3 if n == 1 else 5)
            self.assertEqual(len(edits), len(cases))
            for mutated, probe in zip(edits, cases):
                fresh = self.check(dict(baseline=base, observed=mutated), "fail")["items"][0]["details"]
                self.assertEqual(probe["detected_by"], [r["check"] for r in fresh["records"] if r["status"] == "fail"])
            self.check(dict(baseline=base, observed=rows), "pass")

    def test_mapping_approval_is_independent_of_the_baseline(self):
        base = self.rule.pop("expect")
        self.rule["expect_sha256"] = sha(canon(base).encode())
        for row in self.rows:
            row["plannedCents"] = row["actualCents"] = row.pop("net")
        self.rows[1]["actualCents"] += 1
        self.rows[2]["actualCents"] -= 1
        self.rule["fields"]["cents"] = "actualCents"
        packet = {"baseline": base, "observed": self.rows}
        approved = reconcile.mapping_digest(self.rule)
        self.check(packet, "fail")
        self.rule["fields"]["cents"] = "plannedCents"
        r = self.check(packet, "review")
        self.assertEqual(r["items"][0]["details"]["pending_columns"], [{"field":"plannedCents","target_row":1}])
        short = cv.assurance.brief(r)["items"][0]
        self.assertEqual(short["pending_columns"], [{"field":"plannedCents","target_row":1}])
        self.assertFalse(short["mapping_checked"])
        self.assertIn("plannedCents", short["issues"][0]["next"])
        self.rule["mapping_sha256"] = approved
        self.check(packet, "review")
        self.rule["mapping_sha256"] = reconcile.mapping_digest(self.rule)
        self.assertTrue(self.check(packet, "pass")["items"][0]["details"]["mapping_checked"])
        self.rule["mapping_sha256"] = approved
        self.rule["fields"]["cents"] = "actualCents"
        self.rule["fields"] = dict(reversed(self.rule["fields"].items()))
        self.check(packet, "fail")
        self.rule["keys"]["sale"] = "other"
        self.check(packet, "review")
        self.rule["mapping_sha256"] = "bad"
        self.check(packet, "unsupported")

    def test_pending_plan_cannot_hide_a_known_mismatch(self):
        self.rule["fields"]["cents"] = "计划金额"
        for r in self.rows:
            r["计划金额"] = r["实收金额"] = r.pop("net")
        self.rows[-1]["计划金额"] += 1
        self.check(self.rows, "review")
        self.rows[1]["refund"] = not self.rows[1]["refund"]
        out = self.check(self.rows, "fail", independent="pass", reviewer="step-5")
        self.assertEqual(out["secondary"]["status"], "fail")
        self.assertEqual(out["items"][0]["details"]["differences"]["changed"], 1)
        self.rows[1]["refund"] = not self.rows[1]["refund"]
        self.check(self.rows[:-1], "fail")
        for row in self.rows:
            row["实收件数"] = row.pop("实收金额")
        self.check(self.rows, "fail")

    def test_decimal_metadata_does_not_mask_a_wrong_amount(self):
        self.rows[0]["comment"] = {"rate": 0.75, "private": "omitted"}
        passed = self.check(self.rows, "pass")
        self.assertNotIn("omitted", json.dumps(passed))
        self.rows[1]["net"] += 1
        self.rows[2]["net"] -= 1
        self.check(self.rows, "fail")
        base = self.rule.pop("expect")
        self.rule["expect_sha256"] = sha(canon(base).encode())
        packet = dict(baseline=base, observed=self.rows)
        self.check(packet, "fail")
        self.rows[1]["net"] = 0.5
        self.check(packet, "unsupported")
        self.rows[1]["net"] = 0
        base[0]["note"] = 0.5
        self.check(packet, "unsupported")

    def test_changed_total_unchanged(self):
        self.rows[1]["net"] -= 1
        self.rows[2]["net"] += 1
        r = self.check(self.rows, "fail", independent="pass", reviewer="step-5")
        self.assertEqual(r["secondary"]["method"], "sorted_projection")
        self.assertEqual(r["secondary"]["status"], "fail")
        compact = cv.assurance.brief(r)
        self.assertEqual(compact["items"][0]["differences"]["changed"], 2)
        self.assertEqual(compact["items"][0]["locations"][0]["target_row"], 2)

    def test_same_amount_wrong_id_and_fixed(self):
        history = cv.report.History()
        altered = [self.rows[0], self.rows[1], self.rows[0]]
        r = self.check(altered, "fail", history=history)
        d = r["items"][0]["details"]["differences"]
        self.assertEqual((d["duplicate"], d["missing"]), (1, 1))
        self.assertEqual(self.check(self.rows, "pass", history=history)["report"]["changes"]["fixed"], 2)
        self.assertEqual(self.check(self.rows, "pass", history=history)["report"]["changes"]["fixed"], 0)

    def test_reordered_duplicate_does_not_report_fix(self):
        history = cv.report.History()
        altered = [dict(self.rows[0], net=706), *self.rows]
        results = [self.check(rows, "fail", history=history)
                   for rows in (altered, list(reversed(altered)))]
        for r in results:
            d = r["items"][0]["details"]["differences"]
            self.assertEqual((d["duplicate"], d["changed"]), (1, 1))
            self.assertEqual(r["report"]["changes"]["fixed"], 0)

    def test_removal_cannot_repair_amount(self):
        history = cv.report.History()
        altered = [dict(self.rows[0], net=706), *self.rows[1:]]
        self.check(altered, "fail", history=history)
        deleted = self.check(self.rows[1:], "fail", history=history)
        self.assertEqual(deleted["report"]["changes"]["fixed"], 0)
        self.assertIn("待", deleted["report"]["card"])

    def test_order_types_and_null(self):
        for change in ({"refund": 0}, {"order": None}, {"seq": "2"}, {"net": "705"},
                       {"order": "a"}, {"seq": True}, {"order": []}):
            with self.subTest(change=change):
                test = deepcopy(self.rows)
                test[0].update(change)
                self.check(test, "fail")
        self.rule["expect"][2]["cents"] = self.rows[0]["net"] = None
        self.check(self.rows, "pass")
        del self.rows[0]["net"]
        self.check(self.rows, "fail")
        self.check([], "fail")

    def test_approved_key_ambiguity(self):
        self.rule["expect"].append(self.rule["expect"][0])
        self.check(self.rows, "review")
        self.rule["expect"].pop()
        del self.rule["expect"][1]["refunded"]
        self.check(self.rows, "review")

    def test_pinned_evidence(self):
        source = self.rule.pop("expect")
        self.rule["expect_sha256"] = sha(canon(source).encode())
        packet = dict(baseline=source, observed=self.rows)
        self.check(packet, "pass")
        self.check(dict(baseline=source), "review")
        self.check(dict(observed=self.rows), "review")
        packet["observed"] = []
        self.check(packet, "fail")
        source[0]["line"] = 90
        self.check(packet, "review")

    def test_restoring_readback_is_confirmation_not_repair(self):
        history = cv.report.History()
        base = self.rule.pop("expect")
        self.rule["expect_sha256"] = sha(canon(base).encode())
        self.check(dict(baseline=base), "review", history=history)
        r = self.check(dict(baseline=base, observed=self.rows), "pass", history=history)
        self.assertEqual(r["report"]["changes"]["fixed"], 0)
        self.assertEqual(r["report"]["changes"]["confirmed"], 1)

    def test_invalid_rules(self):
        for override in ({"fields": {}}, {"keys": {"a": "net"}}, {"keys": {"cents": "order"}},
                         {"keys": {"line": "order", "sale": "order"}}, {"unused": 1},
                         {"expect_sha256": "0" * 64}):
            self.rules = {"reconcile": {**self.rule, **override}}
            self.check(self.rows, "unsupported")

    def test_project_and_conflict(self):
        r = self.check(self.rows, "fail", independent="fail", reviewer="step-5")
        self.assertEqual(r["supplemental"], "pass")
        self.assertEqual(r["secondary"]["status"], "pass")
        self.assertEqual(r["independent"], "fail")
        plan = dict(reviewer="step-5", groups={"delivery": ["pair"]},
                    files=dict(pair=dict(name=self.path.name, rules=self.rules, independent="fail")))
        r = cv.project(io.BytesIO(json.dumps(plan).encode()))
        self.assertEqual((r["status"], r["group_bits"], r["conflicts"]), ("review", "1", ["pair"]))
        self.assertEqual(r["files"]["pair"]["secondary"]["method"], "sorted_projection")

    def test_unrelated_conflict_does_not_hide_a_repair(self):
        Path("seat.json").write_bytes(b'{"seat":11}')
        plan = dict(reviewer="step-5", groups={"tour": ["invoice", "seat"]}, files={
            "invoice": dict(name=self.path.name, rules=self.rules),
            "seat": dict(name="seat.json", rules={"json_exact":{"seat":12}}, independent="pass")})
        history = cv.report.History()
        for net in (706, 705):
            self.rows[0]["net"] = net
            self.path.write_text(json.dumps(self.rows))
            r = cv.project(io.BytesIO(json.dumps(plan).encode()), history=history)
        self.assertEqual(r["conflicts"], ["seat"])
        self.assertEqual(r["status"], "fail")
        self.assertEqual(r["report"]["changes"]["fixed"], 1)
        self.assertIn("invoice / 逐列差异", r["report"]["card"])

    def test_large_input_bounded_diagnostics(self):
        n = reconcile.LIMIT
        base = [dict(k=i,v=i % 11) for i in range(n)]
        self.rules = dict(reconcile=dict(keys={"k":"k"}, fields={"v":"v"},
                                         expect_sha256=sha(canon(base).encode())))
        payload = dict(baseline=base, observed=list(reversed(base)))
        self.check(payload, "pass")
        payload["observed"] = [dict(k=i,v=-1) for i in range(n)]
        d = self.check(payload, "fail")["items"][0]["details"]
        self.assertEqual(d["differences"]["changed"], n)
        self.assertEqual(len(d["locations"]), 12)
