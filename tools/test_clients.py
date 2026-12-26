"""Check the shipped bundle from outside the working tree. No accounts or network."""
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_release as kit
import test_macos_mcp
import portable as cv


def verify(z):
    names = z.namelist()
    assert not z.testzip() and len(set(names)) == len(names)
    assert all(not Path(n).is_absolute() and ".." not in Path(n).parts
               and Path(n).name.lower() != ".ds_store" for n in names)
    expected = "".join(f"{hashlib.sha256(z.read(n)).hexdigest()}  {n}\n"
                       for n in sorted(names) if n != "SHA256.txt")
    assert z.read("SHA256.txt").decode() == expected


def execute(path, cwd, expected, *args):
    r = subprocess.run([sys.executable, "-IB", str(path), *args], cwd=cwd,
                       stdin=subprocess.DEVNULL, capture_output=True, timeout=50)
    assert r.returncode == expected, (path.name, r.returncode, r.stderr[-500:], r.stdout[:400])
    result = json.loads(r.stdout)
    assert result["version"] == cv.VERSION and result["status"] == {0:"pass",1:"fail",2:"unsupported",4:"review"}[expected]
    return result


def probe_audit_set(entry, cwd, examples, plan, mobile):
    """Preserve the initial opinion, distinguish a missing log from a duplicate."""
    task = plan["files"]["workflow"]
    rule = task["rules"]["audit"]
    good = json.loads((examples / task["name"]).read_bytes())
    duplicate = dict(good, readback=["pack", "review", "review"])
    missing = {"events": good["events"]}
    records = dict(A=good, B=duplicate, C=missing)
    manifest = {key: rule for key in records}
    raw = json.dumps(manifest, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
    opinions = dict(A="fail", B="pass", C="review")
    opts = dict(manifest_sha256=hashlib.sha256(raw).hexdigest(), independent=opinions)
    tutorial = examples.parent / "field"
    assert json.loads((tutorial / "rules.json").read_bytes()) == dict(audit_set=opts)
    assert json.loads((tutorial / "workflow.json").read_bytes()) == dict(manifest=manifest, records=records)
    f = cwd / "本轮回读.json"
    payload = json.dumps(dict(manifest=manifest, records=records)).encode()
    f.write_bytes(payload)
    target = ["--file", f.name] if mobile else ["check", f.name, "--json"]
    def review():
        result = execute(entry, cwd, 1, *target, "--brief", "--rules", json.dumps(dict(audit_set=opts)))
        assert f.read_bytes() == payload and result["report"]["card"]
        return result["items"][0]
    item = review()
    index = item["case_index"]
    assert index["pass"] == ["A"] and index["fail"] == ["B"] and index["review"] == ["C"]
    assert index["conflicts"] == index["reproduced"] == ["A", "B"]
    assert index["missing_evidence"] == ["C"]
    contrast = item["verdicts"]["C"]["missing_evidence"]
    assert contrast["hypothetical"] and contrast["observed_status"] == "review"
    assert [v["outcome"] for v in contrast["alternatives"]] == ["pass", "fail"]
    assert item["verdicts"]["B"]["basis"]["confirmed_failures"] >= 1
    for key, row in item["verdicts"].items():
        assert row["independent"] == opinions[key]
        if key in index["conflicts"]:
            assert row["secondary"]["method"] == "same_snapshot"
            assert row["secondary"]["reproduced"] is True
            assert row["secondary"]["status"] == row["status"]
    opts["manifest_sha256"] = "0" * 64
    assert "verdicts" not in review()
    f.unlink()


def probe_quality(entry, cwd, mobile):
    """Exercise each shipping entry. Candidate identity and output bytes must survive."""
    sample_action = "--example" if mobile else "example"
    p = cwd / "review-quality.json"
    target = ["--file", p.name] if mobile else ["check", p.name]
    try:
        for key in ("quality-allocation", "quality-dispatch", "quality-expression", "quality-equivalence", "quality-audit", "quality-decisions", "quality-boundary", "handoff"):
            sample = execute(entry, cwd, 0, sample_action, key)
            assert sample["scope"] == "synthetic_example"
            data = json.dumps(sample["input"],ensure_ascii=False).encode()
            p.write_bytes(data)
            args = ["--rules", json.dumps(sample["rules"])]
            out = execute(entry,cwd,1,*target,*args,"--brief")
            assert p.read_bytes() == data and out["report"]["card"]
            part = out["items"][0]
            if key != "handoff":
                row = part["enhancement"]
                expected = "review" if key=="quality-boundary" else "pass"
                assert (row["original_status"],row["action"],row["proposal_status"]) == ("fail","suggest",expected)
                if key=="quality-boundary":
                    assert row["assessments"]["initial"]["errors"][0]["actual_change"]==-38772
                assert row["rechecked"] and not row["applied"]
                if key == "quality-decisions":
                    assert row["proposal"] == {"R17":"pass","R18":"fail","R21":"review"}
                    assert out["report"]["subject_states"] == {"pass":1,"fail":1,"review":1}
                continue
            preview = part["handoff"]
            assert not preview["ready"] and not preview["applied"]
            choices=dict.fromkeys(preview["offers"],"proposal")
            rules = dict(handoff=dict(sample["rules"]["handoff"],offer_sha256=preview["offer_sha256"],select=choices))
            receipt = execute(entry,cwd,0,*target,"--rules",json.dumps(rules),"--brief")
            h=receipt["items"][0]["handoff"]
            def emit(rc):
                cmd=[sys.executable,"-IB",str(entry),*target,"--rules",json.dumps(rules),"--emit-selected"]
                result=subprocess.run(cmd,cwd=cwd,capture_output=True,stdin=subprocess.DEVNULL,timeout=60)
                assert result.returncode==rc and p.read_bytes()==data and result.stderr
                return result.stdout
            raw=emit(0)
            assert json.loads(raw)==h["content"] and hashlib.sha256(raw).hexdigest()==h["content_sha256"]
            choices["staff"]="hold"
            assert emit(2)==b""
            choices["staff"]="proposal"
            rules["handoff"]["offer_sha256"]="0"*64
            assert emit(2)==b""
    finally:
        p.unlink(missing_ok=True)
    print(entry.name, "quality, missing evidence, exact-byte handoff and refusal OK")


def probe_project(path, cwd, *, mobile=False):
    # Same plan across CLI, extracted scripts and Windows. One asset is shared.
    a, b = cwd / "routeA.json", cwd / "routeB.json"
    a.write_bytes(b'{"n":2}')
    b.write_bytes(b'{"n":3}')
    files = {tag: dict(name=file.name, rules={"json_exact": {"n": count}})
             for tag, file, count in (("R1", a, 2), ("R2", b, 3))}
    plan = dict(files=files, groups={"HallA": ["R1"], "HallB": ["R1", "R2"], "HallC": ["R2"]})
    options = ["--project", "-"] if mobile else ["project"]

    def run(code, bits, groups):
        p = subprocess.run([sys.executable, "-IB", str(path), *options], cwd=cwd,
                           input=json.dumps(plan).encode(), capture_output=True, timeout=50)
        assert p.returncode == code, (path.name, p.returncode, p.stderr[-500:], p.stdout[:400])
        row = json.loads(p.stdout)
        assert row["file_bits"] == bits and row["group_bits"] == groups, row
        assert row["version"] == cv.VERSION, row
        assert a.read_bytes() == b'{"n":2}' and b.read_bytes() == b'{"n":3}'
        return row

    run(0, "11", "111")
    plan["expected_groups"] = dict(plan["groups"], HallA=["R2"])
    mismatch = run(1, "11", "011")["groups"]["HallA"]
    assert mismatch["missing"] == ["R2"] and mismatch["extra"] == ["R1"]
    del plan["expected_groups"]
    files["R2"].update(independent="pass", evidence="fail")
    files["R2"]["rules"]["json_exact"]["n"] = 4
    plan["reviewer"] = "step-5"
    conflict = run(1, "10", "100")
    assert conflict["conflicts"] == ["R2"] and conflict["files"]["R2"]["secondary"]["bit"] == "0"
    from test_business import samples
    tasks = samples()
    for name, text, rules, status in tasks:
        (cwd / name).write_text(text, encoding="utf-8")
    plan = dict(files={k:dict(name=n, rules=r) for k,(n,t,r,s) in zip("HWDQ", tasks)},
                groups={"first":["H","W"],"second":["D","Q"]})
    row = run(1,"1100","10")
    assert row["needs_review"] == ["H"] and row["groups"]["first"]["review"] == ["H"]
    for name, text, rules, status in tasks:
        assert (cwd / name).read_text(encoding="utf-8") == text
        (cwd / name).unlink()
    a.unlink()
    b.unlink()


def main():
    if not __debug__:
        raise SystemExit("Run without optimization")
    name, data = kit.build()
    assert (name, data) == kit.build()
    version = cv.VERSION
    with tempfile.TemporaryDirectory() as tmp:
        bundle = Path(tmp).resolve() / "suite"
        work = bundle.parent / "test inputs"
        work.mkdir(mode=0o700)
        with zipfile.ZipFile(io.BytesIO(data)) as outer:
            verify(outer)
            outer.extractall(bundle)
            step = zipfile.ZipFile(io.BytesIO(outer.read(f"codeverify-lab-{version}.zip")))
            with step:
                assert json.loads(step.read("step.plugin.json"))["version"] == version
                assert "start.sh" in step.namelist()
                assert step.read("portable.py") == outer.read("codeverify-stepcode/portable.py")
        plugin = bundle / "codeverify-stepcode"
        assert json.loads((plugin / "plugin.json").read_bytes())["version"] == version
        assert json.loads((plugin / "mcp.json").read_bytes())["mcpServers"]["codeverify-lab"]["command"] == "./start.sh"
        assert len(kit.GUIDES) == 8
        assert len(test_macos_mcp.templates()) == 3
        for guide in kit.GUIDES[1:]:
            assert Path(guide).name in (bundle / kit.GUIDES[0]).read_text(encoding="utf-8")
            assert "README.md#项目验收" in (bundle / guide).read_text(encoding="utf-8")
        skill = bundle / f"CodeVerify-Skill-{version}.zip"
        phone = bundle / f"CodeVerify-Amoo-{version}.py.txt"
        for attachment, prompt in [(skill, "Step-Studio-接入.txt"), (phone, "Amoo-接入.txt")]:
            text = (bundle / prompt).read_text(encoding="utf-8")
            assert "--project - < plan.json" in text
            assert attachment.name in text and hashlib.sha256(attachment.read_bytes()).hexdigest() in text
        studio = (bundle / "Step-Studio-接入.txt").read_text(encoding="utf-8")
        assert "JyVerify" in studio and phone.name in studio
        assert hashlib.sha256(phone.read_bytes()).hexdigest() in studio
        unpacked = bundle.parent / "extracted"
        with zipfile.ZipFile(skill) as z:
            verify(z)
            assert z.read("VERSION").decode().strip() == version
            assert "name: jiayu-codeverify" in z.read("SKILL.md").decode()
            assert z.read("references/rules.md") == (bundle / "mobile/references/rules.md").read_bytes()
            for f in kit.pack.MEMBERS:
                if f.endswith(".py"):
                    assert z.read("scripts/core/" + f) == (plugin / f).read_bytes()
            z.extractall(unpacked)
        # POSIX is the target execution environment for both mobile entries.
        if os.name != "posix":
            print("Client packages verified. Run the mobile commands on POSIX.")
            return
        sample = work / "测试 1.json"
        original = b'{"count":37}'
        sample.write_bytes(original)
        (work / "link.json").symlink_to(sample)
        audit_examples=bundle/"examples/audit"
        plan=json.loads((audit_examples/"plan.json").read_bytes())
        def probe_reconcile(entry, mobile):
            examples = bundle / "examples/reconcile"
            rules = json.loads((examples / "rules.json").read_bytes())
            assert rules["reconcile"]["expect"] == json.loads((examples / "approved.json").read_bytes())
            cfg = json.dumps(rules)
            def probe(name, code, *, prior=True):
                source = (examples / name).read_bytes()
                target = ["--file", name] if mobile else ["check", name, "--json"]
                args = ["--independent", "pass", "--reviewer", "step-5"] if prior else []
                r = execute(entry, examples, code, *target, "--rules", cfg, *args, "--brief")
                assert (examples / name).read_bytes() == source
                return r
            good = probe("posted.json", 0)["items"][0]
            assert good["mutations"]["caught"] == good["mutations"]["generated"] == 5
            assert good["mutations"]["survived"] == good["mutations"]["unverified"] == 0
            bad = probe("wrong.json", 1)
            assert bad["secondary"]["method"] == "sorted_projection"
            assert bad["secondary"]["status"] == "fail" and bad["independent"] == "pass"
            assert bad["items"][0]["differences"]["changed"] == 2
            assert {loc["target_row"] for loc in bad["items"][0]["locations"]} == {2, 3}
            approved = subprocess.check_output(
                [sys.executable, "-IB", str(bundle / "tools/capture.py"), "mapping", "mapping.json"],
                cwd=examples, stderr=subprocess.PIPE, timeout=15)
            rules["reconcile"].update(json.loads(approved))
            cfg = json.dumps(rules)
            assert probe("posted.json", 0)["items"][0]["mapping_checked"]
            rules["reconcile"]["fields"]["amount"] = "planned"
            cfg = json.dumps(rules)
            mismatch = probe("posted.json", 4, prior=False)
            assert "映射" in mismatch["items"][0]["summary"]
            print(entry.name, "reconcile, locations, mapping approval and sorted confirmation OK")

        def probe_domains(entry,mobile):
            probe_reconcile(entry, mobile)
            probe_audit_set(entry, work, audit_examples, plan, mobile)
            probe_quality(entry, work, mobile)
            check = dict(op="unordered", path="/clips", value=["M2", "M1"])
            rules = dict(requirements=dict(source={"S":"两份成片各一份"}, checks={"S":check},
                         bindings={"S":dict(path="/clips", items=["M1", "M2"])}))
            delivery = work / "clips.json"
            target = ["--file", delivery.name] if mobile else ["check", delivery.name, "--json"]
            for clips, code in [(["M1", "M1"], 1), (["M2", "M1"], 0)]:
                payload = json.dumps(dict(clips=clips)).encode()
                delivery.write_bytes(payload)
                r = execute(entry, work, code, *target, "--rules", json.dumps(rules), "--brief")
                assert delivery.read_bytes() == payload
                if code:
                    delta = r["items"][0]["issues"][0]["list_difference"]
                    assert delta["missing_positions"] == [2]
                    assert delta["extra_examples"] == [dict(position=2, same_as=1)]
            delivery.unlink()
            rules["requirements"]["bindings"]["S"]["path"] = "/approved"
            delivery.write_bytes(b"{}")
            r = execute(entry, work, 4, *target, "--rules", json.dumps(rules), "--brief")
            issue = r["items"][0]["issues"][0]
            assert issue["status"] == "review" and issue["reason"] == "path_conflict"
            assert issue["condition"] == "S" and issue["evaluated"] is False
            delivery.unlink()
            for key in ("ui","game","release"):
                sample=execute(entry,work,0,("--example" if mobile else "example"),key)
                assert sample["scope"]=="synthetic_example"
                assert sample["rules"]==plan["files"][key]["rules"]
            raw=(json.dumps(plan)+"\n").encode()
            cmd=[sys.executable,"-IB",str(entry)]+(["--project","-"] if mobile else ["project"])
            r=subprocess.run(cmd+["--stream"],cwd=audit_examples,input=raw+raw,capture_output=True,timeout=45)
            assert r.returncode==0,(r.stdout[:320],r.stderr[-320:])
            first,repeat=map(json.loads,r.stdout.splitlines())
            assert first["report"]["round"]==1 and repeat["report"]["round"]==2
            assert repeat["report"]["comparison"]=="same" and repeat["report"]["changes"]["fixed"]==0
            view=[sys.executable,"-IB",str(entry),"--timeline" if mobile else "timeline"]
            page=subprocess.run(view,cwd=audit_examples,input=r.stdout,capture_output=True,timeout=45)
            total = first["report"]["counts"]["total"]
            assert total >= 63 and first["report"]["counts"]["passed"] == total
            assert page.returncode==0 and f"{total}/{total}" in page.stdout.decode()
            changed=work/"progress.json"
            play=plan["files"]["game"]
            normal=json.loads((audit_examples/play["name"]).read_bytes())
            argv=[sys.executable,"-IB",str(entry)]+(["--file",changed.name] if mobile else ["check",changed.name,"--json"])
            argv+=["--rules",json.dumps(play["rules"])]
            changed.write_text(json.dumps(dict(normal,save=3)),encoding="utf8")
            before=subprocess.run(argv,cwd=work,capture_output=True,timeout=45)
            changed.write_text(json.dumps(normal),encoding="utf8")
            after=subprocess.run(argv+["--previous","-","--brief"],input=before.stdout,cwd=work,capture_output=True,timeout=45)
            card=json.loads(after.stdout)["report"]
            assert before.returncode==1 and after.returncode==0
            assert card["round"]==2 and card["changes"]["fixed"]==1 and "3 → 6" in card["card"]
            changed.unlink()
            print(entry.name,"rounds, fix, timeline OK")
            assert first["file_bits"]==repeat["file_bits"]=="1"*30
            for item in first["files"].values():
                probes=item["audit"]["mutations"]
                assert not item["audit"]["reused"] and probes["generated"]==probes["caught"]>=2
            assert all(i["audit"]["reused"] for i in repeat["files"].values())
            wrong=json.loads(raw)
            wrong["files"]["game"]["rules"]["audit"]["expect"]["initial"]=3
            r=subprocess.run(cmd+["--brief"],cwd=audit_examples,input=json.dumps(wrong).encode(),capture_output=True)
            assert r.returncode==1 and json.loads(r.stdout)["files"]["game"]["status"]=="fail"
            print(entry.name,"30 domains, wrong balance, incremental stream OK")
        probe_domains(plugin/"portable.py",False)
        probe_project(plugin / "portable.py", work)
        for entry in (skill, unpacked / "scripts/verify.py", phone):
            probe_domains(entry,True)
            probe_project(entry, work, mobile=True)
            assert execute(entry, work, 0, "--self-test")["scope"] == "self-test"
            assert execute(entry, work, 0, "--capabilities")["scope"] == "dependency-probe"
            target = ("--file", sample.name, "--rules")
            execute(entry, work, 0, *target, '{"json_exact":{"count":37}}')
            fail = execute(entry, work, 1, *target, '{"json_exact":{"count":38}}',
                           "--independent", "pass", "--reviewer", "step-5")
            assert fail["resolution"] == "confirmed_failure"
            execute(entry, work, 2, *target, '{"x":1,"x":2}')
            for bad in ("link.json", "../other.json", "secret.json", str(sample)):
                execute(entry, work, 2, "--file", bad)
            assert sample.read_bytes() == original
            print(entry.name, "self-test, capabilities, project, pass, conflict, invalid inputs OK")
        subprocess.run([sys.executable, "-IB", "benchmarks/clients/replay.py",
                        "--entry", str(phone)], cwd=bundle, check=True)
        subprocess.run([sys.executable, "-IB", "tools/build_release.py"], cwd=bundle, check=True)
        assert (bundle / "dist" / name).read_bytes() == data
        print("Seven client guides, package checksums and isolated rebuild OK", version)


if __name__ == "__main__":
    main()
