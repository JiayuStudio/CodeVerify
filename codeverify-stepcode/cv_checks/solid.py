"""Closed-edge binary STL follow-up. Exact transverse hits only, bounded work."""
from collections import defaultdict
import struct

MAX_FACES = 60_000
MAX_PAIRS = 400_000


def sub(a, b):
    return a[0]-b[0], a[1]-b[1], a[2]-b[2]


def dot(a, b):
    return a[0]*b[0]+a[1]*b[1]+a[2]*b[2]


def cross(a, b):
    x,y,z=a
    u,v,w=b
    return y*w-z*v, z*u-x*w, x*v-y*u


def penetrates(source, target):
    # Open segment crosses the interior of the target, excluding coplanar contact.
    a,b,c=target
    n=cross(sub(b,a), sub(c,a))
    heights=[dot(n,sub(p,a)) for p in source]
    if min(heights)>=0 or max(heights)<=0:
        return False
    for i,p in enumerate(source):
        if heights[i]*heights[i-1]>=0:
            continue
        ray=sub(source[i-1],p)
        x,y,z=sub(a,p),sub(b,p),sub(c,p)
        signs=dot(ray,cross(x,y)),dot(ray,cross(y,z)),dot(ray,cross(z,x))
        if min(signs)>0 or max(signs)<0:
            return True
    return False


def connected(faces):
    # Each directed edge already has exactly one opposite. Each vertex link
    # must also be one cycle. Disjoint cycles mean pinched shells.
    links=defaultdict(dict)
    parent=list(range(len(faces)))
    def root(i):
        while i!=parent[i]:
            parent[i]=parent[parent[i]]
            i=parent[i]
        return i
    for i,(a,b,c) in enumerate(faces):
        for v,x,y in ((a,b,c),(b,c,a),(c,a,b)):
            links[v][x]=(y,i)
            if v in links[x]:
                parent[root(i)]=root(links[x][v][1])
    bad=[]
    for v,ring in links.items():
        p=next(iter(ring))
        while p in ring:
            p=ring.pop(p)[0]
        if ring:
            bad.append(v)
    return bad,[root(i) for i in range(len(faces))]


def analyze(data, count):
    report={'vertex_links':'unchecked','strict_crossings':'unchecked',
            'excluded':['coplanar overlap','boundary-only contact','containment']}
    if count>MAX_FACES:
        return dict(report,limit='face_count')
    pts=[(r[:3],r[3:6],r[6:]) for r in struct.iter_unpack('<12x9f2x',memoryview(data)[84:])]
    bad,part=connected(pts)
    report.update(vertex_links='checked',bad_vertices=len(bad),vertex_examples=bad[:3],
                  components=len(set(part)))
    # Binary32 coordinates are dyadic. Scale uniformly to preserve exact signs.
    scale=max(v.as_integer_ratio()[1] for tri in pts for p in tri for v in p)
    xyz={p:tuple(int(v*scale) for v in p) for tri in pts for p in tri}
    triangles=[tuple(xyz[p] for p in tri) for tri in pts]
    bounds=[tuple((min(axis),max(axis)) for axis in zip(*tri)) for tri in triangles]
    # Split by median centroid along the widest axis. Compare overlapping
    # subtrees only. Each unordered face pair is visited at most once.
    def tree(ids):
        b=tuple((min(bounds[i][j][0] for i in ids),max(bounds[i][j][1] for i in ids)) for j in range(3))
        if len(ids)==1:
            return b,ids[0],None
        axis=max(range(3),key=lambda j:b[j][1]-b[j][0])
        ids.sort(key=lambda i:sum(bounds[i][axis]))
        m=len(ids)//2
        return b,tree(ids[:m]),tree(ids[m:])
    node=tree(list(range(count)))
    stack=[(node,node)]
    examples={}
    visits=pairs=0
    while stack:
        s,t=stack.pop()
        visits+=1
        if visits>MAX_PAIRS*12 or pairs>=MAX_PAIRS:
            report['limit']='pair_budget'
            break
        if s is t:
            if s[2] is not None:
                stack.extend(((s[1],s[2]),(s[1],s[1]),(s[2],s[2])))
            continue
        if any(a>d or c>b for (a,b),(c,d) in zip(s[0],t[0])):
            continue
        if s[2] is not None:
            stack.extend(((t,s[1]),(t,s[2])))
            continue
        if t[2] is not None:
            stack.extend(((s,t[1]),(s,t[2])))
            continue
        i,j=s[1],t[1]
        pairs+=1
        kind='self' if part[i]==part[j] else 'between'
        if kind in examples:
            continue
        u,v=triangles[i],triangles[j]
        if penetrates(u,v) or penetrates(v,u):
            examples[kind]=[i+1,j+1]
        if 'self' in examples and ('between' in examples or report['components']==1):
            break
    report.update(strict_crossings='detected' if examples else ('incomplete' if stack or 'limit' in report else 'none_found'),
                  witnesses=examples, tested_box_pairs=pairs)
    return report
