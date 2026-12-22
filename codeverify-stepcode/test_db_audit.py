"""Use independent SQL transactions in an isolated, short-lived local database."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from cv_checks import db_audit


def probe(rules, data, suffix=".json"):
    if not isinstance(data, bytes):
        data = json.dumps(data, ensure_ascii=False).encode()
    sample = SimpleNamespace(data=data, suffix=suffix)
    return db_audit.check(sample, rules)


BASE = [{"id": "A", "cents": 0, "route": 1}, {"id": "B", "cents": 0, "route": 2},
        {"id": "C", "cents": 50000, "route": 3}]
PATCH = [{"id": "A", "cents": 360000}, {"id": "B", "cents": 840000}]
RULES = dict(key="id", before=BASE, update=PATCH)
AFTER = [dict(BASE[0], cents=360000), dict(BASE[1], cents=840000), BASE[2]]
PACKET = dict(before=BASE, after=AFTER, affected=2)


class WritePlanTests(unittest.TestCase):
    def test_update_evidence(self):
        ok = probe(RULES, dict(PACKET, after=AFTER[::-1]))
        self.assertEqual(ok["status"], "pass")
        self.assertTrue(ok["details"]["technical_pass"])
        for bad in [
            dict(PACKET, before=BASE[:-1]), dict(PACKET, after=AFTER[:-1]),
            dict(PACKET, after=AFTER + [AFTER[0]]), dict(PACKET, after=AFTER + [dict(AFTER[0], id="D")]),
            dict(PACKET, after=[dict(AFTER[0], cents=840000), dict(AFTER[1], cents=360000), AFTER[2]]),
            dict(PACKET, after=[dict(AFTER[0], route=True), *AFTER[1:]]),
            dict(PACKET, after=[dict(AFTER[0], cents=360000.0), *AFTER[1:]]),
            dict(PACKET, after=[dict(AFTER[0], account="X"), *AFTER[1:]]),
            dict(PACKET, after=[*AFTER[:2], dict(AFTER[2], cents=360000)]),
            dict(PACKET, after=BASE), dict(PACKET, affected=3), dict(PACKET, affected=2.0),
            dict(PACKET, update=PATCH), dict(PACKET, retry=BASE), dict(PACKET, rollback=AFTER)
        ]:
            with self.subTest(packet=bad):
                self.assertEqual(probe(RULES, bad)["status"], "fail")

    def test_insert_delete_update(self):
        addition = dict(id="D", cents=0, route=4)
        rules = dict(RULES, insert=[addition], delete=["C"])
        packet = dict(PACKET, after=[addition, *AFTER[:2]], affected=4)
        self.assertEqual(probe(rules, packet)["status"], "pass")
        self.assertEqual(probe(rules, dict(packet, affected=3))["status"], "fail")
        empty = dict(key="id", before=[], insert=[addition])
        self.assertEqual(probe(empty, dict(before=[], after=[addition], affected=1))["status"], "pass")

    def test_rule_conflicts_and_type_errors(self):
        for wrong in [
            {}, dict(RULES, key=False), dict(RULES, delete=["A"]), dict(RULES, delete=["C", "C"]),
            dict(RULES, retry=1), dict(RULES, insert=[BASE[0]]), dict(RULES, delete=["D"]),
            dict(RULES, before=BASE + [BASE[0]]), dict(RULES, insert=[dict(id="D")]),
            dict(RULES, update=[dict(id="B", typo=1)]), dict(RULES, update=[dict(id=True, cents=1)])
        ]:
            with self.subTest(rules=wrong), self.assertRaises(ValueError):
                probe(wrong, PACKET)
        repeated = b'{"affec\\u0074ed":0,' + json.dumps(PACKET).encode()[1:]
        self.assertEqual(probe(RULES, repeated)["status"], "fail")

    def test_actual_commit_retry_failure_and_readback(self):
        rules = dict(RULES, retry=True, rollback=True)
        self.assertEqual(probe(rules, PACKET)["status"], "fail")
        with TemporaryDirectory() as folder:
            file = Path(folder) / "payments.db"
            def read():
                with closing(sqlite3.connect(file.as_uri() + "?mode=ro", uri=True)) as rd:
                    rd.row_factory = sqlite3.Row
                    return [dict(row) for row in rd.execute("SELECT * FROM invoices")]
            with closing(sqlite3.connect(file)) as writer:
                writer.execute("CREATE TABLE invoices (id TEXT PRIMARY KEY, cents INTEGER, route INTEGER UNIQUE)")
                writer.executemany("INSERT INTO invoices VALUES(:id, :cents, :route)", BASE)
                writer.commit()
                before = read()
                with self.assertRaises(sqlite3.IntegrityError), writer:
                    writer.execute("UPDATE invoices SET cents=360000 WHERE id='A'")
                    writer.execute("UPDATE invoices SET route=1 WHERE id='B'")
                rollback = read()
                update = "UPDATE invoices SET cents=:cents WHERE id=:id"
                with writer:
                    affected = writer.executemany(update, PATCH).rowcount
                after = read()
                with writer:
                    writer.executemany(update, PATCH)
                retry = read()
                with writer:
                    writer.execute("UPDATE invoices SET cents=360000")
                    writer.executemany(update, PATCH)
                wide = read()
            self.assertEqual((rollback, after, retry, affected), (BASE, AFTER, AFTER, 2))
            packet = dict(before=before, after=after, retry=retry, rollback=rollback, affected=affected)
            self.assertEqual(probe(rules, packet)["status"], "pass")
            self.assertEqual(wide[:2], after[:2])
            self.assertEqual(wide[-1]["cents"], 360000)
            self.assertEqual(probe(rules, dict(packet, after=wide))["status"], "fail")

    @unittest.skipUnless(hasattr(sqlite3.Connection, "deserialize") and sqlite3.sqlite_version_info >= (3, 37, 0),
                         "SQLite memory snapshots unavailable")
    def test_independent_sqlite_snapshot(self):
        rules = dict(RULES, table="invoices")
        with closing(sqlite3.connect(":memory:")) as c:
            c.execute("CREATE TABLE invoices (id TEXT PRIMARY KEY, cents INTEGER, route INTEGER)")
            c.executemany("INSERT INTO invoices VALUES(:id, :cents, :route)", AFTER)
            c.commit()
            blob = c.serialize()
            for ext in (".db", ".sqlite", ".sqlite3"):
                self.assertEqual(probe(rules, blob, ext)["status"], "pass")
            self.assertEqual(probe(rules, blob[:18]+b'\x02\x02'+blob[20:], ".db")["status"], "unsupported")
            self.assertEqual(probe(rules, b"not SQLite", ".db")["status"], "fail")
            c.execute("UPDATE invoices SET route=4 WHERE id='C'")
            c.commit()
            self.assertEqual(probe(rules, c.serialize(), ".db")["status"], "fail")
            c.execute("CREATE VIEW selected AS SELECT * FROM invoices WHERE id != 'C'")
            self.assertEqual(probe(dict(rules, table="selected"), c.serialize(), ".db")["status"], "unsupported")
            c.execute("ALTER TABLE invoices ADD COLUMN doubled INTEGER AS (2*cents)")
            self.assertEqual(probe(rules, c.serialize(), ".db")["status"], "unsupported")
            for bad in [dict(rules, rollback=True), dict(rules, table='accounts;'), dict(rules, table='sqlite_schema')]:
                with self.assertRaises(ValueError):
                    probe(bad, blob, ".db")

    def test_sql_never_executes_or_clears_writes(self):
        update = dict(operation="update", table="invoices")
        for sql in [
            b"UPDATE invoices SET cents=0", b"UPDATE invoices SET note='WHERE id=1' -- WHERE",
            b"UPDATE invoices SET cents=0 /* WHERE id=2 */", b"UPDATE invoices SET cents=0 WHERE (1=1)",
            b"UPDATE invoices SET cents=(SELECT cents FROM invoices WHERE id=1)",
            b"UPDATE invoices SET cents=0 WHERE id='A' OR 1=1",
            b"UPDATE other SET cents=0 WHERE id='A'", b"UPDATE invoices SET cents=0 WHERE id=1; DELETE FROM invoices",
        ]:
            with self.subTest(sql=sql):
                self.assertEqual(probe(update, sql, ".sql")["status"], "fail")
        for verb, sql in [("delete", b"DELETE FROM invoices WHERE id=?"),
                          ("update", b"UPDATE invoices SET note='A; B' WHERE (id='A');"),
                          ("insert", b"INSERT INTO invoices(id) VALUES (?)")]:
            d = probe(dict(update, operation=verb), sql, ".sql")
            self.assertEqual(d["status"], "review")
            self.assertFalse(d["details"]["technical_pass"])
        self.assertEqual(probe(dict(update, operation="delete"), b"DELETE FROM invoices", ".sql")["status"], "fail")


if __name__ == "__main__":
    unittest.main()
