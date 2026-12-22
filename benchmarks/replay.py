"""Reproduce the technical observations and paired accuracy without a model."""
from pathlib import Path
import json, csv, sys, tempfile
here = Path(__file__).resolve().parent
sys.path.insert(0, str(here.parent / "codeverify-stepcode"))
import portable
cases = json.loads((here/"cases.json").read_text())
scores = json.loads((here/"results.json").read_text())
with (here/"decisions.csv").open(encoding="utf-8-sig") as f:
    rows = list(csv.reader(f))[1:]
db = {(r[0], r[1]):r[2:] for r in rows}
assert len(rows)==len(db)==sum(map(len,cases.values()))==96
with tempfile.TemporaryDirectory() as work:
    p = Path(work)/"subject.json"
    for key, group in cases.items():
        payload = {}
        for i, item in group.items():
            truth, raw, final, content, after, measured = db[key,i]
            assert int(truth)==item["gold"] and measured==str(bool(item["gold"]))
            payload[i]=dict(data=item["data"],original={"":None,"True":True,"False":False}[raw],final=final=="True")
        p.write_text(json.dumps(payload))
        rules={"indexed_review":{"ids":list(group),"kind":"room" if key.startswith("game") else "tetra"}}
        state="fail" if any(x["original"] is False for x in payload.values()) else "review" if any(x["original"] is None for x in payload.values()) else "pass"
        r=portable.run([str(p)],rules,independent=state,reviewer="step-5")
        detail=r["items"][0]["details"]
        assert not detail["pending"]
        assert all(detail["records"][i]["measured"] is bool(x["gold"]) for i,x in group.items())
for label, j in [("严格编号",1),("仅看内容",3)]:
    for key, score in scores[label].items():
        answers=[row for (batch,_),row in db.items() if key=="all" or batch.startswith(key)]
        a,b=[sum(r[col]==str(bool(int(r[0]))) for r in answers) for col in (j,j+1)]
        assert (len(answers),a,b)==(score["n"],score["base"],score["after"])
    print(label, a,"->",b,"/",len(answers))
