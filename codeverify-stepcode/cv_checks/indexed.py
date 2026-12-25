"""Opt-in, keyed technical measurements. Never import or run the subject's code."""
from fractions import Fraction
from itertools import combinations
import json
import re
from .physics import simulate
from .small_mesh import dot, cross, sub, normal

NAME = 'indexed_review'
SPEC = 'Step 5 专项 JSON。kind 为 tetra、room 或 walls，ids 是独立清单，最多 32 项。每项按 ID 提供 data、original，可另附 final。'
LIMIT = 10**15

def require(cond, message='专项输入超出范围或字段不完整'):
    if not cond:
        raise ValueError(message)

def vector(row, count):
    require(type(row) is list and len(row)==count and
            all(type(v) is int and abs(v)<=LIMIT for v in row))

def unique(items):
    obj=dict(items)
    require(len(obj)==len(items),'重复键或重复编号，拒绝按顺序覆盖')
    return obj

def validate(path,rules):
    require(path.suffix.lower()=='.json' and set(rules)=={NAME} and path.stat().st_size<=524288)
    spec=rules[NAME]
    require(type(spec) is dict and set(spec)=={'kind','ids'} and spec['kind'] in ('tetra','room','walls'))
    ids=spec['ids']
    require(type(ids) is list and 1<=len(ids)<=32 and
            all(isinstance(k,str) and re.fullmatch('[A-Za-z0-9_-]{1,32}',k) for k in ids))
    require(len(set(ids))==len(ids),'清单含重复编号')

def planes(tet):
    for i,v in enumerate(tet):
        a,b,c=tet[:i]+tet[i+1:]
        n=normal(a,b,c)
        d=dot(n,sub(v,a))
        require(d!=0,'四面体退化')
        yield a,n if d>0 else tuple(-x for x in n)

def segment_hits(a,b,sides):
    """Clip a closed segment against the other solid's four inward half-spaces."""
    lo,hi=Fraction(0),Fraction(1)
    for base,n in sides:
        x,y=dot(n,sub(a,base)),dot(n,sub(b,base))
        if x<0 and y<0:
            return False
        if x<0:
            lo=max(lo,Fraction(-x,y-x))
        elif y<0:
            hi=min(hi,Fraction(x,x-y))
    return lo<=hi

def tetra(data):
    require(type(data) is list and len(data)==2)
    for t in data:
        require(type(t) is list and len(t)==4)
        for v in t:
            vector(v,3)
    a,b=data
    fa,fb=list(planes(a)),list(planes(b))
    ea,eb=list(combinations(a,2)),list(combinations(b,2))
    axes=[n for _,n in fa+fb]+[cross(sub(x,y),sub(u,v)) for x,y in ea for u,v in eb]
    gaps=touch=0
    for n in axes:
        if not any(n):
            continue
        x=[dot(n,v) for v in a]
        y=[dot(n,v) for v in b]
        delta=max(min(x)-max(y),min(y)-max(x))
        gaps+=delta>0
        touch+=delta==0
    intersects=any(segment_hits(x,y,fb) for x,y in ea) or any(segment_hits(x,y,fa) for x,y in eb)
    require((gaps>0)==(not intersects),'分离轴与线段裁剪结论不一致')
    return gaps>0,dict(gap_axes=gaps,touch_axes=touch,edge_hits_solid=intersects)

def replay(data,room):
    require(type(data) is list and len(data)==2)
    scene,claim=data
    if room:
        vector(scene,9)
        l,h,u,v,x,y,vx,vy,t=scene
        require(l>0 and h>0 and 0<x<l and 0<y<h)
        walls=[[1,-1,-1,0,h+1,u,v],[2,l,-1,l+1,h+1,u,v],
               [3,-1,-1,l+1,0,u,v],[4,-1,h,l+1,h+1,u,v]]
        scene=[x,y,vx,vy,t,walls]
    else:
        require(type(scene) is list and len(scene)==6)
        vector(scene[:5],5)
        walls=scene[5]
        require(type(walls) is list and len(walls)<=32)
        for wall in walls:
            vector(wall,7)
            require(wall[1]<wall[3] and wall[2]<wall[4])
        require(len(set(w[0] for w in walls))==len(walls),'墙编号重复')
    require(scene[4]>0 and type(claim) is list and len(claim)<=64)
    for e in claim:
        require(type(e) is list and len(e)==(3 if room else 5))
        require(type(e[2]) is list and len(e[2])<=32 and
                all(type(v) is int for v in e[:2]+e[2]+e[3:]),'回放事件含非整数值')
    expected=simulate(scene)
    require(expected==simulate(scene,1),'碰撞平面与时间区间复验不一致')
    if room:
        expected=[e[:3] for e in expected]
    info=dict(recorded=len(claim),events=len(expected))
    for i in range(max(len(expected),len(claim))):
        a=claim[i] if i<len(claim) else None
        b=expected[i] if i<len(expected) else None
        if a!=b:
            info.update(first_difference=i+1,observed=a,reference=b)
            return False,info
    return True,info

