"""CAD regressions with independently specified local and world geometry."""
from pathlib import Path
import math
import tempfile
import unittest

import ezdxf

from cv_checks import cad


class DrawingQuality(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "assembly.dxf"
        self.doc = ezdxf.new("R2000", units=4)

    def measure(self, rules):
        self.doc.saveas(self.path)
        details, failed, pending = {}, {}, []

        def check(field, expected, actual, ok=None):
            if not (expected == actual if ok is None else ok):
                failed[field] = (expected, actual)

        cad.drawing(self.path, rules, details, check, pending)
        return details, failed, pending

    def test_nested_array_spacing(self):
        valve = self.doc.blocks.new("VALVE")
        valve.add_line((0, 0), (1, 0))
        rack = self.doc.blocks.new("RACK")
        rack.add_blockref("VALVE", (0, 0), dxfattribs=dict(column_count=2, column_spacing=10))
        self.doc.modelspace().add_blockref("RACK", (100, 30), dxfattribs=dict(xscale=2, yscale=2))
        target = dict(lines=[[100, 30, 102, 30], [120, 30, 122, 30]], tolerance_mm=.01)
        d, failed, pending = self.measure(target)
        self.assertEqual(d["lines"], target["lines"])
        self.assertFalse(failed or pending)
        target["lines"][1] = [110, 30, 112, 30]
        d, failed, _ = self.measure(target)
        self.assertIn("lines", failed)
        self.assertEqual(d["geometry_matches"]["lines"]["unmatched_actual"], [2])

    def test_row_and_column_array_with_reflection_and_rotation(self):
        valve = self.doc.blocks.new("V", base_point=(5, 5))
        valve.add_line((5, 5), (6, 5))
        rack = self.doc.blocks.new("R")
        rack.add_blockref("V", (1, 2), dxfattribs=dict(column_count=2, column_spacing=3,
                                                     row_count=2, row_spacing=4, rotation=90))
        self.doc.modelspace().add_blockref("R", (100, 30), dxfattribs=dict(
            xscale=-2, yscale=3, rotation=90))
        # Local centres (1,2), (1,5), (-3,2), (-3,5), with +Y unit vectors.
        # The outer transform maps (x,y) to (100-3*y, 30-2*x).
        lines = [[94, 28, 91, 28], [85, 28, 82, 28], [94, 36, 91, 36], [85, 36, 82, 36]]
        d, failed, pending = self.measure(dict(lines=lines, tolerance_mm=.01))
        self.assertFalse(failed or pending, (d, pending))
        self.assertEqual(d["blocks"], {"R": 1})
        self.assertEqual(d["entities"], {"LINE": 4})

    def test_composed_scales_and_mirrored_arc(self):
        valve = self.doc.blocks.new("V")
        valve.add_circle((1, 0), 2)
        valve.add_arc((1, 0), 3, 350, 45)
        rack = self.doc.blocks.new("R")
        rack.add_blockref("V", (3, 0), dxfattribs=dict(xscale=2))
        ref = self.doc.modelspace().add_blockref("R", (0, 5), dxfattribs=dict(xscale=-.5))
        # Combined mirror restores equal radii and changes the arc orientation.
        d, failed, pending = self.measure(dict(circles=[[-2.5, 5, 2]],
                                              arcs=[[-2.5, 5, 3, 135, 190]], tolerance_mm=0))
        self.assertFalse(failed or pending, (d, pending))
        ref.dxf.xscale = -.6
        d, failed, _ = self.measure(dict(entities={"ELLIPSE": 2}))
        self.assertFalse(failed)
        self.assertEqual(d["circles"], [])

    def test_clipped_block_requires_review(self):
        from ezdxf.xclip import XClip
        block = self.doc.blocks.new("VALVE")
        block.add_line((-5, 0), (5, 0))
        ref = self.doc.modelspace().add_blockref("VALVE", (0, 0))
        clip = XClip(ref)
        clip.set_block_clipping_path([(-1, -1), (1, 1)])
        clip.enable_clipping()
        d, failed, pending = self.measure(dict(lines=[[-5, 0, 5, 0]], tolerance_mm=.01))
        self.assertFalse(failed)
        self.assertTrue(pending)
        self.assertNotIn("geometry_reference", d)

    def test_far_from_origin_arc_and_endpoints(self):
        self.doc.modelspace().add_arc((1e8, 1e8), .005, 350, 70)
        d, failed, pending = self.measure(dict(arcs=[[1e8, 1e8, .005, -10, 70]], tolerance_mm=.0001))
        self.assertFalse(failed or pending, d)
        self.assertFalse(cad.matched([[0, 0, 1, 0, 1e-8]], [[0, 0, 1, 0, 360-1e-8]], "arcs", 0))
        self.assertTrue(cad.matched([[0, 0, 1, -90, 270]], [[0, 0, 1, 270, 630]], "arcs", 0))

    def test_error_witness_is_not_first_three_good_rows(self):
        for x in (1, 2, 3, 7):
            self.doc.modelspace().add_line((x, 0), (x, 2))
        target = dict(lines=[[x, 0, x, 2] for x in (1, 2, 3, 4)], tolerance_mm=.01)
        d, failed, _ = self.measure(target)
        expected, actual = failed["lines"]
        self.assertEqual(expected["row"], 4)
        self.assertEqual(actual["geometry"], [7, 0, 7, 2])
        self.assertEqual(d["geometry_matches"]["lines"]["unmatched_expected"], [4])

    def test_reversed_line_measured_tolerance(self):
        expected = [[156.698872, -60.803633, 290.168895, 18.436509]]
        actual = [[290.1688951687391, 18.436509380268895, 156.65087237861954, -60.803632531625226]]
        match = cad.geometry_match(expected, actual, "lines", .05)
        self.assertTrue(match["matched"])
        self.assertAlmostEqual(match["max_delta_mm"], .04799962138)
        self.assertFalse(cad.matched(expected, actual, "lines", .047))
        self.assertFalse(cad.matched(expected * 2, actual + [[0, 0, 1, 1]], "lines", .05))

    def test_duplicate_and_missing_rows(self):
        target = [[0, 1, 2], [2, 1, 2]]
        duplicate = cad.geometry_match(target, target + [target[1]], "circles", 0)
        self.assertFalse(duplicate["matched"])
        self.assertEqual(duplicate["unmatched_actual"], [3])
        missing = cad.geometry_match(target, [target[0]], "circles", 0)
        self.assertFalse(missing["matched"])
        self.assertEqual(missing["unmatched_expected"], [2])
        self.assertTrue(cad.geometry_match([], [], "lines", 0)["matched"])

    def test_nonuniform_bulge_expands_to_line_and_ellipse(self):
        block = self.doc.blocks.new("V")
        block.add_lwpolyline([(0, 0, .5), (1, 0, 0), (1, 1, 0)], format="xyb")
        self.doc.modelspace().add_blockref("V", (0, 0), dxfattribs=dict(xscale=2))
        d, failed, pending = self.measure(dict(entities={"ELLIPSE": 1, "LINE": 1},
                                             lines=[[2, 0, 2, 1]], tolerance_mm=.01))
        self.assertFalse(failed or pending, (d, failed, pending))

    def test_repeated_zero_spacing_needs_review(self):
        block = self.doc.blocks.new("V")
        block.add_line((0, 0), (1, 0))
        self.doc.modelspace().add_blockref("V", (0, 0), dxfattribs=dict(column_count=2, column_spacing=0))
        d, failed, pending = self.measure(dict(blocks={"V": 1}))
        self.assertFalse(failed)
        self.assertTrue(pending)
        self.assertNotIn("geometry_reference", d)

    def test_confirmation_considers_counts_text_and_geometry(self):
        self.doc.modelspace().add_line((0, 1), (1, 1))
        self.doc.modelspace().add_text("Valve A")
        d, _, pending = self.measure({})
        d.update(format="dxf", check="cad", pending=pending)
        rules = dict(entities={"LINE": 1}, lines=[[1, 1, 0, 1]], tolerance_mm=.01, no_text=True)
        result = cad.confirm(d, rules)
        self.assertEqual(result["status"], "fail")
        self.assertIn("entities", result["summary"])
        self.assertIn("text_count", result["summary"])
        self.assertNotIn("lines", result["summary"])
        self.assertIsNone(cad.confirm(dict(d, lines=[]), rules))
        self.assertIsNone(cad.confirm(dict(d, truncated=True), rules))
        self.assertIsNone(cad.confirm(dict(d, format="dwg"), rules))
        self.assertIsNone(cad.confirm(dict(d, unknown=["IMAGE"]), rules))
        self.assertIsNone(cad.confirm(dict(d, pending=["unit"]), rules))

    def test_confirmation_reassigns_and_ignores_first_verdict(self):
        for x in (.07, -.07):
            self.doc.modelspace().add_line((x, 0), (2, 2))
        d, _, pending = self.measure({})
        d.update(format="dxf", check="cad", pending=pending, technical_pass=False)
        rules = dict(lines=[[0, 0, 2, 2], [.15, 0, 2, 2]], tolerance_mm=.1)
        self.assertEqual(cad.confirm(d, rules)["status"], "pass")
        d["technical_pass"] = True
        rules["tolerance_mm"] = .075
        self.assertEqual(cad.confirm(d, rules)["status"], "fail")


class AssemblyQuality(unittest.TestCase):
    def measure(self, cubes, clearance=0):
        from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
        from OCP.STEPControl import STEPControl_Writer, STEPControl_AsIs
        from OCP.gp import gp_Pnt
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "rack.stp"
            writer = STEPControl_Writer()
            for x, y, z, side in cubes:
                shape = BRepPrimAPI_MakeBox(gp_Pnt(x, y, z), side, side, side).Shape()
                writer.Transfer(shape, STEPControl_AsIs)
            writer.Write(str(p))
            d, failed, pending = {}, [], []

            def check(field, expected, actual, ok=None):
                if not (expected == actual if ok is None else ok):
                    failed.append(field)

            cad.solid(p, dict(no_interference=True, min_clearance_mm=clearance), d, check, pending)
            return d, failed, pending

    def test_pair_pruning_does_not_replace_diagonal_distance(self):
        d, failed, pending = self.measure([(0, 0, 0, 10), (13, 14, 0, 10), (30, 0, 0, 10)], 5)
        self.assertFalse(failed or pending, (d, pending))
        self.assertEqual(d["separated_box_pairs"], 3)
        self.assertEqual(d["boolean_pairs"], 0)
        self.assertAlmostEqual(d["min_clearance_mm"], math.hypot(3, 4))
        self.assertEqual(len(d["pairs"]), 3)

    def test_contained_part_must_run_boolean(self):
        d, failed, _ = self.measure([(0, 0, 0, 10), (3, 3, 3, 2), (20, 0, 0, 5)])
        self.assertEqual(d["boolean_pairs"], 1)
        self.assertEqual(d["separated_box_pairs"], 2)
        self.assertEqual(failed, ["max_overlap_mm3"])
        self.assertAlmostEqual(d["max_overlap_mm3"], 8)

    def test_near_contact_must_not_silently_pass(self):
        d, failed, pending = self.measure([(0, 0, 0, 10), (10-1e-7, 0, 0, 10)])
        self.assertTrue(failed or pending, d)
        _, failed, pending = self.measure([(0, 0, 0, 10), (10, 0, 0, 10)], 1e-9)
        self.assertTrue(failed or pending)

    def test_confirmation_needs_complete_distinct_pairs(self):
        d, _, pending = self.measure([(0, 0, 0, 10), (13, 14, 0, 10), (30, 0, 0, 10)])
        d.update(check="cad", format="step", pending=pending)
        rules = dict(solids=3, size_mm=[40, 24, 10], tolerance_mm=.01, volume_mm3=3000,
                     volume_tolerance_mm3=.01, no_interference=True, min_clearance_mm=5)
        self.assertEqual(cad.confirm(d, rules)["status"], "pass")
        self.assertEqual(cad.confirm(d, dict(rules, volume_mm3=2000))["status"], "fail")
        self.assertEqual(cad.confirm(d, dict(rules, min_clearance_mm=5.1))["status"], "fail")
        self.assertIsNone(cad.confirm(dict(d, valid=False), rules))
        self.assertIsNone(cad.confirm(dict(d, pairs=d["pairs"][:-1]), rules))
        self.assertIsNone(cad.confirm(dict(d, pairs=d["pairs"][:2] + d["pairs"][:1]), rules))
        self.assertIsNone(cad.confirm(dict(d, min_clearance_mm=7), rules))
