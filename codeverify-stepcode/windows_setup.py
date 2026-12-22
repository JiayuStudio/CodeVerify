"""Prepare per-user Windows adapters. No shell or registry changes."""
import json
from pathlib import Path
from contextlib import ExitStack
import os
import shutil
import stat
import subprocess
import sys
import tempfile
from zipfile import ZipFile, ZIP_DEFLATED

import project_scope as scope

SOURCE = Path(__file__).resolve().parent
LAB = scope.LAB
ENV = LAB / ".venv"
PY = ENV / "Scripts/python.exe"
MARKER = LAB / ".windows-preview"
ID = "CodeVerify Windows 0.11 beta"


def plain(path):
    if path.exists() or path.is_symlink():
        scope.check(not path.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def adapters():
    step = json.loads((SOURCE / "step.plugin.json").read_bytes())
    mcp = json.loads((SOURCE / "mcp.json").read_bytes())
    server = dict(command=str(PY), args=["-IB", "-Xutf8", str(SOURCE / "portable.py"), "mcp"])
    step["mcpServers"]["local"] = server
    mcp["mcpServers"]["codeverify-lab"].update(server)
    skill = "skills/codeverify-lab/SKILL.md"
    encode = lambda data: json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")
    target = LAB / "windows"
    with tempfile.TemporaryDirectory(dir=LAB) as folder:
        stage = Path(folder)
        with ZipFile(stage / "codeverify-lab-windows.zip", "x", ZIP_DEFLATED) as z:
            z.writestr("step.plugin.json", encode(step))
            z.write(SOURCE / skill, skill)
        market = Path(".agents/plugins/marketplace.json")
        (stage / market.parent).mkdir(parents=True)
        shutil.copyfile(SOURCE.parent / market, stage / market)
        plugin = stage / SOURCE.name
        (plugin / skill).parent.mkdir(parents=True)
        (plugin / "mcp.json").write_bytes(encode(mcp))
        shutil.copyfile(SOURCE / "plugin.json", plugin / "plugin.json")
        shutil.copyfile(SOURCE / skill, plugin / skill)
        for p in stage.rglob("*"):
            if p.is_file():
                dest = target / p.relative_to(stage)
                with ExitStack() as locks:
                    parent = LAB
                    for part in dest.parent.relative_to(LAB).parts:
                        parent /= part
                        parent.mkdir(exist_ok=True)
                        locks.enter_context(scope.directory(parent))
                    plain(dest)
                    os.replace(p, dest)
    print("Step Code 本机导入包", target / "codeverify-lab-windows.zip")
    print("Codex 本地插件源", target)


def setup(project, revoke, cad):
    if sys.version_info[:2] not in ((3, 11), (3, 12), (3, 13)) or sys.maxsize <= 2**32:
        sys.exit("请使用 Windows x64 Python 3.11–3.13")
    for path in (Path.home(), LAB, MARKER, ENV, ENV / "Scripts", PY, scope.INBOX):
        plain(path)
    if LAB.exists():
        scope.check(MARKER.is_file() and MARKER.read_bytes() == ID.encode() and PY.is_file(),
                    "已有其他 CodeVerify-Lab，已停止，未覆盖")
    else:
        scope.check(not revoke, "尚未安装，无需撤销")
        LAB.mkdir(mode=0o700)
        try:
            subprocess.run([sys.executable, "-IB", "-m", "venv", str(ENV)], check=True)
            subprocess.run([str(PY), "-IB", "-m", "pip", "install", "--only-binary=:all:",
                            "-r", str(SOURCE / "requirements.txt"), "pywin32>=306"], check=True)
            subprocess.run([str(PY), "-IB", "-c",
                            "import win32file, win32security, PIL; from mcp.server.fastmcp import FastMCP"], check=True)
            scope.INBOX.mkdir()
            MARKER.write_bytes(ID.encode())
        except BaseException:
            if ENV.exists():
                shutil.rmtree(ENV)
            if not any(LAB.iterdir()):
                LAB.rmdir()
            raise
    if Path(sys.executable) != PY:
        args = (["--project", str(project)] if project is not None else [])
        if cad:
            args.append("--cad")
        if revoke:
            args.append("--revoke")
        sys.exit(subprocess.call([str(PY), "-IB", "-Xutf8", str(SOURCE / "prepare.py"), *args]))
    with scope.directory(LAB):
        if revoke:
            scope.authorize()
            print("已撤销项目授权。请重开会话。")
            return
        if project is not None:
            scope.validate(project, project=True)
        if cad:
            subprocess.run([str(PY), "-IB", "-m", "pip", "install", "--only-binary=:all:",
                            "-r", str(SOURCE / "requirements-cad.txt")], check=True)
            subprocess.run([str(PY), "-IB", "-c",
                            "import ezdxf; from OCP.STEPControl import STEPControl_Reader"], check=True)
        adapters()
        if cad and project is None and (LAB / scope.GRANT).exists():
            scope.load()
            print("已保留现有授权")
        else:
            scope.authorize(project)
            print("仅授权只读检查目录", project or scope.INBOX)
