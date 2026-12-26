"""Identifiers belong to source records. A correct review can reject a bad subject."""

from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch
from cv_checks import audit_set
from test_quality import check, example
from test_handoff import dispatch


class Decisions(TestCase):
    def test_manifest_identity_preserves_exact_keys(self):
        from types import SimpleNamespace
        from cv_checks.trace import fingerprint
        from cv_checks.audit_core import canon

        spec = example("decisions")["spec"]
        ids = ["现场.01", "A-01", "A-1"]
        manifest = dict(zip(ids, spec["manifest"].values()))
        records = dict(zip(ids, spec["records"].values()))
        for keys in (ids, ids[::-1]):
            current = {k: manifest[k] for k in keys}
            # Canonical JSON can sort keys, so compare key sets rather than entry order.
            packet = dict(manifest=current, records=records)
            r = audit_set.check(
                SimpleNamespace(suffix=".json", data=canon(packet).encode()),
                dict(manifest_sha256=fingerprint(current)), "1.0.0",
            )
            row = r["details"]["case_index"]["identity"]
            self.assertEqual(row["count"], 3)
            self.assertEqual(sorted(row["required"]), sorted(ids))
            self.assertEqual(row["keys_sha256"], fingerprint(sorted(ids)))

    def test_unknown_and_missing_not_aligned(self):
        p = example("decisions")
        original = deepcopy(p)
        r = check(p)
        self.assertEqual(r["status"], "fail")
        e = r["items"][0]["details"]["enhancement"]
        a = e["assessments"]["initial"]
        self.assertEqual(a["unknown"], ["Z17"])
        self.assertEqual(a["missing"], ["R17"])
        self.assertEqual(a["disagreements"], ["R18", "R21"])
        self.assertEqual(e["proposal"], {"R17": "pass", "R18": "fail", "R21": "review"})
        self.assertEqual(e["subject_status"], "fail")
        self.assertEqual(e["proposal_status"], "pass")
        self.assertTrue(e["reproduced"])
        self.assertEqual(p, original)
        self.assertFalse(e["applied"])
        self.assertEqual(r["report"]["subject_states"], {"pass": 1, "fail": 1, "review": 1})

    def test_correct_review_does_not_approve_subjects(self):
        p = example("decisions")
        p["candidates"]["initial"] = {"R21": "review", "R17": "pass", "R18": "fail"}
        r = check(p)
        e = r["items"][0]["details"]["enhancement"]
        self.assertEqual((r["status"], e["action"], e["subject_status"]), ("pass", "retain", "fail"))
        self.assertIn("被审对象未通过", r["items"][0]["summary"])
        self.assertIn("被审对象通过 1，不合格 1，待核 1", r["report"]["card"])

    def test_correct_second_candidate_does_not_change_original(self):
        p = example("decisions")
        p["candidates"]["fixed"] = {"R18": "fail", "R21": "review", "R17": "pass"}
        r = check(p)
        self.assertEqual(r["status"], "fail")
        e = r["items"][0]["details"]["enhancement"]
        self.assertEqual(e["selected_id"], "fixed")
        self.assertEqual(e["proposal_sha256"], e["candidate_sha256"]["fixed"])

    def test_invalid_opinions_cannot_pass(self):
        for v in [None, [], True, "PFR", {"R17": True, "R18": [], "R21": "review"}]:
            p = example("decisions")
            p["candidates"]["initial"] = v
            self.assertEqual(check(p)["status"], "fail")

    def test_missing_unsupported_or_ambiguous_stays_open(self):
        p = example("decisions")
        p["candidates"]["initial"] = {"R17": "review", "R18": "fail", "R21": "review"}
        del p["spec"]["records"]["R17"]
        r = check(p)
        e = r["items"][0]["details"]["enhancement"]
        self.assertEqual(e["unresolved"], ["R17"])
        self.assertNotIn("proposal", e)
        self.assertEqual(r["status"], "review")
        p["spec"]["records"]["R17"] = dict(other=True)
        self.assertEqual(check(p)["status"], "review")

    def test_replay_disagreement_blocks_generation(self):
        original = audit_set.check
        n = 0

        def changed(*a, **kw):
            nonlocal n
            n += 1
            r = original(*a, **kw)
            if n == 2:
                r["status"] = "review"
            return r

        with patch.object(audit_set, "check", side_effect=changed):
            r = check(example("decisions"))
            e = r["items"][0]["details"]["enhancement"]
            self.assertFalse(e["reproduced"])
            self.assertNotIn("proposal", e)

    def test_explicit_handoff_is_separate(self):
        p = example("decisions")
        batch = dict(manifest={"reviews": p["spec"]}, candidates={"reviews": p["candidates"]})
        start, _ = dispatch(batch)
        spec = start["items"][0]["details"]["handoff"]
        self.assertFalse(spec["ready"])
        self.assertEqual(spec["subject_statuses"], {"reviews": "fail"})
        self.assertEqual(spec["offers"]["reviews"]["available"], ["proposal"])
        result, _ = dispatch(batch, offer_sha256=spec["offer_sha256"], select={"reviews": "proposal"})
        h = result["items"][0]["details"]["handoff"]
        self.assertEqual(result["status"], "pass")
        self.assertTrue(h["ready"])
        self.assertEqual(h["content"]["reviews"], {"R17": "pass", "R18": "fail", "R21": "review"})
        self.assertEqual(result["report"]["subject_states"], {"pass": 1, "fail": 1, "review": 1})
        self.assertIn("判定表单独计分", result["report"]["card"])
