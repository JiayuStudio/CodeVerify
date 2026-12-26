"""Offline walk-through of the shipped CLI. All inputs are synthetic."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

ENTRY = Path(__file__).resolve().parents[1] / "codeverify-stepcode" / "portable.py"
CASES = {
    "quality-allocation": "排期与成本",
    "quality-dispatch": "锁定承诺后的临时改派",
    "quality-expression": "计价公式",
    "quality-equivalence": "十亿个数量下的公式迁移",
    "quality-boundary": "跨档反例",
    "quality-audit": "回读对照",
    "quality-decisions": "审核表与对象",
    "handoff": "按编号交付",
}


def request(folder, code, *args):
    cmd = [sys.executable, "-IB", str(ENTRY), *args]
    proc = subprocess.run(cmd, cwd=folder, stdin=subprocess.DEVNULL, capture_output=True, timeout=60)
    if proc.returncode != code:
        raise RuntimeError(f"{args[0]} exit {proc.returncode}, expected {code}: {proc.stderr[-200:]!r}")
    return proc.stdout


def run(folder):
    target = folder / "example.json"
    print("离线演示 · 合成数据 · 只写临时目录")
    for name, title in CASES.items():
        sample = json.loads(request(folder, 0, "example", name))
        if sample["scope"] != "synthetic_example":
            raise ValueError("Unexpected sample")
        contents = json.dumps(sample["input"], ensure_ascii=False).encode("utf-8")
        target.write_bytes(contents)
        check = ("check", target.name, "--rules", json.dumps(sample["rules"]))
        report = json.loads(request(folder, 1, *check, "--brief"))
        print(f"\n{title}\n{report['report']['card']}")
        if target.read_bytes() != contents:
            raise RuntimeError("Original input was modified")
        if name != "handoff":
            continue
        preview = report["items"][0]["handoff"]
        choices = dict.fromkeys(preview["offers"], "proposal")
        rule = dict(sample["rules"]["handoff"], offer_sha256=preview["offer_sha256"], select=choices)

        def selected(code, action):
            return request(folder, code, "check", target.name, "--rules", json.dumps({"handoff": rule}), action)

        receipt = json.loads(selected(0, "--brief"))
        output = receipt["items"][0]["handoff"]
        raw = selected(0, "--emit-selected")
        digest = hashlib.sha256(raw).hexdigest()
        if not output["ready"] or output["content_sha256"] != digest or output["content"] != json.loads(raw):
            raise ValueError("Delivered content did not match the receipt")
        print(receipt["report"]["card"])
        print(f"交付内容已回读核对 · SHA-256 {digest}")
        choices[next(iter(choices))] = "hold"
        if selected(2, "--emit-selected") or target.read_bytes() != contents:
            raise RuntimeError("Hold failed")
        print("一项暂缓，整批交付输出0字节。原始文件未变。")


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    with tempfile.TemporaryDirectory(prefix="cv-demo-") as workspace:
        run(Path(workspace))
