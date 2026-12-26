"""Build the Step Code import package from a fixed list of source files."""
from pathlib import Path
import io, zipfile, hashlib, json

ROOT = Path(__file__).resolve().parent
MEMBERS = ("step.plugin.json", "skills/codeverify-lab/SKILL.md", "start.sh", "portable.py",
           "project_scope.py", "puzzle_check.py", "billing_check.py", "enhance.py",
           "cv_checks/__init__.py", "cv_checks/cad.py", "cv_checks/contracts.py", "cv_checks/solid.py",
           "cv_checks/small_mesh.py", "cv_checks/physics.py", "cv_checks/indexed.py", "cv_checks/second.py",
           "cv_checks/delivery.py", "cv_checks/writing.py", "cv_checks/db_audit.py",
           "cv_checks/requirements.py","cv_checks/assurance.py","cv_checks/audit_core.py","cv_checks/trace.py",
           "cv_checks/office_readback.py","cv_checks/audit_set.py","cv_checks/contrast.py","cv_checks/decisions.py",
           "cv_checks/quality.py","cv_checks/arithmetic.py","cv_checks/boundaries.py","cv_checks/search.py","cv_checks/allocation.py","cv_checks/handoff.py",
           "cv_checks/dispatch.py","cv_checks/dispatch_proof.py",
           "cv_checks/affine_bounds.py","cv_checks/equivalence.py",
           "cv_checks/field_ops.py","cv_checks/field_business.py","cv_checks/field_assets.py","cv_checks/field_samples.py",
           "cv_checks/reconcile.py","cv_checks/domains.py","cv_checks/artifacts.py","cv_checks/samples.py","cv_checks/report.py","cv_checks/timeline.py")


def archive():
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for name in MEMBERS:
            p = ROOT / name
            if p.resolve() != p or not p.is_file():
                raise ValueError("缺少原始文件或含链接")
            entry = zipfile.ZipInfo(name)
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            z.writestr(entry, p.read_bytes(), compress_type=zipfile.ZIP_DEFLATED)
    return out.getvalue()


if __name__ == "__main__":
    data = archive()
    version = json.loads((ROOT / "step.plugin.json").read_bytes())["version"]
    file = ROOT / f"codeverify-lab-{version}.zip"
    if file.exists() or file.is_symlink():
        if file.is_symlink() or file.read_bytes() != data:
            raise SystemExit("已有同名文件，先保留并移走后再打包")
    else:
        with file.open("xb") as stream:
            stream.write(data)
    print(file.name, hashlib.sha256(data).hexdigest())
