"""Small declarative contracts. No user code, imports from the subject, or expressions."""
import ast
import json
import keyword
import operator
import struct
from decimal import Decimal

KEYS={".py":"python_signature",".pyw":"python_signature",".json":"json_exact",
      ".wave":"pcm_wave",".wav":"pcm_wave"}
FIELDS={
    "python_signature":"仅一个模块直属函数，须为同步，无默认值或可变参数。name 函数名，args 普通参数名数组，kwonly 仅关键字参数名数组。均必填。可加 half_up_rates（1..4 个采样率），仅 ms、关键字 rate，0..600000 整数毫秒静态核对半帧进位。",
    "json_exact":"完整期望对象。UTF-8 无 BOM、无重复键，严格比较类型和数组顺序。仅支持无浮点的期望对象。禁止填入敏感数据。",
    "pcm_wave":"严格 RIFF PCM 格式 1，rate 采样率、channels 声道数、bits 位深、frames 帧数均为必填正整数。可加布尔 require_signal，真时每声道至少一个样本不为数字静音。另需听审。"
}


class Mismatch(Exception):
    """Evidence of a defect in the input relative to valid rules."""


def need(condition, msg):
    if not condition:
        raise Mismatch(msg)


def valid(condition):
    if not condition:
        raise ValueError("验收条件不完整或不适用，须按 capabilities 中的类型和范围传入")


def scalar_tree(value):
    if isinstance(value,dict):
        return all(type(k) is str and scalar_tree(v) for k,v in value.items())
    if isinstance(value,list):
        return all(map(scalar_tree,value))
    return type(value) in (type(None),str,bool,int)


def validate(path,rules):
    kind=KEYS.get(path.suffix.lower())
    valid(kind and set(rules)=={kind} and isinstance(rules[kind],dict))
    spec=rules[kind]
    valid(len(json.dumps(rules,allow_nan=False))<=4096)
    if kind=='python_signature':
        valid(set(spec)-{'half_up_rates'}=={'name','args','kwonly'} and type(spec['args']) is list and type(spec['kwonly']) is list)
        names=spec['args']+spec['kwonly']
        valid(all(type(n) is str and n.isidentifier() and not keyword.iskeyword(n)
                  for n in [spec['name'],*names]) and len(set(names))==len(names))
        if 'half_up_rates' in spec:
            rates = spec['half_up_rates']
            valid(spec['args']==['ms'] and spec['kwonly']==['rate'] and
                  type(rates) is list and 1<=len(rates)<=4 and
                  all(type(r) is int and 1<=r<=384000 for r in rates) and len(set(rates))==len(rates))
    elif kind=='pcm_wave':
        required = {'rate','channels','bits','frames'}
        valid(set(spec)-{'require_signal'}==required and type(spec.get('require_signal', False)) is bool and
              all(type(spec[k]) is int and spec[k]>0 for k in required) and spec['bits'] in (8,16,24,32))
        align=spec['channels']*(spec['bits']//8)
        valid(align<=65535 and align*max(spec['rate'],spec['frames'])<=0xffffffff)
    else:
        valid(scalar_tree(spec))


def signature(path,expected):
    # Compilation is checked by the existing isolated file checker.
    tree=ast.parse(path.read_bytes())
    defs=[node for node in tree.body if isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef))]
    need(len(defs)==1 and isinstance(defs[0],ast.FunctionDef),"模块直属函数数量或同步类型不符")
    func=defs[0]
    a=func.args
    need(func.name==expected['name'],"函数名称不符")
    need(not a.posonlyargs and a.vararg is None and a.kwarg is None,"存在仅限位置或可变参数")
    need(not a.defaults and all(x is None for x in a.kw_defaults),"存在非必填参数")
    need([arg.arg for arg in a.args]==expected['args'] and
         [arg.arg for arg in a.kwonlyargs]==expected['kwonly'],"参数名称、顺序或传参方式不符")
    if 'half_up_rates' in expected:
        return check_frames(tree, func, expected['half_up_rates'])
    return '模块直属函数签名一致'


def without_docstring(body):
    if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant) and type(body[0].value.value) is str:
        return body[1:]
    return body


# Only numeric operations on built-in constants and the two integer inputs.
# No name lookup, user calls, attributes, imports, eval or execution of the file.
_FRAME_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
              ast.Div: operator.truediv, ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod}


def frame_formula(node):
    if isinstance(node, ast.Name):
        if node.id == 'ms':
            return lambda ms, rate: ms
        if node.id == 'rate':
            return lambda ms, rate: rate
    if isinstance(node, ast.Constant) and type(node.value) in (int, float) and abs(node.value)<=10**9:
        return lambda ms, rate: node.value
    if isinstance(node, ast.BinOp) and type(node.op) in _FRAME_OPS:
        op = _FRAME_OPS[type(node.op)]
        lhs, rhs = frame_formula(node.left), frame_formula(node.right)
        return lambda ms, rate: op(lhs(ms, rate), rhs(ms, rate))
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and not node.keywords:
        if node.func.id in ('round', 'int') and len(node.args)==1:
            op = round if node.func.id=='round' else int
            arg = frame_formula(node.args[0])
            return lambda ms, rate: op(arg(ms, rate))
    if isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Constant) and type(node.slice.value) is int:
        call = node.value
        if (isinstance(call, ast.Call) and isinstance(call.func, ast.Name) and call.func.id=='divmod'
                and len(call.args)==2 and not call.keywords and node.slice.value in (0,1)):
            lhs, rhs = map(frame_formula, call.args)
            return lambda ms, rate: divmod(lhs(ms, rate), rhs(ms, rate))[node.slice.value]
    raise ValueError('毫秒转帧表达式不在静态检查范围内')


