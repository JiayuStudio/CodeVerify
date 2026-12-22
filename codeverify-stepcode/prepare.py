"""Opt-in setup for the Step Code demo. Use only with a trusted source package."""
from pathlib import Path
import os
import shutil
import subprocess
import sys
import argparse

sys.path.insert(0, str(Path(__file__).resolve().parent))
import project_scope as access

ROOT = Path(__file__).resolve().parent
LAB = Path.home() / "CodeVerify-Lab"
MARKER = "codeverify-lab-0.5.0"


def setup(project, revoke, cad=False):
    if os.name == "nt":
        import windows_setup
        return windows_setup.setup(project, revoke, cad)
    if sys.version_info < (3, 11) or os.name != "posix":
        sys.exit("插件示例需要 macOS 或兼容的 POSIX 环境和 Python 3.11 以上。")
    os.umask(0o077)
    if project is not None:
        access.validate(project, project=True)
    if revoke:
        access.authorize()
        print("已撤销项目授权。旧连接停止受理，请重开会话。")
        return
    venv = LAB / ".venv"
    py = venv / "bin/python"
    inbox = LAB / "inbox"
    marker = LAB / ".edition"
    existing = LAB.exists()
    if LAB.is_symlink() or existing:
        if (LAB.is_symlink() or not LAB.is_dir() or marker.is_symlink() or not marker.is_file()
                or marker.stat().st_nlink != 1 or marker.stat().st_size != len(MARKER)
                or marker.read_text() != MARKER or venv.is_symlink() or inbox.is_symlink()
                or (inbox.exists() and not inbox.is_dir()) or not py.is_file()):
            sys.exit("主目录下已有其他 CodeVerify-Lab。保留原样，请先检查目录。")
        print("复用现有实验环境，跳过安装。")
    else:
        LAB.mkdir(mode=0o700)
        try:
            print("在主目录的 CodeVerify-Lab 中准备独立环境，仅安装公开依赖。", flush=True)
            if shutil.which("uv"):
                subprocess.run(["uv", "venv", "--no-project", "--python", sys.executable, str(venv)], check=True)
                installer = ["uv", "pip", "install", "--python", str(py)]
            else:
                subprocess.run([sys.executable, "-IB", "-m", "venv", str(venv)], check=True)
                installer = [str(py), "-IB", "-m", "pip", "install"]
            subprocess.run(installer + ["--only-binary", ":all:", "-r", str(ROOT/"requirements.txt")], check=True)
            subprocess.run([str(py), "-IB", "-c", "from mcp.server.fastmcp import FastMCP; import PIL"], check=True)
            inbox.mkdir()
            marker.write_text(MARKER)
        except BaseException:
            if venv.is_dir() and not venv.is_symlink():
                shutil.rmtree(venv)
            if not any(LAB.iterdir()):
                LAB.rmdir()
            raise
    inbox.mkdir(mode=0o700, exist_ok=True)
    if cad:
        installer = (["uv", "pip", "install", "--python", str(py)] if shutil.which("uv")
                     else [str(py), "-IB", "-m", "pip", "install"])
        subprocess.run(installer + ["--only-binary", ":all:", "-r", str(ROOT/"requirements-cad.txt")],check=True)
        subprocess.run([str(py), "-IB", "-c", "import ezdxf; from OCP.STEPControl import STEPControl_Reader"],check=True)
        print("DXF 与 STEP 依赖已验证。DWG 另需 LibreDWG。")
        if existing and project is None:
            print("保留原有目录授权。")
            return
    access.authorize(project)
    print("仅授权只读检查目录", project or inbox)
    print("运行 python3 -IB pack.py，在 Step Code 导入插件并开新会话。")


if __name__ == "__main__":
    if os.name == "nt":
        # A redirected Windows console may default to a legacy code page.
        for stream in (sys.stdout, sys.stderr):
            if hasattr(stream, "reconfigure"):
                stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    cli = argparse.ArgumentParser(description="一次只授权一个目录。不带选项时使用独立 inbox。")
    choice = cli.add_mutually_exclusive_group()
    choice.add_argument("--project", type=Path, help="已存在的独立项目绝对路径")
    choice.add_argument("--revoke", action="store_true", help="撤销项目授权，恢复 inbox")
    cli.add_argument("--cad",action="store_true",help="安装并验证可选 CAD 解析依赖")
    args = cli.parse_args()
    if args.revoke and args.cad:
        cli.error("撤销与安装请分别操作")
    try:
        setup(args.project, args.revoke, args.cad)
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        sys.exit("未更改授权，请检查目录、权限和环境。" + (str(exc) if isinstance(exc, ValueError) else ""))
