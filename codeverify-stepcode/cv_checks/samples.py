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


QUALITY = ["quality-allocation", "quality-dispatch", "quality-expression", "quality-equivalence", "quality-audit", "quality-decisions", "quality-boundary"]
SPECIAL = QUALITY + ["handoff"]


def quality_example(domain):
    from .trace import fingerprint
    if domain == "quality-allocation":
        spec = dict(kind="allocation", description="两处会场各选一组，现场技术组同一时段只能服务一处。",
                    resources={"crew":[0,1]}, jobs={
                      "A":{"house":{"cost":40,"use":{"crew":1}},"guest":{"cost":55,"use":{}}},
                      "B":{"house":{"cost":25,"use":{"crew":1}},"guest":{"cost":70,"use":{}}}})
        candidates = {"initial":{"assignment":{"A":"house","B":"guest"},"cost":110}}
    elif domain == "quality-dispatch":
        spec = dict(kind="dispatch",description="三场后期制作，两个本地档期共用配额，第一场已锁定。按成本优先改派。",
                    priority="cost",slots={"local":{"quota":[1,2]},"A":{"quota":[0,1],"parent":"local"},
                    "B":{"quota":[0,1],"parent":"local"},"C":{"quota":[1,2]}},
                    jobs={"J01":{"A":40,"B":20},"J02":{"B":85,"C":32},"J03":{"B":60,"C":40}},
                    previous={"J01":"A","J02":"B","J03":"C"},locked=["J01"])
        candidates = {"initial":dict(assignment=dict(spec["previous"]),cost=165,changes=0)}
    elif domain == "quality-equivalence":
        spec = dict(kind="equivalence",description="按整箱计费。改写后核对阶梯优惠从第几件生效。",
                    reference="ceildiv(qty, 12) * 30 - (50 if qty >= 18731 else 0)",
                    variables={"qty":[1,1000000000]},
                    cases=[dict(input={"qty":q},output=(q+11)//12*30-(50 if q>=18731 else 0))
                           for q in (1,12,14,20000)])
        candidates = {"initial":"30 * ((qty + 11) // 12) - (50 if qty > 18731 else 0)",
                      "revised":"30 * ((qty + 11) // 12) - (0 if qty < 18731 else 50)"}
    elif domain == "quality-expression":
        spec = dict(kind="expression", description="每3件用一箱，不满一箱也需要一箱。",
                    variables={"n":[0,6]}, constants=[3],
                    cases=[dict(input={"n":n},output=(n+2)//3) for n in range(7)])
        candidates = {"initial":"n // 3","second":"ceildiv(n,3)"}
    elif domain == "quality-boundary":
        spec=dict(kind="expression",description="按数量计价。每多一件，总额不能下降。",
                  variables={"qty":[0,500000]},relations={"qty":{"step":1,"min_change":0}},
                  cases=[dict(input={"qty":n},output=30*n) for n in (1,4,10)])
        candidates={"initial":"qty * 30 if 17 * qty < 219862 else qty * 27","second":"qty * 30"}
    elif domain == "quality-decisions":
        row = example("workflow")
        spec = dict(kind="decisions", manifest={k:row["rules"]["audit"] for k in ("R17","R18","R21")},
                    records={"R17":row["input"], "R18":dict(row["input"], readback=[]),
                             "R21":{"events":row["input"]["events"]}})
        candidates = {"initial":{"Z17":"pass", "R18":"pass", "R21":"fail"}}
    else:
        row = example("flow")
        spec = dict(kind="audit",rule=row["rules"]["audit"])
        bad = dict(row["input"],reopened={"count":0})
        candidates = {"initial":bad, "second":row["input"]}
    return dict(status="pass",scope="synthetic_example",filename=domain+".json",
                input=dict(spec=spec,candidates=candidates),
                rules={"quality":dict(spec_sha256=fingerprint(spec),initial_sha256=fingerprint(candidates["initial"]))})


def example(domain):
    if domain=="handoff":
        from .trace import fingerprint
        first=quality_example("quality-allocation")["input"]
        second=quality_example("quality-expression")["input"]
        manifest={"staff":first["spec"],"packing":second["spec"]}
        candidates={"staff":first["candidates"],"packing":second["candidates"]}
        return dict(status="pass",scope="synthetic_example",filename="handoff.json",
                    input=dict(manifest=manifest,candidates=candidates),
                    rules={"handoff":dict(manifest_sha256=fingerprint(manifest),candidates_sha256=fingerprint(candidates))})
    if domain in QUALITY:
        return quality_example(domain)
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
