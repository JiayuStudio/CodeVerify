"""Small declarative contracts. No user code, imports from the subject, or expressions."""
import ast
import json
import keyword
import struct
from decimal import Decimal

KEYS={".py":"python_signature",".pyw":"python_signature",".json":"json_exact",
      ".wave":"pcm_wave",".wav":"pcm_wave"}
FIELDS={
    "python_signature":"仅一个模块直属函数，须为同步，无默认值或可变参数。name 函数名，args 普通参数名数组，kwonly 仅关键字参数名数组。均必填。",
    "json_exact":"完整期望对象。UTF-8 无 BOM、无重复键，严格比较类型和数组顺序。仅支持无浮点的期望对象。禁止填入敏感数据。",
    "pcm_wave":"严格 RIFF PCM 格式 1，rate 采样率、channels 声道数、bits 位深、frames 帧数均为必填正整数。另需听审。"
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
        valid(set(spec)=={'name','args','kwonly'} and type(spec['args']) is list and type(spec['kwonly']) is list)
        names=spec['args']+spec['kwonly']
        valid(all(type(n) is str and n.isidentifier() and not keyword.iskeyword(n)
                  for n in [spec['name'],*names]) and len(set(names))==len(names))
    elif kind=='pcm_wave':
        valid(set(spec)=={'rate','channels','bits','frames'} and
              all(type(n) is int and n>0 for n in spec.values()) and spec['bits'] in (8,16,24,32))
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
    return '模块直属函数签名一致'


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


def wave(path,spec):
    # Read headers only. The standard decoder checks the audio separately.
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
                found=True
            stream.seek(end)
        need(found,'缺少 PCM 数据块')
    return 'RIFF 块边界、PCM 规格和帧数一致'


def check(path,rules):
    key=KEYS[path.suffix.lower()]
    if key!='pcm_wave' and path.stat().st_size>8*1024**2:
        raise ValueError('超过 8 MiB，未执行精确契约检查')
    try:
        return {'python_signature':signature,'json_exact':exact,'pcm_wave':wave}[key](path,rules[key])
    except (RecursionError,SyntaxError,ArithmeticError) as exc:
        raise ValueError('不能可靠复核指定条件') from exc
