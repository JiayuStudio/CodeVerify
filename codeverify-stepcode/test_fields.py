"""Independent pass/fail/incomplete and interaction tests, no network or account dependencies."""

from copy import deepcopy
from pathlib import Path
import tempfile
import unittest

import portable as cv
from cv_checks import domains, trace
from cv_checks.audit_core import canon, sha, Report, same
from test_audit import rules, read, check, ITEMS


class Infrastructure(unittest.TestCase):
    def test_all_new_domains_abstain_on_empty_evidence(self):
        self.assertEqual(len(domains.FIELD_CHECKS), 18)
        for k in domains.FIELD_CHECKS:
            with self.subTest(tag=k):
                self.assertEqual(check(k, {})["status"], "review")
                self.assertNotEqual(check(k, {**read(k), "unverified_flag": True})["status"], "pass")

    def test_mutations_are_executable(self):
        total = 0
        for k in domains.FIELD_CHECKS:
            x = read(k)
            row = check(k, x)
            probes = row["details"]["mutations"]
            for case in probes["cases"]:
                y = deepcopy(x)
                for action in case.get("steps", [case]):
                    obj = y
                    for key in action["path"][:-1]:
                        obj = obj[key]
                    if isinstance(action["after"], dict) and "sha256" in action["after"]:
                        break
                    self.assertTrue(
                        same(obj[action["path"][-1]], action["before"])
                        or len(canon(obj[action["path"][-1]])) > 160
                    )
                    obj[action["path"][-1]] = action["after"]
                else:
                    again = Report()
                    domains.CHECKS[k](again, rules(k)["audit"]["expect"], y)
                    self.assertEqual(again.status, "fail", (k, case))
                    total += 1
            self.assertEqual(x, read(k))
        self.assertGreater(total, 85)

    def test_disjoint_double_faults_that_cancel_are_visible(self):
        t = Report()

        def equation(a, x):
            a.eq("合计", 30, x["left"] + x["right"])
            a.fault("多记", ["left"], 11)
            a.fault("少记", ["right"], 19)

        data = dict(left=10, right=20)
        equation(t, data)
        probes = t.challenge(data, equation, stress=True)
        self.assertEqual((probes["combined"], probes["caught"], probes["survived"]), (1, 2, 1))
        self.assertEqual(data, dict(left=10, right=20))

    def test_legacy_domains_can_opt_in_without_weakening(self):
        for k in set(ITEMS) - domains.FIELD_CHECKS.keys():
            config = rules(k)
            config["audit"]["stress"] = True
            result = check(k, read(k), config)
            self.assertEqual(result["status"], "pass", k)

    def test_trace_is_exhaustive_and_bound(self):
        r = rules("runtime")
        raw = {"need": "程序必须正常退出", "test": "必须真实执行两个边界案例"}
        spec = {
            "requirements": raw,
            "source_sha256": trace.fingerprint(raw),
            "checks": {"need": ["进程退出码"]},
        }
        r["audit"]["trace"] = spec
        step = check("runtime", read("runtime"), r)
        self.assertEqual(step["status"], "review")
        self.assertEqual(step["details"]["coverage"]["uncovered"], 1)
        spec["checks"]["test"] = ["用例 boundary", "用例 exception", "应运行的用例"]
        step = check("runtime", read("runtime"), r)
        self.assertEqual(step["details"]["coverage"]["pass"], 2)
        raw["need"] = "新版本改成忽略退出码"
        self.assertEqual(check("runtime", read("runtime"), r)["status"], "fail")

    def test_trace_includes_all_results_and_warns_on_wrong_title(self):
        r = rules("runtime")
        r["audit"]["trace"] = dict(
            requirements={"A": "退出和编译均应正常"}, checks={"A": ["进程退出码", "不存在"]}
        )
        step = check("runtime", dict(read("runtime"), exit=1), r)
        self.assertEqual(step["status"], "fail")
        self.assertEqual(step["details"]["coverage"]["linked"], 0)
        self.assertEqual(step["details"]["coverage"]["rows"]["A"]["status"], "fail")

    def test_provenance_observed(self):
        r = rules("runtime")
        x = read("runtime")
        self.assertEqual(check("runtime", x, r)["details"]["evidence_grade"]["level"], "E1")
        r["audit"].update(min_evidence="E2")
        self.assertEqual(check("runtime", x, r)["status"], "review")
        r["audit"]["observed_sha256"] = trace.fingerprint(x)
        self.assertEqual(check("runtime", x, r)["status"], "pass")
        x["elapsed_ms"] += 1
        self.assertEqual(check("runtime", x, r)["status"], "fail")

    def test_provenance_matching_but_not_bound(self):
        r = rules("runtime")
        x = read("runtime")
        pkg = dict(observed=x, witness={"rc": 0})
        r["audit"].update(
            verify_paths={"/exit": "/rc"}, observed_sha256=trace.fingerprint(x), min_evidence="E3"
        )
        self.assertEqual(check("runtime", pkg, r)["status"], "review")
        r["audit"]["witness_sha256"] = trace.fingerprint(pkg["witness"])
        result = check("runtime", pkg, r)
        self.assertEqual(result["status"], "pass")
        self.assertEqual(result["details"]["evidence_grade"]["level"], "E3")
        pkg["witness"]["rc"] = False
        self.assertEqual(check("runtime", pkg, r)["status"], "fail")

    def test_same_record_is_not_independent(self):
        r = rules("runtime")
        x = read("runtime")
        r["audit"].update(
            verify_paths={"/exit": "/exit"},
            observed_sha256=trace.fingerprint(x),
            witness_sha256=trace.fingerprint(x),
            min_evidence="E3",
        )
        self.assertEqual(check("runtime", dict(observed=x, witness=x), r)["status"], "review")

    def test_regression_detect_lost_checks(self):
        old = check("runtime", read("runtime"))["details"]["history"]
        r = rules("runtime")
        r["audit"]["previous"] = old
        x = read("runtime")
        x.pop("tests")
        less = check("runtime", x, r)
        self.assertEqual(less["status"], "review")
        self.assertGreater(less["details"]["regression"]["counts"]["missing"], 0)
        x = read("runtime")
        x["exit"] = 41
        bad = check("runtime", x, r)
        self.assertEqual(bad["status"], "fail")
        self.assertEqual(bad["details"]["regression"]["counts"]["regressed"], 1)
        r["audit"]["previous"] = bad["details"]["history"]
        fixed = check("runtime", read("runtime"), r)
        self.assertEqual(fixed["status"], "pass")
        self.assertEqual(fixed["details"]["regression"]["counts"]["recovered"], 1)
        r["audit"]["expect"]["timeout_ms"] += 1
        changed = check("runtime", read("runtime"), r)
        self.assertEqual(changed["status"], "review")
        self.assertFalse(changed["details"]["regression"]["comparable"])

    def test_previous_in_batch_is_integrity_checked(self):
        old = check("runtime", read("runtime"))["details"]["history"]
        r = rules("runtime")
        r["audit"]["previous_sha256"] = trace.fingerprint(old)
        pkt = dict(observed=read("runtime"), previous=deepcopy(old))
        self.assertEqual(check("runtime", pkt, r)["status"], "pass")
        pkt["previous"]["checks"][0][1] = "fail"
        self.assertEqual(check("runtime", pkt, r)["status"], "fail")

    def test_receipt_and_compact_card(self):
        with tempfile.TemporaryDirectory() as tmp:
            sample = Path(tmp) / "project.json"
            r = rules("runtime")
            r["audit"]["trace"] = dict(requirements={"A": "两种错误条件"}, checks={"A": ["用例 exception"]})
            sample.write_text(canon(read("runtime")), encoding="utf-8")
            item = cv.assurance.brief(cv.run([str(sample)], r))
            self.assertEqual(item["status"], "pass")
            self.assertEqual(item["items"][0]["coverage"]["linked"], 1)
            self.assertIn("需求覆盖 1/1", item["report"]["card"])
            self.assertIn("E1", item["report"]["card"])
            self.assertNotIn("两种错误条件", item["report"]["card"])

    def test_batch_seal_and_conflicts(self):
        batch = {k: rules(k)["audit"] for k in domains.FIELD_CHECKS}
        data = {k: read(k) for k in batch}
        r = dict(
            audit_set=dict(
                manifest_sha256=trace.fingerprint(batch),
                independent={"completion": "pass", "terms": "fail"},
            )
        )

        def run():
            return check("", dict(manifest=batch, records=data), r)

        self.assertEqual(run()["status"], "pass")
        del data["runtime"]
        data["completion"]["reopened"] = []
        item = run()
        d = item["details"]
        self.assertEqual(d["case_counts"], {"pass": 16, "review": 1, "fail": 1})
        self.assertEqual(d["verdicts"]["completion"]["secondary"]["status"], "fail")
        self.assertEqual(d["verdicts"]["terms"]["secondary"]["status"], "pass")
        batch["terms"]["expect"]["roles"]["甲方"] = "更换"
        self.assertIn("摘要", run()["summary"])

    def test_batch_conflicts_and_missing_are_distinct_in_both_views(self):
        batch = {k: rules(k)["audit"] for k in ("workflow", "gameplay", "terms")}
        data = {k: read(k) for k in ("workflow", "gameplay")}
        data["workflow"]["readback"][1] = "pack"
        original = {"workflow": "pass", "gameplay": "pass", "terms": "fail"}
        rule = dict(audit_set=dict(manifest_sha256=trace.fingerprint(batch), independent=original.copy()))
        with tempfile.TemporaryDirectory() as folder:
            src = Path(folder) / "batch.json"
            src.write_bytes(canon(dict(manifest=batch, records=data)).encode())
            result = cv.run([str(src)], rule)
        detail = result["items"][0]["details"]
        idx = detail["case_index"]
        self.assertEqual(idx["fail"], ["workflow"])
        self.assertEqual(idx["pass"], ["gameplay"])
        self.assertEqual(idx["review"], ["terms"])
        self.assertEqual(set(idx["conflicts"]), {"workflow", "terms"})
        self.assertEqual(idx["reproduced"], ["workflow"])
        self.assertEqual(original, rule["audit_set"]["independent"])
        self.assertEqual(cv.assurance.brief(result)["items"][0]["case_index"], idx)
        self.assertIn("原判分歧 2", result["report"]["card"])
        self.assertIn("同份证据重验一致 1", result["report"]["card"])

    def test_overlap_exact_product_at_boundary(self):
        r = rules("document")["audit"]
        r["expect"]["max_overlap"] = 125
        x = read("document")
        a = x["pages"][0]["boxes"][0]
        a["box"] = [20000, 20000, 260000, 100000]
        b = {**a, "box": [257000, 20000, 497000, 100000]}
        x["pages"][0]["boxes"].append(b)
        pkg = dict(manifest={"stage": r}, records={"stage": x})
        rule = dict(audit_set=dict(manifest_sha256=trace.fingerprint(pkg["manifest"])))
        for offset in (0, -1):
            b["box"] = [257000 + offset, 20000, 497000 + offset, 100000]
            verdict = check("", pkg, rule)["details"]["verdicts"]["stage"]
            self.assertEqual(verdict["status"], "pass" if offset == 0 else "fail")
            op = next(x["comparison"] for x in verdict["observations"] if "comparison" in x)
            self.assertEqual(op["excess"], -offset * 80000 * 10000)

    def test_batch_does_not_execute_nested_requests(self):
        packet = {"manifest": {"item": {"audit_set": {}}}, "records": {"item": {"path": "../upload"}}}
        r = dict(audit_set=dict(manifest_sha256=trace.fingerprint(packet["manifest"])))
        self.assertEqual(check("", packet, r)["status"], "unsupported")


