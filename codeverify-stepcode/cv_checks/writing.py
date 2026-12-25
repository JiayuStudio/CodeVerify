"""Literal editorial rules and labelled contract checks on the submitted bytes."""
from collections import Counter, defaultdict
from datetime import date
import io
import re
from xml.etree import ElementTree as ET
import zipfile

COMMON = {"required", "forbidden", "conflicts", "counts", "numbers", "fields", "min_chars", "max_chars"}
CONTRACT = {"parties", "total_cents", "payments_cents", "dates", "uppercase", "total_label", "uppercase_label"}
NUMBER = re.compile(r"[0-9]+(?:\.[0-9]+)?")
MONEY = re.compile(r"(?:人民币\s*)?[¥￥]?\s*([0-9]{1,12}|[0-9]{1,3}(?:,[0-9]{3}){1,3})(?:\.([0-9]{1,2}))?\s*元?")
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
RELS = "{http://schemas.openxmlformats.org/package/2006/relationships}"
AMBIGUOUS = set(("del delText ins moveFrom moveTo rPrChange pPrChange vanish webHidden specVanish "
                 "fldSimple fldChar instrText altChunk txbxContent drawing pict object sym sdt "
                 "AlternateContent footnoteReference endnoteReference subDoc bidiOverride softHyphen").split())


class Uncertain(Exception):
    """Cannot establish the requested visible body from this file."""


def require(ok, why="文字核对条件不完整或类型不符"):
    if not ok:
        raise ValueError(why)


def phrase(s):
    return isinstance(s, str) and s.strip() and len(s.splitlines()) == 1 and "\n" not in s and "\r" not in s


