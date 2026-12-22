"""Check or export only the public preview downloads from a clean local build."""
import hashlib
import io
from pathlib import Path
import sys
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_release as kit

target = kit.ROOT / "downloads"

# This immutable kit predates the expanded GitHub homepage. Only its top-level
# README may differ. All other members still have to match the source build.
PUBLISHED_KIT = "e522c5a89984d34cce438a60179dfcbb59ae76ba24e1ac0ce888f31388f5b909"


def files():
    name, data = kit.build()
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        assets = {n: z.read(n) for n in z.namelist() if n.endswith(".py.txt") or n.endswith("-接入.txt")}
    assert len(assets) == 3
    assets[name] = data
    assets["SHA256.txt"] = "".join(
        f"{hashlib.sha256(v).hexdigest()}  {n}\n" for n,v in sorted(assets.items())
    ).encode()
    return assets


def compare_zip(actual, expected):
    # Deflate implementations can differ. Verify the contents and the shipped hashes.
    with zipfile.ZipFile(io.BytesIO(actual)) as a, zipfile.ZipFile(io.BytesIO(expected)) as b:
        assert a.namelist() == b.namelist()
        if "SHA256.txt" in a.namelist():
            assert a.read("SHA256.txt").decode() == "".join(
                f"{hashlib.sha256(a.read(n)).hexdigest()}  {n}\n"
                for n in sorted(a.namelist()) if n != "SHA256.txt")
        for n in a.namelist():
            if n.endswith(".zip"):
                compare_zip(a.read(n), b.read(n))
            elif n == "Step-Studio-接入.txt":
                skill, = (k for k in a.namelist() if k.startswith("CodeVerify-Skill-"))
                assert a.read(n) == b.read(n).replace(
                    hashlib.sha256(b.read(skill)).hexdigest().encode(),
                    hashlib.sha256(a.read(skill)).hexdigest().encode())
            elif n == "README.md" and a.read(n) != b.read(n):
                assert hashlib.sha256(actual).hexdigest() == PUBLISHED_KIT
            elif n != "SHA256.txt":
                assert a.read(n) == b.read(n), n


def main():
    if not __debug__ or sys.argv[1:] not in ([], ["--export"]):
        raise SystemExit("Run python -IB tools/preview.py [--export]")
    assets = files()
    if sys.argv[1:]:
        target.mkdir()
        for name, content in assets.items():
            with (target/name).open("xb") as f:
                f.write(content)
    assert not target.is_symlink() and set(p.name for p in target.iterdir()) == set(assets)
    for name in assets:
        assert not (target/name).is_symlink()
    names = sorted(set(assets) - {"SHA256.txt"})
    assert (target/"SHA256.txt").read_bytes() == "".join(
        f"{hashlib.sha256((target/n).read_bytes()).hexdigest()}  {n}\n" for n in names).encode()
    kit_name, = (n for n in names if n.endswith(".zip"))
    actual = (target/kit_name).read_bytes()
    compare_zip(actual, assets[kit_name])
    with zipfile.ZipFile(io.BytesIO(actual)) as z:
        for n in names:
            if n != kit_name:
                assert z.read(n) == (target/n).read_bytes()
    homepage = (kit.ROOT/"README.md").read_text(encoding="utf-8")
    for name in assets:
        assert "/downloads/" + name in homepage, name
    for section in ("最近更新", "实测结果", "Mac", "Windows", "Step Studio", "Amoo", "首次验收"):
        assert f"# {section}\n" in homepage, section
    for guide in kit.GUIDES:
        assert f"]({guide})" in homepage, guide
    print("Preview downloads match source and suite")


if __name__ == "__main__":
    main()