def accuracy(records, field):
    if any(row.get(field + "_correct") is False for row in records.values()):
        return "incorrect"
    if any(row.get(field + "_correct") is None for row in records.values()):
        return "incomplete"
    return "correct"


def verdict(details):
    keys = ("object_status", "original_accuracy", "final_accuracy", "open_conflicts", "unanswered")
    return {key: details[key] for key in keys if key in details}


def describe(details):
    objects = {"pass":"合格", "fail":"不合格", "review":"未测完"}
    accuracy_labels = {"correct":"正确", "incorrect":"有误", "incomplete":"待核", "not_submitted":"未提交"}
    return ("对象实测" + objects[details["object_status"]]
            + " · 逐项原判" + accuracy_labels[details["original_accuracy"]]
            + " · 逐项复审" + accuracy_labels[details["final_accuracy"]])


def inspect(path,rules):
    validate(path,rules)
    try:
        with path.open('rb') as f:
            raw=f.read(524289)
        require(len(raw)<=524288)
        data=json.loads(raw.decode('utf8'),object_pairs_hook=unique)
    except RecursionError as exc:
        raise ValueError("专项 JSON 嵌套过深") from exc
    spec=rules[NAME]
    ids,kind=spec['ids'],spec['kind']
    require(type(data) is dict and set(data)==set(ids),'缺少编号或出现清单外编号')
    records={}
    conflicts=[]
    pending=[]
    failed=[]
    final=any(type(r) is dict and 'final' in r for r in data.values())
    for key in ids:
        r=data[key]
        require(type(r) is dict and set(r)==({'data','original','final'} if final else {'data','original'}),
                '每项需提供 data 和 original，提交 final 时必须全量覆盖')
        prior=r['original']
        require(prior is None or type(prior) is bool)
        if final:
            require(type(r['final']) is bool,'final 必须是布尔值')
        try:
            ok,details=tetra(r['data']) if kind=='tetra' else replay(r['data'],kind=='room')
        except ValueError as err:
            records[key]=dict(original=prior,measured=None,reason=str(err))
            pending.append(key)
            continue
        records[key]=dict(original=prior,measured=ok,**details)
        records[key]["original_correct"] = None if prior is None else prior == ok
        if ok!=prior:
            conflicts.append(key)
        if final:
            records[key]['final']=r['final']
            records[key]['final_correct']=r['final']==ok
            if r['final']!=ok:
                pending.append(key)
        if not ok:
            failed.append(key)
    # A missing answer is not a contrary vote. A submitted correction can close
    # an earlier disagreement, but can also introduce a new one.
    rating = "final_correct" if final else "original_correct"
    open_conflicts = [k for k, row in records.items() if row.get(rating) is False]
    unanswered = [k for k, row in records.items() if row.get(rating) is None]
    unmeasured = any(row["measured"] is None for row in records.values())
    scores = dict(object_status="fail" if failed else "review" if unmeasured else "pass",
                  original_accuracy=accuracy(records, "original"),
                  final_accuracy=accuracy(records, "final") if final else "not_submitted")
    # A rejected test object is still a defect even if the reviewer correctly rejected it.
    status='fail' if failed else 'review' if pending or (conflicts and not final) else 'pass'
    summary=f'{kind} 共 {len(ids)} 项，实测不合格 {len(failed)}，原判分歧或缺答 {len(conflicts)}，待核 {len(open_conflicts) + len(unanswered)}'
    issues=[]
    if status!='pass':
        issues.append(dict(expected='逐项满足指定技术条件',actual=summary,next='按编号复核，未决项不放行。'))
    return dict(status=status,summary=summary,issues=issues,
                details=dict(**scores,technical_pass=scores["object_status"]=="pass",kind=kind,
                             records=records,conflicts=conflicts,failed=failed,pending=pending,
                             open_conflicts=open_conflicts,unanswered=unanswered,
                             methods=['sat','edge_clip'] if kind=='tetra' else ['plane','open_interval']))
