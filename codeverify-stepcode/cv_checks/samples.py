"""Create reproducible, synthetic examples. No client login or network needed."""

import hashlib
from . import field_samples


def sha(data):
    return hashlib.sha256(data).hexdigest()


def examples():
    layout = dict(box=[8, 80, 80, 24], font=16, color="#142444")
    yield (
        "ui",
        dict(viewport=[320, 480], nodes={"pay": layout}, tolerance=2),
        dict(viewport=[320, 480], nodes={"pay": dict(layout, top=True)}),
    )
    steps = [
        dict(action="fill", target="name", result="test"),
        dict(action="click", target="save", result="saved"),
    ]
    saved = dict(name="test")
    yield "flow", dict(steps=steps, saved=saved), dict(events=steps, reopened=saved)
    users = [dict(id=1, tier="A"), dict(id=2, tier="B")]
    orders = [dict(id=32, user=1, cents=900)]
    tables = dict(
        users=dict(key="id", before=users),
        orders=dict(key="id", before=orders, update=[dict(id=32, cents=940)]),
    )
    yield (
        "database",
        dict(tables=tables, links=[["orders", "user", "users"]]),
        dict(tables=dict(users=users, orders=[dict(id=32, user=1, cents=940)])),
    )
    yield (
        "ledger",
        dict(amounts=dict(A=900, B=40), sheet="Sales"),
        dict(rows=[dict(id="A", cents=900), dict(id="B", cents=40)], total=940, formula="SUM(B2:B3)"),
    )
    request = dict(method="POST", path="/order", key="k1", status=200, body=dict(id="A"))
    yield (
        "api",
        dict(requests=[request, request], effects=["A"], max_ms=300),
        dict(requests=[dict(request, ms=48), dict(request, ms=42)], readback=["A"]),
    )
    yield (
        "automation",
        dict(targets=dict(A="2027-01-10")),
        dict(receipts=[dict(id="A", result="done")], readback=dict(A="2027-01-10")),
    )
    files = {"score.txt": dict(bytes=3, sha256=sha(b"abc"))}
    yield "backup", dict(files=files), dict(remote=files, restored=files)
    events = [dict(id="win", delta=3), dict(id="buy", delta=-2)]
    yield (
        "game",
        dict(cap=10, initial=5, events=events),
        dict(events=[dict(events[0], balance=8, tick=1), dict(events[1], balance=6, tick=3)], save=6),
    )
    yield (
        "manufacture",
        dict(
            size_um=[40000, 30000, 20000],
            tolerance_um=50,
            min_wall_um=1200,
            probes=[[7630, 2100]],
            unit="mm",
        ),
        dict(size_um=[40000, 30000, 20000], walls_um=[20000]),
    )
    yield (
        "media",
        dict(
            duration_ms=2000,
            tolerance_ms=10,
            max_sync_ms=50,
            max_silence_ms=250,
            max_clip_samples=0,
            max_black_ms=120,
            subtitles=True,
        ),
        dict(
            duration_ms=2000,
            black_ms=80,
            silence_ms=30,
            clip_samples=0,
            sync_ms=15,
            subtitles=[[0, 490], [500, 1900]],
        ),
    )
    content = "第八场于19点开始。"
    yield (
        "knowledge",
        dict(
            sources={"notice": dict(sha256=sha(content.encode()), date="2027-01-05")},
            earliest="2027-01-01",
            claims={"T": "notice"},
        ),
        dict(sources={"notice": content}, claims=[dict(id="T", source="notice", start=4, quote="19点")]),
    )
    yield (
        "release",
        dict(
            version="1.2.0",
            files={"package.json": sha(b'{"version":"1.2.0"}'), "main.py": sha(b"pass\n")},
        ),
        dict(
            version="1.2.0",
            files={"package.json": sha(b'{"version":"1.2.0"}'), "main.py": sha(b"pass\n")},
        ),
    )


    yield from field_samples.examples()


def example(domain):
    for key, expected, data in examples():
        if key == domain:
            return dict(
                status="pass",
                scope="synthetic_example",
                filename=key + ".json",
                input=data,
                rules={"audit": {"domain": key, "expect": expected}},
            )
    return dict(status="unsupported", summary="未知领域")
