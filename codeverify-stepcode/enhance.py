"""Rules for a fixed, authorized snapshot. No callbacks to the model or file owner."""
from pathlib import Path
import subprocess
import tempfile
from cv_checks import contracts, indexed, second, small_mesh, solid

FOCUSED = {"step-5", "deepseek-v4.1-flash"}
ENHANCED = FOCUSED | {"gpt-6.2-sol", "gpt-6.1-terra", "gpt-6-luna"}
REVIEWERS = ENHANCED | {"unknown", "gpt-6.3-astra"}


def specialized(sample, rules, reviewer):
    if indexed.NAME in rules:
        if reviewer not in FOCUSED:
            raise ValueError("按编号复验适用于 Step 5 和 DeepSeek V4.1 Flash 的独立原判")
        return indexed.inspect(sample, rules)
    if set(rules).intersection(contracts.FIELDS):
        contracts.validate(sample, rules)
        if sample.suffix in (".py", ".pyw"):
            try:
                compile(sample.data, "input.py", "exec", dont_inherit=True)
            except (SyntaxError, ValueError) as error:
                raise contracts.Mismatch("Python 编译失败") from error
        summary = contracts.check(sample, rules)
        status = "review" if "pcm_wave" in rules else "pass"
        return dict(status=status, summary=summary, details=dict(technical_pass=True),
                    issues=[] if status == "pass" else [dict(expected="听审核对",actual=summary,next="试听内容")])
    if sample.suffix in {".wav",".wave"}:
        raise ValueError("音频需指定完整 pcm_wave 规则")


def geometry(sample, item, reviewer):
    details = item["details"]
    report = solid.analyze(sample.data, details["faces"])
    details["solid"] = report
    problem = report.get("bad_vertices") or report["strict_crossings"] == "detected"
    reason = "顶点连接异常或实体穿插" if problem else "尚未排除边界接触或包含"
    if reviewer in FOCUSED:
        audit = small_mesh.audit(sample)
        details["geometry_check"] = audit
        if audit["certified"] is True and not problem:
            return item
        problem = problem or audit["certified"] is False
        reason = audit.get("reason", reason)
    if problem:
        item["status"] = "fail"
    details["technical_pass"] = False
    item["issues"].append(dict(expected="封闭且无交叉", actual=reason, next="核对相交位置与实体边界"))
    item["summary"] += " · " + reason
    return item


def recheck(sample, repeat, *, structure_only=True):
    if structure_only and sample.suffix in (".xlsx", ".pptx"):
        try:
            with tempfile.TemporaryDirectory() as folder:
                path = Path(folder).resolve() / ("snapshot" + sample.suffix)
                path.write_bytes(sample.data)
                return second.office(path)
        except (OSError, subprocess.SubprocessError, RuntimeError, ValueError):
            return dict(method="Office", status="review", summary="未完成文档复验")
    item = repeat()
    return dict(method="snapshot", status=item["status"], summary=item["summary"])
