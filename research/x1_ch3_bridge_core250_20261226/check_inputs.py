"""Check the workload generation independently of any scheduler."""
from pathlib import Path
import sys,itertools,json,collections
sys.path.insert(0,str(Path(__file__).resolve().parent))
from core import W,P,v,d,cases,kdim,number,groups,orders,history
def main():
    old=history()
    design=v.read(P/'sampling.json')
    submitted=collections.defaultdict(set)
    counts=[]
    # Independently verify sum-preserving nearest proportions by exchange.
    # The objective is separable convex, so a projected vector is optimal
    # if no legal transfer improves its (squared error, lexicographic) key.
    for k in (2,4):
        l,h=(3,7)if k==2 else(1,4)
        pairs=design[str(k)]['pairs']
        assert len(pairs)==50
        grid=set()
        for pair in pairs:
            assert set(map(int,pair))==set(range(80,161,16))
            for rate,values in pair.items():
                R=int(rate)
                x,y=map(tuple,values)
                assert x!=y and (x,y)not in grid
                if R in (128,160):assert (x,y)not in old
                grid.add((x,y))
                for z,w in zip((x,y),pair['128']):
                    def key(a):return sum((p*128-q*R)**2 for p,q in zip(a,w)),a
                    assert len(z)==k and sum(z)==R and all(l*R<=10*a<=h*R for a in z)
                    for i,j in itertools.permutations(range(k),2):
                        b=list(z);b[i]-=1;b[j]+=1
                        if 10*b[i]>=l*R and 10*b[j]<=h*R:assert key(z)<key(tuple(b))
    for t,c in sorted(cases.items()):
        k=kdim(t);g=d.series(t)
        code,rate,ddl=g.split('_')
        N=8 if code=='L8'else 2
        x=c['counts']
        assert c['id']==t and c['ambient_C']==35 and c['limit_C']==80 and c['entry_clock']=='history_pair'
        assert c['plant']=='P0-S-E0' and c['tail_ms']==40 and c['history_period']==2600
        assert c['deadline_ms']==int(ddl)and c['scene_s']==1 and len(x)==N
        assert (k==4)==(c.get('profile')=='central')
        assert x[:2]==design[str(k)]['pairs'][number(t)-1][rate]
        assert all(a!=b for a,b in zip(x,x[1:]))
        for z in x:
            assert len(z)==k and sum(z)==int(rate) and sum(z)%8==0 and all(isinstance(a,int)for a in z)
            low,high=(3,7)if k==2 else(1,4)
            assert all(low*sum(z)<=10*a<=high*sum(z)for a in z)
        ref=design[str(k)]['pairs'][number(t)-1]['128']
        err=max(abs(a/int(rate)-b/128)*100 for z,w in zip(x[:2],ref)for a,b in zip(z,w))
        submitted[g].add(tuple(map(tuple,x)))
        counts.append(dict(tag=t,group=g,K=k,base_id=number(t),R=int(rate),D_ms=int(ddl),S=N,
            requests=N*int(rate),old_pair=int(tuple(map(tuple,x[:2]))in old),
            max_delta_pp=err,counts=json.dumps(x,separators=(',',':'))))
    assert set(submitted)==set(groups) and all(len(p)==50 for p in submitted.values())
    assert sum(z['old_pair']for z in counts)==0
    v.write('inputs.csv',counts)
    print('PASS',len(cases),'matched by ID;',len(old),'old pairs; max share drift (pp)',max(x['max_delta_pp'] for x in counts))
if __name__=='__main__':main()
