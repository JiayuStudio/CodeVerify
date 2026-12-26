"""Windows integration test. All writes and both MCP clients use a disposable profile."""
from pathlib import Path
import asyncio
import json
import os
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "codeverify-stepcode"


async def test_client(server, project, revoke):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    params = StdioServerParameters(command=server["command"], args=server["args"],
                                   env=dict(os.environ))
    async with stdio_client(params) as pipes, ClientSession(*pipes) as client:
        await client.initialize()
        caps = (await client.call_tool("verify_capabilities", {})).structuredContent
        assert caps["approved_scope"] == "project" and ".dwg" not in caps["formats"], caps
        from test_macos_mcp import probe_quality_mcp
        async def invoke(name, **args):
            response = await client.call_tool(name,args)
            assert not response.isError and response.structuredContent
            return response.structuredContent
        await probe_quality_mcp(invoke, project)

        async def verify(path, status, conditions=None):
            args = dict(paths=[str(path)], rules=conditions or {})
            row = (await client.call_tool("verify_check", args)).structuredContent
            assert row and row["status"] == status, (path, row)
        await verify("中文 1.json", "pass")
        await verify(project / "中文 1.json", "fail", {"json_exact": {"n": 3}})
        await verify("图块.dxf", "pass", {"cad": {"entities": {"LINE": 1}, "no_text": True}})
        await verify("图块.dxf", "fail", {"cad": {"entities": {"LINE": 2}}})
        await verify("零件.step", "pass", {"cad": {"solids": 1, "volume_mm3": 3000,
                                                    "volume_tolerance_mm3": 0.01}})
        await verify("零件.step", "fail", {"cad": {"size_mm": [9, 15, 20], "tolerance_mm": 0.01}})
        for bad in ["../other.json", "link.json", "junction/other.json", "file.json:hidden.json",
                    "CON.json", "C:other.json", r"\\server\share\x.json", "secret.json", "shared.json",
                    project.parent / "other.json", "a.dwg"]:
            await verify(bad, "unsupported")
        if revoke:
            subprocess.run([sys.executable, "-IB", str(SRC / "prepare.py"), "--revoke"], check=True)
            await verify("中文 1.json", "unsupported")
            assert (await client.call_tool("verify_capabilities", {})).structuredContent["approved_scope"] == "inactive"


def profile_boundary(home, project):
    """The same project may be read only from its own profile. Both profiles are disposable."""
    other = home / "second-profile"
    other.mkdir()
    path = project / "profile-case.json"
    expected = b'{"n":2}'
    path.write_bytes(expected)
    plan = {"files": {"A": {"name": path.name, "rules": {"json_exact": {"n": 2}}}},
            "groups": {"run": ["A"]}}
    for root, code in [(home, 0), (other, 2), (home, 0)]:
        result = subprocess.run(
            [sys.executable, "-IB", "-Xutf8", str(SRC / "portable.py"), "project"],
            env=dict(os.environ, USERPROFILE=str(root), HOME=str(root)), cwd=project,
            input=json.dumps(plan).encode(), capture_output=True, timeout=45,
        )
        assert result.returncode == code, (result.returncode, result.stderr[-300:], result.stdout[:240])
        row = json.loads(result.stdout)
        if code:
            assert row["status"] == "unsupported" and "files" not in row
        else:
            assert row["status"] == "pass" and row["file_bits"] == "1"
        assert path.read_bytes() == expected
    print("Project profile scope: pass, refused, pass, input unchanged")


