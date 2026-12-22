"""Caller-provided facts, keyed review semantics, and transport boundaries."""
from pathlib import Path
import copy
import json
import tempfile
import unittest
import portable as cv

RATES = dict(block_minutes=30, block_price=80, minimum_minutes=60,
             night_start="22:00", night_end="08:00", night_multiplier=1.5)
BILL = dict(kind="time_billing", **RATES)
A = dict(start="2026-12-01 14:00", end="2026-12-01 14:20")
B = dict(start="2026-12-02 14:00", end="2026-12-02 14:20")
SPEC = {"indexed_review": dict(ids=["G1"], kind="room")}
GOOD = [[10,8,0,0,1,2,9,0,1], [[1,1,[2]]]]


class Audit(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.file = Path(directory.name) / "demo.json"

    def run_check(self, data, rules, **kwargs):
        self.file.write_text(json.dumps(data))
        return cv.run([str(self.file)], rules, **kwargs)

    def bill(self, *rows, price=80, **options):
        data = dict(records=[dict(row, amount=price*2) for row in rows], total=len(rows)*price*2)
        return self.run_check(data, dict(BILL, block_price=price, **options))

    def test_rule_echo_is_snapshot(self):
        params = dict(BILL, source_records=[A.copy()])
        original = copy.deepcopy(params)
        r = self.run_check([dict(A,amount=160)], params)
        params["source_records"][0].clear()
        self.assertEqual(r["rules"], original)
        self.assertEqual(r["status"], "pass")

    def test_no_oracle(self):
        r = self.bill(A, price=40)
        self.assertEqual(r["status"], "pass")
        self.assertEqual(r["rules"]["block_price"], 40)
        self.assertIn("原始费率未提供",r["summary"])
        self.assertIn("原始清单未提供",r["summary"])

    def test_wrong_rates_and_equivalent_unit_price(self):
        r = self.bill(A, price=40, source_rates=RATES)
        self.assertEqual(r["status"], "fail")
        self.assertEqual(r["items"][0]["details"]["rates_check"]["fields"], ["block_price"])
        self.assertEqual(self.bill(A,source_rates=dict(RATES,block_price="80.00"))["status"],"pass")

    def test_multiplicity_and_order(self):
        self.assertEqual(self.bill(B, A, A, source_records=[A,dict(A,start=A["start"].replace(" ","T")),B])["status"],"pass")
        for rows, lost, extra in [([A],1,0),([A,B,A],0,1),([A,A],1,1),([],2,0)]:
            with self.subTest(rows=rows):
                r = self.bill(*rows, source_records=[A,B])
                self.assertEqual(r["status"],"fail")
                d = r["items"][0]["details"]["records_check"]
                self.assertEqual((d["missing_count"],d["extra_count"]),(lost,extra))

    def test_bad_source_is_not_a_defect_in_the_invoice(self):
        for source in [[],None,["path.csv"],[dict(A,id="X")],[dict(A,end=A["start"])],[dict(B,start="not a date")]]:
            self.assertEqual(self.bill(A,source_records=source)["status"],"unsupported")
        for source in [None,{},dict(RATES,night_multiplier=True),dict(RATES,minimum_minutes=-1)]:
            self.assertEqual(self.bill(A,source_rates=source)["status"],"unsupported")

    def test_source_does_not_mask_bad_amount(self):
        r=self.run_check([dict(A,amount=1)],dict(BILL,source_records=[A],source_rates=RATES))
        self.assertEqual(r["status"], "fail")
        self.assertEqual(r["items"][0]["details"]["records_check"]["status"],"pass")

    def review(self, original, data=GOOD, **kwargs):
        return self.run_check({"G1":dict(data=data,original=original,**kwargs)},SPEC,
                              independent="fail",reviewer="step-5")

    def test_original_wrong_now_correct(self):
        r=self.review(False, final=True)
        self.assertEqual((r["status"],r["supplemental"],r["object_status"]),("fail","pass","pass"))
        self.assertEqual((r["original_accuracy"],r["final_accuracy"]),("incorrect","correct"))
        self.assertIn("勿仅凭综合状态修改对象", r["summary"])
        self.assertTrue(r["items"][0]["details"]["records"]["G1"]["final_correct"])
        self.assertEqual(r["secondary"]["status"],"pass")

    def test_correct_rejection_is_still_a_defect(self):
        r=self.review(False,[GOOD[0],[]],final=False)
        self.assertEqual((r["status"],r["object_status"]),("fail","fail"))
        self.assertEqual((r["original_accuracy"],r["final_accuracy"]),("correct","correct"))

    def test_missing_and_inconclusive(self):
        r=self.review(None)
        self.assertEqual((r["object_status"],r["original_accuracy"],r["final_accuracy"]),
                         ("pass","incomplete","not_submitted"))
        r=self.review(True,[],final=True)
        self.assertEqual((r["object_status"],r["original_accuracy"],r["final_accuracy"]),
                         ("review","incomplete","incomplete"))
        r=self.review(True,final=False)
        self.assertEqual((r["object_status"],r["final_accuracy"],r["supplemental"]),
                         ("pass","incorrect","review"))

    def test_self_report_is_not_authentication(self):
        for reviewer in [None, "unknown", "gpt-6.3-astra", "step-5"]:
            r=self.run_check({}, {}, independent="fail",reviewer=reviewer)
            self.assertEqual(r["reviewer_source"], "self_reported" if reviewer else "unspecified")
            self.assertEqual(r["policy"], "enhanced" if reviewer=="step-5" else "advisory")
        self.assertEqual(self.run_check({}, {}, independent="pass",reviewer="bogus")["status"],"unsupported")

    def test_rule_limit(self):
        rules = {"json_exact":{"v":""}}
        rules["json_exact"]["v"]="x" * (4096-len(json.dumps(rules)))
        self.assertEqual(cv.capabilities()["max_rule_chars"],4096)
        self.assertEqual(self.run_check(rules["json_exact"],rules)["status"],"pass")
        rules["json_exact"]["v"] += "x"
        self.assertEqual(self.run_check(rules["json_exact"],rules)["status"],"unsupported")

    def test_pyw_matches_py(self):
        for ext in [".pyw",".PYW",".py"]:
            f=self.file.with_suffix(ext)
            f.write_text("def hello(): raise AssertionError()\nraise RuntimeError()")
            rules={"python_signature":dict(name="hello",args=[],kwonly=[])}
            self.assertEqual(cv.run([str(f)], rules)["status"],"pass")
            self.assertEqual(cv.run([str(f)])["status"],"pass")
            f.write_text("def hello(\n")
            self.assertEqual(cv.run([str(f)],rules)["status"],"fail")
            self.assertEqual(cv.run([str(f)])["status"],"fail")
