"""Exercise public Mac MCP launch commands without changing real client settings."""
import asyncio
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "integrations/macos"
COMMAND = 'exec /bin/sh "$HOME/.stepcode/plugins/codeverify-lab/start.sh"'
TOOLS = {"verify_capabilities", "verify_check"}


def templates():
    grok = (ROOT / "docs/clients/grok-bot.md").read_text(encoding="utf-8")
    mini = json.loads((CONFIG / "minimax-mcp.json").read_bytes())["mcpServers"]["jiayu-codeverify"]
    deep = (CONFIG / "deepseek-desktop.yml").read_text(encoding="utf-8")
    assert mini["enabled"] and mini["type"] == "stdio" and mini["command"] == "/bin/sh"
    assert "serverName: jiayu-codeverify" in deep and "transport: stdio" in deep and "command: /bin/sh" in deep
    grok_args = ["-c", grok.split("~~~sh\n", 1)[1].split("\n~~~", 1)[0]]
    deep_args = [s.strip()[3:-1] for s in deep.splitlines() if s.strip().startswith("- '") and s.endswith("'")]
    assert grok_args == deep_args == mini["args"] == ["-c", COMMAND]
    assert "report.card" in (CONFIG / "jiayu-codeverify/SKILL.md").read_text(encoding="utf-8")
    return {"Grok Bot": grok_args, "MiniMax Code": mini["args"], "DeepSeek Harness": deep_args}


async def probe_quality_mcp(call, project):
    """The consumer is a real MCP client using the installed service protocol."""
    import hashlib
    p = project / "quality-receipt.json"
    for kind in ("quality-decisions", "quality-allocation", "quality-dispatch", "quality-expression", "quality-equivalence", "quality-audit", "quality-boundary", "handoff"):
        demo = await call("verify_capabilities",domain=kind)
        assert demo["scope"]=="synthetic_example"
        body = json.dumps(demo["input"],ensure_ascii=False).encode()
        p.write_bytes(body)
        kwargs=dict(paths=[p.name],rules=demo["rules"],brief=True,independent="fail",reviewer="deepseek-v4.1-flash")
        r = await call("verify_check",**kwargs)
        assert r["status"]=="fail" and p.read_bytes()==body and r["report"]["card"], (kind,r["summary"])
        item=r["items"][0]
        if kind!="handoff":
            row=item["enhancement"]
            expected="review" if kind=="quality-boundary" else "pass"
            assert row["proposal_status"]==expected and row["action"]=="suggest" and not row["applied"]
            if kind=="quality-boundary":
                assert row["assessments"]["initial"]["errors"][0]["actual_change"]==-38772
            if kind=="quality-decisions":
                assert row["proposal"]["R21"]=="review" and row["subject_status"]=="fail"
            continue
        prev=item["handoff"]
        assert prev["phase"]=="preview" and not prev["ready"]
        # The preview's assessment was about the original. Do not apply it to the selected output.
        del kwargs["independent"], kwargs["reviewer"]
        opts=kwargs["rules"]["handoff"]
        opts.update(offer_sha256=prev["offer_sha256"],select=dict.fromkeys(prev["offers"],"proposal"))
        result=await call("verify_check",**kwargs)
        h=result["items"][0]["handoff"]
        raw=json.dumps(h["content"],sort_keys=True,ensure_ascii=False,separators=(",",":")).encode()
        assert h["ready"] and hashlib.sha256(raw).hexdigest()==h["content_sha256"]
        opts["select"]["staff"]="hold"
        held=await call("verify_check",**kwargs)
        assert held["status"]=="review" and "content" not in held["items"][0]["handoff"]
        assert p.read_bytes()==body
    p.unlink()


