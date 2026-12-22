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
