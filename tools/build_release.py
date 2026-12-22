"""Build the public macOS community kit using an explicit file list."""
from pathlib import Path
import hashlib
import io
import json
import re
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "codeverify-stepcode"
sys.path.insert(0, str(PLUGIN))
import pack

DOCS = (
    ".agents/plugins/marketplace.json", "benchmarks/cases.json", "benchmarks/results.json",
    "benchmarks/cad/README.md", "benchmarks/cad/decisions.csv", "benchmarks/cad/cases.json",
    "benchmarks/cad/measurements.json", "benchmarks/cad/replay.py",
    "benchmarks/cad/sessions.json", "benchmarks/cad/summary.json",
    "benchmarks/decisions.csv", "benchmarks/README.md", "benchmarks/replay.py",
    "WINDOWS.md", "tools/test_windows.py", "README.md", "ARCHITECTURE.md", "INSTALL.md", "MARKETPLACE.md", "RELEASING.md",
    "TESTS.md", "LICENSE", "sessions.csv", ".step-plugin/marketplace.json",
    "examples/billing-rules.json", "examples/before.json", "examples/after.json", "tools/build_release.py",
    "diagrams/overview.png", "diagrams/runtime.svg", "diagrams/runtime.png",
    "diagrams/distribution.svg", "diagrams/distribution.png",
)
DEVELOPMENT = (
    "windows_scope.py", "windows_setup.py", "plugin.json", "mcp.json", "test_enhance.py", "test_review.py",
    ".gitignore", "PRINCIPLES.md", "README.md", "experiment.py", "pack.py",
    "prepare.py", "requirements.txt", "test_billing.py", "test_lab.py",
    "requirements-cad.txt", "test_cad.py", "test_project.py", "test_puzzle.py", "test_special.py",
)


def read(name):
    path = ROOT / name
    if path.resolve() != path or not path.is_file():
        raise ValueError(f"Expected original file: {name}")
    return path.read_bytes()


def build():
    manifest = json.loads(read("codeverify-stepcode/step.plugin.json"))
    market = json.loads(read(".step-plugin/marketplace.json"))
    entry, = market["plugins"]
    if (market["name"], entry["name"], entry["source"]) != (
        "CodeVerify", manifest["id"], "./codeverify-stepcode"
    ):
        raise ValueError("Check marketplace name, plugin ID and source")
    version = manifest["version"]
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(?:-[a-z]+\.[0-9]+)?", version):
        raise ValueError("Unexpected release version")
    items = {name: read(name) for name in DOCS}
    for name in pack.MEMBERS + DEVELOPMENT:
        key = "codeverify-stepcode/" + name
        items[key] = read(key)
    items[f"{manifest['id']}-{version}.zip"] = pack.archive()
    items["SHA256.txt"] = "".join(
        f"{hashlib.sha256(items[n]).hexdigest()}  {n}\n" for n in sorted(items)
    ).encode()
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        for name in sorted(items):
            info = zipfile.ZipInfo(name)
            info.create_system = 3
            info.external_attr = (0o100755 if name.endswith("/start.sh") else 0o100644) << 16
            archive.writestr(info, items[name], compress_type=zipfile.ZIP_DEFLATED)
    return f"JIAYU-CodeVerify-{version}.zip", buf.getvalue()


if __name__ == "__main__":
    name, data = build()
    output = ROOT / "dist" / name
    if output.resolve() != output:
        raise SystemExit("Use a local dist directory without symlinks")
    output.parent.mkdir(exist_ok=True)
    if output.exists():
        if output.read_bytes() != data:
            raise SystemExit("Keep the existing artifact and use a clean build directory")
    else:
        with output.open("xb") as f:
            f.write(data)
    print(hashlib.sha256(data).hexdigest(), name)
