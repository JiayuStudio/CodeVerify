"""Optional desktop collectors. Explicit command inputs only. Never imported by the attachment verifier."""

import argparse
from contextlib import closing
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
import json
import re
import sqlite3
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET

TOOL = Path(__file__).resolve().parent
sys.path[:0] = [str(TOOL), str(TOOL.parent / "codeverify-stepcode")]
from capture import regular, fingerprint, manifest, video as video_read
from cv_checks.audit_core import canon, need, read, sha
from cv_checks import writing


def observed(v):
    return sha(canon(v).encode())


def checked(path):
    need(path.absolute() == path.resolve(strict=True), "路径含链接或不规范目录")
    regular(path)
    return path


def readback(path):
    need(checked(path).stat().st_size <= 8 * 1024**2)
    before = fingerprint(path)
    raw = path.read_bytes()
    need(before == fingerprint(path) and before["sha256"] == sha(raw), "文件已变化")
    return raw


def inspect_dir(path):
    need(path.absolute() == path.resolve(strict=True))
    result = manifest(path)
    rows = {}
    for key, value in sorted(result.items()):
        p = checked(path / key)
        need(fingerprint(p) == value)
        rows[key] = dict(sha256=value["sha256"], size=value["bytes"], mode=p.stat().st_mode & 0o7777)
    need(manifest(path) == result)
    return rows


def completion(path):
    files = inspect_dir(path)
    return dict(files=files, reopened=sorted(files))


def linked(pairs):
    result = {}
    for field in pairs:
        key, sep, path = field.partition("=")
        need(sep and key.strip() and key not in result)
        path = Path(path)
        raw = readback(path)
        if path.suffix.lower() == ".json":
            data = read(raw)
            need(type(data) is dict)
        else:
            need(path.suffix.lower() in (".txt", ".md", ".docx"))
            body = writing.docx(raw) if path.suffix.lower() == ".docx" else raw.decode("utf-8-sig")
            data = {}
            for line in body.splitlines():
                if not line.strip():
                    continue
                m = re.fullmatch(r"([^：:\t]+)[：:\t](.+)", line)
                need(m and m[1].strip() and m[1].strip() not in data, "仅接收每行一个不重复的字段与值")
                k, v = m[1].strip(), m[2].strip()
                data[k] = int(v) if k.endswith(("分", "_cents")) and re.fullmatch(r"-?[0-9]+", v) else v
        result[key] = dict(fields=data, sha256=sha(raw))
    need(len(result) >= 2)
    return dict(documents=result)


