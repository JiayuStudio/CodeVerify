"""The two examples explain the need for evidence. They cannot change the verdict."""

from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch

from cv_checks import assurance, audit_set, contrast, field_samples
from cv_checks.audit_core import canon, sha
from cv_checks.trace import fingerprint
from test_quality import check


def gaps():
    for d, e, x in field_samples.examples():
        if d not in contrast.SUPPORTED:
            continue
        if d == "crossfile":
            del x["documents"]["invoice"]["fields"]["total"]
        elif d == "performance":
            del e["min_duration_ms"]
            x["samples"].pop()
        elif d == "presentation":
            del x["pages"][0]["master"]
        else:
            x.pop(
                dict(
                    statistics="chart",
                    bom="drawing",
                    workflow="readback",
                    av_qc="peak_dbtp100",
                    persistence="reopened",
                )[d]
            )
        yield d, e, x


def single(d, e, x, **kwargs):
    return check(x, rule={"audit": dict(domain=d, expect=e, **kwargs)})


class MissingEvidence(TestCase):
    def test_difference_has_explicit_operands_and_direction(self):
        for expected, measured, state in [(7000, 7000, "pass"), (7010, 7000, "fail"), (6990, 7000, "fail")]:
            row = audit_set.evidence_rows(
                {
                    "records": [
                        dict(check="跨表合计 amount", status=state, actual=measured, expected=expected)
                    ]
                }
            )[0]
            self.assertEqual(row["comparison"]["expected_minus_actual"], expected - measured)
            self.assertEqual(row["comparison"]["approved"], expected)
            self.assertEqual(row["comparison"]["measured"], measured)
            self.assertEqual(row["state"], state)
        pending = audit_set.evidence_rows(
            {"records": [dict(check="未读取", status="review", actual=None, expected=17)]}
        )[0]
        self.assertNotIn("comparison", pending)

    def test_two_valid_completions_preserve_source_and_state(self):
        covered = set()
        for d, e, x in gaps():
            with self.subTest(domain=d):
                before = deepcopy(x)
                first = single(d, e, x)
                detail = first["items"][0]["details"]
                gap = detail["missing_evidence"]
                self.assertTrue(gap["hypothetical"])
                self.assertEqual(gap["observed_status"], "review")
                self.assertEqual(first["status"], "review")
                self.assertEqual(before, x)
                self.assertEqual(detail["artifact_sha256"], sha(canon(x).encode()))
                self.assertEqual(assurance.brief(first)["items"][0]["missing_evidence"], gap)
                self.assertEqual(gap, single(d, e, x)["items"][0]["details"]["missing_evidence"])
                self.assertEqual([r["outcome"] for r in gap["alternatives"]], ["pass", "fail"])
                self.assertEqual(first["report"]["missing_evidence"]["count"], 1)
                a, b, path, _, _ = contrast._pair(d, e, x)
                self.assertEqual(gap["missing_at"], path)
                for candidate, h in zip((a, b), gap["alternatives"]):
                    self.assertTrue(contrast.extends(x, candidate))
                    self.assertEqual(h["example_sha256"], fingerprint(candidate))
                    self.assertEqual(single(d, e, candidate)["status"], h["outcome"])
                covered.add(d)
        self.assertEqual(covered, set(contrast.SUPPORTED))

    def test_batch_open_is_rechecked_not_failed(self):
        inputs = list(gaps())
        spec = {d: dict(domain=d, expect=e) for d, e, x in inputs}
        packet = dict(manifest=spec, records={d: x for d, e, x in inputs})
        rule = dict(
            audit_set=dict(manifest_sha256=fingerprint(spec), independent={k: "fail" for k in spec})
        )
        r = check(packet, rule=rule)
        d = r["items"][0]["details"]
        self.assertEqual(d["case_counts"], {"review": 8})
        self.assertEqual(r["report"]["missing_evidence"]["count"], 8)
        self.assertEqual(set(d["case_index"]["missing_evidence"]), set(spec))
        self.assertEqual(set(d["case_index"]["reproduced"]), set(spec))
        for case in d["verdicts"].values():
            self.assertEqual(case["basis"]["kind"], "open")
            self.assertEqual(case["basis"]["confirmed_failures"], 0)
            self.assertEqual(case["independent"], "fail")
            self.assertEqual(case["status"], "review")
            self.assertIn("missing_evidence", case)
        self.assertEqual(r["status"], "review")

    def test_fail_and_missing_do_not_become_review(self):
        d, e, x = next(c for c in gaps() if c[0] == "workflow")
        x["events"].pop()
        r = single(d, e, x)
        self.assertEqual(r["status"], "fail")
        self.assertNotIn("missing_evidence", r["items"][0]["details"])
        self.assertNotIn("missing_evidence", r["report"])

    def test_one_missing_sum_term(self):
        refs = [["D1", "fee"], ["D2", "fee"], ["D3", "fee"]]
        e = dict(relations=dict(total=dict(op="sum", refs=refs, value=100)))
        x = dict(
            documents=dict(D1=dict(fields=dict(fee=125)), D2=dict(fields=dict(fee=12)), D3=dict(fields={}))
        )
        r = single("crossfile", e, x)
        self.assertEqual(r["status"], "review")
        gap = r["items"][0]["details"]["missing_evidence"]
        self.assertIn("-37", gap["alternatives"][0]["scenario"])
        self.assertEqual(gap["missing_at"], ["documents", "D3", "fields", "fee"])
        del x["documents"]["D2"]["fields"]["fee"]
        self.assertNotIn("missing_evidence", single("crossfile", e, x)["report"])

    def test_never_binding_to_absent_or_modified_sources(self):
        self.assertFalse(contrast.extends({"a": True}, {"a": 1}))
        self.assertFalse(contrast.extends({"a": [0, 1]}, {"a": [1, 0]}))
        self.assertFalse(contrast.extends({"a": [0, 1]}, {"a": [0]}))
        self.assertFalse(contrast.extends({"a": []}, {}))
        self.assertTrue(contrast.extends({"a": [0, 1]}, {"a": [0, 1, 2], "b": 2}))
        d, e, x = next(c for c in gaps() if c[0] == "workflow")
        fake = deepcopy(x)
        fake["events"].pop()
        with patch.object(contrast, "_pair", return_value=(fake, x, ["events"], "", ("a", "b"))):
            self.assertNotIn("missing_evidence", single(d, e, x)["report"])
        with patch.object(contrast, "_pair", return_value=(x, x, ["events"], "", ("a", "b"))):
            self.assertNotIn("missing_evidence", single(d, e, x)["report"])

    def test_double_gaps_and_large_spec_stay_open(self):
        d, e, x = next(c for c in gaps() if c[0] == "av_qc")
        del x["duration_ms"]
        self.assertNotIn("missing_evidence", single(d, e, x)["report"])
        d, e, x = next(c for c in gaps() if c[0] == "performance")
        e["min_samples"] = len(x["samples"]) + 33
        self.assertNotIn("missing_evidence", single(d, e, x)["report"])
        with patch.object(contrast, "MAX_BYTES", 5):
            d, e, x = next(c for c in gaps() if c[0] == "statistics")
            r = single(d, e, x)
            self.assertEqual(r["status"], "review")
            self.assertNotIn("missing_evidence", r["report"])

    def test_external_approval_does_not_infer_missing_facts(self):
        d, e, x = next(c for c in gaps() if c[0] == "statistics")
        r = check(
            dict(observed=x, baseline=e), rule=dict(audit=dict(domain=d, expect_sha256=fingerprint(e)))
        )
        self.assertEqual(r["status"], "review")
        self.assertNotIn("missing_evidence", r["report"])

    def test_no_unknown_value_overwrite(self):
        d, e, x = next(c for c in gaps() if c[0] == "presentation")
        x["pages"][0]["master"] = ""
        r = single(d, e, x)
        self.assertEqual(r["status"], "review")
        self.assertNotIn("missing_evidence", r["report"])
