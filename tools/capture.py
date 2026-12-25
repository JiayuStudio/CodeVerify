"""Optional desktop evidence collection. Separate from the offline attachment checker.
Only operator-selected local inputs. Never executes archive members or connects to a service.
"""

import argparse
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
from decimal import Decimal
from pathlib import Path


def regular(path):
    if path.is_symlink() or not stat.S_ISREG(path.lstat().st_mode) or path.stat().st_nlink != 1:
        raise ValueError("请选择本地独立常规文件")
    return path


def fingerprint(path):
    before = regular(path).stat()
    with path.open("rb") as f:
        h = hashlib.file_digest(f, "sha256").hexdigest()
        end = os.fstat(f.fileno())
    after = regular(path).stat()
    if any(
        not os.path.samestat(before, x)
        or before.st_mtime_ns != x.st_mtime_ns
        or before.st_size != x.st_size
        or before.st_ctime_ns != x.st_ctime_ns
        for x in (after, end)
    ):
        raise ValueError("采集期间文件发生变化")
    return dict(sha256=h, bytes=before.st_size)


def manifest(directory):
    if directory.is_symlink() or not directory.is_dir():
        raise ValueError("请选择本地文件夹")
    out = {}

    def visit_error(exc):
        raise exc

    for root, dirs, files in os.walk(directory, onerror=visit_error, followlinks=False):
        for part in dirs + files:
            p = Path(root) / part
            if p.is_symlink() or getattr(p.lstat(), "st_file_attributes", 0) & 0x400:
                raise ValueError("清单中包含链接或重解析点")
        for f in files:
            if f.casefold() == ".ds_store":
                continue
            p = Path(root) / f
            out[p.relative_to(directory).as_posix()] = fingerprint(p)
    if not out:
        raise ValueError("没有可核对的文件")
    return out


def screenshot(reference, actual):
    from PIL import Image, ImageChops

    rows = []
    hashes = []
    for path in (reference, actual):
        hashes.append(fingerprint(path)["sha256"])
        with Image.open(path, formats=["PNG"]) as im:
            if im.width * im.height > 16000000 or im.n_frames != 1:
                raise ValueError("需要单帧PNG，最多1600万像素")
            rows.append(im.convert("RGBA"))
        if fingerprint(path)["sha256"] != hashes[-1]:
            raise ValueError("截图在比较期间变化")
    if rows[0].size != rows[1].size:
        raise ValueError("两张截图分辨率不一致")
    diff = ImageChops.difference(*rows)
    maximum = diff.getchannel(0)
    for i in range(1, 4):
        maximum = ImageChops.lighter(maximum, diff.getchannel(i))
    return dict(
        reference=hashes[0],
        actual=hashes[1],
        size=list(rows[0].size),
        changed=maximum.width * maximum.height - maximum.histogram()[0],
        box=maximum.getbbox(),
        max_delta=maximum.getextrema()[1],
    )


def millis(value):
    return round(Decimal(value) * 1000)


def video(path):
    if path.suffix.lower() not in (".mov", ".mp4", ".mkv", ".webm"):
        raise ValueError("仅采集本地常规MOV、MP4、MKV、WebM")
    before = fingerprint(path)
    flags = [
        "-protocol_whitelist",
        "file",
        "-format_whitelist",
        "mov,matroska,webm",
        "-i",
        str(path.resolve(strict=True)),
    ]

    def execute(args):
        return subprocess.run(
            args,
            check=True,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=600,
            text=True,
            encoding="utf8",
            errors="replace",
        )

    info = execute(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration:stream=codec_type,start_time",
            "-of",
            "json",
            *flags,
        ]
    )
    meta = json.loads(info.stdout)
    videos = [s for s in meta["streams"] if s["codec_type"] == "video"]
    audio = [s for s in meta["streams"] if s["codec_type"] == "audio"]
    if len(videos) != 1 or len(audio) > 1:
        raise ValueError("需要一条视频和最多一条音频流")
    report = {"duration_ms": millis(meta["format"]["duration"])}
    filters = ["-vf", "blackdetect=d=0:pix_th=0.10:pic_th=0.98"]
    if audio:
        filters += ["-af", "silencedetect=n=-60dB:d=0.001"]
        if "start_time" in audio[0] and "start_time" in videos[0]:
            report["sync_ms"] = abs(millis(audio[0]["start_time"]) - millis(videos[0]["start_time"]))
    log = execute(
        ["ffmpeg", "-nostdin", "-hide_banner", "-nostats", "-xerror", *flags, *filters, "-f", "null", "-"]
    ).stderr
    for key, pattern in (
        ("black_ms", r"black_duration:\s*([\d.eE+-]+)"),
        ("silence_ms", r"silence_duration:\s*([\d.eE+-]+)"),
    ):
        if key == "black_ms" or audio:
            report[key] = max([millis(n) for n in re.findall(pattern, log)] + [0])
    if "frame=" not in log or fingerprint(path) != before:
        raise ValueError("未确认完整解码或文件已变化")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="kind", required=True)
    for cmd, names in {
        "manifest": ["source"],
        "backup": ["download", "restore"],
        "video": ["movie"],
        "screenshot": ["reference", "actual"],
        "baseline": ["expected"],
        "mapping": ["approved"],
    }.items():
        cmdparser = sub.add_parser(cmd)
        for n in names:
            cmdparser.add_argument(n, type=Path)
    a = parser.parse_args()
    if a.kind == "manifest":
        result = dict(files=manifest(a.source))
    elif a.kind == "backup":
        if a.download.samefile(a.restore):
            raise ValueError("请独立恢复后选择两份不同目录")
        result = dict(remote=manifest(a.download), restored=manifest(a.restore))
    elif a.kind == "video":
        result = video(a.movie)
    elif a.kind == "screenshot":
        result = screenshot(a.reference, a.actual)
    elif a.kind == "mapping":
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "codeverify-stepcode"))
        from cv_checks.audit_core import read, shape
        from cv_checks.reconcile import mapping_digest

        approved = shape(read(regular(a.approved).read_bytes()), "keys fields")
        result = {"mapping_sha256": mapping_digest(approved)}
    else:
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "codeverify-stepcode"))
        from cv_checks.audit_core import canon, read, sha

        result = {"expect_sha256": sha(canon(read(regular(a.expected).read_bytes())).encode())}
    print(json.dumps(result, ensure_ascii=True, sort_keys=True))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, KeyError, ImportError, subprocess.SubprocessError) as ex:
        print("未完成采集", type(ex).__name__, file=sys.stderr)
        sys.exit(2)
