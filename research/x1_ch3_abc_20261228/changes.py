"""Cumulative deltas to pinned Lean. No edits to any checkout."""
import inspect, itertools, types
import numpy as np
from numba import njit
import compact, local, fastkernel, variants as vr

def replace_once(src, before, after):
    assert src.count(before)==1, before
    return src.replace(before,after)

def plain_scan(fun, four=False):
    """Preserve the loop order, tie breaks, costs and reuse of partial sums.
    Visit all tuples in the deadline box, testing both loads at the innermost level."""
    s=inspect.getsource(fun.py_func)
    i=s.index('lo=max(')
    j=s.index('load=max',i)
    s=s[:i]+('for h in range(l3,u3+1):\n                    ' if four else
             'for h in range(low[last],high[last]+1):\n            q[last]=h\n            ')+s[j:]
    if four:
        # Eb and E use the same addition order as scan4.
        s=replace_once(s,'for h in range(l3,u3+1):',
          'E=Eb+((n[2]-c)*inc[2,g]+c*inc[2,d])\n                for h in range(l3,u3+1):')
    s=replace_once(s,'i=(load>c0)' if four else 'b=0\n            while',
        'if load>limit:continue\n                    i=(load>c0)' if four else
        'if load>limit:continue\n            b=0\n            while')
    assert 'lo=max(' not in s and 'hi=min(' not in s
    ns=fun.py_func.__globals__.copy()
    exec(compile(s,'<full-box-'+fun.py_func.__name__+'>','exec'),ns)
    return ns[fun.py_func.__name__]

scan0,scan40=local.scan,local.scan4
scan1,scan41=plain_scan(scan0),plain_scan(scan40,True)
recipe0=local.recipe
phases0=local.PHASES
def independent(q,n,g,d,phase):
    return (g,d,*q,*(phase[k]*(int(v)//2) for k,v in enumerate(n)),*n)

@njit
def direct(kinds, ready, dead, entry, H, lo, hi, forbidden, I, dur, idle, act, ib, bs):
    """Ordinary DP. Recompute the predecessor minimum for every query.
    Store each individual adjusted cost (no running minimum). For fixed
    predecessor frequency, terms added after the minimum are independent
    of predecessor time. Keep the same arithmetic order as the prefix DP."""
    assert len(I)==0  # only the Lean Init power model
    n,m=len(kinds),hi-lo
    first=ready+np.array([np.min(dur[k,lo:hi]) for k in kinds])
    widths=np.minimum(dead,H)-1-first
    W=np.max(widths)
    assert np.min(widths)>0 and W*m<32767
    parent=np.full((n,W,m),-1,np.int16)
    # Time is contiguous in each frequency row for the explicit inner scan.
    prev=np.full((m,W),np.inf)
    curr=np.empty_like(prev)
    best,last=np.inf,-1
    for i in range(n):
        k=kinds[i]
        for z in range(widths[i]):
            t=first[i]+z
            for a in range(m):
                curr[a,z]=np.inf
                if forbidden[t]:continue
                f=lo+a
                s=t-dur[k,f]
                if s<ready[i]:continue
                fee,pred=np.inf,-1
                if i==0:
                    if s<5*(entry!=f):continue
                    fee=idle[entry]*s/10000
                    fee+=.000375*(entry!=f)
                else:
                    for b in range(m):
                        g=lo+b
                        j=min(widths[i-1]-1,s-5*(g!=f)-first[i-1])
                        if j<0:continue
                        low,idx=np.inf,-1
                        for h in range(j+1):
                            if prev[b,h]<low:
                                low,idx=prev[b,h],h
                        v=low+idle[g]*s/10000
                        v+=.000375*(g!=f)
                        if v<fee:fee,pred=v,idx*m+b
                if not np.isfinite(fee):continue
                v=fee+(idle[f]+act[k,f])*(t-s)/10000
                parent[i,z,a]=pred
                if i==n-1:
                    final=v+idle[f]*(H-t)/10000
                    if final<best:best,last=final,z*m+a
                else:
                    curr[a,z]=v-idle[f]*t/10000
        prev,curr=curr,prev
    assert np.isfinite(best)
    out=np.empty((n,3),np.int64)
    for i in range(n-1,-1,-1):
        assert last>=0
        z,a=last//m,last%m
        t,f=first[i]+z,lo+a
        out[i,0],out[i,1],out[i,2]=f,t-dur[kinds[i],f],t
        last=parent[i,z,a]
    return out,best

prefix=compact.solve
assert vr.st.compact is compact.compact and vr.local is local
assert '384' in inspect.getsource(vr.truncate)
assert 'for value,path,_,_ in beam:' in inspect.getsource(vr.Select.map_candidates)
def configure(arm,k,lean):
    assert arm in ('MP','A','B','C') and k in (2,4)
    vr.enable(lean)
    # In Lean the 384-wide last layer already bounds checks. No second cut exists.
    local.scan,local.scan4=(scan0,scan40) if arm=='MP' else (scan1,scan41)
    full=(arm in ('B','C') and k==4)
    local.recipe=independent if full else recipe0
    local.PHASES=tuple(itertools.product((0,1),repeat=k)) if full else phases0
    compact.solve=direct if arm=='C' else prefix
    assert (arm=='C')==(compact.compact.__globals__['solve'] is direct)
    assert local.exact_menu is vr.quota_menu and vr.st.x.retime is vr.retime
