"""Build the multi-client community kit using an explicit file list."""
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
sys.path.insert(0, str(ROOT / "tools"))
import build_mobile

GUIDES = ("docs/clients/README.md", "docs/clients/step-code.md", "docs/clients/codex.md",
          "docs/clients/step-studio.md", "docs/clients/amoo.md",
          "docs/clients/grok-bot.md", "docs/clients/minimax-code.md", "docs/clients/deepseek-harness.md")
AUDIT_FILES = tuple("examples/audit/"+name+".json" for name in
                    "plan ui flow database ledger api automation backup game manufacture media knowledge release runtime browser completion file_guard persistence workflow performance crossfile statistics bom factcheck terms directives document presentation spreadsheet av_qc gameplay".split())
DOCS = GUIDES + AUDIT_FILES + (
    "examples/first-check/README.md", "examples/first-check/changes.json",
    "examples/first-check/delivered.json", "examples/first-check/plate-02.dxf",
    "examples/first-check/rules.json", "examples/first-check/run.py",
    "benchmarks/upgrade/compare.py", "benchmarks/upgrade/solo.json",
    "benchmarks/upgrade/with_without.json", "benchmarks/upgrade/with_without.csv",
    "benchmarks/domains/README.md", "benchmarks/domains/brief.py", "benchmarks/domains/evidence.py",
    "benchmarks/domains/oracle.py", "benchmarks/domains/papers.zip", "benchmarks/domains/replay.py",
    "benchmarks/domains/records.json", "benchmarks/domains/summary.json", "benchmarks/domains/decisions.csv",
    "benchmarks/domains/results.csv", "benchmarks/domains/measure.py", "benchmarks/domains/report.html",
    "benchmarks/domains/direct.png", "benchmarks/domains/program.png",
    "benchmarks/assisted/README.md", "benchmarks/assisted/cases.zip", "benchmarks/assisted/decisions.csv",
    "benchmarks/assisted/records.json", "benchmarks/assisted/summary.json", "benchmarks/assisted/report.html",
    "benchmarks/assisted/reference.py", "benchmarks/assisted/evaluate.py", "benchmarks/assisted/replay.py",
    "benchmarks/assisted/solve_references.py",
    "benchmarks/upgrade/README.md", "benchmarks/upgrade/box_case.py", "benchmarks/upgrade/validation.json",
    "benchmarks/upgrade/engines.py", "benchmarks/upgrade/engines.json", "benchmarks/upgrade/faults.py",
    "benchmarks/upgrade/legacy.json", "benchmarks/upgrade/pricing.json", "benchmarks/upgrade/submissions.json",
    "benchmarks/upgrade/decisions.csv", "benchmarks/upgrade/summary.json", "benchmarks/upgrade/replay.py",
    "docs/quality.md", "tools/quality_demo.py",
    "examples/field/workflow.json", "examples/field/rules.json",
    "benchmarks/field/README.md", "benchmarks/field/cases.zip", "benchmarks/field/replay.py",
    "benchmarks/field/decisions.csv", "benchmarks/field/usage.json", "benchmarks/field/summary.json",
    "benchmarks/field/read_office.py", "benchmarks/field/report.html", "benchmarks/field/calculator.json",
    "integrations/macos/minimax-mcp.json", "integrations/macos/deepseek-desktop.yml",
    "integrations/macos/jiayu-codeverify/SKILL.md", "tools/test_macos_mcp.py",
    "benchmarks/quality/clients.md", "benchmarks/quality/clients.json",
    "benchmarks/quality/README.md", "benchmarks/quality/cases.zip", "benchmarks/quality/replay.py",
    "benchmarks/quality/results.json", "benchmarks/quality/decisions.csv", "benchmarks/quality/speed.json",
    "benchmarks/quality/holdout.py", "benchmarks/quality/extra_domains.py", "benchmarks/quality/paired_speed.py",
    "benchmarks/desktop/README.md", "benchmarks/desktop/results.json", "benchmarks/clients/studio-preview.json",
    "docs/reports.md","docs/audit.md","tools/prove.py","tools/observe.mjs","tools/capture.py","tools/field_capture.py","tools/trusted_probe.py","tools/browser_capture.mjs","docs/field-audit.md","tools/scenarios.py",
    "docs/reconcile.md", "examples/reconcile/approved.json", "examples/reconcile/posted.json",
    "examples/reconcile/mapping.json", "examples/reconcile/wrong.json", "examples/reconcile/rules.json",
    "docs/writing.md", "docs/database.md", "docs/requirements.md",
    "tools/build_mobile.py", "tools/test_clients.py", "mobile/amoo.py", "mobile/SKILL.md",
    "mobile/references/rules.md", "mobile/scripts/verify.py", "mobile/__main__.py",
    ".agents/plugins/marketplace.json", "benchmarks/cases.json", "benchmarks/results.json",
    "benchmarks/cad/README.md", "benchmarks/cad/decisions.csv", "benchmarks/cad/cases.json",
    "benchmarks/cad/measurements.json", "benchmarks/cad/replay.py",
    "benchmarks/cad/sessions.json", "benchmarks/cad/summary.json",
    "benchmarks/clients/replay.py", "benchmarks/clients/results.json", "benchmarks/clients/README.md",
    "benchmarks/decisions.csv", "benchmarks/README.md", "benchmarks/replay.py",
    "WINDOWS.md", "tools/test_windows.py", "README.md", "ARCHITECTURE.md", "INSTALL.md", "MARKETPLACE.md", "RELEASING.md",
    "TESTS.md", "LICENSE", "sessions.csv", ".step-plugin/marketplace.json",
    "examples/billing-rules.json", "examples/before.json", "examples/after.json", "tools/build_release.py",
    "diagrams/overview.png", "diagrams/runtime.svg", "diagrams/runtime.png",
    "diagrams/distribution.svg", "diagrams/distribution.png",
)
DEVELOPMENT = (
    "test_dispatch.py",
    "test_equivalence.py",
    "test_quality.py", "test_handoff.py", "test_contrast.py", "test_decisions.py", "test_boundaries.py",
    "test_fields.py", "test_cad_quality.py", "test_domain_quality.py", "test_records_quality.py", "test_reconcile.py",
    "test_report.py","test_audit.py","windows_scope.py", "windows_setup.py", "plugin.json", "mcp.json", "test_enhance.py", "test_review.py",
    ".gitignore", "PRINCIPLES.md", "README.md", "experiment.py", "pack.py",
    "prepare.py", "requirements.txt", "test_billing.py", "test_lab.py",
    "test_writing.py", "test_db_audit.py", "test_requirements.py", "test_business.py",
    "test_contract_plus.py", "test_image_plus.py", "test_delivery.py",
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
    # Repository downloads sit outside the archive. In the offline guide, link
    # directly to the included checksums, script and per-client instructions.
    for page in ("README.md", *GUIDES):
        prefix = "./" if page == "README.md" else "../../"
        text = items[page].decode()
        label = "七端套件 " + ("v" if page == "README.md" else "") + version
        text = text.replace(f"[下载{label}]({prefix}downloads/JIAYU-CodeVerify-{version}.zip)", label)
        items[page] = text.replace(prefix + "downloads/", prefix).encode()
    for name in pack.MEMBERS + DEVELOPMENT:
        key = "codeverify-stepcode/" + name
        items[key] = read(key)
    import portable
    if json.loads(items["codeverify-stepcode/plugin.json"])["version"] != version or portable.VERSION != version:
        raise ValueError("Step Code, Codex and verification core versions must match")
    for page in GUIDES[1:]:
        guide = items[page].decode()
        if not all(heading in guide for heading in ("## 安装", "## 验证", "## 更新与撤销")):
            raise ValueError(f"Incomplete integration guide {page}")
    items.update(build_mobile.assets())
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
