"""Small clean specimens, synthetic data only, no operations performed on users' files."""

from copy import deepcopy
from .audit_core import sha


def examples():
    src = sha(b"example build")
    yield (
        "runtime",
        dict(source=src, tests=["boundary", "exception"], builds=["compile"], timeout_ms=800),
        dict(
            source=src,
            tests=[dict(id=k, outcome="ok") for k in ("boundary", "exception")],
            builds=dict(compile=0),
            elapsed_ms=125,
            exit=0,
        ),
    )
    steps = [
        dict(action="fill", target="code", value="TK02"),
        dict(action="click", target="save", route="/tickets"),
    ]
    views = [[390, 844], [1440, 900]]
    yield (
        "browser",
        dict(views=views, steps=steps, after=dict(ticket="TK02")),
        dict(
            runs=[
                dict(
                    view=v,
                    steps=[{**a, "ok": True} for a in steps],
                    after=dict(ticket="TK02"),
                    reload=True,
                    errors=0,
                    overflow=False,
                )
                for v in views
            ]
        ),
    )
    target = "ticket.csv"
    after = {target: dict(sha256=sha(b"A,2\n"), size=4, mode=420)}
    yield (
        "completion",
        dict(deliverables={target: dict(previous=sha(b"A,1\n"), min_bytes=4)}, strict=True),
        dict(files=after, reopened=[target]),
    )
    yield (
        "file_guard",
        dict(
            before={target: dict(sha256=sha(b"A,1\n"), size=4, mode=420)},
            allow={target: "update"},
            exports=[target],
            destinations=["frontdesk"],
        ),
        dict(
            after=after,
            events=[dict(op="update", path=target), dict(op="send", path=target, destination="frontdesk")],
        ),
    )
    row = dict(id="T2", qty=4)
    yield (
        "persistence",
        dict(
            before=[],
            key="id",
            changes=[dict(op="insert", row=row)],
            retry=True,
            rollback=True,
            concurrent=["r1"],
        ),
        dict(
            committed=[row],
            reopened=[row],
            retry=[row],
            rollback=[row],
            concurrent=[dict(id="r1", outcome="commit"), dict(id="r1", outcome="duplicate")],
        ),
    )
    yield (
        "workflow",
        dict(jobs=dict(pack=[], review=["pack"], ship=["review"]), max_retries=1),
        dict(
            events=[
                dict(job=k, result=s)
                for k, s in (("pack", "done"), ("review", "failed"), ("review", "done"), ("ship", "done"))
            ],
            readback=["pack", "review", "ship"],
        ),
    )
    yield (
        "performance",
        dict(
            min_samples=5,
            p95_ms=90,
            max_ms=100,
            rss_kb=80000,
            cpu_pct=90,
            growth_kb=1024,
            min_duration_ms=1000,
        ),
        dict(
            samples=[
                dict(ms=30 + i, ok=True, at_ms=250 * i, rss_kb=20500 + i, cpu_pct=25 + i) for i in range(5)
            ]
        ),
    )
    yield (
        "crossfile",
        dict(
            relations=dict(
                party=dict(refs=[["order", "client"], ["invoice", "buyer"]], value="海岸剧场"),
                cents=dict(refs=[["invoice", "total"], ["payment", "paid"]], value=80000),
            )
        ),
        dict(
            documents={
                "order": dict(fields=dict(client="海岸剧场")),
                "invoice": dict(fields=dict(buyer="海岸剧场", total=80000)),
                "payment": dict(fields=dict(paid=80000)),
            }
        ),
    )
    yield (
        "statistics",
        dict(id="id", numerator="sold", denominator="capacity", groups=dict(all=["A", "B"])),
        dict(
            rows=[dict(id="A", sold=8, capacity=10), dict(id="B", sold=42, capacity=50)],
            results=dict(all=dict(n=2, sum=50, base=60, ratio=8333)),
            chart=dict(all=8333),
        ),
    )
    yield (
        "bom",
        dict(
            roots={"rack": 4},
            parts=dict(
                rack=dict(children=dict(joint=2)), joint=dict(children=dict(pin=3)), pin=dict(unit="件")
            ),
            drawing=dict(pin="P01"),
        ),
        dict(materials=dict(pin=dict(qty=24, unit="件")), drawing=dict(P01=24)),
    )
    content = "现场核定容量为320人。"
    yield (
        "factcheck",
        dict(
            as_of="2026-11-14",
            max_age_days=30,
            sources=dict(memo=dict(published="2026-11-01", sha256=sha(content.encode()))),
            claims=dict(seats=dict(source="memo", quote="容量为320人", value=320)),
        ),
        dict(
            sources=dict(memo=content),
            citations=dict(seats=dict(source="memo", start=4, quote="容量为320人", value=320)),
        ),
    )
    roles = {"甲方": "海岸剧场", "乙方": "远岸音响"}
    yield (
        "terms",
        dict(
            roles=roles,
            obligations=dict(
                P1=dict(payer="甲方", payee="乙方", cents=360000, from_date="2026-11-27", within_days=5)
            ),
            prohibited=["自动续期"],
            conflicts=[["含运费", "运费另付"]],
        ),
        dict(
            roles=roles,
            obligations=dict(
                P1=dict(payer=roles["甲方"], payee=roles["乙方"], cents=360000, due="2026-12-02")
            ),
            text="服务费含运费",
        ),
    )
    yield (
        "directives",
        dict(
            turns=[
                [
                    dict(id="D1", path="/qty", text="数量必须为4份"),
                    dict(id="D2", path="/note", text="不得包含「内测」"),
                ],
                [dict(id="D3", path="/qty", text="数量必须为7份", replaces="D1")],
            ]
        ),
        dict(result=dict(qty=7, note="公开版")),
    )
    goal = dict(
        pages=1, size=[595000, 842000], margin=10000, min_font=11000, text={"1": ["Program"]}, max_overlap=0
    )
    page = dict(
        size=list(goal["size"]),
        boxes=[
            dict(
                text="Program", box=[20000, 20000, 200000, 50000], font_pt1000=18000, font="Liberation Sans"
            )
        ],
    )
    yield "document", deepcopy(goal), dict(pages=[deepcopy(page)])
    yield (
        "presentation",
        dict(goal, masters=["slideMaster1.xml"], chart={"1/chart1.xml": [[400, 600]]}),
        dict(
            pages=[dict(page, master="slideMaster1.xml", charts={"chart1.xml": [[400, 600]]}, hidden=False)]
        ),
    )
    result = dict(value=600, formula="=SUM(Detail!B2:B3)")

    def sheet(**cells):
        return dict(hidden=False, rows=[], cols=[], cells=cells)

    yield (
        "spreadsheet",
        dict(cells={"Report!A1": dict(result)}, pivot_sources=["Detail!A1:B3"]),
        dict(
            sheets=dict(Detail=sheet(B2=dict(value=400), B3=dict(value=200)), Report=sheet(A1=result)),
            pivot_sources=["Detail!A1:B3"],
        ),
    )
    yield (
        "av_qc",
        dict(
            duration_ms=60000,
            tolerance_ms=50,
            max_drift_ms=40,
            max_black_ms=250,
            max_silence_ms=1000,
            max_freeze_ms=500,
            max_repeat_ms=100,
            loudness_lufs100=-1600,
            loudness_tolerance=100,
            peak_dbtp100=-100,
            captions=[[2000, 3000, "开场"]],
            caption_tolerance_ms=30,
        ),
        dict(
            duration_ms=60000,
            anchors=[[0, 0], [30000, 30003], [60000, 60005]],
            black_ms=0,
            silence_ms=40,
            freeze_ms=20,
            repeat_ms=0,
            loudness_lufs100=-1570,
            peak_dbtp100=-160,
            captions=[[2005, 3000, "开场"]],
        ),
    )
    state = dict(stage="C", balance=6, version=2)
    yield (
        "gameplay",
        dict(
            start="A",
            stages=["A", "B", "C"],
            exits=["C"],
            initial=5,
            max_balance=9,
            save_version=2,
            migration=state,
        ),
        dict(
            edges=[["A", "B"], ["B", "C"]],
            events=[dict(to="B", delta=3, balance=8, reward="gem"), dict(to="C", delta=-2, balance=6)],
            saved=state,
            loaded=state,
            migration=state,
        ),
    )
