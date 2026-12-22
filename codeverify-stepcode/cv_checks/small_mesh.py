"""Exact tests on small binary STL meshes. A positive result covers geometry only."""
from fractions import Fraction as F
from collections import defaultdict
from itertools import combinations
import struct,math

def sub(a,b):return tuple(x-y for x,y in zip(a,b))
def dot(a,b):return sum(x*y for x,y in zip(a,b))
def cross(a,b):
    x,y,z=a; u,v,w=b
    return y*w-z*v,z*u-x*w,x*v-y*u
def normal(a,b,c):return cross(sub(b,a),sub(c,a))
def edges(t):return zip(t,t[1:]+t[:1])
def box(pts):return tuple((min(axis),max(axis)) for axis in zip(*pts))
def separate(b,c):return any(q<r or s<p for (p,q),(r,s) in zip(b,c))
def need(condition,why):
    if not condition:raise ValueError(why)

def interval(a,b,tri,n):
    # Intersect the segment's parameter interval with the plane and the three closed half-spaces.
    h0,h1=dot(n,sub(a,tri[0])),dot(n,sub(b,tri[0]))
    if h0*h1>0:return
    lo,hi=0,1
    if h0!=h1:lo=hi=F(h0,h0-h1)
    for u,v in edges(tri):
        w=cross(n,sub(v,u))
        p=dot(w,sub(a,u));q=dot(w,sub(b,u))
        if max(p,q)<0:return
        if p<0:lo=max(lo,F(-p,q-p))
        if q<0:hi=min(hi,F(p,p-q))
        if lo>hi:return
    return lo,hi

def disjoint_except_shared(a,b,n):
    for u,v in edges(a):
        if u in b and v in b:continue
        hits=interval(u,v,b,n)
        if hits is None:continue
        lo,hi=hits
        if lo==hi and ((lo==0 and u in b) or (lo==1 and v in b)):continue
        return False
    return True

def inspect(data):
    need(len(data)>=84,'header')
    count=struct.unpack_from('<I',data,80)[0]
    need(4<=count<=128 and len(data)==84+50*count,'count or budget')
    values=list(struct.iter_unpack('<12x9f2x',data[84:]))
    need(all(math.isfinite(n) for r in values for n in r),'nonfinite')
    scale=max(n.as_integer_ratio()[1] for r in values for n in r)
    triangles=[tuple(tuple(int(v*scale) for v in r[i:i+3]) for i in (0,3,6)) for r in values]

    ns=[normal(*t) for t in triangles]
    need(all(any(n) for n in ns),'zero area')
    directed={};fans=defaultdict(dict)
    for i,t in enumerate(triangles):
        for j,v in enumerate(t):
            a,b=t[j-1],t[(j+1)%3]
            need((v,b) not in directed,'edge repeated')
            directed[v,b]=i
            fans[v][b]=a
    need(all((b,a) in directed for a,b in directed),'open boundary')
    for ring in fans.values():
        k=next(iter(ring));seen=set()
        while k not in seen:
            seen.add(k)
            k=ring[k]
        need(len(seen)==len(ring),'non-manifold vertex')
    remaining=set(range(count));groups=[]
    while remaining:
        todo=[remaining.pop()];group=set(todo)
        while todo:
            for a,b in edges(triangles[todo.pop()]):
                j=directed[b,a]
                if j in remaining:remaining.remove(j);group.add(j);todo.append(j)
        need(sum(dot(triangles[i][0],ns[i]) for i in group)>0,'orientation or volume')
        groups.append(box([p for i in group for p in triangles[i]]))

    boxes=[box(t) for t in triangles]
    pairs=0
    for i,j in combinations(range(count),2):
        if separate(boxes[i],boxes[j]):continue
        x,y=triangles[i],triangles[j]
        need(len(set(x)&set(y))<3,'duplicate face')
        pairs+=1
        need(disjoint_except_shared(x,y,ns[j]) and disjoint_except_shared(y,x,ns[i]),'nonlocal contact or crossing')
    if not all(separate(a,b) for a,b in combinations(groups,2)):
        return dict(certified=None,reason='分量包围盒相交，包含关系待复核')
    return dict(certified=True,faces=count,components=len(groups),pairs=pairs)


def audit(path):
    if path.stat().st_size > 84+50*128:
        return dict(certified=None, reason="超过 128 面或非二进制 STL")
    with path.open("rb") as stream:
        data = stream.read(84+50*128+1)
    if len(data)<84 or 84+50*struct.unpack_from("<I",data,80)[0]!=len(data):
        return dict(certified=None,reason="仅支持二进制 STL")
    try:
        return inspect(data)
    except ValueError as e:
        return dict(certified=False,reason=str(e))
    except (ArithmeticError,KeyError,struct.error):
        return dict(certified=None,reason="精确复验未完成")