def iso(s):
    if not isinstance(s, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", s):
        return False
    try:
        date.fromisoformat(s)
    except ValueError:
        return False
    return True


def validate(kind, r):
    require(isinstance(r, dict) and r and kind in ("contract", "copy"))
    require(not r.keys() - COMMON - (CONTRACT if kind == "contract" else set()), "存在未知文字条件")
    for key in ("required", "forbidden"):
        if key in r:
            items = r[key]
            require(isinstance(items, list) and items and all(map(phrase, items)) and len(set(items)) == len(items))
    require(not set(r.get("required", [])) & set(r.get("forbidden", [])), "同一词句不能同时必含和禁用")
    if "conflicts" in r:
        require(isinstance(r["conflicts"], list) and r["conflicts"] and all(
            isinstance(x, list) and len(x) == 2 and all(map(phrase, x)) and x[0] != x[1] for x in r["conflicts"]))
    if "numbers" in r:
        require(isinstance(r["numbers"], list) and all(isinstance(x, str) and NUMBER.fullmatch(x) for x in r["numbers"]))
    for key in ("min_chars", "max_chars"):
        if key in r:
            require(type(r[key]) is int and r[key] >= 0)
    require(r.get("min_chars", 0) <= r.get("max_chars", float("inf")), "最低字数超过上限")
    if "counts" in r:
        require(isinstance(r["counts"], dict) and r["counts"] and all(
            phrase(k) and type(n) is int and n >= 0 for k, n in r["counts"].items()))
    labels = []
    if kind == "contract":
        require({"parties", "total_cents", "payments_cents", "dates"} <= r.keys())
        require(type(r.get("uppercase", False)) is bool and ("uppercase_label" not in r or r.get("uppercase")))
        labels.append(r.get("total_label", "总价"))
        if r.get("uppercase"):
            labels.append(r.get("uppercase_label", "大写"))
    for key in ("fields", "dates", "parties", "payments_cents"):
        if key not in r:
            continue
        obj = r[key]
        require(isinstance(obj, dict) and obj)
        labels.extend(obj)
        if key == "payments_cents":
            require(all(type(x) is int and 0 <= x < 10**14 for x in [r["total_cents"], *obj.values()]))
            require(sum(obj.values()) == r["total_cents"], "给定分期合计与给定总价不一致，请核对原始条件")
        elif key == "dates":
            require(all(map(iso, obj.values())), "日期条件须为有效的 YYYY-MM-DD")
        else:
            require(all(phrase(x) and x == x.strip() for x in obj.values()))
            require(key != "parties" or len(obj) >= 2, "须列出至少两方")
    require(all(phrase(k) and k == k.strip() and not re.search(r"[:：\t]", k) for k in labels)
            and len(labels) == len(set(labels)), "字段标签不明确或重复")


def read_part(z, name):
    if z.getinfo(name).file_size > 4 * 1024**2:
        raise Uncertain("Word 正文或样式超过轻量检查范围")
    xml = z.read(name).decode("utf-8-sig")
    if "<!DOCTYPE" in xml or "\x00" in xml:
        raise Uncertain("Word XML 声明或编码不在支持范围")
    return ET.fromstring(xml)


def docx(raw):
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        members = z.infolist()
        if (len(members) > 2048 or sum(m.file_size for m in members) > 64 * 1024**2 or
                any(m.flag_bits & 1 or m.compress_type not in (0, 8) for m in members)):
            raise Uncertain("Word 归档超限、加密或压缩方式不支持")
        if z.testzip() is not None:
            raise zipfile.BadZipFile()
        if len(set(z.namelist())) != len(members):
            raise Uncertain("Word 归档含重名部件")
        rel = read_part(z, "_rels/.rels")
        main = [x for x in rel.findall(RELS+"Relationship") if x.get("Type", "").endswith("/officeDocument")]
        if (len(main) != 1 or main[0].get("TargetMode", "Internal") != "Internal"
                or main[0].get("Target") not in ("word/document.xml", "/word/document.xml")):
            raise Uncertain("无法确定 Word 主文档")
        if read_part(z, "[Content_Types].xml").tag.rsplit("}", 1)[-1] != "Types":
            raise Uncertain("Word 包声明不完整")
        root = read_part(z, "word/document.xml")
        if root.tag != W+"document" or len(root.findall(W+"body")) != 1:
            raise Uncertain("不是支持的 Word 正文结构")
        for name in ("word/styles.xml", "word/stylesWithEffects.xml"):
            if name in z.namelist() and any(t.tag in {W+"vanish", W+"webHidden", W+"specVanish"}
                                           for t in read_part(z, name).iter()):
                raise Uncertain("Word 样式可能隐藏正文")
    body = root.find(W+"body")
    if any(t.tag.rsplit("}", 1)[-1] in AMBIGUOUS for t in body.iter()):
        raise Uncertain("Word 含修订、隐藏文字、域或复杂对象，请核对最终可见稿")
    lines = []
    seen = 0
    tokens = {W+"tab": "\t", W+"br": "\n", W+"cr": "\n", W+"noBreakHyphen": "\u2011"}
    def paragraph(p):
        nonlocal seen
        seen += sum(1 for _ in p.iter(W+"t"))
        return "".join((t.text or "") if t.tag == W+"t" else tokens.get(t.tag, "") for t in p.iter())
    for child in body:
        if child.tag == W+"p":
            lines.append(paragraph(child))
        elif child.tag == W+"tbl":
            for row in child.findall(W+"tr"):
                cells = []
                for cell in row.findall(W+"tc"):
                    if cell.find(W+"tbl") is not None:
                        raise Uncertain("Word 包含嵌套表格")
                    cells.append("\n".join(map(paragraph, cell.findall(W+"p"))))
                lines.append("\t".join(cells))
    # Reject wrappers and cells that were omitted by the simple view.
    if seen != sum(1 for _ in body.iter(W+"t")):
        raise Uncertain("Word 正文不能完整提取")
    return "\n".join(lines)


def money(value):
    m = MONEY.fullmatch(value)
    if m:
        return int(m[1].replace(",", "")) * 100 + int((m[2] or "").ljust(2, "0"))


def uppercase(cents):
    """Canonical upper-case RMB. Keep all calculations in integral cents."""
    digits = "零壹贰叁肆伍陆柒捌玖"
    yuan, part = divmod(cents, 100)
    out = ""
    gap = False
    for i in (2, 1, 0):
        group = (yuan // 10000**i) % 10000
        if not group:
            gap = bool(out)
            continue
        for j in (3, 2, 1, 0):
            n = (group // 10**j) % 10
            if n:
                if gap:
                    out += "零"
                out += digits[n] + ("", "拾", "佰", "仟")[j]
                gap = False
            elif out:
                gap = True
        out += ("", "万", "亿")[i]
        gap = False
    out = (out or "零") + "元"
    jiao, fen = divmod(part, 10)
    if not part:
        return out + "整"
    if jiao:
        out += digits[jiao] + "角"
    elif yuan:
        out += "零"
    return out + (digits[fen] + "分" if fen else "")


def extract(text, r):
    """Read one label per line/table row, plus a short set of common prose forms."""
    values = defaultdict(list)
    amounts = [r.get("total_label", "总价"), *r.get("payments_cents", {})] if "total_cents" in r else []
    amount_keys = tuple(sorted(amounts, key=len, reverse=True))
    named = set(r.get("fields", {})) | set(r.get("parties", {})) | set(r.get("dates", {}))
    if r.get("uppercase"):
        named.add(r.get("uppercase_label", "大写"))
    if not named and not amount_keys:
        return values

    for line in text.splitlines():
        line = line.strip()
        kv = re.split(r"[:：\t]", line, maxsplit=1)
        if len(kv) == 2 and kv[0].strip() in named:
            values[kv[0].strip()].append(kv[1].strip())
            continue
        pair = re.fullmatch(r"委托方(.+?)与承接方(.+?)[。]?", line)
        if pair and {"委托方", "承接方"} <= r.get("parties", {}).keys():
            values["委托方"].append(pair[1].strip())
            values["承接方"].append(pair[2].strip())
            continue
        if line.startswith(amount_keys):
            # Thousands separators are ASCII commas, not Chinese punctuation.
            for segment in re.split(r"[，；;]", line.removesuffix("。")):
                segment = segment.strip()
                for label in amount_keys:
                    if not segment.startswith(label):
                        continue
                    tail = segment[len(label):].lstrip(" \u3000")
                    # An explicit field counts even with an invalid value. A longer
                    # heading or a payment deadline is not a second amount.
                    if tail.startswith((":", "：", "\t", "为")):
                        values[label].append(tail[1:].strip())
                    elif not tail or re.fullmatch(r"(?:人民币\s*)?[¥￥]?\s*[0-9.,+-]+\s*元?", tail):
                        values[label].append(tail)
                    break
        for label in r.get("dates", {}):
            if line.startswith(label+"为"):
                values[label].append(line[len(label)+1:].strip().removesuffix("。"))
                break
    return values


def check(sample, kind, rules):
    r = rules
    validate(kind, r)
    require(sample.suffix in (".txt", ".md", ".docx"), "仅支持 UTF-8 TXT、Markdown 源文及 DOCX 正文")
    details = dict(check=kind, technical_pass=False)
    issues = []

    def result(status, summary):
        return dict(status=status, summary=summary, issues=issues, details=details)

    def problem(key, expected, actual):
        issues.append(dict(code=key, expected=expected, actual=actual,
                           next="请核对原始委托和最终可见稿，再按同一要求复验。"))

    try:
        if sample.suffix == ".docx":
            text = docx(sample.data)
        else:
            require(len(sample.data) <= 2 * 1024**2, "文本超过 2 MiB")
            text = sample.data.decode("utf-8-sig")
    except Uncertain as error:
        return result("review", str(error))
    except (UnicodeDecodeError, ET.ParseError, KeyError, zipfile.BadZipFile):
        return result("fail", "无法解析指定编码的文本或 Word 主文档")
    if re.search(r"[\x00-\x08\x0b\x0e-\x1f\u00ad\u200b\u202a-\u202e\u2060\u2066-\u2069\ufeff]", text):
        return result("review", "包含控制字符或不可见分隔符，请核对原件")
    chars = sum(not x.isspace() for x in text)
    details["chars"] = chars
    if not chars:
        return result("fail", "未提取到非空正文")
    for key in ("min_chars", "max_chars"):
        if key in r and (chars < r[key] if key == "min_chars" else chars > r[key]):
            problem(key, f"{key}={r[key]}", f"{chars} 字符")
    for key in ("required", "forbidden"):
        for word in r.get(key, []):
            wanted = key == "required"
            if (word in text) != wanted:
                problem(key, ("须含 " if wanted else "禁用 ") + word, "未找到" if wanted else "出现禁用词句")
    for a, b in r.get("conflicts", []):
        if a in text and b in text:
            problem("conflicts", f"不允许同时出现 {a} 和 {b}", "两句并存")
    for word, n in r.get("counts", {}).items():
        count = text.count(word)
        if count != n:
            problem("counts", f"{word} 出现 {n} 次", f"{count} 次")
    if "numbers" in r:
        numbers = Counter(r["numbers"])
        for m in NUMBER.finditer(text):
            if numbers[m[0]] == 0:
                problem("numbers", "数字串和次数符合清单", f"存在多余或不同数字，字符位置 {m.start()+1}")
                break
            numbers[m[0]] -= 1
        else:
            if any(numbers.values()):
                problem("numbers", "数字串和次数符合清单", f"缺 {sum(numbers.values())} 处数字")

    values = extract(text, r)
    if kind == "contract" and not issues:
        labels = {*r["parties"], *r["payments_cents"], *r["dates"], r.get("total_label", "总价")}
        if not labels.intersection(values):
            return result("review", "未识别到合同字段，未覆盖这种行文格式，请对照签署稿复核")

    def field(label):
        options = values.get(label, ())
        if len(options) != 1:
            problem("label", f"{label} 唯一", f"找到 {len(options)} 处")
            return None
        return options[0]

    for label, expected in {**r.get("fields", {}), **r.get("parties", {})}.items():
        got = field(label)
        if got is not None and got != expected:
            problem("field", f"{label} 应与原始条件一致", "字段值不同")
    if kind == "contract":
        for label, expected in r["dates"].items():
            value = field(label)
            if value is None:
                continue
            m = re.fullmatch(r"([0-9]{4})年([0-9]{1,2})月([0-9]{1,2})日", value)
            if m:
                value = f"{m[1]}-{m[2]:0>2}-{m[3]:0>2}"
            if value != expected:
                problem("date", f"{label} 为 {expected}", "日期或格式不符")
        total = r.get("total_label", "总价")
        actual = {}
        for label, expected in {total: r["total_cents"], **r["payments_cents"]}.items():
            value = field(label)
            if value is not None:
                actual[label] = money(value)
                if actual[label] != expected:
                    problem("amount", f"{label} 为 {expected} 分", "金额格式不符" if actual[label] is None
                            else f"{actual[label]} 分")
        details["amounts_cents"] = actual
        if len(actual) == 1 + len(r["payments_cents"]) and None not in actual.values():
            subtotal = sum(actual.values()) - actual[total]
            details["payment_sum_cents"] = subtotal
            if subtotal != actual[total]:
                problem("sum", "分期合计等于总价", f"合计差 {subtotal-actual[total]} 分")
        if r.get("uppercase"):
            value = field(r.get("uppercase_label", "大写"))
            expected = uppercase(r["total_cents"])
            if value is not None and value.removeprefix("人民币").strip().replace("元正", "元整") != expected:
                problem("uppercase", expected, "大写金额与约定写法不符")
    if issues:
        return result("fail", f"发现 {len(issues)} 项文字或字段偏差 · " + issues[0]["expected"])
    details["technical_pass"] = True
    if kind == "contract":
        return result("review", "指定合同条件符合，仍需核对全文语义、权责及签署版本")
    return result("pass", f"指定字面条件符合，共 {chars} 个非空白字符，未验事实来源和排版")