def check_frames(tree, func, rates):
    body = without_docstring(func.body)
    annotations = (func.returns, func.args.args[0].annotation, func.args.kwonlyargs[0].annotation)
    if (without_docstring(tree.body)!=[func] or func.decorator_list or getattr(func, 'type_params', ())
            or func.name in ('round','divmod','int') or len(body)!=1 or not isinstance(body[0],ast.Return)
            or any(a is not None and not (isinstance(a,ast.Name) and a.id=='int') for a in annotations)
            or body[0].value is None or sum(1 for _ in ast.walk(body[0].value))>32):
        raise ValueError('毫秒转帧仅支持独立、无装饰器的单一算术返回式')
    formula = frame_formula(body[0].value)
    for rate in rates:
        for ms in range(600001):
            expected = (ms * rate + 500) // 1000
            try:
                actual = formula(ms, rate)
            except (ArithmeticError, ValueError) as exc:
                raise Mismatch(f'ms={ms}, rate={rate} 算术错误 {type(exc).__name__}') from exc
            if type(actual) is not int or actual!=expected:
                raise Mismatch(f'ms={ms}, rate={rate} 应返回整数 {expected}，静态推算为 {actual} ({type(actual).__name__})')
    return f'函数签名一致，采样率 {rates}，0..600000 整数毫秒逐项符合半帧进位'


def distinct(pairs):
    data={}
    for k,v in pairs:
        need(k not in data,"JSON 含解码后重复的键")
        data[k]=v
    return data


def match(actual,expected):
    if type(actual) is not type(expected):
        return False
    if isinstance(expected,dict):
        return actual.keys()==expected.keys() and all(match(actual[k],v) for k,v in expected.items())
    if isinstance(expected,list):
        return len(actual)==len(expected) and all(map(match,actual,expected))
    return actual==expected


def exact(path,expected):
    try:
        actual=json.loads(path.read_bytes().decode('utf8'),object_pairs_hook=distinct,parse_float=Decimal)
    except (UnicodeError,json.JSONDecodeError):
        raise Mismatch('需要无 BOM 的 UTF-8 标准 JSON')
    need(match(actual,expected),'JSON 结构、值、顺序或类型与要求不一致')
    return 'JSON 逐层类型和值一致'


def check_signal(stream, size, step, width):
    # 8-bit PCM is unsigned. Wider PCM is signed little-endian.
    silence = 128 if width == 1 else 0
    silent = list(range(step // width))
    chunk = max(1, 262144 // step) * step
    while size and silent:
        block = stream.read(min(size, chunk))
        need(len(block)==min(size, chunk), 'PCM 数据块未读完')
        size -= len(block)
        frames = len(block) // step
        silent = [ch for ch in silent if all(block[ch*width+j::step].count(silence)==frames
                                             for j in range(width))]
    if silent:
        channels = ', '.join(str(ch+1) for ch in silent[:16])
        raise Mismatch(f'共 {len(silent)} 个声道整轨静音，声道编号从 1 起 [{channels}]')


def wave(path,spec):
    total=path.stat().st_size
    with path.open('rb') as stream:
        def take(size):
            raw=stream.read(size)
            need(len(raw)==size,'RIFF 块或头部缺失')
            return raw
        tag,length,kind=struct.unpack('<4sI4s',take(12))
        need(tag==b'RIFF' and kind==b'WAVE' and length+8==total,'RIFF WAVE 标识或总长度错误')
        fmt=found=False
        step=spec['bits']//8*spec['channels']
        count=0
        while stream.tell()<total:
            count+=1
            if count>100000:
                raise ValueError('超出轻量 RIFF 检查范围')
            name,n=struct.unpack('<4sI',take(8))
            end=stream.tell()+n+(n&1)
            need(end<=total,'块越界或缺少奇数长度填充')
            if name==b'fmt ':
                need(not fmt and n in (16,18),'PCM 格式块重复或长度错误')
                desc=struct.unpack('<HHIIHH',take(16))
                need(desc==(1,spec['channels'],spec['rate'],step*spec['rate'],step,spec['bits']),
                     'PCM 编码、声道、采样率、字节速率、帧对齐或位深不符')
                need(n==16 or take(2)==b'\0\0','PCM 扩展长度应为零')
                fmt=True
            elif name==b'data':
                need(fmt and not found,'数据块顺序错误或重复')
                need(n==step*spec['frames'],'PCM 数据字节数与指定帧数不符')
                if spec.get("require_signal"):
                    check_signal(stream, n, step, spec["bits"] // 8)
                found=True
            stream.seek(end)
        need(found,'缺少 PCM 数据块')
    summary = 'RIFF 块边界、PCM 规格和帧数一致'
    if spec.get('require_signal'):
        summary += f"，{spec['channels']} 个声道均有非静音采样"
    return summary


def check(path,rules):
    key=KEYS[path.suffix.lower()]
    if key!='pcm_wave' and path.stat().st_size>8*1024**2:
        raise ValueError('超过 8 MiB，未执行精确契约检查')
    try:
        return {'python_signature':signature,'json_exact':exact,'pcm_wave':wave}[key](path,rules[key])
    except (RecursionError,SyntaxError,ArithmeticError) as exc:
        raise ValueError('不能可靠复核指定条件') from exc
