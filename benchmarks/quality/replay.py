"""Offline differential replay. Runs the trusted local verifier, never attachment code."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile

HERE = Path(__file__).resolve().parent
LABELS = {"pass": "P", "fail": "F", "review": "R", "unsupported": "U"}


def read(z, name):
    return json.loads(z.read(name))


def verify(z):
    names = z.namelist()
    assert len(names) == len(set(names)) and z.testzip() is None
    assert all(Path(n).name.lower() != ".ds_store" for n in names)
    expected = "".join(f"{hashlib.sha256(z.read(n)).hexdigest()}  {n}\n"
                       for n in sorted(names) if n != "SHA256.txt")
    assert z.read("SHA256.txt") == expected.encode()


def measure(core, z, batch, legacy):
    key = read(z, batch + ".key.json")
    filename = "legacy.json" if legacy and batch == "B" else "plan.json"
    plan = read(z, batch + "/" + filename)
    assert set(key) == set(plan["files"]) | set(plan["groups"])
    with tempfile.TemporaryDirectory(prefix="cv-quality-") as temp:
        cwd = Path(temp)
        originals = {}
        for row in plan["files"].values():
            name = row["name"]
            assert name == Path(name).name and name not in (".", "..") and ":" not in name
            raw = z.read(batch + "/" + name)
            originals[name] = raw
            (cwd / name).write_bytes(raw)
        proc = subprocess.run([sys.executable, "-IB", str(core), "project"], cwd=cwd,
                              input=json.dumps(plan, ensure_ascii=False).encode(),
                              capture_output=True, timeout=300)
        if proc.returncode not in (0, 1, 2, 4):
            raise RuntimeError(proc.stderr.decode(errors="replace")[-600:])
        result = json.loads(proc.stdout)
        assert all((cwd / k).read_bytes() == v for k, v in originals.items())
        # Keep the historical baseline pinned. For the live replay verify the
        # exact release declared by the installed copy being exercised.
        expected = "0.13.1" if legacy else json.loads(
            core.with_name("step.plugin.json").read_bytes()
        )["version"]
        assert result["version"] == expected
        got = {k: LABELS[r["status"]] for k, r in result["files"].items()}
        got.update({k: {"1": "P", "0": "F", "?": "R"}[r["bit"]] for k, r in result["groups"].items()})
        assert set(got) == set(key)
        return got, key


def main():
    if not __debug__:
        raise SystemExit("Checks require assertions")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--legacy", type=Path, help="Trusted 0.13.1 codeverify-stepcode/portable.py")
    args = parser.parse_args()
    legacy = args.legacy is not None
    core = (args.legacy or HERE.parents[1] / "codeverify-stepcode" / "portable.py").resolve(strict=True)
    scores = {"files": [], "groups": []}
    with (HERE / "decisions.csv").open(encoding="utf-8-sig", newline="") as f:
        table = [r for r in csv.DictReader(f) if r["scope"] != "repeat"]
    saved = {r["item"]: r for r in table}
    assert len(saved) == len(table) == 151
    with zipfile.ZipFile(HERE / "cases.zip") as z:
        verify(z)
        for batch in "ABCD":
            got, key = measure(core, z, batch, legacy)
            for k, actual in got.items():
                expected, _, domain = key[k]
                assert saved[k]["truth"] == expected
                reference = saved[k]["raw_old" if legacy else "raw_new"]
                if actual != reference:
                    raise AssertionError(f"{k}: expected recorded {reference}, got {actual}. Check CAD dependencies.")
                scores["groups" if domain == "group" else "files"].append(actual == expected)
            print(batch, sum(v == key[k][0] for k, v in got.items()), "/", len(key))
    for name, values in scores.items():
        print(name, sum(values), "/", len(values))
    assert [len(v) for v in scores.values()] == [143, 8]
    for arm in ("first", "control", "old", "new"):
        valid = [r for r in table if r["scope"] == "primary"]
        print("recorded", arm, sum(r[arm] == r["truth"] for r in valid), "/", len(valid))


if __name__ == "__main__":
    main()
