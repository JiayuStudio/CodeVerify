"""Exact point versus moving AABB, linear motion with perfectly elastic response."""
from fractions import Fraction as F
def simulate(data,method=0):
    x,y,v,w,T,walls=data
    t=F(0);out=[]
    while t<=T:
        hits=[]
        for i,a,b,c,d,u,h in walls:
            X=x-u*t;Y=y-h*t;V=v-u;W=w-h
            if a<X<c and b<Y<d: raise ValueError("弹丸处于墙体内部")
            if not method:
                # Enumerate boundary planes, then test right-hand continuation.
                def into(q,s,left,right):
                    return left<q<right or (q==left and s>0) or (q==right and s<0)
                for axis,start,s,lo,hi,q,r,L,H in [(0,X,V,a,c,Y,W,b,d),(1,Y,W,b,d,X,V,a,c)]:
                    if s==0:continue
                    dt=F((lo if s>0 else hi)-start,s)
                    if 0<=dt<=T-t and into(q+dt*r,r,L,H):hits.append((dt,i,axis,(u,h)[axis]))
            else:
                # Independent open interval intersection, including end-of-frame contacts.
                if (V==0 and not a<X<c) or (W==0 and not b<Y<d):continue
                windows=[sorted((F(l-q,s),F(r-q,s))) if s else (-float('inf'),float('inf')) for l,r,q,s in [(a,c,X,V),(b,d,Y,W)]]
                enter=max(p[0] for p in windows)
                if 0<=enter<=T-t and enter<min(p[1] for p in windows):
                    hits.extend((enter,i,axis,(u,h)[axis]) for axis,p in enumerate(windows) if p[0]==enter)
        if not hits:break
        dt=min(hits)[0];x+=v*dt;y+=w*dt;t+=dt
        H=[z for z in hits if z[0]==dt]
        for axis in (0,1):
            s={e[3] for e in H if e[2]==axis}
            if s:
                if len(s)!=1: raise ValueError("不支持同一轴相冲的墙速")
                if axis:w=2*s.pop()-w
                else:v=2*s.pop()-v
        out.append([t.numerator,t.denominator,sorted(set(e[1] for e in H)),v,w])
        if len(out)>64: raise ValueError("事件超过 64 次")
        if t==T:break
    return out
