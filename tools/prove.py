"""Opt-in verification for two fixed, local Rattle models. No subject code or MCP.
The operator supplies a trusted installation and a workspace accessible to its sandbox.
"""

import argparse
import hashlib
import json
import os
import signal
import subprocess
import tempfile
from pathlib import Path

CHUNK = """#![total]
pub fn length(count: u64, start: u64) -> u64
    requires { start < count }
    ensures { 0 < result }
    ensures { result ≤ 32768 }
    ensures { start + result ≤ count }
    ensures { count ≤ start + 32768 → start + result ≡ count }
    ensures { start + 32768 ≤ count → result ≡ 32768 }
{
    let left = count - start;
    if left < 32768 { left } else { 32768 }
}
"""
GAP = """#![total]
pub fn gap(pocket: u64, tray: u64) -> u64
    requires { tray ≤ pocket }
    ensures { result + tray ≡ pocket }
{
    pocket - tray
}
"""


def goals(crate, labels):
    body = ["from RattleGenerated.Prelude use ThisTarget", "mod proofs ⦃this_target : ThisTarget⦄ where"]
    body.extend(f"from Rattle.{crate}.crate.needs use {k}-goal" for k in labels)
    for k in labels:
        body += [f"pub {k} {{𝓁}} : {k}-goal {{𝓁}}", f"{k} known = grind_qf"]
    return "\n".join(body) + "\n"


def model(kind, a, b, negative=False):
    if not 0 <= b <= a < 2**64 or kind == "chunk" and b == a:
        raise ValueError("需要u64范围的有效参数，分块起点须小于总帧数")
    if kind == "chunk":
        lib = CHUNK
        fn = "length"
        labels = ["length-overflow_sub-left", "length-returns"] + [
            "length-returns-clause-unnamed-" + str(i) for i in range(2, 6)
        ]
        expected = min(a - b, 32768)
        if negative:
            lib = lib.replace(
                "left < 32768 { left } else { 32768 }", "left < 32767 { left } else { 32767 }"
            )
    elif kind == "gap":
        lib = GAP
        fn = "gap"
        labels = ["gap-overflow_sub-result", "gap-returns"]
        expected = a - b
        if negative:
            lib = lib.replace("pocket - tray", "pocket - pocket")
    else:
        raise ValueError("未知证明模型")
    main = f"#![total]\nfn main() -> u8 {{\n    let _n = limit::{fn}({a}, {b});\n    0\n}}\n"
    return {
        "limit/src/lib.rt": lib,
        "limit/proofs/Lib.antt": goals("limit", labels),
        "app/src/main.rt": main,
        "app/proofs/Lib.antt": goals("app", [f"main-{fn}-_n-requires"]),
    }, expected


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def verify(opt, negative=False):
    sources, expected = model(opt.kind, opt.a, opt.b, negative)
    compiler = opt.compiler.resolve(strict=True)
    driver = opt.driver.resolve(strict=True)
    with tempfile.TemporaryDirectory(dir=opt.work.resolve(strict=True), prefix="proof-") as directory:
        root = Path(directory)
        for rel, body in sources.items():
            f = root / rel
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(body, encoding="utf8")
        verdict = root / "verified.mir"
        cmd = [str(opt.sandbox.resolve(strict=True))] if opt.sandbox else []
        cmd += [
            "/bin/bash",
            str(driver),
            "--rattle",
            str(compiler),
            "--threads",
            "4",
            "--cache",
            str(opt.cache.resolve()),
            "--target",
            opt.target,
            "--mir",
            "--output",
            str(verdict),
            "limit=" + str(root / "limit"),
            "app=" + str(root / "app") + ",limit",
        ]
        with (root / "proof.log").open("w+b") as f:
            with subprocess.Popen(
                cmd,
                cwd=root,
                stdin=subprocess.DEVNULL,
                stdout=f,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            ) as p:
                try:
                    rc = p.wait(timeout=opt.timeout)
                except subprocess.TimeoutExpired:
                    os.killpg(p.pid, signal.SIGKILL)
                    p.wait()
                    raise
            f.seek(0)
            log = f.read(2**20).decode("utf8", "replace")
        ok = rc == 0 and verdict.is_file() and verdict.stat().st_size > 0 and "the verdict holds" in log
        rejected = bool(rc and "goal fails" in log and "returns" in log and "grind_qf" in log)
        report = dict(
            model=opt.kind,
            target=opt.target,
            arguments=[opt.a, opt.b],
            reference=expected,
            compiler=digest(compiler),
            driver=digest(driver),
            negative_control=negative,
            contract_sha256=hashlib.sha256(sources["limit/src/lib.rt"].encode()).hexdigest(),
            engine_exit=rc,
            proved=ok,
            counterexample=rejected,
            scope="仅限固定数学模型的MIR。输入来源、实际应用、输出文件和原生后端另验。",
        )
        if ok:
            report.update(level=5, mir_sha256=digest(verdict))
        elif rejected:
            report["example"] = next((s.strip()[:400] for s in log.splitlines() if "goal fails" in s), "")
        return report


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("kind", choices=("chunk", "gap"))
    cli.add_argument("a", type=int, help="总帧数或孔径（微米）")
    cli.add_argument("b", type=int, help="起始帧或零件宽度（微米）")
    for arg in ("compiler", "driver", "work", "cache", "sandbox"):
        cli.add_argument("--" + arg, type=Path, required=arg != "sandbox")
    cli.add_argument("--target", choices=["aarch64-macos", "x86_64-linux"], default="aarch64-macos")
    cli.add_argument("--actual", type=int, help="原始成品的独立实测值")
    cli.add_argument("--timeout", type=int, default=300)
    opt = cli.parse_args()
    try:
        if os.name != "posix" or not 1 <= opt.timeout <= 7200:
            raise ValueError("需要POSIX及有效超时")
        row = verify(opt)
        bad = verify(opt, True)
        result = dict(proof=row, mutant=bad, actual=opt.actual)
        state = "pass" if row["proved"] and bad["counterexample"] and not bad["proved"] else "review"
        if opt.actual is not None and opt.actual != row["reference"]:
            state = "fail"
        result["status"] = state
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        result = dict(status="unsupported", reason=type(exc).__name__)
    print(json.dumps(result, ensure_ascii=False))
    return {"pass": 0, "fail": 1, "review": 4, "unsupported": 2}[result["status"]]


if __name__ == "__main__":
    raise SystemExit(main())
