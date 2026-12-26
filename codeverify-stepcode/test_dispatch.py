"""Differential tests for late assignment changes, quotas and replayable evidence."""

from copy import deepcopy
from itertools import product
from random import Random
from unittest import TestCase
from unittest.mock import patch

from cv_checks import dispatch, dispatch_proof, handoff
from cv_checks.trace import fingerprint
from test_quality import check, example


def random_spec(r):
    n = r.randint(1, 6)
    ids = [str(j) for j in range(r.randint(2, 4))]
    jobs = {f"T{j}": {key: r.randint(-4, 7) for key in ids if r.randrange(4)} for j in range(n)}
    slots = {}
    previous = {}

    def bounds():
        return sorted([r.randrange(n + 1), r.randrange(n + 1)]) if r.randrange(3) else [0, n]

    for i in range(2):
        slots["g" + str(i)] = {"quota": bounds()}
    slots["g0"]["parent"] = "top"
    slots["g1"]["parent"] = "top"
    slots["top"] = {"quota": [0, n]}
    for i, key in enumerate(ids):
        slots[key] = {"quota": bounds(), "parent": "g" + str(i % 2)}
    for j in jobs:
        previous[j] = r.choice(ids + ["retired"])
    return dict(
        kind="dispatch",
        jobs=jobs,
        slots=slots,
        previous=previous,
        locked=[j for j in jobs if r.randrange(9) == 0],
        priority=r.choice(["changes", "cost"]),
    )


def brute(spec):
    # Exhaust the original choices. No normalization, prices, residual capacities or proof helper.
    jobs = list(spec["jobs"])
    result = None
    for pick in product(*(spec["jobs"][j] for j in jobs)):
        chosen = dict(zip(jobs, pick))
        if any(chosen[j] != spec["previous"][j] for j in spec["locked"]):
            continue
        uses = dict.fromkeys(spec["slots"], 0)
        for slot in pick:
            while slot is not None:
                uses[slot] += 1
                slot = spec["slots"][slot].get("parent")
        if any(not b["quota"][0] <= uses[k] <= b["quota"][1] for k, b in spec["slots"].items()):
            continue
        cost = sum(spec["jobs"][j][k] for j, k in chosen.items())
        changed = sum(chosen[j] != old for j, old in spec["previous"].items())
        key = (cost, changed) if spec["priority"] == "cost" else (changed, cost)
        if result is None or key < result:
            result = key
    if result is None:
        return None
    return result if spec["priority"] == "cost" else result[::-1]


def compare_small(spec):
    expected = brute(spec)
    result = dispatch.solve(spec)
    proposal = result["proposal"]
    if expected is None:
        assert proposal == {"infeasible": True}
        assert result["verification"]["deficit"] > 0
    else:
        assert (proposal["cost"], proposal["changes"]) == expected
        assert result["verification"]["lower_bound"] == result["verification"]["objective"]
    assert dispatch_proof.verify(spec, proposal, result["certificate"]) == result["verification"]
    return expected is not None


