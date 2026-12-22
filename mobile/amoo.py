"""JIAYU CodeVerify for Amoo. Plain Python source. Requires Python 3.11+.

Run with python3 -IB followed by this file and --self-test.
The generated SOURCES table holds the exact UTF-8 modules from the skill.
Only bundled modules are staged. No user file is ever imported or executed.
"""
from pathlib import Path
import subprocess
import sys
import tempfile


def main():
    with tempfile.TemporaryDirectory(prefix="codeverify-") as folder:
        root = Path(folder)
        for name, source in SOURCES.items():
            relative = Path(name)
            if relative.is_absolute() or ".." in relative.parts or relative.suffix != ".py":
                raise ValueError("Unexpected source name")
            dest = root / relative
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(source.encode("utf-8"))
        return subprocess.call([sys.executable, "-IB", str(root / "scripts/verify.py"), *sys.argv[1:]])


# Build inserts the public Python modules below this line.
