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

        async def verify(path, status, conditions=None):
            args = dict(paths=[str(path)], rules=conditions or {})
            row = (await client.call_tool("verify_check", args)).structuredContent
            assert row and row["status"] == status, (path, row)
        await verify("中文 1.json", "pass")
        await verify(project / "中文 1.json", "fail", {"json_exact": {"n": 3}})
        for bad in ["../other.json", "link.json", "junction/other.json", "file.json:hidden.json",
                    "CON.json", "C:other.json", r"\\server\share\x.json", "secret.json", "shared.json",
                    project.parent / "other.json", "a.dwg"]:
            await verify(bad, "unsupported")
        if revoke:
            subprocess.run([sys.executable, "-IB", str(SRC / "prepare.py"), "--revoke"], check=True)
            await verify("中文 1.json", "unsupported")
            assert (await client.call_tool("verify_capabilities", {})).structuredContent["approved_scope"] == "inactive"


def probe():
    home = Path.home()
    assert home.name.startswith("cv-preview-") and os.name == "nt"
    base = home / "CodeVerify-Lab/windows"
    project = home / "Work/图块 1"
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
        run(sys.executable, "-I", "prepare.py", "--project", str(project))
        run(py, "-I", "prepare.py", "--cad")
        run(py, "-I", str(Path(__file__).resolve()), "probe")
        run(py, "-m", "unittest", "-v", "test_billing", "test_puzzle", "test_special",
            "test_review", "test_lab", "test_enhance", "test_cad")
        for script in ("benchmarks/replay.py", "benchmarks/cad/replay.py"):
            run(py, "-I", str(ROOT / script))


if __name__ == "__main__":
    probe() if sys.argv[1:] == ["probe"] else main()
