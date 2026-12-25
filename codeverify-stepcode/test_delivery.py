import io
import json
import os
from pathlib import Path
import tempfile
import unittest
import portable as cv


class DeliveryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=Path.home() if os.name == "nt" else None)
        self.addCleanup(tmp.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(tmp.name)
        Path("sound.json").write_bytes(b'{"armed":true}')
        Path("track.json").write_bytes(b'{"armed":1}')
        self.a = dict(name="sound.json", rules={"json_exact": {"armed": True}})
        self.b = dict(name="track.json", rules=self.a["rules"])
        self.plan = dict(files={"A": self.a, "B": self.b}, groups={"main":["A"],"relay":["A","B"]})

    def probe(self):
        return cv.project(io.BytesIO(json.dumps(self.plan).encode()))

    def test_indexed_object_bits_distinguish_prior_and_unmeasured(self):
        rules = {"indexed_review": {"kind": "walls", "ids": ["Z01"]}}
        self.plan = dict(reviewer="step-5", groups={"show":["sim"]},
                         files={"sim":dict(name="track.json", rules=rules, independent="pass")})
        for claim, prior, final, bit, state in [
            ([], True, True, "1", "pass"),
            ([], False, True, "1", "pass"),
            ([], True, False, "1", "review"),
            ([[1, 2, [], 1, 1]], True, True, "0", "fail"),
            (None, True, True, "?", "review"),
        ]:
            row = dict(data=[[5, 3, 4, 1, 24, []], claim], original=prior, final=final)
            Path("track.json").write_text(json.dumps(dict(Z01=row)))
            verdict = self.probe()
            self.assertEqual((verdict["file_bits"], verdict["group_bits"]), (bit, bit))
            self.assertEqual(verdict["status"], state)
            self.assertEqual(verdict["files"]["sim"]["needs_review"], state != "pass")

    def test_indexed_current_conflict_is_preserved_in_projects(self):
        rules = {"indexed_review": {"kind": "walls", "ids": ["K"]}}
        row = dict(name="track.json", rules=rules, independent="pass")
        self.plan = dict(reviewer="step-5", files={"A": row}, groups={"all": ["A"]})
        for prior, correction, waiting, conflict in (
            (False, None, True, True), (False, True, False, False),
            (True, False, True, True), (None, None, True, False),
        ):
            sample = dict(data=[[5, 7, 1, -1, 40, []], []], original=prior)
            if correction is not None:
                sample["final"] = correction
            Path("track.json").write_text(json.dumps(dict(K=sample)))
            one = cv.run(["track.json"], rules, independent="pass", reviewer="step-5")
            result = self.probe()
            unit = cv.assurance.brief(result)["files"]["A"]
            self.assertEqual(unit["object_status"], "pass")
            self.assertEqual(unit["open_conflicts"], ["K"] if conflict else [])
            self.assertEqual(result["needs_review"], ["A"] if waiting else [])
            self.assertEqual(result["conflicts"], ["A"] if conflict else [])
            self.assertEqual("secondary" in one, conflict)
            self.assertEqual("secondary" in unit, conflict)
            self.assertEqual(result["file_bits"], "1")

        # An unanswered item can keep the audit pending despite a definite object verdict.
        row["independent"] = "fail"
        one = cv.run(["track.json"], rules, independent="fail", reviewer="step-5")
        self.assertEqual((one["object_status"], one["supplemental"]), ("pass", "review"))
        self.assertIn("secondary", one)
        self.assertIn("secondary", self.probe()["files"]["A"])

    def test_groups(self):
        d = self.probe()
        self.assertEqual((d["file_bits"], d["group_bits"], d["status"]), ("10","10","fail"))
        self.assertEqual(d["groups"]["relay"]["blocked"],["B"])
        self.assertEqual(d["file_counts"], dict(passed=1,failed=1,pending=0))

    def test_conflicts(self):
        self.a.update(independent="pass",evidence="fail")
        self.b.update(independent="pass")
        for model in cv.enhance.REVIEWERS:
            self.plan["reviewer"] = model
            d = self.probe()
            self.assertEqual(d["conflicts"], ["A","B"])
            for k in d["files"]:
                row = d["files"][k]
                self.assertEqual(row["independent"], "pass")
                self.assertEqual("secondary" in row,model in cv.enhance.ENHANCED)
                if model in cv.enhance.ENHANCED:
                    self.assertEqual(row["secondary"]["bit"],row["bit"])
        self.b["rules"]={"json_exact":{"armed":1}}
        self.assertEqual(self.probe()["status"],"review")

    def test_brief_preserves_original_opinions_and_source(self):
        Path("fees.json").write_bytes(b'[{"id":2,"net":100}]')
        rules = dict(reconcile=dict(keys={"id": "id"}, fields={"amt": "net"},
                                    expect=[dict(id=2, amt=100)]))
        row = dict(name="fees.json", rules=rules)
        self.plan = dict(reviewer="step-5", files={"A": row}, groups={"all": ["A"]})
        for first, second in (("fail", "pass"), ("pass", "fail")):
            row.update(independent=first, evidence=second)
            brief = cv.assurance.brief(self.probe())["files"]["A"]
            self.assertEqual((brief["independent"], brief["evidence"]), (first, second))
            self.assertEqual((brief["evidence_source"], brief["bit"]), ("submitted", "1"))
            self.assertTrue(brief["conflict"])
            self.assertEqual(brief["secondary"]["method"], "sorted_projection")
        row.pop("evidence")
        self.assertNotIn("evidence", cv.assurance.brief(self.probe())["files"]["A"])

    def test_unresolved_independent(self):
        self.a["independent"]="review"
        self.b["rules"]={"json_exact":{"armed":1}}
        d=self.probe()
        self.assertEqual((d["status"],d["file_bits"]),("review","11"))
        self.assertEqual(d["groups"]["main"]["review"], ["A"])

    def test_wrong_reference(self):
        self.plan["expected_groups"]={"main":["B"],"relay":["A","B"]}
        d=self.probe()
        self.assertEqual(d["group_bits"],"00")
        self.assertEqual(d["groups"]["main"]["missing"],["B"])
        self.assertEqual(d["groups"]["main"]["extra"],["A"])
        self.assertIn("分组 main 缺少 B，多出 A", d["report"]["card"])

    def test_pending_blocks(self):
        Path("track.json").unlink()
        d=self.probe()
        self.assertEqual((d["status"],d["group_bits"]),("unsupported","1?"))
        self.assertEqual(d["groups"]["relay"]["pending"],["B"])
        if os.name!="nt":
            Path("track.json").symlink_to("sound.json")
            self.assertEqual(self.probe()["group_bits"],"1?")

    def test_bad_input(self):
        for raw in (b'{"groups":{},"groups":{}}',b'[]',b'\xff',b'x'*(512*1024+1)):
            self.assertEqual(cv.project(io.BytesIO(raw))["status"],"unsupported")
        for bad in ("sound.json","../x.json","/x.json",".env","secret.json","a\\x.json"):
            self.b["name"]=bad
            self.assertEqual(self.probe()["status"],"unsupported")
        self.b["name"]="track.json"
        for ids in ([],["Z"],["A","A"]):
            self.plan["groups"]["main"]=ids
            self.assertEqual(self.probe()["status"],"unsupported")


if __name__ == "__main__":
    unittest.main()
