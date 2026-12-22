from pathlib import Path
import unittest, tempfile, json, wave
import portable as cv

class Review(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
    def check(self, file, rules=None, prior="pass", reviewer="step-5", scope=None):
        return cv.run([str(file)],rules,independent=prior,reviewer=reviewer,independent_scope=scope)
    def test_office_and_astra(self):
        for ext in ("xlsx", "pptx"):
            f=self.root / ("file."+ext)
            cv.fixture(f,ext)
            for name in ("gpt-6.3-astra","unknown","step-5","gpt-6.2-sol","gpt-6.1-terra","gpt-6-luna"):
                result=self.check(f,None,"fail",name,"office_structure")
                if name in ("unknown","gpt-6.3-astra"):
                    self.assertEqual(result["status"],"fail")
                    self.assertNotIn("secondary",result)
                else:
                    self.assertEqual(result["resolution"],"structure_only",result)
                    self.assertEqual(result["independent"],"fail")
            self.assertEqual(self.check(f,None,"fail")["status"],"fail")
            cv.fixture(f,ext,broken=True)
            self.assertEqual(self.check(f)["status"],"fail")
    def test_room(self):
        f=self.root/"room.json"
        data={"G1":{"data":[[10,8,0,0,1,2,9,0,1],[[1,1,[2]]]],"original":False}}
        rule={"indexed_review":{"kind":"room","ids":["G1"]}}
        f.write_text(json.dumps(data))
        self.assertEqual(self.check(f,rule,"fail")["supplemental"],"review")
        self.assertEqual(self.check(f,rule,"pass","gpt-6.3-astra")["status"],"unsupported")
        data["G1"]["final"]=True
        f.write_text(json.dumps(data))
        self.assertEqual(self.check(f,rule,"fail")["supplemental"],"pass")
        rule["indexed_review"]["ids"].append("G2")
        self.assertEqual(self.check(f,rule)["status"],"unsupported")
    def test_mesh(self):
        f=self.root/"box.stl"
        cv.write_box(f)
        r=self.check(f,{"solid":True,"unit":"mm","size_mm":[40,30,20],"tolerance_mm":0})
        self.assertEqual(r["status"],"review")
        self.assertTrue(r["items"][0]["details"]["geometry_check"]["certified"])
    def test_exact(self):
        f=self.root/"data.json"
        f.write_text('{"x":true}')
        self.assertEqual(self.check(f,{"json_exact":{"x":1}})["status"],"fail")
        f=self.root/"test.py"
        f.write_text("def test(x): raise Exception()")
        self.assertEqual(self.check(f,{"python_signature":{"name":"test","args":["x"],"kwonly":[]}})["status"],"pass")
        f=self.root/"a.wav"
        with wave.open(str(f),"wb") as w:
            w.setparams((1,2,44100,3,"NONE",""))
            w.writeframes(bytes(6))
        spec={"pcm_wave":dict(rate=44100,channels=1,bits=16,frames=3)}
        self.assertEqual(self.check(f,spec)["status"],"review")
        spec["pcm_wave"]["frames"]=4
        self.assertEqual(self.check(f,spec)["status"],"fail")
