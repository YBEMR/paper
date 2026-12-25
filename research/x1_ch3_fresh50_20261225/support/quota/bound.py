from inputs_q import *
def test(c,durs=((60,191),(152,180)),trace=False):
    prev={(0,0):''};hist=[]
    last=0
    for idx,(r,k,d,p,a) in enumerate(events(c),1):
        assert a>=last;last=a
        cand={};edges=[]
        for (g,h),seq in prev.items():
            for u in [0,1]:
                e=max((g,h)[u],a)+durs[k][u]
                if e<=d-2:
                    key=(e,h)if u==0 else (g,e)
                    cand.setdefault(key,seq+str(u))
                if trace:edges.append([g,h,u,e,d-2])
        keep={};v=10**9
        for k1 in sorted(cand):
            if k1[1]<v:keep[k1]=cand[k1];v=k1[1]
        hist.append([idx,len(prev),len(keep),list(prev) if not keep else None])
        if not keep:
            return dict(ok=False,index=idx,task=k+1,arrival=r,ready=a,due=d,prior=len(prev),max_width=max(q[1]for q in hist),excess=min(max((g,h)[u],a)+durs[k][u]+2-d for g,h in prev for u in [0,1]),last=edges)
        prev=keep
    return dict(ok=True,index=idx,max_width=max(q[1]for q in hist),sequences=list(prev.values()))
if __name__=='__main__':
    a={t:test(prev[t],trace=True)for t in focus}
    (Q/'oracle'/'relax.json').write_text(json.dumps(a,indent=1))
    for t,b in a.items():print(t,b['ok'],b['index'],b.get('prior'),b.get('excess'),b['max_width'])
    print('local')
    for n,d in configset(focus):
        b=test(dict(counts=[n],deadline_ms=d,scene_s=1))
        print(n,d,b['ok'],b['index'],b.get('max_width'))
