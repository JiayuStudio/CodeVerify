"""Secondary evidence only. Never reads a model answer or the first parser's graph."""
from pathlib import PurePosixPath
from urllib.parse import unquote, urljoin, urlsplit
from xml.parsers import expat
from zipfile import ZipFile, BadZipFile
import os
import subprocess

PACKAGE = 'http://schemas.openxmlformats.org/package/2006/'
TRANS = 'http://schemas.openxmlformats.org/'
STRICT = 'http://purl.oclc.org/ooxml/'
LIMIT = 128 * 1024**2


class Defect(Exception):
    pass


class Unknown(Exception):
    pass


def require(ok, message):
    if not ok:
        raise Defect(message)


def no_dtd(*args):
    raise Unknown('不裁决含 DTD 的部件')


def parse(archive, name, root, collect=None):
    """Stream events. Only hand the caller qualified direct child paths and attributes."""
    parser = expat.ParserCreate(namespace_separator=' ')
    parser.StartDoctypeDeclHandler = no_dtd
    stack = []
    def start(tag, attrs):
        if not stack:
            require(tag == root, 'XML 根或命名空间不符')
        if len(stack) > 128:
            raise Unknown('XML 深度超限')
        if collect and 0 < len(stack) < 3:
            collect(stack, tag, attrs)
        stack.append(tag)
    parser.StartElementHandler = start
    parser.EndElementHandler = lambda tag: stack.pop()
    with archive.open(name) as stream:
        parser.ParseFile(stream)


def links(archive, part):
    table = {}
    def collect(stack, tag, attrs):
        if len(stack) != 1 or tag != PACKAGE+'relationships Relationship':
            raise Unknown('非常规关系结构')
        key = attrs.get('Id','')
        require(key.strip() and key not in table, '关系编号缺失或重复')
        table[key] = attrs
    parse(archive, part, PACKAGE+'relationships Relationships', collect)
    return table


def locate(origin, link, names):
    raw = link.get('Target','')
    require(link.get('TargetMode','Internal') == 'Internal', '引用外部部件')
    uri = urlsplit(raw)
    require(uri.path and not (uri.scheme or uri.netloc or uri.query or uri.fragment),
            '目标不是包内部件')
    if raw.startswith('//') or '\\' in raw or raw.strip()!=raw:
        raise Unknown('目标路径存在歧义')
    path = urljoin('https://package.invalid/'+origin, raw)
    name = urlsplit(path).path.lstrip('/')
    decoded = unquote(name,errors='strict')
    if decoded != name and (decoded in names and name in names or
                            any(s in ('','.','..') for s in decoded.split('/')) or
                            decoded.count('/') != name.count('/')):
        raise Unknown('部件名称解码有歧义')
    if name not in names:
        name = decoded
    require(name in names, '引用的部件不存在')
    return name


def graph(archive, names, book):
    parse(archive,'[Content_Types].xml',PACKAGE+'content-types Types')
    root = links(archive,'_rels/.rels')
    versions = {TRANS+'officeDocument/2006/relationships':TRANS,
                STRICT+'officeDocument/relationships':STRICT}
    candidates = [(rel,link) for link in root.values() for rel in versions
                  if link.get('Type') == rel+'/officeDocument']
    require(len(candidates)==1, '主文档关系不唯一或缺失')
    rel, doc = candidates[0]
    main = locate('',doc,names)
    family, tag, group, page = (('spreadsheetml','workbook','sheets','sheet') if book
                                else ('presentationml','presentation','sldIdLst','sldId'))
    ns = versions[rel]+family+('/main ' if versions[rel]==STRICT else '/2006/main ')
    ids = []
    groups = []
    def collect(stack, child, attrs):
        if len(stack)==1 and child.split()[-1]==group:
            require(child==ns+group and not groups, '列表重复或命名空间错误')
            groups.append(child)
        elif len(stack)==2 and stack[1]==ns+group:
            if child!=ns+page:
                raise Unknown('列表含未覆盖元素')
            rid = attrs.get(rel+' id')
            require(rid and sum(k+' id' in attrs for k in versions)==1, '页面引用缺失或重复')
            ids.append(rid)
    parse(archive,main,ns+tag,collect)
    if not ids:
        raise Unknown('空列表不在范围内')
    base = PurePosixPath(main)
    table = links(archive,str(base.parent/'_rels'/(base.name+'.rels')))
    kinds = {'worksheet':'worksheet','chartsheet':'chartsheet'} if book else {'slide':'sld'}
    seen = set()
    for idx,rid in enumerate(ids,1):
        require(rid in table, f'第 {idx} 页关系缺失')
        link = table[rid]
        kind = link.get('Type','')
        allowed = {rel+'/'+k:v for k,v in kinds.items()}
        if kind.endswith(('/dialogsheet','/xlMacrosheet','/xlIntlMacrosheet')):
            raise Unknown('特殊工作表留给专项检查')
        require(kind in allowed, f'第 {idx} 页类型不符')
        target = locate(main,link,names)
        require(target not in seen, f'第 {idx} 页重复指向同一部件')
        seen.add(target)
        parse(archive,target,ns+allowed[kind])
    return len(ids)


def office(path):
    method = 'unzip -t + Expat'
    try:
        with ZipFile(path) as z:
            if len(z.filelist)>10000 or sum(i.file_size for i in z.filelist)>LIMIT:
                raise Unknown('包大小超过复验上限')
            names = set(z.namelist())
            require(len(names)==len(z.filelist), 'ZIP 重名成员')
            if os.name == "nt":
                method = "ZIP CRC + Expat"
                if z.testzip() is not None:
                    raise Unknown("ZIP 校验未通过")
            else:
                # Info-ZIP can expand wildcards. Only allow a literal absolute filename.
                if any(s in str(path) for s in '*?[]\\'):
                    raise Unknown('路径含模式字符')
                proc = subprocess.run(['/usr/bin/unzip','-tqq',str(path)], timeout=12,
                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    env={'PATH':'/usr/bin:/bin','HOME':'/var/empty'})
                if proc.returncode:
                    raise Unknown('系统 ZIP 校验未通过')
            count = graph(z,names,path.suffix.lower()=='.xlsx')
        return dict(method=method,status='pass',pages=count,summary=f'包校验及 {count} 页关系与 XML 通过')
    except (Defect, expat.ExpatError, BadZipFile, KeyError) as exc:
        return dict(method=method,status='fail',summary=str(exc) if isinstance(exc,Defect) else '包、部件或 XML 破损')
    except Unknown as exc:
        return dict(method=method,status='review',summary=str(exc))
