"""Render explicitly supplied consecutive receipts as a local, self-contained HTML document."""

import html
import json
import sys

from .report import LABEL, MARKS, NOTES, change_text, digest, unpack

PAGE = """<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>验收记录 | JIAYU CodeVerify</title>
<style>
:root{--ink:#14294a;--blue:#2054bc;--red:#ae3630;--muted:#4d6380;--line:#dbe2ee;--amber:#8c5300}
*{box-sizing:border-box}
body{margin:0;background:#edf2f9;color:var(--ink);font:16px/1.5 -apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei",sans-serif;font-variant-numeric:tabular-nums}
main{max-width:780px;margin:clamp(12px,4vw,65px) auto;background:white;border-radius:22px;padding:clamp(18px,5vw,48px);overflow-wrap:anywhere}
header,.ends,summary,.line{display:flex;align-items:center;gap:12px}
header,.ends{justify-content:space-between}
header{font-weight:650;font-size:16px}header span,footer{font-size:13px;color:var(--muted);font-weight:450}
strong{font-weight:700}header b{background:var(--blue);color:white;padding:4px 7px;border-radius:7px;font-size:14px;letter-spacing:-.5px;margin-right:6px}
h1{margin:28px 0 17px;font-size:clamp(20px,3.4vw,28px);line-height:1.35;letter-spacing:-.4px}
h2{font-size:16px;margin:32px 0 8px}
.ends{font-weight:600;margin:0 0 12px}.ends strong{font-size:28px;letter-spacing:-.8px}
.pass,.fixed,.confirmed{color:var(--blue)}.fail,.new,.failed{color:var(--red)}.pending,.review,.unsupported{color:var(--amber)}
.chart{display:flex;gap:4px;align-items:stretch;height:20px;border-radius:5px;overflow:hidden}.chart i{background:currentColor;min-width:2px}
.counts{font-size:14px;display:flex;flex-wrap:wrap;gap:16px;margin-top:10px;font-weight:550}
details{border-top:1px solid var(--line)}
summary{cursor:pointer;padding:16px 0;list-style:none;font-weight:570;font-size:15px}
summary::-webkit-details-marker{display:none}
summary:focus-visible{outline:3px solid var(--blue);outline-offset:3px;border-radius:5px}
summary::after{content:"";width:7px;height:7px;border:solid var(--muted);border-width:0 1.8px 1.8px 0;transform:rotate(45deg);margin:-4px 4px 0 0;flex:none}
details[open] summary::after{transform:rotate(225deg);margin-top:4px}
summary strong{min-width:3.1em}summary .chart{flex:1;height:10px;gap:2px;border-radius:3px}
summary b{min-width:3em;text-align:right}summary span{min-width:3em;font-size:14px;text-align:right}
.line{align-items:baseline;margin-bottom:8px;font-size:15px;white-space:pre-wrap}
.line b{font-size:14px;min-width:82px;flex:none}
section{padding:0 0 12px 1px}
p{font-size:14px;color:var(--muted);margin:4px 0 9px}
footer{border-top:1px solid var(--line);padding-top:20px}
@media(max-width:560px){main{margin:0 auto;border-radius:0;min-height:100vh}summary{gap:9px}summary strong,summary b{min-width:auto}
.line{gap:4px;font-size:14px}.line b{font-size:13px;min-width:78px}.ends strong{font-size:24px}h1{margin-top:24px}}
@media print{main{padding:0;margin:auto}body{background:white}.chart{print-color-adjust:exact}details{break-inside:avoid}}
</style></head><body><main>"""


def bar(n):
    segments = [("pass", n["passed"]), ("fail", n["failed"]), ("pending", n["pending"])]
    if n["total"] <= 24:
        segments = [(kind, 1) for kind, amount in segments for _ in range(amount)]
    return (
        '<div class="chart" aria-hidden="true">'
        + "".join(f'<i class="{kind}" style="flex:{amt}"></i>' for kind, amt in segments if amt)
        + "</div>"
    )


def score(n):
    return f"{n['passed']}/{n['total']}"


def render(receipts):
    first, last = receipts[0], receipts[-1]
    state = last["status"]
    n = last["counts"]
    title = html.escape(last["title"])
    start = score(first["counts"]) + " → " if len(receipts) > 1 else ""
    out = [
        PAGE,
        f"<header><div><b>CV</b> JIAYU CodeVerify</div><span>{len(receipts)} 轮记录</span></header>",
        f'<h1>{title}</h1><div class="ends"><span class="{state}">最新一轮{LABEL[state]}</span>',
        f"<strong>{start}{score(n)}</strong></div>",
        bar(n),
        f'<div class="counts"><span class="pass">通过 {n["passed"]}</span><span class="fail">未通过 {n["failed"]}</span><span class="pending">待核 {n["pending"]}</span></div>',
        "<h2>逐轮变化</h2>",
    ]
    for index, r in enumerate(reversed(receipts)):
        status = r["status"]
        expanded = " open" if index < 2 else ""
        out.append(
            f"<details{expanded}><summary><strong>第 {r['round']} 轮</strong>{bar(r['counts'])}"
            f'<b>{score(r["counts"])}</b><span class="{status}">{LABEL[status]}</span></summary><section>'
        )
        for event in r["events"]:
            kind = event["kind"]
            mark = MARKS[kind]
            out.append(
                f'<div class="line"><b class="{kind}">{mark}</b><span>{html.escape(change_text(event))}</span></div>'
            )
        if not r["events"] or r["comparison"] not in ("first", "compared"):
            out.append("<p>" + NOTES[r["comparison"]] + "</p>")
        for warning in r["warnings"]:
            out.append('<p class="pending">' + html.escape(warning) + "</p>")
        out.append("</section></details>")
    out.append(
        "<footer>根据提供的验收回执汇总。通过数只涵盖已检查的条件。</footer></main></body></html>"
    )
    return "".join(out)


def timeline(stream):
    docs = []
    previous = None
    raw = stream.read(16 * 1024**2 + 1)
    if len(raw) > 16 * 1024**2:
        raise ValueError
    for line in raw.splitlines():
        if not line.strip():
            continue
        data = json.loads(line)
        r = data["report"]
        snap = unpack(r)
        if (
            not snap
            or len(docs) >= 512
            or data["status"] != r["status"]
            or r["round"] != snap["round"]
            or r["status"] not in LABEL
            or type(r["round"]) is not int
            or r["receipt"] != digest({k: v for k, v in r.items() if k != "receipt"})
        ):
            raise ValueError
        if previous and (
            previous["checksum"] != r["previous_checksum"]
            or previous["subject"] != snap["subject"]
            or previous["rules"] != snap["rules"]
            or previous["round"] + 1 != snap["round"]
        ):
            raise ValueError
        n = r["counts"]
        if (
            any(
                type(n[k]) is not int or not 0 <= n[k] <= len(snap["rows"])
                for k in ("passed", "failed", "pending", "total")
            )
            or n["total"] != len(snap["rows"])
            or n["passed"] + n["failed"] + n["pending"] != n["total"]
        ):
            raise ValueError
        previous = snap
        docs.append(r)
    if not docs:
        raise ValueError
    return render(docs)


def main():
    try:
        page = timeline(sys.stdin.buffer)
        sys.stdout.buffer.write(page.encode("utf-8"))
        return 0
    except (AttributeError, KeyError, TypeError, IndexError, ValueError, RecursionError):
        print("请按时间顺序提供同一对象、同一条件下连续的JSON验收回执，每行一份。", file=sys.stderr)
        return 2
