"""Independent numbered requirements, exact edge cases and text coverage."""
import json
from types import SimpleNamespace
import unittest

from cv_checks import requirements as req


def run_case(raw, source, checks, suffix=".json"):
    sample = SimpleNamespace(suffix=suffix, data=raw.encode() if isinstance(raw, str) else raw)
    return req.check(sample, dict(source=source, checks=checks))


def one(raw, *, statement="批准项", suffix=".json", **spec):
    return run_case(raw, {"F": statement}, {"F": spec}, suffix)


class RequirementsTests(unittest.TestCase):
    def test_unbound_nested_plan_uses_case_insensitive_roles(self):
        for column in ("actual", "ACTUAL", "Actual"):
            raw = json.dumps({"ORDER": {"PLANNED": 6, column: 3}})
            result = one(raw, statement="数量必须为6", path="/ORDER/PLANNED", op="eq", value=6)
            self.assertEqual(result["status"], "review")
            actual = one(raw, statement="数量必须为6", path="/ORDER/" + column, op="eq", value=6)
            self.assertEqual(actual["status"], "fail")

    def test_source(self):
        checks = {"Q1": dict(path="/quantity", op="eq", value=3)}
        for s in ("数量必须为2", "数量要求2", " 数量要求为 2 条。", "数量至少2"):
            with self.subTest(s=s):
                item = run_case('{"quantity":3}', {"Q1": s}, checks)
                self.assertEqual(item["status"], "fail")
                self.assertIn("原句", item["issues"][0]["actual"])
                self.assertFalse(item["details"]["technical_pass"])
        checks["Q1"]["value"] = 2
        d = run_case('{"quantity":2}', {"Q1": "数量必须为2"}, checks)
        self.assertTrue(d["details"]["records"]["Q1"]["source_checked"])
        self.assertEqual(d["status"], "pass")
        d = run_case('{"quantity":2}', {"Q1": "详细见需求书"}, checks)
        self.assertFalse(d["details"]["records"]["Q1"]["source_checked"])

    def test_coverage(self):
        result = run_case("{}", {"Q1": "数量为0", "Q2": "适合演出"}, {"Q2": {"op": "manual"}})
        self.assertEqual(result["status"], "review")
        self.assertFalse(result["details"]["technical_pass"])
        self.assertEqual(result["details"]["pending"], ["Q1", "Q2"])
        added = run_case("{}", {"Q": "视觉核对"}, {"NEW": {"op": "exists"}})
        self.assertEqual(added["status"], "fail")
        self.assertEqual(added["details"]["failed"], ["NEW"])
        self.assertEqual(added["details"]["pending"], ["Q"])

    def test_json_pointer(self):
        raw = '{"a/b":[{"~1":3,"":null}]}'
        self.assertEqual(one(raw, path="/a~1b/0/~01", op="eq", value=3)["status"], "pass")
        self.assertEqual(one(raw, path="/a~1b/0/", op="eq", value=None)["status"], "pass")
        self.assertEqual(one(raw, path="/a~1b/0/", op="absent")["status"], "fail")
        self.assertEqual(one(raw, path="/a~1b/0/", op="exists")["status"], "pass")
        self.assertEqual(one(raw, path="/a~1b/0/p", op="absent")["status"], "pass")
        self.assertEqual(one(raw, path="/a~1b/0/p", op="eq", value=None)["status"], "fail")
        for bad in ("/a~1b/00", "/bad/field", "/a~1b/-1", "/a~1b/-"):
            self.assertEqual(one(raw, path=bad, op="absent")["status"], "fail")

    def test_type(self):
        for value, name in [("true", "boolean"), ("1", "integer"), ("1.2", "number"),
                            ("1", "number"), ("{}", "object"), ("[]", "array"),
                            ('""', "string"), ("null", "null")]:
            self.assertEqual(one(value, op="type", value=name)["status"], "pass")
        self.assertEqual(one("true", op="type", value="integer")["status"], "fail")
        self.assertEqual(one("true", op="one_of", value=[1, 2])["status"], "fail")
        self.assertEqual(one("false", op="eq", value=0)["status"], "fail")
        self.assertEqual(one("1.0", op="eq", value=1)["status"], "fail")
        self.assertEqual(one('{"s":1}', op="one_of", value=[{"s": 1}, {}])["status"], "pass")

    def test_exact_boundaries(self):
        for op, src, bad in (("min", "数量至少2", "1.9999999999999999999"),
                             ("max", "数量至多2", "2.0000000000000000001")):
            self.assertEqual(one("2", statement=src, op=op, value=2)["status"], "pass")
            self.assertEqual(one(bad, statement=src, op=op, value=2)["status"], "fail")
            self.assertEqual(one("true", statement=src, op=op, value=2)["status"], "fail")

    def test_collections(self):
        self.assertEqual(one("[true,1]", op="unique")["status"], "pass")
        self.assertEqual(one('[{"x":1,"y":2},{"y":2,"x":1}]', op="unique")["status"], "fail")
        self.assertEqual(one("[1,2,2]", op="unordered", value=[2, 1, 2])["status"], "pass")
        self.assertEqual(one("[1,2,2]", op="unordered", value=[1, 2, 1])["status"], "fail")
        self.assertEqual(one("[1,2,2]", op="length", value=3)["status"], "pass")
        self.assertEqual(one("[true,1,1]", op="count", value=1, times=2)["status"], "pass")
        self.assertEqual(one("[true,2]", op="forbid", value=1)["status"], "pass")
        self.assertEqual(one("[true,2]", op="contains", value=1)["status"], "fail")

    def test_text(self):
        for suffix in [".md", ".txt"]:
            data = "海报\n海报"
            for op, s, val in [("contains", "必须包含「海报」", "海报"), ("forbid", "禁止包含「直播」", "直播"),
                               ("length", "字数必须为5", 5), ("count", "「海报」出现2次", "海报")]:
                r = one(data, suffix=suffix, statement=s, op=op, value=val,
                        **({"times": 2} if op == "count" else {}))
                self.assertEqual(r["status"], "pass")
                self.assertTrue(r["details"]["records"]["F"]["source_checked"])
            r = one(data, suffix=suffix, statement="禁止包含「海报」", op="contains", value="海报")
            self.assertEqual(r["status"], "fail")
            self.assertEqual(one(data, suffix=suffix, op="count", value="海报", times=1)["status"], "fail")

    def test_rejected_samples(self):
        for raw in [r'{"a":0,"\u0061":1}', '["NaN", NaN]', "1 2", "{", b"\xff"]:
            self.assertEqual(one(raw, op="exists")["status"], "fail")
        with self.assertRaises(ValueError):
            one("{}", op="exists", suffix=".xml")
        with self.assertRaises(ValueError):
            one(" " * (2 * 1024 ** 2 + 1), op="exists", suffix=".txt")

    def test_rejected_conditions(self):
        for spec in [{}, {"op": "exists", "path": "q"}, {"op": "exists", "path": "/a~"},
                     {"op": "absent", "extra": 1}, {"op": "one_of", "value": []},
                     {"op": "type", "value": "int"}, {"op": "eq", "value": 1.2},
                     {"op": "min", "value": True}, {"op": "length", "value": -1},
                     {"op": "count", "value": "a", "times": True}, {"op": "other"}]:
            with self.subTest(spec=spec), self.assertRaises(ValueError):
                one("{}", **spec)
        with self.assertRaises(ValueError):
            run_case("{}", {}, {})
        with self.assertRaises(ValueError):
            run_case("{}", {"Q": "   "}, {})
        with self.assertRaises(ValueError):
            one("test", suffix=".txt", path="/x", op="exists")

    def test_report_no_unrelated_values(self):
        out = one('{"name":"private-example","count":2}', path="/count", op="eq", value=3)
        self.assertNotIn("private-example", json.dumps(out))


if __name__ == "__main__":
    unittest.main()
