"""One change per example, then restore the original file. No external action is taken."""

import argparse
import json
import re
import sys
import tempfile
from copy import deepcopy
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from engines import ROOT, check, read, snapshot

# Key, location, expected snapshot value, wrong value, what the verifier must notice.
VARIANTS = {
    "ui": ("nodes/pay/box/0", 8, 11, "按钮水平偏移3像素，超过2像素容差"),
    "flow": ("reopened/name", "test", "old", "页面重开后出现旧值"),
    "database": ("tables/orders/0/cents", 940, 900, "订单金额仍是写入前的旧值"),
    "ledger": ("rows/1/id", "B", "A", "凭证编号重复，总额不变"),
    "api": ("readback/0", "A", "B", "接口返回成功，回读订单号不符"),
    "automation": ("readback/A", "2027-01-10", "2027-01-11", "执行完成，目标日期偏后一天"),
    "backup": ("restored/score.txt/bytes", 3, 2, "恢复后的文件少了一个字节"),
    "game": ("save", 6, 5, "存档余额与事件回放不符"),
    "manufacture": ("size_um/0", 40000, 40051, "尺寸偏差51微米，超过50微米容差"),
    "media": ("sync_ms", 15, 51, "声画错位超过50毫秒"),
    "knowledge": ("claims/0/quote", "19点", "18点", "引文与来源的开场时间不符"),
    "release": ("version", "1.2.0", "1.1.0", "发布包版本号落后"),
    "runtime": ("exit", 0, 1, "测试记录为通过，程序退出码异常"),
    "browser": ("runs/0/after/ticket", "TK02", "TK01", "手机视口保存后刷新，票号退回旧值"),
    "completion": ("files/ticket.csv/size", 4, 3, "交付的文件低于最小长度"),
    "file_guard": ("events/1/destination", "frontdesk", "other", "传送记录中的接收方不符"),
    "persistence": ("retry/0/qty", 4, 8, "重试后库存从4件变成8件"),
    "workflow": ("events/2/result", "done", "failed", "复核重试失败后仍记录发货"),
    "performance": ("samples/0/ms", 30, 101, "单次时延比上限多1毫秒"),
    "crossfile": ("documents/invoice/fields/buyer", "海岸剧场", "内陆剧场", "订单和发票客户不同"),
    "statistics": ("chart/all", 8333, 8334, "图表与重算比例相差万分之一"),
    "bom": ("drawing/P01", 24, 23, "图纸中少了一个销钉"),
    "factcheck": ("citations/seats/value", 320, 321, "引文正确，提取的座位数多了一个"),
    "terms": ("obligations/P1/due", "2026-12-02", "2026-12-03", "约定付款日期晚了一天"),
    "directives": ("result/qty", 7, 6, "成品数量与生效要求不符"),
    "document": ("pages/0/boxes/0/font_pt1000", 18000, 10900, "正文字号低于要求的11磅"),
    "presentation": ("pages/0/charts/chart1.xml/0/1", 600, 601, "演示稿的图表数据偏差1"),
    "spreadsheet": ("sheets/Detail/cells/B3/value", 200, 201, "明细多了1，汇总缓存未更新"),
    "av_qc": ("anchors/2/1", 60005, 60041, "片尾声画偏差超过40毫秒"),
    "gameplay": ("loaded/balance", 6, 5, "加载存档后少了一个奖励点"),
}


def change(source, domain):
    path, old, new, _ = VARIANTS[domain]
    data = deepcopy(source)
    location = data
    parts = path.split("/")

    def slot(obj, name):
        return int(name) if type(obj) is list else name

    for name in parts[:-1]:
        location = location[slot(location, name)]
    key = slot(location, parts[-1])
    check(
        type(old) is type(location[key]) and location[key] == old and old != new, (domain, "source changed")
    )
    location[key] = new
    return data


def test(cv, version, folder, only=None):
    fixtures = ROOT / "examples/audit"
    plan = read(fixtures / "plan.json")["files"]
    check(len(plan) == 30 and plan.keys() == VARIANTS.keys(), "domain list")
    check(version in {"0.9.0", "1.0.0"}, "unexpected version")
    expected = ["unsupported"] * 3 if version == "0.9.0" else ["pass", "fail", "pass"]
    dst = folder / "evidence.json"
    failures = []
    for domain, case in plan.items():
        if only and only != domain:
            continue
        check(re.fullmatch(r"[a-z_0-9]+\.json", case["name"]), domain)
        source = (fixtures / case["name"]).read_bytes()
        faulty = json.dumps(change(json.loads(source), domain), ensure_ascii=False).encode("utf-8")
        states = []
        for payload in [source, faulty, source]:
            dst.write_bytes(payload)
            result = cv.run([str(dst)], deepcopy(case["rules"]))
            check(result["version"] == version and dst.read_bytes() == payload, domain)
            states.append(result["status"])
        print(domain, " → ".join(states), VARIANTS[domain][3])
        if states != expected:
            failures.append((domain, states))
    check(not failures, failures)
    print(version, 1 if only else len(plan), "domains checked")


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=sorted(VARIANTS))
    parser.add_argument("--legacy-root", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as name:
        root = Path(name).resolve()
        src = (
            snapshot(args.legacy_root, root / "legacy")
            if args.legacy_root
            else ROOT / "codeverify-stepcode"
        )
        sys.path.insert(0, str(src))
        import portable

        check(Path(portable.__file__).resolve() == (src / "portable.py").resolve(), "module")
        test(portable, "0.9.0" if args.legacy_root else "1.0.0", root, args.case)
