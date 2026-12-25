"""Business acceptance tests use synthetic public requests and isolated local evidence."""

import json
import sqlite3
import unittest
from contextlib import closing
from types import SimpleNamespace
from unittest.mock import patch

from cv_checks import artifacts, db_audit, requirements, writing


def sample(data, suffix=".json"):
    if suffix == ".json":
        data = json.dumps(data, ensure_ascii=False)
    return SimpleNamespace(suffix=suffix, data=data.encode("utf-8"))


def requirement(data, sentence, path, op, value, *, binding=None):
    rules = dict(source={"A": sentence}, checks={"A": dict(path=path, op=op, value=value)})
    if binding is not None:
        rules["bindings"] = {"A": binding}
    return requirements.check(sample(data), rules)


class RequirementEvidence(unittest.TestCase):
    def test_specific_lengths_preserve_type(self):
        for sentence, value, expected in [
            ("数组长度必须为2", "M1", "fail"),
            ("数组长度恰好2", {"id": 1, "title": 2}, "fail"),
            ("数组长度要求为2。", ["M1", "M2"], "pass"),
            ("字数必须为2", ["北", "京"], "fail"),
            ("字数等于2", "北京", "pass"),
            ("长度必须为2", {"x": 1, "y": 2}, "pass"),
        ]:
            with self.subTest(sentence=sentence, value=value):
                r = requirement({"clips": value}, sentence, "/clips", "length", 2)
                self.assertEqual(r["status"], expected)
                self.assertTrue(r["details"]["records"]["A"]["source_checked"])

    def test_plan_and_delivery_must_share_parent(self):
        for data, pointer, expected in [
            ({"shipment": {"planned": 7, "actual": 2}}, "/shipment/planned", "review"),
            ({"planned": 0, "actual": 7}, "/planned", "review"),
            ({"batch": [{"计划": {"数量": 7}, "实交": {}}]}, "/batch/0/计划/数量", "review"),
            ({"a/b": {"requested": [7], "delivered": []}}, "/a~1b/requested/0", "review"),
            ({"units": {"expected": 7}, "output": 2}, "/units/expected", "pass"),
            ({"planned": 7}, "/planned", "pass"),
            ({"planned": 7, "actual": 2}, "/actual", "fail"),
        ]:
            with self.subTest(data=data):
                r = requirement(data, "数量必须为7", pointer, "eq", 7)
                self.assertEqual(r["status"], expected)
        r = requirement({"planned": 7, "actual": 2}, "数量必须为7", "/planned", "eq", 7,
                        binding={"path": "/planned"})
        self.assertEqual(r["status"], "pass")

    def test_equal_size_corruption_after_initial_duplicates(self):
        data = {"assets": ["A", "A", "B"]}
        binding = {"path": "/assets", "items": ["B", "A", "A"]}
        r = requirement(data, "数组长度为3", "/assets", "length", 3, binding=binding)
        self.assertEqual(r["status"], "pass")
        self.assertEqual(r["details"]["mutations"]["survived"], 1)
        self.assertEqual(data, {"assets": ["A", "A", "B"]})
        wrong = {"assets": ["A", "A", "A"]}
        r = requirement(wrong, "数组长度为3", "/assets", "length", 3, binding=binding)
        self.assertEqual(r["status"], "fail")

    def test_single_item_length_does_not_prove_identity(self):
        for items in (["MASTER-2"], [None], [True, True]):
            with self.subTest(items=items):
                n = len(items)
                r = requirement(items, f"数组长度为{n}", "", "length", n,
                                binding={"path": "", "items": items})
                self.assertEqual(r["status"], "pass")
                self.assertEqual(r["details"]["mutations"]["survived"], 1)


class ContractLabels(unittest.TestCase):
    RULES = dict(parties={"甲方": "甲公司", "乙方": "乙公司"}, total_cents=1200000,
                 payments_cents={"首款": 360000, "尾款": 840000}, dates={"交付日期": "2027-01-10"})
    TEXT = "甲方：甲公司\n乙方：乙公司\n总价：12,000.00元\n首款：3600元\n尾款：8400元\n交付日期：2027年1月10日\n"

    def test_labels_are_not_arbitrary_prefixes(self):
        for extra in ("总价说明：金额已含税。", "尾款支付期限：验收后七天内。",
                      "首款支付后启动。", "尾款30日内支付。"):
            with self.subTest(extra=extra):
                r = writing.check(sample(self.TEXT + extra, ".txt"), "contract", self.RULES)
                self.assertEqual((r["status"], r["details"]["technical_pass"]), ("review", True))

    def test_duplicate_and_bad_amount_still_fail(self):
        for extra in ("尾款：8400元", "首款为3300元。", "总价人民币12000元", "总价：未填", "首款\t未填"):
            with self.subTest(extra=extra):
                r = writing.check(sample(self.TEXT + extra, ".txt"), "contract", self.RULES)
                self.assertEqual(r["status"], "fail")
        r = writing.check(sample(self.TEXT.replace("8400", "-8400"), ".txt"), "contract", self.RULES)
        self.assertEqual(r["status"], "fail")

    def test_invisible_separators_are_not_proof_of_absence(self):
        for sep in ("\u200b", "\u2060", "\u00ad"):
            with self.subTest(sep=repr(sep)):
                r = writing.check(sample("全场唯" + sep + "一", ".txt"), "copy", {"forbidden": ["唯一"]})
                self.assertEqual(r["status"], "review")


