"""Synthetic CAD checks with measured geometry, known damage and independent controls."""
from pathlib import Path
import tempfile
import unittest
import shutil
import subprocess
import ezdxf
import portable as cv
from cv_checks import cad


class Drawings(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.p = Path(tmp.name)/"symbol.dxf"
        self.doc = ezdxf.new("R2000",units=4)
        self.block = self.doc.blocks.new(name="V")
        self.block.add_line((0,0),(4,0))
        self.block.add_circle((0,0),1)
        self.ref = self.doc.modelspace().add_blockref("V",(20,10),dxfattribs=dict(rotation=90,xscale=-2,yscale=2))
        self.spec = dict(blocks={"V":1},entities={"LINE":1,"CIRCLE":1},no_text=True,
                         lines=[[20,2,20,10]],circles=[[20,10,2]],tolerance_mm=.01)

    def run_case(self, **extra):
        self.doc.saveas(self.p)
        return cv.run([str(self.p)],{"cad":self.spec},**extra)

    def test_transform_and_reference(self):
        self.assertEqual(self.run_case()["status"],"pass")
        r=cv.run([str(self.p)],{})
        self.assertEqual(r["status"],"review")
        geometry=r["items"][0]["details"]["geometry_reference"]
        self.block.add_line((0,0),(1,2))
        self.spec=dict(geometry,tolerance_mm=.01)
        self.assertEqual(self.run_case()["status"],"fail")

    def test_text_frame_and_conflict(self):
        self.block.add_text("P-2")
        self.block.add_lwpolyline([(1,1),(4,1),(4,4),(1,4)],close=True)
        r=self.run_case(independent="pass",reviewer="step-5")
        self.assertEqual(r["secondary"]["status"],"fail")
        self.assertEqual({x["code"] for x in r["items"][0]["issues"]},{"entities","text_count"})

    def test_missing_duplicate(self):
        self.doc.modelspace().add_blockref("V",(0,0))
        self.spec["blocks"]={"V":1,"P":1}
        self.assertEqual(self.run_case()["status"],"fail")

    def test_ambiguous_pairing(self):
        self.assertTrue(cad.matched([[0,0,2,2],[.15,0,2,2]],[[.07,0,2,2],[-.07,0,2,2]],"lines",.1))
        self.assertFalse(cad.matched([[0,0,2,2],[0,0,2,2]],[[0,0,2,2]],"lines",.1))

    def test_arc_wrap_and_units(self):
        self.doc.units=1
        self.doc.modelspace().add_arc((0,0),2,350,10)
        self.spec=dict(arcs=[[0,0,50.8,-10,10]],tolerance_mm=.001)
        self.assertEqual(self.run_case()["status"],"pass")
        self.doc.units=0
        self.assertEqual(self.run_case()["status"],"review")

    def test_invalid_inputs(self):
        for bad in ({"lines":[[1,2]]},{"tolerance_mm":1},{"blocks":{"V":True}},
                    {"no_text":False},{"solids":1},{"path":"x.dxf"}):
            self.assertEqual(cad.validate(".dxf",{}),{})
            with self.assertRaises(ValueError):
                cad.validate(".dxf",{"cad":bad})
        self.p.write_bytes(b"not a CAD drawing")
        self.assertIn(cv.run([str(self.p)])["status"],("review","unsupported"))
        self.assertEqual(cv.run([str(self.p)],{"width":100})["status"],"unsupported")

    def test_dwg_conversion(self):
        self.doc.saveas(self.p)
        dwg=self.p.with_suffix(".dwg")
        if not shutil.which("dxf2dwg"):
            dwg.write_bytes(b"AC1015")
            self.assertNotEqual(cv.run([str(dwg)])["status"],"pass")
            return
        subprocess.run(["dxf2dwg","-o",str(dwg),str(self.p)],check=True,capture_output=True,timeout=15)
        v=cv.run([str(dwg)],{"cad":self.spec})
        self.assertEqual(v["status"],"review",v)
        self.assertEqual(v["items"][0]["details"]["blocks"],{"V":1})
        self.spec["blocks"]={"V":2}
        self.assertEqual(cv.run([str(dwg)],{"cad":self.spec})["status"],"fail")


class Solids(unittest.TestCase):
    def run_pair(self, offset, **conditions):
        from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
        from OCP.STEPControl import STEPControl_Writer, STEPControl_AsIs
        from OCP.gp import gp_Pnt
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/"a.stp"
            w=STEPControl_Writer()
            for x in [0,offset]:
                w.Transfer(BRepPrimAPI_MakeBox(gp_Pnt(x,0,0),10,15,20).Shape(),STEPControl_AsIs)
            w.Write(str(p))
            return cv.run([str(p)],{"cad":dict(solids=2,no_interference=True,**conditions)})

    def test_volume_dimensions_clearance(self):
        r=self.run_pair(11,volume_mm3=6000,volume_tolerance_mm3=.01,size_mm=[21,15,20],tolerance_mm=.01,min_clearance_mm=.99)
        self.assertEqual(r["status"],"pass",r)
        self.assertAlmostEqual(r["items"][0]["details"]["min_clearance_mm"],1)

    def test_contact_vs_interference(self):
        r=self.run_pair(10,min_clearance_mm=.01)
        self.assertEqual([i["code"] for i in r["items"][0]["issues"]],["min_clearance_mm"])
        r=self.run_pair(9)
        self.assertEqual(r["status"],"fail")
        self.assertAlmostEqual(r["items"][0]["details"]["max_overlap_mm3"],300)

    def test_bad_solid_rules(self):
        for bad in ({"solids":True},{"volume_mm3":2},{"min_clearance_mm":-1},{"size_mm":[1,1,1]},{"lines":[]}):
            with self.assertRaises(ValueError):
                cad.validate(".step",{"cad":bad})
