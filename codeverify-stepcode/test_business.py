"""Four independent inputs through the actual plugin dispatcher and project command."""
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import portable as cv


def samples():
    base = [{"id":"A","n":1},{"id":"B","n":2}]
    return [
        ("合同.txt", "甲方：月光剧场\n乙方：录制组\n总价：50元\n尾款：50元\n交付日期：2027-03-20",
         {"contract":{"parties":{"甲方":"月光剧场","乙方":"录制组"},"total_cents":5000,
                      "payments_cents":{"尾款":5000},"dates":{"交付日期":"2027-03-20"}}}, "review"),
        ("演出.md", "五月场仅售88元", {"copy":{"numbers":["88"],"forbidden":["免费"]}}, "pass"),
        ("回读.json", json.dumps(dict(before=base, after=[{"id":"A","n":2},{"id":"B","n":3}], affected=1)),
         {"database":{"key":"id","before":base,"update":[{"id":"A","n":2}]}}, "fail"),
        ("规格.json", '{"n":3}', {"requirements":{"source":{"Q1":"数量必须为2"},
                             "checks":{"Q1":{"op":"eq","path":"/n","value":3}}}}, "fail"),
    ]


class BusinessTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(dir=Path.home() if os.name == "nt" else None)
        self.addCleanup(folder.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(folder.name)
        for name, text, _, _ in samples():
            Path(name).write_text(text, encoding="utf-8")

    def test_single(self):
        for name, text, rules, status in samples():
            with self.subTest(name=name):
                res = cv.run([name], rules, independent="pass", reviewer="step-5")
                self.assertEqual(res["status"], status, res)
                self.assertEqual(res["rules"], rules)
                if status == "fail":
                    self.assertEqual(res["resolution"], "confirmed_failure")
                self.assertEqual(Path(name).read_text(encoding="utf-8"), text)

    def test_mixed(self):
        plan = dict(files={k:dict(name=n, rules=r) for k,(n,t,r,s) in zip("HWDQ",samples())},
                    groups={"A":["H","W"], "B":["D","Q"]})
        report = cv.project(io.BytesIO(json.dumps(plan).encode()))
        self.assertEqual(report["file_bits"], "1100", report)
        self.assertEqual(report["group_bits"], "10")
        self.assertEqual(report["groups"]["A"]["review"], ["H"])
        self.assertEqual(report["groups"]["B"]["blocked"], ["D","Q"])

    def test_bad_rules(self):
        for suffix in [".txt",".md",".sql",".sqlite",".sqlite3",".db"]:
            path = Path("new" + suffix)
            path.write_bytes(b'{"ok":true}')
            self.assertEqual(cv.run([str(path)])["status"], "unsupported")
        for r in [{"database":None},{"contract":[]},{"copy":{"unknown":1}},
                  {"copy":{"required":["剧场"]},"database":{}},{"copy":{}}]:
            self.assertEqual(cv.run(["合同.txt"],r)["status"], "unsupported")
        self.assertEqual(cv.run(["规格.json"],{"copy":{"min_chars":1}})["status"],"unsupported")

    def test_repeated_rules(self):
        p = subprocess.run([sys.executable,"-IB",str(Path(cv.__file__).resolve()),"check","合同.txt",
                            "--rules",'{"copy":{"max_chars":1,"max_chars":100}}'],capture_output=True)
        self.assertEqual(p.returncode, 2)

if __name__ == "__main__":
    unittest.main()