class Business(unittest.TestCase):
    def test_repeated_readback_is_not_a_malformed_requirement(self):
        x = read("workflow")
        expected = list(x["readback"])
        x["readback"] = [expected[0], expected[0], expected[-1]]
        result = check("workflow", x)
        self.assertEqual(result["status"], "fail")
        issue = next(r for r in result["details"]["records"] if r["check"] == "最终落地步骤")
        self.assertEqual(issue["actual"]["missing"], [canon(expected[1])])
        self.assertEqual(issue["actual"]["extra"], [canon(expected[0])])
        x["readback"] = list(reversed(expected))
        self.assertEqual(check("workflow", x)["status"], "pass")
        x["readback"].append(expected[0])
        self.assertEqual(check("workflow", x)["status"], "fail")
        del x["readback"]
        self.assertEqual(check("workflow", x)["status"], "review")

    def test_multiple_reopens_are_allowed_but_cannot_cover_a_missing_file(self):
        x = read("completion")
        x["reopened"] *= 2
        self.assertEqual(check("completion", x)["status"], "pass")
        x["reopened"] = ["other.csv", "other.csv"]
        self.assertEqual(check("completion", x)["status"], "fail")

    def test_originals_and_domain_errors(self):
        variants = [
            ("runtime", ["tests", 0, "outcome"], "skip"),
            ("browser", ["runs", 0, "after", "ticket"], "TK002"),
            ("file_guard", ["after", "ticket.csv", "mode"], 511),
            ("workflow", ["events", 0, "job"], "review"),
            ("persistence", ["retry", 0, "qty"], "4"),
            ("statistics", ["results", "all", "ratio"], 8334),
            ("bom", ["materials", "pin", "unit"], "套"),
            ("crossfile", ["documents", "invoice", "fields", "buyer"], "海岸剧院"),
            ("directives", ["result", "qty"], 4),
            ("terms", ["obligations", "P1", "due"], "2026-12-03"),
            ("factcheck", ["citations", "seats", "start"], 3),
            ("presentation", ["pages", 0, "charts", "chart1.xml", 0, 1], 601),
            ("document", ["pages", 0, "boxes", 0, "font_pt1000"], 10999),
            ("spreadsheet", ["sheets", "Detail", "cells", "B2", "value"], 399),
            ("av_qc", ["anchors", 1, 1], 30041),
            ("av_qc", ["captions", 0, 1], 3031),
            ("performance", ["samples", 3, "ms"], 91),
            ("completion", ["files", "ticket.csv", "sha256"], sha(b"A,1\n")),
            ("gameplay", ["events", 1, "reward"], "gem"),
        ]
        for k, keys, replacement in variants:
            with self.subTest(tag=k, path=keys):
                x = read(k)
                obj = x
                for i in keys[:-1]:
                    obj = obj[i]
                obj[keys[-1]] = replacement
                self.assertEqual(check(k, x)["status"], "fail")

    def test_missing_evidence_after_valid_static_check(self):
        for k, key in (
            ("runtime", "exit"),
            ("file_guard", "events"),
            ("workflow", "readback"),
            ("persistence", "concurrent"),
            ("browser", "runs"),
            ("spreadsheet", "pivot_sources"),
            ("completion", "reopened"),
            ("gameplay", "migration"),
            ("factcheck", "citations"),
            ("terms", "text"),
            ("av_qc", "anchors"),
            ("statistics", "results"),
        ):
            with self.subTest(tag=k):
                x = read(k)
                x.pop(key)
                self.assertEqual(check(k, x)["status"], "review")

    def test_unmapped_language(self):
        x = read("directives")
        cfg = rules("directives")
        cfg["audit"]["expect"]["turns"][1][0]["text"] = "大概七件看实际情况"
        self.assertEqual(check("directives", x, cfg)["status"], "review")

    def test_negative_path_invalid_parent_is_not_proof(self):
        cfg = {
            "audit": dict(
                domain="directives", expect=dict(turns=[[dict(id="M", path="/A/old", text="不得存在")]])
            )
        }
        for result in ({"A": None}, {"A": False}, {"A": 4}, {}):
            self.assertNotEqual(check("directives", dict(result=result), cfg)["status"], "pass")
        self.assertEqual(check("directives", dict(result={"A": {}}), cfg)["status"], "pass")

    def test_multiple_concurrent_attempts(self):
        cfg = rules("persistence")
        cfg["audit"]["expect"]["attempts"] = dict(r1=3)
        x = read("persistence")
        self.assertEqual(check("persistence", x, cfg)["status"], "fail")
        x["concurrent"].append(dict(id="r1", outcome="duplicate"))
        self.assertEqual(check("persistence", x, cfg)["status"], "pass")

    def test_cyclic_bom_and_formula(self):
        cfg = rules("bom")
        cfg["audit"]["expect"]["parts"]["pin"] = dict(children=dict(rack=1))
        self.assertEqual(check("bom", read("bom"), cfg)["status"], "unsupported")
        cfg = rules("spreadsheet")
        x = read("spreadsheet")
        x["sheets"]["Report"]["cells"]["A1"]["formula"] = "=Report!A1"
        cfg["audit"]["expect"]["cells"]["Report!A1"]["formula"] = "=Report!A1"
        self.assertEqual(check("spreadsheet", x, cfg)["status"], "review")

    def test_missing_denominator(self):
        x = read("statistics")
        for row in x["rows"]:
            row["capacity"] = 0
        self.assertEqual(check("statistics", x)["status"], "review")

    def test_age_and_smaller_substring(self):
        x = read("factcheck")
        cfg = rules("factcheck")
        cfg["audit"]["expect"]["max_age_days"] = 1
        self.assertEqual(check("factcheck", x, cfg)["status"], "review")
        cfg = rules("factcheck")
        cfg["audit"]["expect"]["claims"]["seats"].update(quote="20人", value=20)
        x["citations"]["seats"].update(start=8, quote="20人", value=20)
        self.assertNotEqual(check("factcheck", x, cfg)["status"], "pass")

    def test_exact_p95(self):
        x = read("performance")
        x["samples"] = [dict(x["samples"][0], ms=70 + i, at_ms=100 * i) for i in range(20)]
        x["samples"][-1]["ms"] = 100
        self.assertEqual(check("performance", x)["status"], "pass")
        x["samples"][-2]["ms"] = 91
        self.assertEqual(check("performance", x)["status"], "fail")

    def test_recorded_game_exit_cannot_unlock_other_stages(self):
        e = rules("gameplay")
        e["audit"]["expect"]["stages"].append("vault")
        x = read("gameplay")
        x["edges"].extend([["C", "vault"], ["vault", "C"]])
        self.assertNotEqual(check("gameplay", x, e)["status"], "pass")

    def test_timed_anchors_cover_real_endpoints(self):
        x = read("av_qc")
        x["anchors"] = [[300, 300], [60300, 60300]]
        self.assertEqual(check("av_qc", x)["status"], "review")

    def test_missing_font_and_declared_source(self):
        x = read("presentation")
        del x["pages"][0]["boxes"][0]["font_pt1000"]
        self.assertEqual(check("presentation", x)["status"], "review")
        x = read("terms")
        x["ambiguous"] = True
        self.assertEqual(check("terms", x)["status"], "review")

    def test_text_contract_daily_deadline(self):
        doc = "甲方：海岸剧场\n乙方：远岸音响\nP1：甲方向乙方支付3600.00元，最迟2026-12-02。\n"

        def run(raw):
            return check("terms", raw.encode(), rules("terms"), ".txt")["status"]

        self.assertEqual(run(doc), "pass")
        self.assertEqual(run(doc + "如果迟延，则另议。"), "review")
        self.assertEqual(run(doc.replace("3600.00", "3600.01")), "fail")
        self.assertEqual(run(doc.replace("甲方向乙方", "乙方向甲方")), "fail")

    def test_crossfile_no_unanchored_consensus(self):
        x = read("crossfile")
        cfg = rules("crossfile")
        del cfg["audit"]["expect"]["relations"]["party"]["value"]
        self.assertEqual(check("crossfile", x, cfg)["status"], "review")

    def test_overlaps_compare_smaller_rectangle_exactly(self):
        cfg = rules("document")
        cfg["audit"]["expect"]["max_overlap"] = 250
        x = read("document")
        x["pages"][0]["boxes"].append(dict(text="v", font_pt1000=12000, box=[199000, 20000, 239000, 50000]))
        self.assertEqual(check("document", x, cfg)["status"], "pass")
        x["pages"][0]["boxes"][1]["box"][0] -= 1
        self.assertEqual(check("document", x, cfg)["status"], "fail")


if __name__ == "__main__":
    unittest.main()