async def probe(home, project, args, version, authorize):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    launch = StdioServerParameters(command="/bin/sh", args=args, env={"HOME": str(home)}, cwd=str(home))
    async with stdio_client(launch) as streams, ClientSession(*streams) as session:
        await session.initialize()
        tools = (await session.list_tools()).tools
        assert {t.name for t in tools} == TOOLS
        assert all(t.annotations.readOnlyHint and not t.annotations.destructiveHint for t in tools)

        async def call(name, **kwargs):
            response = await session.call_tool(name, kwargs)
            assert not response.isError and response.structuredContent
            return response.structuredContent

        caps = await call("verify_capabilities")
        assert caps["version"] == version and caps["approved_scope"] == "project"
        await probe_quality_mcp(call, project)
        examples = ROOT / "examples/audit"
        cases = json.loads((examples / "plan.json").read_bytes())["files"]
        assert set(cases) == set(caps["audit"]["domains"])
        results = {}
        for tag, row in cases.items():
            source = (examples / row["name"]).read_bytes()
            f = project / row["name"]
            f.write_bytes(source)
            kwargs = dict(paths=[f.name], rules=row["rules"], independent="pass", reviewer="unknown")
            first = await call("verify_check", **kwargs)
            assert f.read_bytes() == source and first["status"] == "pass", tag
            assert first["report"]["round"] == 1 and first["report"]["card"]
            m = first["items"][0]["details"]["mutations"]
            assert m["caught"] == m["generated"] >= 2 and not m["survived"]
            results[tag] = m["caught"]
            if tag == "game":
                changed = json.loads(source)
                changed["save"] = 3
                f.write_bytes(json.dumps(changed).encode())
                bad = await call("verify_check", **kwargs)
                assert bad["status"] == "fail" and bad["report"]["conflict"]
                f.write_bytes(source)
                fixed = await call("verify_check", **kwargs)
                assert fixed["report"]["changes"]["fixed"] == 1 and "3 → 6" in fixed["report"]["card"]
                same = await call("verify_check", **kwargs)
                assert same["report"]["comparison"] == "same" and same["report"]["changes"]["fixed"] == 0
                assert f.read_bytes() == source
        pairs = ROOT / "examples/reconcile"
        path = project / "ticket.json"
        rules = json.loads((pairs / "rules.json").read_bytes())
        ticket = dict(paths=[path.name], rules=rules, independent="pass", reviewer="step-5")
        path.write_bytes((pairs / "wrong.json").read_bytes())
        failed = await call("verify_check", **ticket)
        assert failed["status"] == "fail" and failed["secondary"]["method"] == "sorted_projection"
        assert failed["items"][0]["details"]["differences"]["changed"] == 2
        path.write_bytes((pairs / "posted.json").read_bytes())
        repaired = await call("verify_check", **ticket)
        assert repaired["status"] == "pass" and repaired["report"]["changes"]["fixed"] == 1
        assert repaired["items"][0]["details"]["mutations"]["caught"] == 5
        repeated = await call("verify_check", brief=True, **ticket)
        assert repeated["report"]["comparison"] == "same" and not repeated["report"]["changes"]["fixed"]
        assert path.read_bytes() == (pairs / "posted.json").read_bytes()
        baseline = json.loads((ROOT / "benchmarks/desktop/results.json").read_bytes())
        if version == baseline["version"]:
            assert len(baseline["clients"]) == 3
            for item in baseline["clients"]:
                assert results == item["caught_by_domain"]
                assert len(results) == item["samples_passed"] == item["samples_total"]
                assert sum(results.values()) == item["mutations_caught"] == item["mutations_generated"]
        outside = home / "other.json"
        outside.write_bytes(b'{"ok":true}')
        assert (await call("verify_check", paths=[str(outside)]))["status"] == "unsupported"
        authorize(False)
        assert (await call("verify_check", **kwargs))["status"] == "unsupported"
        return len(results), sum(results.values())


async def main():
    plugin = ROOT / "codeverify-stepcode"
    version = json.loads((plugin / "step.plugin.json").read_bytes())["version"]
    with TemporaryDirectory(prefix="cv mac ") as tmp:
        home = Path(tmp).resolve()
        project = home / "Examples" / "测试成品"
        project.mkdir(parents=True, mode=0o700)
        lab = home / "CodeVerify-Lab"
        (lab / "inbox").mkdir(parents=True, mode=0o700)
        lab.chmod(0o700)
        py = lab / ".venv/bin/python"
        py.parent.mkdir(parents=True)
        py.write_text('#!/bin/sh\nexec ' + shlex.quote(sys.executable) + ' "$@"\n', encoding="utf-8")
        py.chmod(0o700)
        runtime = home / ".stepcode/plugins/codeverify-lab"
        shutil.copytree(plugin, runtime, ignore=lambda _, names: [
            n for n in names if n.lower() == ".ds_store" or n in (".venv", "__pycache__", "inbox") or n.endswith(".zip")])

        def authorize(active):
            code = ("import sys,pathlib;sys.path.insert(0,sys.argv[1]);import project_scope as scope;"
                    "assert scope.HOME == pathlib.Path(sys.argv[2]);"
                    "scope.authorize(pathlib.Path(sys.argv[3]) if len(sys.argv)>3 else None)")
            cmd = [sys.executable, "-IB", "-c", code, str(runtime), str(home)]
            subprocess.run(cmd + ([str(project)] if active else []), env={"HOME": str(home)}, check=True)

        entries = templates()
        entries["Standalone kit"] = ["-c", COMMAND.replace(".stepcode/plugins/codeverify-lab",
                                                          "Applications/CodeVerify/codeverify-stepcode")]
        dest = home / "Applications/CodeVerify/codeverify-stepcode"
        dest.parent.mkdir(parents=True)
        for name, args in entries.items():
            if name == "Standalone kit":
                runtime.rename(dest)
                runtime = dest
            authorize(True)
            counts = await probe(home, project, args, version, authorize)
            print(name, version, *counts, "report, scope and revocation OK")


if __name__ == "__main__":
    if not __debug__ or os.name != "posix":
        raise SystemExit("Use Python 3.11+ on macOS without -O")
    asyncio.run(main())
