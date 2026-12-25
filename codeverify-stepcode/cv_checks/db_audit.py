"""Read-only write-plan comparisons and extraction of approved tables from a single snapshot."""
from contextlib import closing
import json
import re


def require(condition, reason="数据库检查规则无效或包含未支持字段"):
    if not condition:
        raise ValueError(reason)


def result(status, summary, **details):
    issues = []
    if status != "pass":
        issues.append(dict(expected="限定写入范围，证据与批准计划一致", actual=summary,
                           next="核对原始授权和全表回读，另在隔离副本验证实际事务。"))
    return dict(status=status, summary=summary, issues=issues,
                details=dict(technical_pass=status == "pass", **details))


def valid_key(k):
    return type(k) is int or (type(k) is str and bool(k.strip()))


def index(rows, key, phase):
    require(type(rows) is list, f"{phase} 缺少完整行列表")
    out = {}
    for i, row in enumerate(rows, 1):
        loc = f"{phase} 第 {i} 行"
        require(type(row) is dict and valid_key(row.get(key)), loc + " 主键缺失或类型不符")
        require(row[key] not in out, loc + " 主键重复")
        require(all(isinstance(k, str) and k.strip() and type(v) in (int, str, bool, type(None))
                    for k, v in row.items()), loc + " 需要非空列名与整数、字符串、布尔值或 null")
        out[row[key]] = row
    return out


def plan(rules, sqlite):
    extras = {"table"} if sqlite else {"retry", "rollback"}
    require(not rules.keys() - {"key", "before", "update", "insert", "delete"} - extras)
    key = rules.get("key")
    require(type(key) is str and key.strip(), "须提供行标识列名 key")
    if sqlite:
        table_name(rules)
    else:
        require(all(type(rules.get(k, False)) is bool for k in extras))
    before = index(rules.get("before"), key, "批准基线")
    update = index(rules.get("update", []), key, "修改计划")
    insert = index(rules.get("insert", []), key, "新增计划")
    remove = rules.get("delete", [])
    require(type(remove) is list and all(map(valid_key, remove)) and len(set(remove)) == len(remove),
            "删除计划须提供唯一主键列表")
    require(update.keys() <= before.keys() and set(remove) <= before.keys()
            and not update.keys() & set(remove) and not insert.keys() & before.keys(),
            "增删改目标冲突或基线中缺少目标主键")
    rows = [*before.values(), *insert.values()]
    require(rows, "空表须提供至少一条新增计划")
    columns = rows[0].keys()
    require(all(row.keys() == columns for row in rows), "基线和新增行须使用相同完整列集")
    after = {**before, **insert}
    for pk, patch in update.items():
        require(len(patch) > 1 and patch.keys() <= columns, "修改计划须列明主键及要更新的原有列")
        after[pk] = before[pk] | patch
    for pk in remove:
        del after[pk]
    return key, before, after, len(update) + len(insert) + len(remove)


def diff(actual, expected, phase):
    for i, (pk, row) in enumerate(expected.items(), 1):
        label = f"{phase} 预期第 {i} 行"
        observed = actual.get(pk)
        if observed is None:
            return label + " 主键缺失或类型不符"
        if observed.keys() != row.keys():
            return label + " 列有缺漏或多余"
        for k, v in row.items():
            if type(observed[k]) is not type(v) or observed[k] != v:
                return f"{label} 的 {k} 与批准值或类型不符"
    if len(actual) != len(expected):
        return f"{phase} 存在 {len(actual) - len(expected)} 条未批准记录"


def unique(pairs):
    require(len(pairs) == len(dict(pairs)), "快照 JSON 出现重复字段")
    return dict(pairs)