def probe():
    home = Path.home()
    assert home.name.startswith("cv-preview-") and os.name == "nt"
    base = home / "CodeVerify-Lab/windows"
    project = home / "Work/图块 1"
    import ezdxf
    sys.path.insert(0, str(ROOT / "tools"))
    from test_clients import probe_project, probe_quality
    profile_boundary(home, project)
    probe_project(SRC / "portable.py", project)
    probe_quality(SRC / "portable.py", project, False)
    from contextlib import chdir
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCP.STEPControl import STEPControl_Writer, STEPControl_AsIs
    doc = ezdxf.new("R2000", units=4)
    doc.modelspace().add_line((0, 0), (3, 4))
    doc.saveas(project / "图块.dxf")
    with chdir(project):
        writer = STEPControl_Writer()
        writer.Transfer(BRepPrimAPI_MakeBox(10, 15, 20).Shape(), STEPControl_AsIs)
        writer.Write("box.step")
        Path("box.step").rename("零件.step")
    shared = project / "shared.json"
    shared.write_bytes(b'{}')
    subprocess.run(["icacls", str(shared), "/grant", "*S-1-5-32-545:W"], check=True)
    (project / "中文 1.json").write_bytes(b'{"n":2}')
    (project.parent / "other.json").write_bytes(b'{}')
    (project / "link.json").hardlink_to(project.parent / "other.json")
    outside = home / "outside"
    outside.mkdir()
    (outside / "other.json").write_bytes(b'{}')
    subprocess.run(["cmd.exe", "/d", "/c", "mklink", "/J", str(project / "junction"), str(outside)], check=True)
    with zipfile.ZipFile(base / "codeverify-lab-windows.zip") as z:
        step = json.loads(z.read("step.plugin.json"))["mcpServers"]["local"]
        assert z.testzip() is None and "skills/codeverify-lab/SKILL.md" in z.namelist()
    codex = json.loads((base / SRC.name / "mcp.json").read_bytes())["mcpServers"]["codeverify-lab"]
    for name, server in (("Step Code", step), ("Codex", codex)):
        asyncio.run(test_client(server, project, name == "Codex"))
        print(name, "stdio OK")


def main():
    assert os.name == "nt" and __debug__
    with tempfile.TemporaryDirectory(prefix="cv-preview-", dir=Path.home()) as tmp:
        home = Path(tmp)
        # Apply a private ACL to this new disposable profile only. Hosted runner
        # homes can inherit write permissions for unrelated service accounts.
        import getpass
        subprocess.run(["icacls", str(home), "/inheritance:r", "/grant:r",
                        getpass.getuser() + ":(OI)(CI)F", "*S-1-5-18:(OI)(CI)F",
                        "*S-1-5-32-544:(OI)(CI)F"], check=True)
        env = dict(os.environ, USERPROFILE=str(home), HOME=str(home))
        project = home / "Work/图块 1"
        project.mkdir(parents=True)
        py = home / "CodeVerify-Lab/.venv/Scripts/python.exe"
        def run(exe, *args):
            subprocess.run([str(exe), "-Xutf8", "-B", *args], env=env, cwd=SRC, check=True)
        try:
            run(sys.executable, "-I", "prepare.py", "--project", str(project))
        except subprocess.CalledProcessError:
            for folder in (home, home / "CodeVerify-Lab", project):
                if folder.is_dir():
                    subprocess.run(["icacls", str(folder)])
            raise
        run(py, "-I", "prepare.py", "--cad")
        run(py, "-I", str(Path(__file__).resolve()), "probe")
        run(py, "-m", "unittest", "-v", "test_billing", "test_puzzle", "test_special",
            "test_review", "test_lab", "test_enhance", "test_cad",
            "test_fields", "test_contract_plus", "test_image_plus", "test_delivery", "test_audit", "test_report",
            "test_cad_quality", "test_domain_quality", "test_records_quality", "test_reconcile",
            "test_business", "test_requirements", "test_writing", "test_db_audit",
            "test_quality", "test_boundaries", "test_decisions", "test_contrast",
            "test_handoff", "test_dispatch", "test_equivalence")
        for script in ("benchmarks/replay.py", "benchmarks/cad/replay.py"):
            run(py, "-I", str(ROOT / script))


if __name__ == "__main__":
    probe() if sys.argv[1:] == ["probe"] else main()
