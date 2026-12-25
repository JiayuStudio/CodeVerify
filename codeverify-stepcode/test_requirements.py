"""Independent numbered requirements, exact edge cases and text coverage."""
import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from cv_checks import requirements as req


def run_case(raw, source, checks, suffix=".json"):
    sample = SimpleNamespace(suffix=suffix, data=raw.encode() if isinstance(raw, str) else raw)
    return req.check(sample, dict(source=source, checks=checks))


def one(raw, *, statement="批准项", suffix=".json", **spec):
    return run_case(raw, {"F": statement}, {"F": spec}, suffix)


class RequirementsTests(unittest.TestCase):
    def test_unchecked_field_cannot_prove_failure_or_success(self):
        rules = dict(source={"Q": "数量必须为2", "T": "禁止内部备注"},
                     checks={"Q": dict(op="eq", value=2, path="/privateCount"),
                             "T": dict(op="absent", path="/notes")},
                     bindings={"Q": dict(path="/confirmed"), "T": dict(path="/notes")})
        for document in ({}, {"privateCount": 2}, {"privateCount": 3}, {"notes": None}):
            sample = SimpleNamespace(suffix=".json", data=json.dumps(document).encode())
            result = req.check(sample, rules)
            self.assertEqual(result["status"], "fail" if "notes" in document else "review")
            self.assertIn("待核 Q", result["summary"])
            self.assertIn("失败 T" if "notes" in document else "符合 T", result["summary"])
            issue = result["issues"][0]
            self.assertEqual(issue["condition"], "Q")
            self.assertFalse(issue["evaluated"])
            self.assertEqual(issue["reason"], "path_conflict")
            self.assertEqual(issue["status"], "review")
            self.assertNotIn("privateCount", json.dumps(result))

    def test_unresolved_summary_keeps_complete_record_count(self):
        rules = dict(source={f"R{i}": "核对字段" for i in range(12)},
                     checks={f"R{i}": dict(op="exists", path="/candidate") for i in range(12)},
                     bindings={f"R{i}": dict(path="/approved") for i in range(12)})
        sample = SimpleNamespace(suffix=".json", data=b'{"candidate":1}')
        result = req.check(sample, rules)
        self.assertIn("待核 R0、R1、R2、R3等", result["summary"])
        self.assertNotIn("R4", result["summary"])
        self.assertEqual(len(result["issues"]), 12)
        self.assertEqual(len(result["details"]["pending"]), 12)

    def test_unordered_replacement_reports_both_positions(self):
        approved = [f"private-{n}" for n in range(1, 14)]
        submitted = approved[:10] + approved[11:] + [approved[7]]
        result = one(json.dumps(submitted), op="unordered", value=approved)
        info = result["details"]["records"]["F"]
        self.assertEqual(info["status"], "fail")
        self.assertEqual(info["list_difference"], {
            "missing": 1, "extra": 1, "position_base": 1,
            "missing_positions": [11], "extra_examples": [{"position": 13, "same_as": 8}]})
        self.assertEqual(result["issues"][0]["list_difference"], info["list_difference"])
        self.assertIn("第13项与第8项", info["actual"])
        self.assertNotIn("private-", json.dumps(result))

    def test_multiplicity_and_type_positions(self):
        a = [{"a": [True], "b": "X"}, {"b": "X", "a": [True]}, "0", 0, False]
        actual = [0, {"b": "X", "a": [True]}, "0", {"a": [True], "b": "X"}, False]
        self.assertIsNone(req.list_difference(actual, a))
        actual[-1] = {"a": [True], "b": "X"}
        delta = req.list_difference(actual, a)
        self.assertEqual(delta["extra_examples"], [{"position": 5, "same_as": 2}])
        self.assertEqual(delta["missing_positions"], [5])
        report = one('[1.0,1,"1"]', op="unordered", value=[True,1,"1"])
        self.assertEqual(report["issues"][0]["list_difference"]["extra_examples"], [{"position":1}])

    def test_binding_items_produce_evidence_only_after_approval(self):
        rules = dict(source={"D":"数组长度为2"},
                     checks={"D":dict(op="length", path="/x", value=2)},
                     bindings={"D":dict(path="/x", items=["A","B"])})
        source = SimpleNamespace(suffix=".json", data=b'{"x":["A","A"]}')
        detail = req.check(source, rules)["issues"][0]
        self.assertEqual(detail["list_difference"]["missing_positions"], [2])
        for payload, missing, extra in [(b'{"x":["B"]}', [1], 0), (b'{"x":["A","B","B"]}', [], 1)]:
            row = req.check(SimpleNamespace(suffix=".json", data=payload), rules)["issues"][0]
            self.assertIn("长度", row["actual"])
            self.assertEqual(row["list_difference"]["missing_positions"], missing)
            self.assertEqual(row["list_difference"]["extra"], extra)
        rules["bindings"]["D"]["path"] = "/y"
        result = req.check(source, rules)
        self.assertEqual(result["status"], "review")
        self.assertNotIn("list_difference", result["issues"][0])

    def test_positions_follow_approved_order_even_when_check_is_reordered(self):
        spec = dict(op="unordered", path="/x", value=["A", "B"])
        rules = dict(source={"Q": "按批准单交付"}, checks={"Q": spec},
                     bindings={"Q": dict(path="/x", items=["B", "A"])})
        sample = SimpleNamespace(suffix=".json", data=b'{"x":["A","A"]}')
        row = req.check(sample, rules)["issues"][0]
        self.assertEqual(row["list_difference"]["missing_positions"], [1])
        spec["value"] = ["A", "X"]
        for raw in (b'{"x":["A","B"]}', b'{"x":["A","X"]}', b'{"x":["A","A"]}'):
            sample.data = raw
            result = req.check(sample, rules)
            self.assertEqual(result["status"], "fail")
            self.assertIn("清单冲突", result["issues"][0]["actual"])
            self.assertNotIn("list_difference", result["issues"][0])

    def test_unordered_diagnostics_bound_positions_not_counts(self):
        delta = req.list_difference(list(range(200, 230)), list(range(35)))
        self.assertEqual((delta["missing"], delta["extra"]), (35,30))
        self.assertEqual(len(delta["extra_examples"]), 4)
        self.assertEqual(delta["missing_positions"], [1,2,3,4])
        self.assertIsNone(req.list_difference(None, []))
        self.assertIsNone(req.list_difference([1]*65537, []))

    def test_unbound_nested_plan_uses_case_insensitive_roles(self):
        for column in ("actual", "ACTUAL", "Actual"):
            raw = json.dumps({"ORDER": {"PLANNED": 6, column: 3}})
            result = one(raw, statement="数量必须为6", path="/ORDER/PLANNED", op="eq", value=6)
            self.assertEqual(result["status"], "review")
            actual = one(raw, statement="数量必须为6", path="/ORDER/" + column, op="eq", value=6)
            self.assertEqual(actual["status"], "fail")

    def test_unbound_plan_does_not_guess_from_values(self):
        for plan, result in [
            ("approved", "actual"), ("planned", "observed"), ("expected", "result"),
            ("预计", "实际"), ("应交", "实收"), ("计划", "实交"), ("plannedQty", "actualQty"),
            ("requested_qty", "delivered_qty"), ("计划数量", "实交数量"), ("计划金额", "实收金额"),
            ("qtyPlanned", "qtyActual"), ("QTY_PLANNED", "qty_delivered"),
            ("order.plannedQty", "order.actual_qty"), ("收入计划", "收入实际"),
        ]:
            for before, delivered in [(2, 1), (1, 2), (2, "2"), (2, None), (2, 2)]:
                with self.subTest(plan=plan, result=result, before=before, delivered=delivered):
                    raw = json.dumps({plan: before, result: delivered})
                    out = one(raw, statement="数量必须为2", path="/" + plan, op="eq", value=2)
                    self.assertEqual(out["status"], "review")
                    row = out["details"]["records"]["F"]
                    self.assertTrue(row["source_checked"])
                    self.assertFalse(row["path_checked"])
                    self.assertIn("bindings", row["actual"])
                    self.assertEqual(out["details"]["mutations"]["generated"], 0)
                    verdict = one(raw, path="/" + result, op="eq", value=2)
                    self.assertEqual(verdict["status"], "pass" if delivered == 2 else "fail")

    def test_bindings_choose_the_approved_field_even_when_it_is_the_plan(self):
        raw = b'{"plannedQty":2,"actualQty":1}'
        for requested, approved, expected in [
            ("/plannedQty", "/plannedQty", "pass"), ("/actualQty", "/actualQty", "fail"),
            ("/plannedQty", "/actualQty", "review"), ("/actualQty", "/plannedQty", "review"),
        ]:
            with self.subTest(requested=requested, approved=approved):
                rules = dict(source={"A": "数量必须为2"},
                             checks={"A": dict(path=requested, op="eq", value=2)},
                             bindings={"A": {"path": approved}})
                out = req.check(SimpleNamespace(data=raw, suffix=".json"), rules)
                self.assertEqual(out["status"], expected)
                self.assertEqual(out["details"]["records"]["A"]["path_checked"], requested == approved)

    def test_unrelated_fields_are_not_candidates(self):
        for key, other in [
            ("planet", "actualet"), ("plannedQty", "actualCost"), ("expected", "resultCount"),
            ("plannedQty", "unrelatedActualQty"), ("plannedQty", "actualQtyNote"),
            ("plannedQty", "qtyActual"), ("preplannedQty", "actualQty"),
            ("plannedQty", "actualityQty"), ("order.planned.qty", "return.actual.qty"),
            ("计划金额", "实交数量"), ("项目计划", "实际项目"), ("plannedQty", "planQty"),
            ("plan", "planets"), ("approved", "approvedBy"),
        ]:
            with self.subTest(key=key, other=other):
                data = json.dumps({key: 2, other: 1})
                self.assertEqual(one(data, path="/" + key, op="eq", value=2)["status"], "pass")
                self.assertEqual(one(data, path="/" + key, op="eq", value=1)["status"], "fail")
        self.assertEqual(one('{"approved":2}', path="/approved", op="eq", value=2)["status"], "pass")

    def test_peer_must_have_the_corresponding_subpath(self):
        for other in ({"note": 2}, {"items": [{"cost": 1}]}, {"items": {"0": {"qty": 1}}},
                      {"items": None}, None, "pending"):
            with self.subTest(other=other):
                raw = json.dumps({"planned": {"items": [{"qty": 2}]}, "actual": other})
                r = one(raw, path="/planned/items/0/qty", op="eq", value=2)
                self.assertEqual(r["status"], "pass")
        for other in ({}, {"items": []}, {"items": [{}]}, {"items": [{"qty": None}]}):
            with self.subTest(other=other):
                raw = json.dumps({"planned": {"items": [{"qty": 2}]}, "actual": other})
                self.assertEqual(one(raw, path="/planned/items/0/qty", op="eq", value=2)["status"], "review")
        raw = '{"planned":[{"qty":2},{"qty":2}],"actual":[{"qty":1}]}'
        self.assertEqual(one(raw, path="/planned/1/qty", op="eq", value=2)["status"], "pass")
        self.assertEqual(one(raw, path="/planned/01/qty", op="absent")["status"], "fail")
        self.assertEqual(one(raw, path="/planned/0/missing/leaf", op="absent")["status"], "fail")

    def test_pointer_escape_and_multiple_peers_are_private(self):
        for first, last in (("actual", "observed"), ("observed", "actual")):
            data = {"a/b": [{"approved": {"~qty": "private-plan"}, first: {"notes": "private-note"},
                             last: {"~qty": "private-delivery"}}]}
            out = one(json.dumps(data), path="/a~1b/0/approved/~0qty", op="exists")
            self.assertEqual(out["status"], "review")
            self.assertNotIn("private-", json.dumps(out))
            self.assertEqual(out["details"]["pending"], ["F"])

    def test_paired_results_only_reads_names(self):
        class Forbidden:
            def __iter__(self):
                raise AssertionError("ordinary columns must not scan their siblings")

        for key in ("qty", "actual", "planet", "planned_actual", "plannedByActual"):
            self.assertFalse(req.is_plan_name(key))
            self.assertEqual(list(req.paired_results(key, Forbidden())), [])
        self.assertTrue(req.is_plan_name("plannedCents"))
        keys = ("plannedCents", "actualCents", "paidCents", "actualQty", "actual")
        self.assertEqual(list(req.paired_results(keys[0], iter(keys))), ["actualCents", "paidCents"])
        self.assertEqual(list(req.paired_results("planned", {"paid": None})), ["paid"])

    def test_index_is_local_to_each_parent_and_document(self):
        raw = {
            "first": {"plannedQty": 2, "actualQty": 1, "plannedCost": 2},
            "second": {"plannedQty": 2, "plannedCost": 2, "actualCost": 1},
        }
        checks = {"A": {"op": "eq", "value": 2, "path": "/first/plannedQty"},
                  "B": {"op": "eq", "value": 2, "path": "/first/plannedCost"},
                  "C": {"op": "eq", "value": 2, "path": "/second/plannedQty"},
                  "D": {"op": "eq", "value": 2, "path": "/second/plannedCost"}}
        source = dict.fromkeys(checks, "数量为2")
        with patch.object(req, "_result_names", wraps=req._result_names) as scan:
            result = run_case(json.dumps(raw), source, checks)
            self.assertEqual(scan.call_count, 2)
        self.assertEqual(result["details"]["pending"], ["A", "D"])
        del raw["first"]["actualQty"], raw["second"]["actualCost"]
        self.assertEqual(run_case(json.dumps(raw), source, checks)["status"], "pass")
        raw["first"].update(actualCost=0, actualQty=None)
        bindings = {k: {"path": spec["path"]} for k, spec in checks.items()}
        with patch.object(req, "_result_names", side_effect=AssertionError("approved paths are explicit")):
            out = req.check(SimpleNamespace(data=json.dumps(raw).encode(), suffix=".json"),
                            dict(source=source, checks=checks, bindings=bindings))
        self.assertEqual(out["status"], "pass")

    def test_unrelated_missing_leaf_and_source_conflict(self):
        raw = '{"planned":{"notes":1},"actual":{}}'
        self.assertEqual(one(raw, path="/planned/extra", op="absent")["status"], "pass")
        raw = '{"planned":{"qty":3},"actual":{"qty":2}}'
        out = one(raw, path="/planned/qty", op="eq", value=3, statement="数量为2")
        self.assertEqual(out["status"], "fail")
        self.assertIn("原句", out["issues"][0]["actual"])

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
