"""Independent adversarial inputs for CV. Test real artifacts as well as normalized readbacks."""

import copy
import io
import json
import tempfile
import unittest
import wave
import zipfile
from pathlib import Path

import portable as cv
from cv_checks.audit_core import canon, sha

ROOT = Path(__file__).resolve().parents[1]
DEMOS = ROOT / "examples" / "audit"
PLAN = json.loads((DEMOS / "plan.json").read_bytes())
ITEMS = PLAN["files"]


def read(kind):
    return json.loads((DEMOS / (kind + ".json")).read_bytes())


def rules(kind):
    return copy.deepcopy(ITEMS[kind]["rules"])


def check(kind, x, config=None, suffix=".json"):
    data = x if isinstance(x, bytes) else canon(x).encode()
    return cv.inspect(
        "item" + suffix, config or rules(kind), None, snapshot_cache=[cv.Sample(suffix, data)]
    )


class DomainTests(unittest.TestCase):
    def test_domains_and_mutants(self):
        self.assertEqual(set(ITEMS), set(cv.capabilities()["audit"]["domains"]))
        self.assertEqual(len(ITEMS), 12)
        for kind in ITEMS:
            x = read(kind)
            with self.subTest(domain=kind):
                item = check(kind, x)
                self.assertEqual(item["status"], "pass", item)
                p = item["details"]["mutations"]
                self.assertGreaterEqual(p["generated"], 2)
                self.assertEqual(p["generated"], p["caught"], p)
                self.assertEqual(read(kind), x)
                wrong = rules(kind)
                wrong["audit"]["expect"]["accidental_typo"] = 1
                self.assertNotEqual(check(kind, x, wrong)["status"], "pass")

    def test_ui_thresholds_and_screenshot_consistency(self):
        for left in range(5, 12):
            x = read("ui")
            x["nodes"]["pay"]["box"][0] = left
            result = check("ui", x)
            self.assertEqual(result["status"], "pass" if 6 <= left <= 10 else "fail", result)
        config = rules("ui")
        config["audit"]["expect"]["screenshot"] = dict(reference="a" * 64, max_changed=8)
        x = read("ui")
        x["screenshot"] = dict(
            reference="a" * 64, actual="b" * 64, size=[320, 480], changed=0, max_delta=0, box=None
        )
        for changes, status in (
            ({}, "pass"),
            (dict(max_delta=32), "fail"),
            (dict(changed=4, box=[20, 40, 22, 42]), "pass"),
            (dict(changed=5), "fail"),
            (dict(changed=4, box=[319, 40, 321, 42]), "fail"),
        ):
            x["screenshot"].update(changes)
            self.assertEqual(check("ui", x, config)["status"], status)

    def test_independently_changed_inputs(self):
        for k, path, v in (
            ("ui", ["nodes", "pay", "box", 1], 479),
            ("ui", ["nodes", "pay", "color"], "#444444"),
            ("flow", ["events", 0, "target"], "wrong"),
            ("flow", ["reopened", "name"], ""),
            ("database", ["tables", "orders", 0, "user"], 3),
            ("database", ["tables", "users", 1, "tier"], "A"),
            ("ledger", ["rows", 1, "cents"], -40),
            ("ledger", ["total"], 900),
            ("api", ["requests", 1, "ms"], 500),
            ("api", ["requests", 1, "body", "id"], "B"),
            ("automation", ["receipts", 0, "id"], "B"),
            ("automation", ["readback", "A"], "2027-01-01"),
            ("backup", ["restored", "score.txt", "bytes"], 30),
            ("backup", ["remote", "score.txt", "sha256"], "a" * 64),
            ("game", ["events", 1, "tick"], 0),
            ("game", ["save"], 0),
            ("manufacture", ["size_um", 2], 19949),
            ("manufacture", ["walls_um", 0], 1199),
            ("media", ["sync_ms"], 80),
            ("media", ["subtitles", 1, 0], 487),
            ("knowledge", ["sources", "notice"], "节目取消"),
            ("knowledge", ["claims", 0, "quote"], "18点"),
            ("release", ["files", "main.py"], "f" * 64),
            ("release", ["version"], "1.1.2"),
        ):
            with self.subTest(domain=k, path=path):
                subject = read(k)
                field = subject
                for key in path[:-1]:
                    field = field[key]
                field[path[-1]] = v
                result = check(k, subject)
                self.assertEqual(result["status"], "fail", result)
                self.assertFalse(result["details"]["technical_pass"])

    def test_missing_external_evidence(self):
        for kind, field in (
            ("api", "readback"),
            ("media", "subtitles"),
            ("flow", "reopened"),
            ("backup", "restored"),
            ("automation", "readback"),
            ("game", "save"),
        ):
            with self.subTest(domain=kind):
                packet = read(kind)
                del packet[field]
                self.assertEqual(check(kind, packet)["status"], "review")

    def test_dual_readback_and_baseline_substitution(self):
        cfg = rules("game")
        spec = cfg["audit"]
        old = spec.pop("expect")
        spec.update(expect_sha256=sha(canon(old).encode()), verify_paths={"/save": "/loaded"})
        packet = dict(observed=read("game"), witness=dict(loaded=6), baseline=old)
        self.assertEqual(check("game", packet, cfg)["status"], "pass")
        packet["witness"]["loaded"] = 5
        self.assertEqual(check("game", packet, cfg)["status"], "fail")
        packet["witness"] = {}
        self.assertEqual(check("game", packet, cfg)["status"], "review")
        old["initial"] = 4
        self.assertEqual(check("game", packet, cfg)["status"], "fail")

    def test_missing_witness_preserves_observed_failure(self):
        cfg = rules("game")
        cfg["audit"]["verify_paths"] = {"/save": "/loaded"}
        packet = {"observed": read("game")}
        self.assertEqual(check("game", packet, cfg)["status"], "review")
        packet["observed"]["save"] = 1
        self.assertEqual(check("game", packet, cfg)["status"], "fail")

    def test_requirements_binding(self):
        q = dict(
            source=dict(Q="数组长度必须为2"), checks=dict(Q=dict(path="/requested", op="length", value=2))
        )
        cfg = dict(requirements=q)
        d = dict(requested=["A", "B"], delivered=["A"])
        self.assertEqual(check("", d, cfg)["status"], "review")
        q["bindings"] = dict(Q=dict(path="/delivered", items=["A", "B"]))
        self.assertEqual(check("", d, cfg)["status"], "review")
        q["checks"]["Q"]["path"] = "/delivered"
        for items in (["A"], ["B", "B"], ["X", "Y"]):
            d["delivered"] = items
            self.assertEqual(check("", d, cfg)["status"], "fail")
        d["delivered"] = ["B", "A"]
        receipt = check("", d, cfg)
        self.assertEqual(receipt["status"], "pass")
        self.assertGreater(receipt["details"]["mutations"]["survived"], 0)
        q["checks"]["Q"] = {"path": "/delivered", "op": "unordered", "value": ["A", "B"]}
        q["source"]["Q"] = "A和B各一份"
        self.assertEqual(check("", d, cfg)["details"]["mutations"]["survived"], 0)

    def test_incremental_reuse_and_invalidation(self):
        cfg = rules("flow")
        cache = cv.assurance._recent
        cache.clear()
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "flow.json"
            file.write_bytes((DEMOS / file.name).read_bytes())

            def run():
                return cv.run([str(file)], cfg)["items"][0]

            a = run()
            self.assertFalse(a["details"]["reused"])
            a["details"]["records"].clear()
            self.assertTrue(run()["details"]["records"])
            self.assertTrue(run()["details"]["reused"])
            cfg["audit"]["expect"]["saved"]["name"] = "renamed"
            b = run()
            self.assertFalse(b["details"]["reused"])
            self.assertEqual(b["status"], "fail")
            x = read("flow")
            x["reopened"]["name"] = "renamed"
            file.write_text(json.dumps(x))
            self.assertFalse(run()["details"]["reused"])
            self.assertTrue(run()["details"]["reused"])
            file.unlink()
            self.assertEqual(run()["status"], "unsupported")

    def test_type_confusion_and_bad_proof(self):
        for data in (b"{}", b'{"fake":1,"fake":2}', b'{"claims":NaN}', b"[]"):
            self.assertNotEqual(check("knowledge", data)["status"], "pass")
        cfg = rules("ui")
        cfg["audit"]["level"] = 5
        self.assertEqual(check("ui", read("ui"), cfg)["status"], "unsupported")
        x = read("ui")
        x["nodes"]["pay"]["top"] = 1
        self.assertEqual(check("ui", x)["status"], "fail")

    def test_multi_table(self):
        import sqlite3

        if not hasattr(sqlite3.Connection, "deserialize"):
            self.skipTest("no SQLite deserialize")
        con = sqlite3.connect(":memory:")
        try:
            con.executescript("""create table users(id integer, tier text);
                create table orders(id integer,user integer,cents integer);
                insert into users values(1,'A'),(2,'B');
                insert into orders values(32,1,940);""")
            r = check("database", con.serialize(), suffix=".sqlite")
            self.assertEqual(r["status"], "pass", r)
            con.execute("update orders set user=3")
            con.commit()
            self.assertEqual(check("database", con.serialize(), suffix=".sqlite")["status"], "fail")
        finally:
            con.close()

    def test_binary_wall_and_wav(self):
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "model.stl"
            cv.write_box(file, (40, 30, 20))
            item = check("manufacture", file.read_bytes(), suffix=".stl")
            self.assertEqual(item["status"], "pass", item)
            rule = rules("manufacture")
            rule["audit"]["expect"]["min_wall_um"] = 20001
            self.assertEqual(check("manufacture", file.read_bytes(), rule, ".stl")["status"], "fail")
            rule["audit"]["expect"]["probes"] = [[0, 0]]
            self.assertNotEqual(check("manufacture", file.read_bytes(), rule, ".stl")["status"], "pass")
        for value in (1, 0, 32767):
            target = io.BytesIO()
            with wave.open(target, "wb") as w:
                w.setparams((1, 2, 8000, 0, "NONE", ""))
                w.writeframes(value.to_bytes(2, "little") * 8000)
            rule = {
                "audit": dict(
                    domain="media",
                    expect=dict(duration_ms=1000, tolerance_ms=1, max_clip_samples=0, max_silence_ms=100),
                )
            }
            it = check("media", target.getvalue(), rule, ".wav")
            self.assertEqual(it["status"], "pass" if value == 1 else "fail", it)

    def test_release_archive(self):
        for file, state in (("main.py", "pass"), ("old.py", "fail"), ("../main.py", "fail")):
            stream = io.BytesIO()
            with zipfile.ZipFile(stream, "w") as z:
                z.writestr("package.json", '{"version":"1.2.0"}')
                z.writestr(file, b"pass\n")
            self.assertEqual(check("release", stream.getvalue(), suffix=".zip")["status"], state)

    def test_workbook_identifiers_have_real_values(self):
        import xml.etree.ElementTree as ET

        with tempfile.TemporaryDirectory() as folder:
            template = Path(folder) / "example.xlsx"
            cv.fixture(template, "xlsx")
            with zipfile.ZipFile(template) as source:
                sheet = ET.fromstring(source.read("xl/workbook.xml")).find(".//{*}sheet").get("name")
                for key, kind, payload, header, status in (
                    ("1", "n", "<v>1</v>", "ID", "pass"),
                    ("1", "b", "<v>1</v>", "ID", "fail"),
                    ("#N/A", "e", "<v>#N/A</v>", "ID", "fail"),
                    ("1", "n", "<v>1</v>", "  ", "fail"),
                    ("AB", "inlineStr", "<is><r><t>A</t></r><r><t>B</t></r><rPh><t>Y</t></rPh></is>",
                     "ID", "pass"),
                ):
                    body = f"""<sheetData>
                    <row><c r="A1" t="inlineStr"><is><t>{header}</t></is></c><c r="B1"><v>2</v></c></row>
                    <row><c r="A2" t="{kind}">{payload}</c><c r="B2"><v>900</v></c></row>
                    <row><c r="A3" t="inlineStr"><is><t>B</t></is></c><c r="B3"><v>40</v></c></row>
                    <row><c r="B4"><f>SUM(B2:B3)</f><v>940</v></c></row>
                    </sheetData>""".encode()
                    out = io.BytesIO()
                    with zipfile.ZipFile(out, "w") as z:
                        for member in source.namelist():
                            data = source.read(member)
                            if member == "xl/worksheets/sheet1.xml":
                                data = data.replace(b"<sheetData/>", body)
                            z.writestr(member, data)
                    rule = rules("ledger")
                    rule["audit"]["expect"].update(sheet=sheet, amounts={key: 900, "B": 40})
                    result = check("ledger", out.getvalue(), rule, ".xlsx")
                    self.assertEqual(result["status"], status, result)

    def test_actual_spreadsheet(self):
        with tempfile.TemporaryDirectory() as tmp:
            template = Path(tmp) / "book.xlsx"
            cv.fixture(template, "xlsx")
            with zipfile.ZipFile(template) as source:
                for formula in ("SUM(B2:B3)", "SUM(B2:B2)"):
                    buf = io.BytesIO()
                    with zipfile.ZipFile(buf, "w") as z:
                        for k in source.namelist():
                            body = source.read(k)
                            if k == "xl/worksheets/sheet1.xml":
                                body = body.replace(
                                    b"<sheetData/>",
                                    f"""<sheetData>
                                <row><c r="A1"><v>1</v></c><c r="B1"><v>2</v></c></row>
                                <row><c r="A2" t="inlineStr"><is><t>A</t></is></c><c r="B2"><v>900</v></c></row>
                                <row><c r="A3" t="inlineStr"><is><t>B</t></is></c><c r="B3"><v>40</v></c></row>
                                <row><c r="B4"><f>{formula}</f><v>940</v></c></row>
                                </sheetData>""".encode(),
                                )
                            z.writestr(k, body)
                    rule = rules("ledger")
                    import xml.etree.ElementTree as ET

                    rule["audit"]["expect"]["sheet"] = (
                        ET.fromstring(source.read("xl/workbook.xml")).find(".//{*}sheet").get("name")
                    )
                    result = check("ledger", buf.getvalue(), rule, ".xlsx")
                    self.assertEqual(
                        result["status"], "pass" if formula == "SUM(B2:B3)" else "fail", result
                    )
                    if formula != "SUM(B2:B3)":
                        path = Path(tmp) / "separate.xlsx"
                        path.write_bytes(buf.getvalue())
                        r = cv.run([str(path)], rule, independent="pass", reviewer="step-5")
                        self.assertEqual(r["secondary"]["status"], "fail")
                        self.assertEqual(r["resolution"], "confirmed_failure")
                        self.assertEqual(r["independent"], "pass")