def table(path, table, key):
    """Independent read-only snapshot of a closed SQLite table. No submitted SQL."""
    checked(path)
    need(path.stat().st_size <= 64 * 1024**2)
    need(all(re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]{0,63}", x) for x in (table, key)))

    def stable():
        need(
            not any(Path(str(path) + s).exists() for s in ("-wal", "-shm", "-journal")),
            "需要稳定的已关闭副本，不能跳过尚未合并的事务",
        )
        return fingerprint(path)

    before = stable()
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        db.execute("PRAGMA query_only=ON")
        db.execute("PRAGMA trusted_schema=OFF")
        deadline = time.monotonic() + 10
        db.set_progress_handler(lambda: int(time.monotonic() > deadline), 1000)
        meta = db.execute("SELECT type,sql FROM sqlite_master WHERE name=?", (table,)).fetchone()
        need(meta and meta[0] == "table" and re.match(r"CREATE\s+TABLE\b", meta[1], re.I))
        fields = [r[1] for r in db.execute('PRAGMA table_xinfo("' + table + '")')]
        need(key in fields and len(fields) < 256)
        cur = db.execute('SELECT * FROM "' + table + '" ORDER BY "' + key + '" LIMIT 4097')
        fields = [d[0] for d in cur.description]
        rows = []
        for row in cur:
            need(all(type(v) in (type(None), int, str) for v in row))
            rows.append(dict(zip(fields, row)))
        need(len(rows) <= 4096)
    need(before == stable())
    return rows


def fixed(v, scale=1000):
    return int((Decimal(v) * scale).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def pdf(path):
    path = checked(path)
    need(path.suffix.lower() == ".pdf" and path.stat().st_size <= 64 * 1024**2)
    before = fingerprint(path)
    with tempfile.TemporaryDirectory(prefix="cv-pages-") as tmp, tempfile.TemporaryFile() as out:
        subprocess.run(
            ["pdftohtml", "-q", "-xml", "-i", "-zoom", "1", "-stdout", str(path.resolve())],
            cwd=tmp,
            stdin=subprocess.DEVNULL,
            stdout=out,
            stderr=subprocess.PIPE,
            timeout=90,
            check=True,
        )
        need(out.tell() <= 32 * 1024**2)
        out.seek(0)
        body = out.read()
    need(before == fingerprint(path))
    # The XML is converter output. No document type extensions or external entities.
    need(b"<!ENTITY" not in body and b"<![CDATA" not in body)
    root = ET.fromstring(body)
    fonts = {}
    pages = []
    for page in root.findall("page"):
        boxes = []
        need(int(page.get("number")) == len(pages) + 1)
        for item in page.findall("fontspec"):
            fonts[item.get("id")] = item.attrib
        for txt in page.findall("text"):
            x, y, w, h = [fixed(txt.get(k)) for k in ("left", "top", "width", "height")]
            spec = fonts.get(txt.get("font"), {})
            data = dict(box=[x, y, x + w, y + h], text="".join(txt.itertext()))
            if "size" in spec:
                data["font_pt1000"] = fixed(spec["size"])
            if "family" in spec:
                data["font"] = re.sub(r"^[A-Z]{6}\+", "", spec["family"])
            if data["text"].strip():
                boxes.append(data)
        pages.append(dict(size=[fixed(page.get(k)) for k in ("width", "height")], boxes=boxes))
    need(pages)
    return dict(pages=pages)


def seconds(v):
    return fixed(str(v))


def srt(path):
    out = []

    def stamp(s):
        h, m, n = map(int, s[:8].split(":"))
        need(m < 60 and n < 60)
        return ((h * 60 + m) * 60 + n) * 1000 + int(s[-3:])

    body = readback(path).decode("utf-8-sig").replace("\r\n", "\n").strip()
    for block in re.split(r"\n\s*\n", body):
        index, pair, text = block.split("\n", 2)
        need(index.isdecimal() and text.strip() and int(index) == len(out) + 1)
        pair = pair.split(" --> ")
        need(len(pair) == 2 and all(re.fullmatch(r"[0-9]{2}:[0-9]{2}:[0-9]{2},[0-9]{3}", v) for v in pair))
        out.append([stamp(s) for s in pair] + [text])
    return out


def av(path, subtitles=None):
    path = checked(path)
    before = fingerprint(path)
    result = video_read(path)
    result.pop("sync_ms", None)
    args = [
        "-protocol_whitelist",
        "file",
        "-format_whitelist",
        "mov,matroska,webm",
        "-i",
        str(path.resolve()),
    ]

    def execute(cmd):
        with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
            subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=out, stderr=err, timeout=900, check=True)
            need(out.tell() + err.tell() <= 96 * 1024**2, "请分段测量超长视频")
            out.seek(0)
            err.seek(0)
            return out.read().decode(), err.read().decode(errors="replace")

    meta, _ = execute(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "stream=codec_type,start_time,duration",
            "-of",
            "json",
            *args,
        ]
    )
    meta = json.loads(meta)["streams"]
    streams = [next((s for s in meta if s["codec_type"] == typ), {}) for typ in ("video", "audio")]
    if all("start_time" in s and "duration" in s for s in streams):
        # Container timestamps only. No assertion about acoustic or visual content alignment.
        first = [seconds(s["start_time"]) for s in streams]
        last = [first[i] + seconds(s["duration"]) for i, s in enumerate(streams)]
        result["anchors"] = [first, last]
    flags = ["ffmpeg", "-hide_banner", "-nostdin", "-nostats", "-xerror", *args]
    frames, log = execute(
        [
            *flags,
            "-map",
            "0:v:0",
            "-vf",
            "freezedetect=n=-60dB:d=0.04",
            "-fps_mode",
            "passthrough",
            "-f",
            "framehash",
            "-",
        ]
    )
    ratio = re.search(r"#tb 0:\s*(\d+)/(\d+)", frames)
    need(ratio, "没有帧时基")
    duration = Decimal(ratio[1]) / Decimal(ratio[2])
    longest = run = 0
    prior = None
    for row in frames.splitlines():
        if row.startswith("#") or not row.strip():
            continue
        pieces = [i.strip() for i in row.split(",")]
        need(len(pieces) == 6)
        run = run + int(pieces[3]) if prior == pieces[-1] else 0
        longest = max(longest, run)
        prior = pieces[-1]
    need(prior)
    result["repeat_ms"] = fixed(longest * duration)
    freezes = [seconds(i) for i in re.findall(r"freeze_duration:\s*([\d.eE+-]+)", log)]
    starts = re.findall(r"freeze_start:\s*([\d.eE+-]+)", log)
    if len(starts) > len(freezes):
        freezes.append(max(0, result["duration_ms"] - seconds(starts[-1])))
    result["freeze_ms"] = max(freezes + [0])
    if streams[1]:
        _, stats = execute(
            [*flags, "-map", "0:a:0", "-af", "loudnorm=print_format=json", "-f", "null", "-"]
        )
        for k, label in (("input_i", "loudness_lufs100"), ("input_tp", "peak_dbtp100")):
            m = re.search('"' + k + r'"\s*:\s*"(-?[0-9.]+)"', stats)
            if m:
                result[label] = fixed(m[1], 100)
    if subtitles:
        result["captions"] = srt(subtitles)
    need(before == fingerprint(path))
    return result


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    modes = cli.add_subparsers(dest="name", required=True)
    for command in ("pdf", "av", "completion", "files", "sqlite"):
        p = modes.add_parser(command)
        p.add_argument("path", type=Path)
        if command == "av":
            p.add_argument("--srt", type=Path)
        if command == "sqlite":
            p.add_argument("table")
            p.add_argument("key")
    modes.add_parser("crossfile").add_argument("pairs", nargs="+")
    a = cli.parse_args()
    if a.name == "crossfile":
        out = linked(a.pairs)
    elif a.name == "av":
        out = av(a.path, a.srt)
    elif a.name == "sqlite":
        out = table(a.path, a.table, a.key)
    else:
        out = {"pdf": pdf, "completion": completion, "files": inspect_dir}[a.name](a.path)
    print(canon(out))
    print("observed_sha256=" + observed(out), file=sys.stderr)


if __name__ == "__main__":
    main()
