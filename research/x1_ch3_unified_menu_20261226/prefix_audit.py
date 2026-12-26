"""Independent two-clock reference with full mode strings, outside the timed solve."""
from functools import lru_cache
import hashlib
from certify_slim import rv,base
def reference(n,dl,tail,k,width=2):
    j,H=rv.calendar(dict(counts=[n],scene_s=1,deadline_ms=dl,tail_ms=tail))
    duration=rv.physics(k)[4].tolist()
    assert all(min(row[:8])==row[7] and min(row[8:])==row[11] for row in duration)
    # Collapse equal clocks by insertion order, reject dominated points by
    # pairwise comparisons, then truncate. No shared code with prefixes().
    active={(5,5):()}
    edges=0
    for i,(_,c,due,_,ready) in enumerate(j.tolist(),1):
        stages={}
        for times,seq in active.items():
            for slot,f in enumerate((7,11)):
                edges+=1
                clock=list(times)
                clock[slot]=max(ready,clock[slot])+duration[c][f]
                if clock[slot]+2<=due:stages.setdefault(tuple(clock),seq+(f,))
        front=[a for a in stages if not any(a!=b and a[0]>=b[0] and a[1]>=b[1] for b in stages)]
        active={a:stages[a] for a in sorted(front,key=lambda w:(max(w),w))[:width]}
        if not active:break
    if width==2:assert edges<=4*len(j)
    kept=[];hashes=[];words=[]
    for z,seq in enumerate(active.values()):
        post=set()
        free=[5,5]
        counts=[0]*len(n)
        for (_,c,due,_,ready),f in zip(j.tolist(),seq,strict=True):
            dev=int(f==11)
            counts[c]+=dev
            end=max(free[dev],ready)+duration[c][f]
            while end in post or end+1 in post:end+=1
            if end+2>due:break
            post.update((end,end+1));free[dev]=end
        else:
            kept.append([7,11,*counts,-1-z,*([0]*(len(n)-1)),*n])
            hashes.append(hashlib.sha256(base.np.array(seq,dtype='<i8').tobytes()).hexdigest())
            words.append(''.join('G' if f==7 else 'D' for f in seq))
    return dict(n=list(n),depth=i,edges=edges,proposed=len(active),kept=kept,hashes=hashes),words
reference=lru_cache(None)(reference)
def check_local(c,k,old,new):
    a,b=old['row'],new['row']
    if 'proof' in a:
        assert new==old
        return
    empty=list(dict.fromkeys(tuple(n) for n,size in zip(c['counts'],a['menu'],strict=True) if not size))
    evidence=[reference(n,c['deadline_ms'],c['tail_ms'],k)[0] for n in empty]
    assert b['prefix']==evidence
    accepted={tuple(z['n']):len(z['kept']) for z in evidence}
    assert b['menu']==[size or accepted[tuple(n)] for size,n in zip(a['menu'],c['counts'],strict=True)]
    if not empty:
        assert dict(new,row={k:v for k,v in b.items() if k!='prefix'})==old
    else:
        assert a['status']=='empty' and not a['winner']
        assert all(b['menu'])==(b['status']!='empty')
