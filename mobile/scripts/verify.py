"""One explicit attachment in the working directory. No MCP server or stored grant."""
import argparse
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).absolute().parent / "core"))
import portable as cv
import project_scope as access


def inspect(directory, name, rules, **opts):
    if (Path(name).name != name or not access.name_ok(name) or "/" in name
            or os.name != "posix" or os.open not in os.supports_dir_fd
            or not hasattr(os, "O_NOFOLLOW")):
        return {"status": "unsupported", "summary": "仅在支持受限读取的执行环境检查当前目录的一份附件"}
    fd = os.open(directory, access.DIR)
    try:
        return cv.run([name], rules, scope=(directory, fd), **opts)
    finally:
        os.close(fd)


def self_test():
    results = {}
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder).resolve()
        data = root / "计数.json"
        data.write_bytes(b'{"count":2}')
        cv.write_box(root / "box.stl", (40, 30, 20))
        for tag, name, rules in (
            ("json", data.name, {"json_exact": {"count": 2}}),
            ("wrong_value", data.name, {"json_exact": {"count": 3}}),
            ("box", "box.stl", cv.BOX_RULES),
            ("wrong_size", "box.stl", dict(cv.BOX_RULES, size_mm=[40, 30, 22])),
            ("outside", "../outside.json", {}),
            ("source_conflict", data.name, {"requirements": {
                "source":{"N":"数量必须为3"}, "checks":{"N":{"path":"/count","op":"eq","value":2}}}}),
        ):
            item = inspect(root, name, rules)
            results[tag] = item["status"]
            if tag == "box":
                d = item["items"][0]["details"]
                results["dimensions"] = d["technical_pass"] and d["size_mm"] == [40, 30, 20]
        conflict = inspect(root, data.name, {"json_exact": {"count": 3}},
                           independent="pass", reviewer="step-5")
        results["conflict"] = conflict.get("resolution")
    ok = results == dict(json="pass", wrong_value="fail", box="review", dimensions=True, wrong_size="fail",
                         outside="unsupported", source_conflict="fail", conflict="confirmed_failure")
    domains={}
    for domain in cv.assurance.SPEC["domains"]:
        example=cv.samples.example(domain)
        with tempfile.TemporaryDirectory() as tmp:
            f=Path(tmp).resolve()/example["filename"]
            f.write_text(json.dumps(example["input"]),encoding="utf8")
            receipt=inspect(f.parent,f.name,example["rules"])
        probes=receipt.get("items",[{}])[0].get("details",{}).get("mutations",{})
        domains[domain]=receipt.get("status")=="pass" and probes.get("caught",0)>=2 and probes["generated"]==probes["caught"]
    quality = {}
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp).resolve()
        for kind in cv.samples.QUALITY:
            sample=cv.samples.example(kind)
            f=root/sample["filename"]
            data=json.dumps(sample["input"]).encode()
            f.write_bytes(data)
            result=inspect(root,f.name,sample["rules"])
            row=result["items"][0]["details"]["enhancement"]
            expected="review" if kind=="quality-boundary" else "pass"
            quality[kind]=(result["status"]=="fail" and row["action"]=="suggest" and
                           row["proposal_status"]==expected and row["rechecked"] and data==f.read_bytes())
            if kind=="quality-boundary":
                quality[kind] &= row["assessments"]["initial"]["errors"][0]["actual_change"]==-38772
        h=cv.samples.example("handoff")
        f=root/h["filename"]
        data=json.dumps(h["input"]).encode()
        f.write_bytes(data)
        original=inspect(root,f.name,h["rules"])
        preview=original["items"][0]["details"]["handoff"]
        rules=dict(handoff=dict(h["rules"]["handoff"],offer_sha256=preview["offer_sha256"],
                                select=dict.fromkeys(preview["offers"],"proposal")))
        selected=inspect(root,f.name,rules)
        raw=cv.handoff.selected_bytes(selected)
        quality["handoff"]=(not preview["ready"] and selected["status"]=="pass" and raw is not None and
                            json.loads(raw).keys()==preview["offers"].keys() and data==f.read_bytes())
    return dict(status="pass" if ok and all(domains.values()) and all(quality.values()) else "fail",
                checks=results,domains=domains,quality=quality,scope="self-test")


