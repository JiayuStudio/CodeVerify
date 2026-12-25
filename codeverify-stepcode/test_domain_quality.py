"""Exercise evidence gaps, physical limits, and complete replays of synthetic mutations."""

import copy
import io
import json
import unittest
import wave

from cv_checks.audit_core import Report, canon, select_probes, sha
from cv_checks.domains import CHECKS
from cv_checks.samples import examples
from test_audit import check, read, rules


def audit(domain, *, requirements=None, observations=None):
    cfg = rules(domain)
    cfg["audit"]["expect"].update(requirements or {})
    subject = read(domain)
    subject.update(observations or {})
    return check(domain, subject, cfg)


class DomainQuality(unittest.TestCase):
    def test_equivalent_excel_ranges_and_misleading_totals(self):
        for formula in ("=SUM($B$2:$B$3)", "sum(b2:B3)", " SUM( $B2 : b$3 ) "):
            with self.subTest(formula=formula):
                self.assertEqual(
                    audit("ledger", observations=dict(formula=formula))["status"], "pass"
                )
        for formula in (
            "SUM(B2:B2)",
            "=SUM($B$2:$B$3)+0",
            "SUM(B2,B3)",
            "SUM(B2:B30)",
            "SUM(B2:C3)",
            "SUM(B2:B 3)",
            "SUM(B2:B$4)",
            "SUM(B2:B3)junk",
            None,
        ):
            with self.subTest(formula=formula):
                self.assertEqual(
                    audit("ledger", observations=dict(formula=formula))["status"], "fail"
                )

    def test_empty_observations_are_distinct_from_missing_evidence(self):
        for domain, observed in (
            ("api", dict(requests=[])),
            ("game", dict(events=[])),
            ("ledger", dict(rows=[])),
            ("media", dict(subtitles=[])),
            ("database", dict(tables={})),
            ("knowledge", dict(sources={})),
            ("release", dict(files={})),
        ):
            with self.subTest(domain=domain):
                self.assertEqual(audit(domain, observations=observed)["status"], "fail")
        probes = read("api")
        del probes["requests"][0]["ms"]
        self.assertEqual(check("api", probes)["status"], "review")
        probes["requests"][1]["ms"] = 301
        self.assertEqual(check("api", probes)["status"], "fail")
        layout = read("ui")
        del layout["nodes"]["pay"]["top"]
        self.assertEqual(check("ui", layout)["status"], "review")
        layout["nodes"]["pay"]["box"][0] = -1
        self.assertEqual(check("ui", layout)["status"], "fail")
        required = dict(dependencies=dict(client="3.2.0"))
        self.assertEqual(audit("release", requirements=required)["status"], "review")
        for actual, result in (({}, "fail"), ({"client": "3.2.0"}, "pass")):
            item = audit("release", requirements=required, observations=dict(dependencies=actual))
            self.assertEqual(item["status"], result)
        empty = dict(dependencies={})
        self.assertEqual(audit("release", requirements=empty, observations=empty)["status"], "pass")

    def test_limits_in_actual_units(self):
        for actual, wall, result in (
            (19980, 19981, "fail"),
            (20001, 20001, "pass"),
            (20000, 1199, "fail"),
            (20000, 1200, "pass"),
        ):
            x = dict(size_um=[40000, 30000, actual], walls_um=[wall])
            self.assertEqual(audit("manufacture", observations=x)["status"], result)
        limits = dict(max_silence_ms=4000, max_black_ms=4000)
        for observed, result in (
            (dict(black_ms=2001), "fail"),
            (dict(black_ms=2000), "pass"),
            (dict(silence_ms=2001), "fail"),
            (dict(silence_ms=2000), "pass"),
        ):
            self.assertEqual(
                audit("media", requirements=limits, observations=observed)["status"], result
            )

    def test_pcm_rounding_never_weakens_the_approved_maximum_or_json(self):
        audio = io.BytesIO()
        with wave.open(audio, "wb") as stream:
            stream.setparams((1, 2, 8000, 0, "NONE", ""))
            stream.writeframes(bytes(8001 * 2))  # 1000.125 ms of silence
        plan = dict(duration_ms=1000, tolerance_ms=0, max_silence_ms=1001)
        cfg = dict(audit=dict(domain="media", expect=plan))
        for suffix in (".wav", ".wave"):
            item = check("media", audio.getvalue(), cfg, suffix)
            self.assertEqual(item["status"], "pass", item)
            seen = {r["check"]: r["actual"] for r in item["details"]["records"]}
            self.assertEqual((seen["时长 ms"], seen["silence_ms"]), (1000, 1001))
        for length, result in ((1000, "pass"), (1001, "fail")):
            x = dict(duration_ms=1000, silence_ms=length)
            self.assertEqual(check("media", x, cfg)["status"], result)
        plan["max_silence_ms"] = 1000
        self.assertEqual(check("media", audio.getvalue(), cfg, ".wav")["status"], "fail")

    def test_single_pixel_and_threshold_specific_probe(self):
        evidence = dict(
            reference="a" * 64,
            actual="b" * 64,
            size=[320, 480],
            changed=1,
            max_delta=2,
            box=[20, 30, 21, 31],
        )
        expect = dict(screenshot=dict(reference="a" * 64, max_changed=20))
        observed = dict(screenshot=evidence)
        item = audit("ui", requirements=expect, observations=observed)
        self.assertEqual(item["status"], "pass")
        shot = next(
            c for c in item["details"]["mutations"]["cases"] if c["fault"] == "像素变化超限"
        )
        self.assertEqual(shot["detected_by"], ["全图变化像素上限"])
        evidence["box"] = [20, 30, 50, 55]
        self.assertEqual(audit("ui", requirements=expect, observations=observed)["status"], "fail")
        evidence["changed"] = 2  # Two opposite corners can span a large box.
        self.assertEqual(audit("ui", requirements=expect, observations=observed)["status"], "pass")

    def test_hex_colors_retain_opacity_and_non_hex_literals(self):
        cfg = rules("ui")
        cfg["audit"]["expect"]["nodes"]["pay"]["color"] = "#aBc"
        layout = read("ui")
        for color, result in (
            ("#AAbbCC", "pass"),
            ("#abcf", "pass"),
            ("#AaBbCCFF", "pass"),
            ("#AABBCC00", "fail"),
            ("#AABBCD", "fail"),
            ("aabbcc", "fail"),
        ):
            layout["nodes"]["pay"]["color"] = color
            self.assertEqual(check("ui", layout, cfg)["status"], result)

    def test_comparisons_keep_scalar_and_nested_types(self):
        for a, b in ((True, 1), (False, 0), ([True], [1]), ({"n": 1}, {"n": True})):
            t = Report()
            t.eq("typed", a, b)
            self.assertEqual(t.status, "fail")

    def test_approved_delete_all_still_gets_challenged(self):
        plan = dict(tables=dict(users=dict(key="id", before=[dict(id=1)], delete=[1])), links=[])
        item = audit("database", requirements=plan, observations=dict(tables=dict(users=[])))
        self.assertEqual(item["status"], "pass")
        self.assertEqual(item["details"]["mutations"]["caught"], 1)
        malformed = read("database")
        malformed["tables"]["orders"][0] = None
        self.assertEqual(check("database", malformed)["status"], "fail")

    def test_incremental_probes_match_independent_full_replays(self):
        for name, approved, subject in examples():
            with self.subTest(domain=name):
                if name == "database":
                    approved.update(rollback=True, retry=True)
                    subject.update(
                        retry=subject["tables"],
                        rollback={k: v["before"] for k, v in approved["tables"].items()},
                    )
                if name == "ui":
                    approved["nodes"] = {f"control{i}": approved["nodes"]["pay"] for i in range(32)}
                    subject["nodes"] = {k: subject["nodes"]["pay"] for k in approved["nodes"]}
                    approved["screenshot"] = dict(reference="b" * 64, max_changed=0)
                    subject["screenshot"] = dict(
                        reference="b" * 64,
                        actual="b" * 64,
                        size=[320, 480],
                        changed=0,
                        max_delta=0,
                        box=None,
                    )
                before = canon(subject)
                baseline = Report()
                CHECKS[name](baseline, approved, subject)
                self.assertEqual(baseline.status, "pass")
                result = baseline.challenge(subject, lambda t, x: CHECKS[name](t, approved, x))
                self.assertEqual(canon(subject), before)
                self.assertEqual(result["generated"], result["caught"])
                if name == "ui":
                    self.assertEqual(result["generated"], 16)
                    self.assertIn("像素变化超限", {m["fault"] for m in result["cases"]})
                    self.assertTrue(any("control31" in m["path"] for m in result["cases"]))
                for (_, path, value), mutation in zip(
                    select_probes(baseline.probes), result["cases"], strict=True
                ):
                    # A JSON round trip deliberately removes aliases shared by the input fixtures.
                    alternate = json.loads(before)
                    node = alternate
                    for field in path[:-1]:
                        node = node[field]
                    node[path[-1]] = copy.deepcopy(value)
                    full = Report()
                    CHECKS[name](full, approved, alternate)
                    failures = [r["check"] for r in full.records if r["status"] == "fail"]
                    self.assertEqual(mutation["detected_by"], failures[:5], mutation)
                    self.assertTrue(failures)

    def test_full_event_list_never_generates_an_oversize_counterexample(self):
        events = [dict(id=str(i), delta=1) for i in range(2048)]
        expected = dict(initial=0, cap=3000, events=events)
        observed = dict(
            events=[dict(e, balance=i + 1, tick=i) for i, e in enumerate(events)], save=2048
        )
        packet = dict(baseline=expected, observed=observed)
        rule = dict(audit=dict(domain="game", expect_sha256=sha(canon(expected).encode())))
        item = check("game", packet, rule)
        self.assertEqual(item["status"], "pass")
        self.assertEqual(item["details"]["mutations"]["caught"], 3)


if __name__ == "__main__":
    unittest.main()
