"""Try the installed checks on two bundled examples. Uses no network or model."""

import argparse
import copy
import json
import sys
import tempfile
from decimal import Decimal
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "codeverify-stepcode"))
import portable


def ensure(ok, why):
    if not ok:
        raise SystemExit(why)


def read(name):
    return json.loads((HERE / name).read_bytes())


def inspect(path, rules):
    before = path.read_bytes()
    result = portable.run([str(path)], rules)
    ensure(before == path.read_bytes(), "原件发生变化，请停止并核对。")
    row = result["items"][0]
    return result["status"], row


def revisions():
    rules = read("changes.json")
    path = HERE / "delivered.json"
    status, row = inspect(path, rules)
    ensure(status == "fail" and len(row["issues"]) == 1, "请核对示例和版本。")
    issue = row["issues"][0]
    actual, expected = issue["actual"], issue["expected"][1]
    ensure(actual == 28 and expected == 30 and "D7" in issue["next"], "未复现指定变更。")
    print(f"未通过 · {issue['next']}  应交{expected}份，实交{actual}份，少了{expected - actual}份。")
    corrected = read(path.name)
    corrected["result"]["qty"] = expected
    with tempfile.TemporaryDirectory() as td:
        dst = Path(td).resolve() / "second.json"
        dst.write_text(json.dumps(corrected, ensure_ascii=False), encoding="utf-8")
        status, _ = inspect(dst, copy.deepcopy(rules))
        ensure(status == "pass", "临时副本仍有差异。")
        print(f"复验通过 · 临时副本改到{expected}份，4项条件符合。原文件保持不变。")


def drawing():
    rules = read("rules.json")
    status, item = inspect(HERE / "plate-02.dxf", rules)
    if status in ("unsupported", "review"):
        raise SystemExit(item["summary"] + "。请用已装好CAD依赖的Python重试，见本目录说明。")
    ensure(status == "fail", "未复现孔位超差，请核对文件和版本。")
    data = item["details"]
    pair = data["geometry_matches"]["circles"]
    ensure(pair["unmatched_actual"] == pair["unmatched_expected"] == [2], "未复现第二个孔位。")
    x0 = Decimal(str(rules["cad"]["circles"][1][0]))
    x1 = Decimal(str(round(data["circles"][1][0], 8)))
    tol = Decimal(str(rules["cad"]["tolerance_mm"]))
    err = abs(x0 - x1)
    ensure(err > tol, "横向偏差未超限。")
    print(f"未通过 · 2号孔 X 目标 {x0:.2f} mm，实测 {x1:.2f} mm。")
    print(f"偏差 {err:.2f} mm，允许 {tol:.2f} mm，超出 {err - tol:.2f} mm。")
    print("仅核对本例指定的图块、文字与圆孔几何。原图保持不变。")


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--cad", action="store_true", help="run the bundled DXF instead")
    args = p.parse_args()
    if args.cad:
        drawing()
    else:
        revisions()
