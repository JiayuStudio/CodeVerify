"""Opt-in local measurement for OWN trusted Python code. Never used by check, mobile or MCP.

Use only in an approved, disposable work directory. This runner measures processes.
It is NOT a sandbox. Do not run downloaded or untrusted attachments with this tool.
"""

import argparse
from pathlib import Path
import os
import re
import signal
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
from field_capture import checked, fingerprint, observed, canon, need


def launch(cmd, root, limit):
    env = {
        k: v
        for k, v in os.environ.items()
        if k
        in (
            "PATH",
            "SYSTEMROOT",
            "SystemRoot",
            "COMSPEC",
            "LANG",
            "LC_ALL",
            "TMPDIR",
            "TEMP",
            "TMP",
            "WINDIR",
        )
    }
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    with tempfile.TemporaryFile() as log:
        now = time.monotonic_ns()
        with subprocess.Popen(
            cmd,
            shell=False,
            cwd=root,
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
            env=env,
            start_new_session=os.name == "posix",
        ) as runner:
            try:
                code = runner.wait(limit)
            except subprocess.TimeoutExpired:
                if os.name == "posix":
                    try:
                        os.killpg(runner.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                else:
                    runner.kill()
                runner.wait()
                code = 124
        elapsed = (time.monotonic_ns() - now + 999999) // 1000000
        need(log.tell() <= 4 * 1024**2, "测试日志超过4MiB")
        log.seek(0)
        return code, elapsed, log.read().decode("utf-8", "replace")


def files(directory):
    need(directory.resolve(strict=True) == directory.absolute() and directory.is_dir())
    names = sorted(directory.glob("*.py"))
    need(0 < len(names) <= 128)
    return {p.name: fingerprint(checked(p))["sha256"] for p in names}


def run_suite(directory, limit):
    """Controlled entry point. Additional test data must be validated separately."""
    initial = files(directory)
    need(any(re.fullmatch("test.*[.]py", n) for n in initial), "需要顶层test*.py")
    need(
        not any(p.is_dir() and (p / "__init__.py").exists() for p in directory.iterdir()),
        "仅接受无嵌套包的平面样本项目",
    )
    base = [sys.executable, "-IB"]
    cmd = base + [
        "-c",
        "import pathlib,sys\nfor n in sys.argv[1:]:compile(pathlib.Path(n).read_bytes(),n,'exec')",
        *["./" + n for n in initial],
    ]
    build, duration, _ = launch(cmd, directory, limit)
    events = []
    if build == 0:
        code, elapsed, output = launch(
            base + ["-m", "unittest", "discover", "-v", "-s", ".", "-p", "test*.py"], directory, limit
        )
        duration += elapsed
        # Python 3.11 vs 3.13 include a different suffix inside the parentheses.
        for line in output.splitlines():
            m = re.fullmatch(
                r"([a-zA-Z_]\w*) \(([\w.]+)\) \.\.\. (ok|ERROR|FAIL|skipped\b.*|expected failure|unexpected success)",
                line,
            )
            if m:
                test = m[2] if m[2].endswith("." + m[1]) else m[2] + "." + m[1]
                events.append(
                    dict(
                        id=test,
                        outcome={
                            "ok": "ok",
                            "ERROR": "error",
                            "FAIL": "failed",
                            "unexpected success": "failed",
                        }.get(m[3], "skip"),
                    )
                )
        if code == 0:
            total = re.findall(r"(?m)^Ran (\d+) tests? in ", output)
            need(len(total) == 1 and int(total[0]) == len(events) and events, "无法识别完整的unittest记录")
    else:
        code = build
    need(files(directory) == initial, "测试期间源码发生变化")
    return dict(
        source=observed(initial), builds=dict(compile=build), tests=events, elapsed_ms=duration, exit=code
    )


def one_trial(program, limit):
    """This helper is a fresh process with a single child. ru_maxrss is per trial."""
    import resource

    code, ms, _ = launch([sys.executable, "-IB", "./" + program.name], program.parent, limit)
    usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    rss = (usage.ru_maxrss + 1023) // 1024 if sys.platform == "darwin" else usage.ru_maxrss
    need(rss > 0)
    return dict(
        ms=ms,
        rss_kb=rss,
        cpu_pct=round((usage.ru_stime + usage.ru_utime) * 100000 / max(1, ms)),
        ok=code == 0,
    )


def profile(program, count, limit):
    import json

    need(os.name == "posix", "当前自动性能采集仅支持macOS和Linux，其他平台可导入同字段读数")
    need(program.suffix == ".py" and 2 <= count <= 500)
    initial = fingerprint(checked(program))
    start = time.monotonic_ns()
    rows = []
    for i in range(count):
        cmd = [
            sys.executable,
            "-IB",
            str(Path(__file__).resolve()),
            "--trusted",
            "_sample",
            str(program.resolve()),
            "--timeout",
            str(limit),
        ]
        info = subprocess.run(cmd, capture_output=True, check=True, timeout=limit + 10)
        row = json.loads(info.stdout)
        row.update(at_ms=(time.monotonic_ns() - start) // 1000000)
        rows.append(row)
    need(fingerprint(program) == initial)
    return dict(samples=rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--trusted", action="store_true", required=True, help="I trust and authorize this code"
    )
    parser.add_argument("mode", choices=["runtime", "performance", "_sample", "source"])
    parser.add_argument("input", type=Path)
    parser.add_argument("--timeout", type=int, default=30)
    parser.add_argument("--samples", type=int, default=20)
    args = parser.parse_args()
    need(1 <= args.timeout <= 600)
    path = args.input.absolute()
    if args.mode == "source":
        print(observed(files(path)))
        return
    if args.mode == "performance":
        out = profile(path, args.samples, args.timeout)
    elif args.mode == "runtime":
        out = run_suite(path, args.timeout)
    else:
        out = one_trial(checked(path), args.timeout)
    print(canon(out))
    print("observed_sha256=" + observed(out), file=sys.stderr)


if __name__ == "__main__":
    main()