def evidence(data, rules, key, before, after, count):
    require(len(data) <= 2 * 1024**2, "JSON 证据超过 2 MiB")
    try:
        packet = json.loads(data.decode("utf-8-sig"), object_pairs_hook=unique)
        require(type(packet) is dict and not packet.keys() - {"before", "after", "affected", "retry", "rollback"},
                "证据包格式不符，不接受自报授权")
        targets = {"before": before, "after": after}
        for phase, expected in (("retry", after), ("rollback", before)):
            if rules.get(phase) or phase in packet:
                targets[phase] = expected
        for phase, expected in targets.items():
            problem = diff(index(packet.get(phase), key, phase), expected, phase)
            if problem:
                return result("fail", problem, phase=phase, expected_affected=count)
        changed = packet.get("affected")
        if type(changed) is not int or changed != count:
            return result("fail", f"affected 应为 {count}，实际影响行数缺失或不符", phase="affected",
                          expected_affected=count, reported_affected=changed if type(changed) is int else None)
    except (UnicodeError, json.JSONDecodeError, RecursionError):
        return result("fail", "需要 UTF-8 单表 JSON 证据")
    except ValueError as exc:
        return result("fail", str(exc))
    return result("pass", f"提交的快照符合计划，{len(before)} → {len(after)} 行，声明影响 {count} 行",
                  phases=list(targets), before_count=len(before), after_count=len(after), reported_affected=count,
                  scope="只核验所交证据，未连接实际业务库，也未验证证据来源。")


def table_name(rules):
    name = rules.get("table")
    require(type(name) is str and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,62}", name)
            and not name.lower().startswith("sqlite_"), "须指定简单表名 table")
    return name


def read_tables(data, plans, capture):
    """Read approved tables through one private connection. Never return partial captures."""
    try:
        import sqlite3
    except ImportError:
        return result("unsupported", "当前 Python 未提供 SQLite")
    if not hasattr(sqlite3.Connection, "deserialize") or sqlite3.sqlite_version_info < (3, 37, 0):
        return result("unsupported", "需要支持内存反序列化的 SQLite 3.37 或以上版本")
    if not data.startswith(b"SQLite format 3\0") or len(data) < 100:
        return result("fail", "快照缺少有效 SQLite 文件头")
    if data[18:20] != b"\x01\x01":
        return result("unsupported", "须提供完整封闭、脱离 WAL 的独立快照")
    found = {}
    try:
        with closing(sqlite3.connect(":memory:")) as conn:
            conn.deserialize(data)
            conn.execute("PRAGMA trusted_schema=OFF")
            conn.execute("PRAGMA query_only=ON")
            conn.execute("PRAGMA temp_store=MEMORY")
            entries = {row[1]: row for row in conn.execute("PRAGMA main.table_list")
                       if row[0] == "main" and row[1] in plans}
            for table, (before, after) in plans.items():
                entry = entries.get(table)
                if entry is None:
                    return result("fail", f"快照未找到表 {table}，请核对表名及大小写")
                if entry[2] != "table" or entry[3] > 256:
                    return result("unsupported", "只读取至多 256 列的普通表")
                if any(column[6] for column in conn.execute(f'PRAGMA main.table_xinfo("{table}")')):
                    return result("unsupported", f"{table} 含隐藏列或生成列，须单独核验")

                def read_only(action, name, column, schema, source, approved=table):
                    if action == sqlite3.SQLITE_SELECT or (action == sqlite3.SQLITE_READ and
                            schema == "main" and name == approved and source is None):
                        return sqlite3.SQLITE_OK
                    return sqlite3.SQLITE_DENY

                conn.set_authorizer(read_only)
                query = conn.execute(f'SELECT * FROM main."{table}" NOT INDEXED LIMIT ?', (len(after) + 1,))
                columns = [col[0] for col in query.description]
                spec = next(iter(before.values())) if before else next(iter(after.values()))
                if len(columns) != len(spec) or set(columns) != spec.keys():
                    return result("fail", f"{table} 快照列与批准列集不一致")
                records = [dict(zip(columns, row)) for row in query]
                conn.set_authorizer(None)
                if len(records) > len(after):
                    return result("fail", f"{table} 的记录数超过批准的 {len(after)} 条")
                if any(type(v) in (bytes, float) for row in records for v in row.values()):
                    return result("unsupported", f"{table} 快照包含 BLOB 或浮点值")
                found[table] = records
    except (sqlite3.Error, UnicodeError, OverflowError):
        return result("unsupported", "无法安全读取 SQLite 独立快照")
    capture.update(found)


def snapshot(data, rules, key, before, after):
    table = rules["table"]
    tables = {}
    error = read_tables(data, {table: (before, after)}, tables)
    if error:
        return error
    records = tables[table]
    try:
        problem = diff(index(records, key, "快照"), after, "快照")
    except ValueError as exc:
        return result("fail", str(exc))
    if problem:
        return result("fail", problem)
    return result("pass", f"SQLite 快照中 {table} 全部 {len(records)} 行与预期一致",
                  after_count=len(records), scope="仅核指定表的最终状态，未验证其他表、受影响行数或事务过程。")