def conditions(raw):
    def unique(pairs):
        if len(pairs) != len(dict(pairs)):
            raise ValueError("duplicate keys")
        return dict(pairs)
    value = json.loads(raw, object_pairs_hook=unique)
    if not isinstance(value, dict):
        raise ValueError("expected object")
    return value


def main():
    cli = argparse.ArgumentParser()
    action = cli.add_mutually_exclusive_group(required=True)
    action.add_argument("--timeline", action="store_true")
    action.add_argument("--self-test", action="store_true")
    action.add_argument("--capabilities", action="store_true")
    action.add_argument("--file")
    action.add_argument("--example",choices=cv.assurance.SPEC["domains"]+cv.samples.SPECIAL)
    action.add_argument("--project", choices=("-",), help="Read an approved project plan from stdin")
    cli.add_argument("--brief",action="store_true")
    cli.add_argument("--emit-selected",action="store_true")
    cli.add_argument("--stream",action="store_true")
    cli.add_argument("--rules", default="{}")
    cli.add_argument("--independent", choices=("pass", "fail", "review"))
    cli.add_argument("--reviewer", choices=sorted(cv.enhance.REVIEWERS))
    cli.add_argument("--independent-scope", choices=("office_structure",))
    cli.add_argument("--previous", choices=("-",), help="Read the prior JSON receipt from stdin before the plan")
    args = cli.parse_args()
    if args.emit_selected and not args.file:
        cli.error("--emit-selected requires --file")
    if args.previous and not (args.file or args.project):
        cli.error("Use --previous - with an actual file or project check")
    previous=cv.report.read_previous(sys.stdin.buffer) if args.previous else None
    if not args.file and (args.rules != "{}" or args.independent or args.reviewer or args.independent_scope):
        cli.error("Only --file accepts review options")
    try:
        if args.stream and not args.project:
            cli.error("--stream requires --project -")
        if args.timeline:
            from cv_checks import timeline
            return timeline.main()
        if args.project and args.stream:
            return cv.project_stream(sys.stdin.buffer,args.brief,mobile=True,previous=previous)
        if args.project:
            result = cv.project(sys.stdin.buffer, mobile=True,previous=previous)
        elif args.example:
            result=cv.samples.example(args.example)
        elif args.self_test:
            result = self_test()
        elif args.capabilities:
            deps = {n: importlib.util.find_spec(n) is not None for n in ("PIL", "ezdxf", "OCP")}
            deps["dwg2dxf"] = any(os.access(p, os.X_OK) for p in cv.cad.CONVERTERS)
            result = dict(status="pass", scope="dependency-probe", detected=deps,
                          reporting=cv.report.SPEC, business=cv.BUSINESS, audit=cv.assurance.SPEC, audit_set=cv.audit_set.SPEC, quality=cv.quality.SPEC, handoff=cv.handoff.SPEC, project_cli=cv.delivery.SPEC, max_bytes=cv.MAX_BYTES, max_rule_chars=cv.MAX_RULE_CHARS)
        else:
            result = inspect(Path.cwd(), args.file, conditions(args.rules),
                             independent=args.independent, reviewer=args.reviewer,
                             independent_scope=args.independent_scope,previous=previous)
            result["scope"] = "one-attachment"
    except (ValueError, OSError, RecursionError):
        result = {"status": "unsupported", "summary": "文件不可用或条件无效"}
    if (args.file or args.project) and "report" not in result:
        result=cv.report.attach(result)
    if args.emit_selected:
        return cv.emit_selected(result)
    if args.brief and (args.file or args.project):
        result=cv.assurance.brief(result)
    result["version"] = cv.VERSION
    print(json.dumps(result, ensure_ascii=False, allow_nan=False, separators=(",", ":")))
    return cv.EXITS[result["status"]]


if __name__ == "__main__":
    raise SystemExit(main())
