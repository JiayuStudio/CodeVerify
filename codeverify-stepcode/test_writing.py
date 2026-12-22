"""Business copy and contract checks use only the supplied snapshot."""
import io
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from cv_checks import writing as w


SPEC = dict(parties={"甲方": "星河剧场", "乙方": "云端影业"}, total_cents=1200000,
            payments_cents={"首款": 360000, "尾款": 840000}, uppercase=True,
            dates={"交付日期": "2027-01-10"}, required=["未经同意不得公开。"],
            forbidden=["免费转让"], conflicts=[["不得转包", "允许转包"]])
TEXT = """甲方：星河剧场
乙方：云端影业
总价：￥12,000.00元
大写：人民币壹万贰仟元整
首款：3600元
尾款：8400元
交付日期：2027年1月10日
未经同意不得公开。不得转包。
"""


def inspect(value=TEXT, spec=SPEC, kind="contract", suffix=".txt"):
    data = value.encode() if isinstance(value, str) else value
    return w.check(SimpleNamespace(data=data, suffix=suffix), kind, spec)


def word(body, *, target="word/document.xml", style=None, pre=""):
    raw = io.BytesIO()
    with zipfile.ZipFile(raw, "w", compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr("_rels/.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="r1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/'
                   f'officeDocument" Target="{target}"/></Relationships>')
        z.writestr("[Content_Types].xml", '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-'
                   'officedocument.wordprocessingml.document.main+xml"/></Types>')
        z.writestr("word/document.xml", pre + f'<w:document xmlns:w="{w.W[1:-1]}"><w:body>{body}</w:body></w:document>')
        if style is not None:
            z.writestr("word/styles.xml", f'<w:styles xmlns:w="{w.W[1:-1]}">{style}</w:styles>')
    return raw.getvalue()


def p(text):
    # Style changes may split words into separate runs.
    return f'<w:p><w:r><w:t>{text[:2]}</w:t></w:r><w:r><w:t>{text[2:]}</w:t></w:r></w:p>'


class WritingTest(unittest.TestCase):
    def test_technical_success_requires_full_contract_review(self):
        r = inspect()
        self.assertEqual(r["status"], "review")
        self.assertTrue(r["details"]["technical_pass"])
        self.assertEqual(r["details"]["payment_sum_cents"], 1200000)
        self.assertEqual(r["details"]["amounts_cents"]["尾款"], 840000)

    def test_short_prose(self):
        value = ("委托方甲与承接方乙。\n总价12000元，首款3600元，尾款8400元。\n"
                 "交付日期为2027年1月10日。\n未经同意不得公开。")
        spec = dict(SPEC, parties={"委托方": "甲", "承接方": "乙"}, uppercase=False)
        self.assertTrue(inspect(value, spec)["details"]["technical_pass"])
        for old, new in [("12000", "120000"), ("8400", "8300"), ("10日", "17日"), ("不得", "可")]:
            self.assertEqual(inspect(value.replace(old, new), spec)["status"], "fail")

    def test_unstructured_prose_is_not_decidable(self):
        result = inspect("双方共同决定，拍摄费用一万二。未经同意不得公开。")
        self.assertEqual(result["status"], "review")
        self.assertFalse(result["details"]["technical_pass"])

    def test_labelled_errors(self):
        for before, after, reason in [
            ("云端影业", "星河剧场", "field"), ("甲方", "未知方", "label"),
            ("3600", "3599.99", "sum"), ("壹万贰仟", "壹万壹仟", "uppercase"),
            ("￥12,000.00", "12,00.00", "amount"), ("1月10日", "2月29日", "date"),
            ("不得公开", "可公开", "required"), ("不得转包", "不得转包。允许转包", "conflicts"),
            ("不得转包", "免费转让", "forbidden"), ("首款", "首款：3600元\n首款", "label")]:
            with self.subTest(reason=reason):
                result = inspect(TEXT.replace(before, after))
                self.assertEqual(result["status"], "fail")
                self.assertIn(reason, {i["code"] for i in result["issues"]})
                self.assertFalse(result["details"]["technical_pass"])

    def test_subtotals_and_custom_labels(self):
        spec = dict(SPEC, total_label="合同总金额", uppercase_label="合同总金额大写")
        text = TEXT.replace("总价", "合同总金额").replace("大写", "合同总金额大写")
        self.assertTrue(inspect(text, spec)["details"]["technical_pass"])
        r = inspect(text.replace("3600", "3601").replace("8400", "8399"), spec)
        self.assertEqual(r["status"], "fail")
        self.assertEqual(r["details"]["payment_sum_cents"], 1200000)

    def test_money_units(self):
        for n, written in [(0, "零元整"), (1, "零元壹分"), (50, "零元伍角"),
                           (101, "壹元零壹分"), (2035, "贰拾元叁角伍分"),
                           (1000100, "壹万零壹元整"), (10000000100, "壹亿零壹元整"),
                           (10001000100, "壹亿零壹万零壹元整")]:
            self.assertEqual(w.uppercase(n), written)
        for bad in ("1,23", "1.025", "+5", "-2", "2万", "0e2"):
            self.assertIsNone(w.money(bad))

    def test_rules_rejected(self):
        for change in (dict(parties={"甲": "A"}), dict(dates={"签署": "2027-02-29"}),
                       dict(total_cents=10), dict(total_cents=1200000.0), dict(uppercase=1),
                       dict(fee="false"), dict(payments_cents={"尾款": False}), dict(total_label="甲方"),
                       dict(min_chars=10, max_chars=2), dict(required=[""]), dict(forbidden=3),
                       dict(counts={"a": True}), dict(numbers=[12.0]), dict(conflicts=[["a"]])):
            with self.subTest(change=change), self.assertRaises(ValueError):
                inspect(TEXT, dict(SPEC, **change))

    def test_copy(self):
        text = "主办：星河\n 2027-01-10 票价99.50 元！"
        n = len("主办：星河2027-01-10票价99.50元！")
        spec = dict(min_chars=n, max_chars=n, fields={"主办":"星河"}, numbers=["10","99.50","2027","01"],
                    counts={"星河":1}, required=["票价"], forbidden=["唯一"])
        self.assertEqual(inspect(text, spec, "copy", ".md")["status"], "pass")
        for edit in (text+"!", text.replace("！", ""), text.replace("星河","银河"),
                     text.replace("票价","唯一"), text.replace("01", "10"), text.replace("99.50","99.05")):
            self.assertEqual(inspect(edit, spec, "copy")["status"], "fail")
        self.assertEqual(inspect("文字5", {"numbers":[]}, "copy")["status"], "fail")
        self.assertEqual(inspect("字\n符", {"required":["字符"]}, "copy")["status"], "fail")
        self.assertEqual(inspect("唯\u200b一", {"forbidden":["唯一"]}, "copy")["status"], "review")

    def test_docx_table_and_split_runs(self):
        rows = TEXT.splitlines()
        table = "<w:tbl>"+"".join("<w:tr>"+"".join("<w:tc>"+p(x)+"</w:tc>" for x in line.split("："))
                  +"</w:tr>" for line in rows[:-1])+"</w:tbl>"
        doc = table+p(rows[-1])
        self.assertTrue(inspect(word(doc), suffix=".docx")["details"]["technical_pass"])
        self.assertEqual(inspect(word(doc.replace("84<","83<")), suffix=".docx")["status"], "fail")
        self.assertEqual(inspect(word(p("禁用词")), {"forbidden":["禁用词"]}, "copy", ".docx")["status"], "fail")

    def test_uncertain_word_content(self):
        body = "".join(map(p, TEXT.splitlines()))
        for raw in (word("<w:del>"+body+"</w:del>"), word(body+"<w:fldSimple/>"),
                    word(body+"<w:p><w:r><w:rPr><w:vanish/></w:rPr></w:r></w:p>"),
                    word(body, style="<w:vanish/>"), word(body, pre="<!DOCTYPE doc>"),
                    word(body, target="word/other.xml"), word(body+"<w:sdt/>")):
            item = inspect(raw, suffix=".docx")
            self.assertEqual(item["status"], "review")
            self.assertFalse(item["details"]["technical_pass"])
        self.assertEqual(inspect(word(body)[:80], suffix=".docx")["status"], "fail")


if __name__ == "__main__":
    unittest.main()