class StaticDatabaseEvidence(unittest.TestCase):
    def test_unconditional_predicates(self):
        rules = dict(operation="update", table="invoices")
        for predicate, expected in [
            ("id = 'A' OR (1 = 1)", "fail"),
            ("(2 = 2) OR id = 'A'", "fail"),
            ("id = 44 OR TRUE", "fail"),
            ("((11=11))", "fail"),
            ("id = 7 OR (9 = 8 OR (2 = 2))", "fail"),
            ("(1=1 AND 9=9) OR id=2", "fail"),
            ("id IN (SELECT id FROM lines) OR 1=1", "fail"),
            ("id=42 OR NOT (0=1)", "fail"),
            ("NOT (NOT (2=2))", "fail"),
            ("(id = 'A' OR 1 = 1) AND region = 'CN'", "review"),
            ("NOT (id BETWEEN -1 AND 0)", "review"),
            ("NOT (id = 7 OR 1=2)", "review"),
            ("id=42 OR NOT (1=1)", "review"),
            ("id = 7 OR (1 = 1 AND flag=1)", "review"),
            ("id = 7 OR (1 = 2)", "review"),
            ("id = 'A OR 1=1'", "review"),
            ("id = 5 AND EXISTS (SELECT id FROM lines WHERE id = 7 OR 1=1)", "review"),
        ]:
            with self.subTest(predicate=predicate):
                sql = "UPDATE invoices SET cents = 0 WHERE " + predicate + ";"
                r = db_audit.check(sample(sql, ".sql"), rules)
                self.assertEqual(r["status"], expected)
                self.assertFalse(r["details"]["technical_pass"])

    def test_database_json_bom(self):
        rows = [{"k": 1, "active": True}]
        packet = sample(dict(before=rows, after=rows, affected=0))
        packet.data = b"\xef\xbb\xbf" + packet.data
        r = db_audit.check(packet, dict(key="k", before=rows))
        self.assertEqual(r["status"], "pass")

    @unittest.skipUnless(hasattr(sqlite3.Connection, "deserialize") and sqlite3.sqlite_version_info >= (3, 37),
                         "SQLite memory snapshots unavailable")
    def test_one_snapshot_multiple_approved_tables_only(self):
        with closing(sqlite3.connect(":memory:")) as db:
            db.executescript("""
                CREATE TABLE users(id PRIMARY KEY);
                INSERT INTO users VALUES(1);
                CREATE TABLE invoices(id PRIMARY KEY, uid INTEGER);
                INSERT INTO invoices VALUES(7,1);
                CREATE TABLE extra(x BLOB);
                INSERT INTO extra VALUES(x'ba');
                CREATE VIEW report AS SELECT id FROM users;
            """)
            blob = db.serialize()
        approved = {"users": [{"id": 1}], "invoices": [{"id": 7, "uid": 1}]}
        plans = {k: dict(key="id", before=v) for k, v in approved.items()}
        traced = []
        connect = sqlite3.connect

        def trace_connection(*args, **kwargs):
            con = connect(*args, **kwargs)
            con.set_trace_callback(traced.append)
            return con

        with patch.object(sqlite3, "connect", side_effect=trace_connection) as opened:
            self.assertEqual(artifacts.sqlite(blob, {"tables": plans}), {"tables": approved})
        opened.assert_called_once_with(":memory:")
        reads = [s for s in traced if s.upper().startswith("SELECT ")]
        self.assertEqual(len(reads), 2)
        self.assertFalse(any("extra" in s or "report" in s for s in reads))
        for name, error in [("report", ValueError), ("absent", artifacts.Defect), ("extra", ValueError)]:
            with self.subTest(name=name), self.assertRaises(error):
                artifacts.sqlite(blob, {"tables": {**plans, name: plans["users"]}})
        for name in ("a;b", "sqlite_schema"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                artifacts.sqlite(blob, {"tables": {**plans, name: plans["users"]}})


if __name__ == "__main__":
    unittest.main()
