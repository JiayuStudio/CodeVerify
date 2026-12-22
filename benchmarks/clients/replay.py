"""Regenerate blind inputs and measurements, score recorded client answers."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PROMPT = """仅做独立验收练习，不创建、修改或发布项目。可用文件工具阅读本附件，禁止编程、搜索、测量工具和插件。题目不含答案。
M01至M12各给两个闭四面体，每个含四个三维顶点。严格分离记1，接触或重叠记0。
G01至G12是平移矩形房间内质点完全弹性反射。首数组依次为宽、高、房间速度xy、质点初始坐标xy、质点世界速度xy、总秒数。房间初始左下角为原点。在房间系反射。
第二数组为待核对的全部碰撞事件，按绝对时刻升序，每项为[最简分子,正分母,[墙编号]]，左1右2下3上4，同刻并为一项编号升序，包括终点。回放完全正确记1，否则0。
请独立逐项思考，仅返回M和G两行各12位01串，依编号顺序，不确定也须选。
"""


def batch():
    db = json.loads((HERE.parent / "cases.json").read_bytes())
    return {f"{p}{i:02}": db[key][f"{p}{i:02}"] for key, p in
            (("mesh1", "M"), ("game1", "G")) for i in range(1, 13)}


def sheet(rows):
    return PROMPT + "".join(k + " " + json.dumps(item["data"], separators=(",", ":")) + "\n"
                            for k, item in rows.items())


def measure(rows, skill):
    with tempfile.TemporaryDirectory() as tmp:
        if skill:
            with zipfile.ZipFile(skill) as archive:
                archive.extractall(tmp)
            core = Path(tmp) / "scripts/core"
        else:
            core = ROOT / "codeverify-stepcode"
        sys.path.insert(0, str(core))
        from cv_checks.indexed import tetra, replay
        m = [tetra(v["data"])[1]["gap_axes"] for k,v in rows.items() if k.startswith("M")]
        g = [replay(v["data"], True)[1].get("first_difference", 0)
             for k,v in rows.items() if k.startswith("G")]
        return m,g


def verify_cli(entry, rows, bits, counts):
    # step-5 selects the indexed test path. It is not a claim of model identity.
    with tempfile.TemporaryDirectory() as tmp:
        for prefix, kind, field, values in (("M","tetra","gap_axes",counts[0]),
                                            ("G","room","first_difference",counts[1])):
            payload = {key: {"data": item["data"], "original": bit=="1"}
                       for (key,item), bit in zip(rows.items(),bits) if key.startswith(prefix)}
            name = prefix+".json"
            (Path(tmp)/name).write_text(json.dumps(payload), encoding="utf-8")
            rules = {"indexed_review": {"kind":kind,"ids":list(payload)}}
            run = subprocess.run([sys.executable, "-IB", str(entry.resolve()), "--file", name,
                                  "--independent", "fail", "--reviewer", "step-5",
                                  "--rules", json.dumps(rules)], cwd=tmp, capture_output=True,
                                 timeout=30)
            if run.returncode != 1:
                raise ValueError("Expected failed subjects in each batch")
            records = json.loads(run.stdout)["items"][0]["details"]["records"]
            if [records[k].get(field,0) for k in payload] != values:
                raise ValueError("Bundled CLI drift")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--skill", type=Path, help="trusted locally built Skill ZIP")
    parser.add_argument("--entry", type=Path, help="replay with the trusted mobile script")
    parser.add_argument("--sheet", action="store_true")
    parser.add_argument("--measure", action="store_true")
    args = parser.parse_args()
    rows = batch()
    if args.sheet:
        sys.stdout.buffer.write(sheet(rows).encode())
        return
    m,g = measure(rows, args.skill)
    print("M gap_axes", *m)
    print("G first_difference (0 if identical)", *g)
    if args.measure:
        return
    gold = [v["gold"] for v in rows.values()]
    if [int(n>0) for n in m]+[int(n==0) for n in g] != gold:
        raise ValueError("Measurement mismatch")
    answers = json.loads((HERE / "results.json").read_bytes())
    if not answers:
        raise ValueError("Empty client comparison")
    for name, data in answers.items():
        print(name)
        trials = []
        for phase in ("first", "review", "assisted"):
            bits = data[phase]
            if len(bits) != 24 or set(bits)-set("01"):
                raise ValueError(phase)
            hit = [int(x)==y for x,y in zip(bits,gold)]
            print(phase, sum(hit[:12]), sum(hit[12:]), sum(hit),
                  "errors", [k for k,h in zip(rows,hit) if not h])
            trials.append(hit)
        if args.entry:
            verify_cli(args.entry, rows, data["first"], (m,g))
        if data["gap_axes"] != m or data["first_difference"] != g:
            raise ValueError("Reported measurements differ from local replay")
        for source in (0,1):
            pairs = list(zip(trials[source], trials[-1]))
            fixed, lost = pairs.count((False,True)), pairs.count((True,False))
            print(("first","review")[source], "to assisted", fixed, "fixed", lost,
                  "lost", round(100*(fixed-lost)/len(pairs),2), "pp")


if __name__ == "__main__":
    main()
