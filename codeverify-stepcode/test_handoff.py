"""Do not lose a verified answer when transcribing it to a deliverable."""

import io
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import portable as cv
from cv_checks import handoff, samples
from cv_checks.audit_core import canon, sha
from cv_checks.trace import fingerprint
from test_quality import check


def preview():
    fixture = samples.example("handoff")
    p = fixture["input"]
    opts = fixture["rules"]
    result = check(p, rule=opts)
    h = result["items"][0]["details"]["handoff"]
    selection = {k: "proposal" for k in p["manifest"]}
    return p, dict(handoff=dict(opts["handoff"], offer_sha256=h["offer_sha256"], select=selection)), result


def dispatch(p, **opts):
    rules = dict(
        manifest_sha256=fingerprint(p["manifest"]), candidates_sha256=fingerprint(p["candidates"]), **opts
    )
    return check(p, rule=dict(handoff=rules)), rules


class Dispatch(unittest.TestCase):
    def test_preview_never_emits(self):
        _, _, result = preview()
        self.assertEqual(result["status"], "fail")
        self.assertIsNone(handoff.selected_bytes(result))
        q = result["items"][0]["details"]["handoff"]
        self.assertEqual(q["phase"], "preview")
        self.assertEqual(q["original_status"], "fail")
        self.assertFalse(q["ready"])
        self.assertNotIn("content", q)
        self.assertEqual(cv.assurance.brief(result)["items"][0]["handoff"], q)

    def test_selection_returns_exact_bytes(self):
        p, opts, _ = preview()
        result = check(p, rule=opts)
        self.assertEqual(result["status"], "pass")
        h = result["items"][0]["details"]["handoff"]
        a = handoff.selected_bytes(result)
        self.assertEqual(sha(a), h["content_sha256"])
        self.assertEqual(a, canon(h["content"]).encode())
        self.assertEqual(h["original_status"], "fail")
        self.assertTrue(h["ready"])
        self.assertEqual(h["content"]["packing"], "ceildiv(n,3)")
        self.assertEqual(h["content"]["staff"]["cost"], 80)
        self.assertFalse(h["applied"])
        self.assertIn("选取建议 2", result["report"]["card"])
        h["content"]["staff"]["cost"] = 70
        self.assertIsNone(handoff.selected_bytes(result))

    def test_changed_approval_changed_draft_and_stale_preview(self):
        for part in ["manifest", "candidates", "offer", "budget"]:
            p, opts, _ = preview()
            if part == "manifest":
                p["manifest"]["staff"]["resources"]["crew"][1] = 9
            if part == "candidates":
                p["candidates"]["staff"]["initial"]["cost"] = 101
            if part == "offer":
                opts["handoff"]["offer_sha256"] = "1" * 64
            if part == "budget":
                opts["handoff"]["budget"] = "deep"
            r = check(p, rule=opts)
            self.assertEqual(r["status"], "fail")
            self.assertIsNone(handoff.selected_bytes(r))
            self.assertIn("摘要", r["summary"])

    def test_missing_hold_and_invalid_selection(self):
        for value, status in [("hold", "review"), ("initial", "fail"), ("pick", "unsupported")]:
            p, opts, _ = preview()
            opts["handoff"]["select"]["staff"] = value
            result = check(p, rule=opts)
            self.assertEqual(result["status"], status)
            self.assertIsNone(handoff.selected_bytes(result))
            self.assertNotIn("content", result["items"][0]["details"].get("handoff", {}))
        p, opts, _ = preview()
        del opts["handoff"]["select"]["packing"]
        self.assertEqual(check(p, rule=opts)["status"], "unsupported")
        del opts["handoff"]["select"]
        self.assertEqual(check(p, rule=opts)["status"], "unsupported")

    def test_unlabelled_inputs_cannot_be_committed(self):
        p, _, _ = preview()
        p["manifest"]["packing"]["cases"].pop()
        first, rules = dispatch(p)
        h = first["items"][0]["details"]["handoff"]
        self.assertEqual(h["offers"]["packing"]["available"], [])
        rules.update(offer_sha256=h["offer_sha256"], select={"packing": "proposal", "staff": "proposal"})
        r = check(p, rule={"handoff": rules})
        self.assertEqual(r["status"], "review")
        self.assertIsNone(handoff.selected_bytes(r))

    def test_sorted_one_character_codes(self):
        jobs = {"T02": {"f": {"cost": 22, "use": {"X": 1}}}, "T01": {"b": {"cost": 7, "use": {}}}}
        spec = dict(kind="allocation", jobs=jobs, resources={"X": [0, 1]})
        p = dict(
            manifest={"live": spec},
            candidates={"live": {"initial": {"assignment": {"T02": "f", "T01": "b"}, "cost": 29}}},
        )
        first, rules = dispatch(p, output="codes")
        h = first["items"][0]["details"]["handoff"]
        self.assertEqual(h["task_order"]["live"], ["T01", "T02"])
        self.assertEqual(h["offers"]["live"]["available"], ["initial"])
        rules.update(offer_sha256=h["offer_sha256"], select={"live": "initial"})
        result = check(p, rule={"handoff": rules})
        self.assertEqual(
            handoff.selected_bytes(result), b'{"live":{"assignment":"bf","cost":29,"penalty":0}}'
        )
        jobs["T01"] = {"large": {"cost": 5, "use": {}}}
        self.assertEqual(dispatch(p, output="codes")[0]["status"], "unsupported")

    def test_conflict_holds_back_all_output(self):
        p, opts, _ = preview()
        for independent in ("fail", "review"):
            r = check(p, rule=opts, independent=independent, reviewer="deepseek-v4.1-flash")
            self.assertIsNone(handoff.selected_bytes(r))
            self.assertEqual(r["status"], independent)
            h = r["items"][0]["details"]["handoff"]
            self.assertEqual(h["blocked_by"], independent)
            self.assertFalse(h["ready"])
            self.assertNotIn("content", h)

    def test_project_rechecks_before_emitting(self):
        p, opts, _ = preview()
        start = Path.cwd()
        with tempfile.TemporaryDirectory(dir=Path.home() if os.name == "nt" else None) as folder:
            try:
                os.chdir(folder)
                Path("choose.json").write_bytes(canon(p).encode())
                plan = dict(
                    files={"choose": {"name": "choose.json", "rules": opts, "independent": "fail"}},
                    groups={"group": ["choose"]},
                    reviewer="step-5",
                )
                r = cv.project(io.BytesIO(canon(plan).encode()))
                self.assertIn("files", r, r.get("summary"))
                self.assertFalse(r["files"]["choose"]["audit"]["handoff"]["ready"])
                self.assertNotIn("content", r["files"]["choose"]["audit"]["handoff"])
                self.assertNotEqual(r["status"], "pass")
            finally:
                os.chdir(start)

    def test_audit_content_returned_by_hash_not_quoted_in_preview(self):
        sample = samples.example("quality-audit")["input"]
        p = dict(manifest={"q": sample["spec"]}, candidates={"q": sample["candidates"]})
        r, opts = dispatch(p)
        h = r["items"][0]["details"]["handoff"]
        self.assertNotIn("preview", h["offers"]["q"])
        opts.update(offer_sha256=h["offer_sha256"], select={"q": "proposal"})
        r = check(p, rule={"handoff": opts})
        self.assertEqual(handoff.selected_bytes(r), canon({"q": sample["candidates"]["second"]}).encode())

    def test_stdout_contains_only_verified_json(self):
        p, opts, view = preview()
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "package.json"
            path.write_bytes(canon(p).encode())
            cmd = [sys.executable, "-IB", cv.__file__, "check", str(path), "--emit-selected", "--rules"]

            def execute(config):
                return subprocess.run(cmd + [canon(config)], capture_output=True, timeout=20)

            plain = execute(view["rules"])
            self.assertNotEqual(plain.returncode, 0)
            self.assertEqual(plain.stdout, b"")
            good = execute(opts)
            self.assertEqual(good.returncode, 0, good.stderr)
            self.assertEqual(good.stdout, handoff.selected_bytes(check(p, rule=opts)))
            self.assertIn(b"CV", good.stderr)
            opts["handoff"]["offer_sha256"] = "f" * 64
            self.assertEqual(execute(opts).stdout, b"")
            self.assertEqual(path.read_bytes(), canon(p).encode())


if __name__ == "__main__":
    unittest.main()