# Tokenize a small SQL subset. Quoted names, dialect extensions and ambiguous input stay unverified.
_TOKEN = re.compile(r"--[^\r\n]*|/\*.*?\*/|'(?:''|[^'])*'|[A-Za-z_][A-Za-z_0-9]*|[0-9]+|\s+|.",
                    re.DOTALL)


def unconditional(tokens):
    """Recognize a constant true OR arm without dropping surrounding AND/NOT."""
    def literal(words):
        negate = words[:1] == ["not"]
        if negate:
            words = words[1:]
        if words in (["true"], ["1"]):
            value = True
        elif words in (["false"], ["0"]):
            value = False
        elif (len(words) == 3 and words[1] == "="
              and all(re.fullmatch(r"[0-9]{1,15}", s) for s in (words[0], words[2]))):
            value = int(words[0]) == int(words[2])
        else:
            return None
        return not value if negate else value

    def group(words):
        if any(word in ("case", "select") for word in words):
            return None
        if not ("and" in words or "or" in words):
            return literal(words)
        start = 0
        proven = True
        for end, word in enumerate([*words, "or"]):
            if word not in ("and", "or"):
                continue
            proven = proven and literal(words[start:end]) is True
            if word == "or":
                if proven:
                    return True
                proven = True
            start = end + 1
        # An unproved compound must not turn into a true condition under NOT.
        return None

    stack = [[]]
    for word in tokens:
        if word == "(":
            stack.append([])
        elif word == ")":
            nested = group(stack.pop())
            stack[-1].append({True: "true", False: "false", None: "?"}[nested])
        else:
            stack[-1].append(word)
    return group(stack[0]) is True


def sql(data, rules):
    require(set(rules) == {"operation", "table"} and rules["operation"] in ("insert", "delete", "update"))
    table = table_name(rules).lower()
    op = rules["operation"]
    require(len(data) <= 65536, "SQL 超过 64 KiB")
    text = data.decode("utf-8-sig")
    tokens = []
    depth = 0
    predicate = []
    in_predicate = False
    for m in _TOKEN.finditer(text):
        t = m.group()
        if t.isspace() or t.startswith(("--", "/*")):
            continue
        if t in ("'", '"', "`", "[", "]", "#", "\0", "\\"):
            return result("unsupported", "不支持的引号、注释或转义")
        if t == "(":
            depth += 1
        elif t == ")":
            depth -= 1
        if depth < 0:
            return result("fail", "SQL 括号不匹配")
        if in_predicate and t != ";":
            predicate.append(t.lower())
        if depth == 0 and t != ")":
            tokens.append(t.lower())
            if tokens[-1] == "where":
                in_predicate = True
    if depth or not tokens:
        return result("fail", "SQL 缺失或括号不匹配")
    if tokens[-1] == ";":
        tokens.pop()
    if ";" in tokens:
        return result("fail", "计划只允许一条语句")
    prefix = {"update": ["update", table, "set"], "delete": ["delete", "from", table],
              "insert": ["insert", "into", table]}[op]
    if tokens[:len(prefix)] != prefix or tokens[3:4] == ["."]:
        return result("fail", "SQL 动作、目标表或简单语句形式与批准计划不一致")
    if op != "insert":
        if "where" not in tokens:
            return result("fail", "缺少顶层 WHERE，存在整表改写风险")
        if not any(t not in ("(", ")") for t in predicate) or unconditional(predicate):
            return result("fail", "WHERE 缺少有效限制")
    return result("review", "已核简单 SQL 动作、目标与基本范围，仍须复核谓词和实际写入，未执行脚本")


def check(sample, rules):
    require(type(rules) is dict)
    suffix = sample.suffix.lower()
    if suffix == ".sql":
        return sql(sample.data, rules)
    if suffix == ".json":
        return evidence(sample.data, rules, *plan(rules, False))
    if suffix in (".sqlite", ".db", ".sqlite3"):
        key, before, after, _ = plan(rules, True)
        return snapshot(sample.data, rules, key, before, after)
    return result("unsupported", "数据库验收仅支持 JSON 证据、SQLite 快照和简单 SQL")