class DispatchTests(TestCase):
    def setUp(self):
        self.packet = example("dispatch")
        self.spec = self.packet["spec"]
        self.initial = self.packet["candidates"]["initial"]

    def test_priority_and_lock(self):
        out = check(self.packet)
        self.assertEqual(out["status"], "fail")
        self.assertIn("165 → 112", out["report"]["card"])
        rec = out["items"][0]["details"]["enhancement"]
        self.assertEqual(rec["solver"]["changed"], ["J02"])
        self.assertEqual(
            rec["proposal"], dict(assignment={"J01": "A", "J02": "C", "J03": "C"}, cost=112, changes=1)
        )
        self.assertEqual(rec["proposal_status"], "pass")
        self.spec["priority"] = "changes"
        self.assertEqual(check(self.packet)["status"], "pass")
        self.spec["jobs"]["J01"]["A"] = 10**12
        self.spec["jobs"]["J02"]["C"] = -(10**12)
        self.assertEqual(dispatch.solve(self.spec)["proposal"]["changes"], 0)
        self.spec["locked"] = []
        self.spec["priority"] = "cost"
        self.assertEqual(dispatch.solve(self.spec)["proposal"]["assignment"]["J01"], "B")

    def test_solver_free_certificate_and_edit(self):
        result = dispatch.solve(self.spec)
        candidate = dict(result["proposal"], certificate=result["certificate"])
        self.packet["candidates"]["initial"] = candidate
        with patch.object(dispatch, "solve", side_effect=AssertionError):
            self.assertEqual(check(self.packet, budget="check")["status"], "pass")
            self.spec["jobs"]["J02"]["B"] = -100
            self.assertEqual(check(self.packet, budget="check")["status"], "fail")
            del candidate["certificate"]
            self.assertEqual(check(self.packet, budget="check")["status"], "review")

    def test_infeasible_lower_capacity(self):
        self.spec["slots"]["local"]["quota"] = [2, 3]
        self.spec["slots"]["C"]["quota"] = [2, 3]
        out = dispatch.solve(self.spec)
        self.assertEqual(out["state"], "infeasible")
        self.assertEqual(out["verification"]["deficit"], 1)
        self.assertIn("缺口 1", check(self.packet)["report"]["card"])
        self.packet["candidates"]["initial"] = dict(infeasible=True, certificate=out["certificate"])
        self.assertEqual(check(self.packet, budget="check")["status"], "pass")
        self.spec["slots"]["C"]["quota"] = [1, 2]
        self.assertEqual(check(self.packet, budget="check")["status"], "fail")

    def test_unavailable_lock_cannot_be_silently_released(self):
        del self.spec["jobs"]["J01"]["A"]
        out = dispatch.solve(self.spec)
        self.assertEqual(out["state"], "infeasible")
        self.assertIn("J01", out["verification"]["forced_jobs"])
        self.assertEqual(check(self.packet)["status"], "fail")
        self.spec["locked"] = []
        self.assertEqual(dispatch.solve(self.spec)["state"], "optimal")
        self.spec["jobs"]["J02"] = {}
        self.assertEqual(dispatch.solve(self.spec)["state"], "infeasible")

    def test_inputs_and_proofs_reject_bad_types(self):
        for spec in (
            dict(self.spec, locked=["J01", "J01"]),
            dict(self.spec, locked=["Q"]),
            dict(self.spec, locked=[{}]),
            dict(self.spec, priority="costs"),
            dict(self.spec, slots={"x": {"parent": "x", "quota": [0, 1]}}),
            dict(self.spec, slots={"x": {"parent": "lost", "quota": [0, 1]}}),
            dict(self.spec, jobs=dict(self.spec["jobs"], J03={"local": 1})),
            dict(self.spec, jobs=dict(self.spec["jobs"], J03={"B": True})),
            dict(self.spec, slots=dict(self.spec["slots"], B={"quota": [8, 7]})),
        ):
            self.assertEqual(check(dict(self.packet, spec=spec))["status"], "unsupported")
        result = dispatch.solve(self.spec)
        for forged in [
            {},
            dict(prices={}),
            dict(prices=dict(result["certificate"]["prices"], B=True)),
            dict(prices=dict(result["certificate"]["prices"], C=10**20)),
        ]:
            with self.assertRaises(ValueError):
                dispatch_proof.verify(self.spec, result["proposal"], forged)
        for bad in [True, 112.0, "112"]:
            with self.assertRaises(ValueError):
                dispatch_proof.verify(self.spec, dict(result["proposal"], cost=bad), result["certificate"])

    def test_nested_cap_and_tied_optima(self):
        spec = dict(
            kind="dispatch",
            jobs={"J1": {"A": 0, "B": 100}, "J2": {"A": 0, "B": 100}},
            slots={"A": {"parent": "P", "quota": [0, 2]}, "P": {"quota": [0, 1]}, "B": {"quota": [0, 2]}},
        )
        result = dispatch.solve(spec)
        self.assertEqual(result["proposal"]["cost"], 100)
        self.assertNotEqual(set(result["certificate"]["prices"].values()), {0})
        for one, two in [("A", "B"), ("B", "A")]:
            initial = dict(assignment={"J1": one, "J2": two}, cost=100, changes=0)
            row = dispatch.compare(spec, dict(initial=initial), "standard")
            self.assertEqual(row["action"], "retain")
            self.assertEqual(row["proposal"], initial)

    def test_locked_and_cost_conflicts(self):
        self.initial["assignment"] = {"J01": "B", "J02": "C", "J03": "C"}
        self.initial["cost"] = 92
        self.initial["changes"] = 2
        result = check(self.packet)
        row = result["items"][0]["details"]["enhancement"]
        self.assertEqual(row["assessments"]["initial"]["errors"][0]["locked"], "J01")
        self.assertNotIn("cost_reduction", row)
        self.packet["candidates"]["initial"] = {"infeasible": True}
        self.assertEqual(check(self.packet)["status"], "fail")
        self.packet["candidates"]["initial"] = dict(assignment=self.spec["previous"], cost=164, changes=0)
        self.assertEqual(check(self.packet)["status"], "fail")

    def test_handoff_rechecks_selection(self):
        p = dict(manifest={"Job": self.spec}, candidates={"Job": self.packet["candidates"]})
        settings = dict(
            manifest_sha256=fingerprint(p["manifest"]), candidates_sha256=fingerprint(p["candidates"])
        )
        row = check(p, rule=dict(handoff=settings))["items"][0]["details"]["handoff"]
        settings.update(offer_sha256=row["offer_sha256"], select={"Job": "proposal"})
        ok = check(p, rule=dict(handoff=settings))
        self.assertEqual(ok["status"], "pass")
        self.assertIn(b'"cost":112', handoff.selected_bytes(ok))
        changed = deepcopy(p)
        changed["manifest"]["Job"]["locked"].append("J02")
        self.assertEqual(check(changed, rule=dict(handoff=settings))["status"], "fail")

    def test_oracle(self):
        r = Random(196127)
        count = sum(compare_small(random_spec(r)) for _ in range(450))
        self.assertGreater(count, 5)
        self.assertLess(count, 445)
