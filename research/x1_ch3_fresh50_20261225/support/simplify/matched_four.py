"""Direct independent menus for the timed runs and for verifying the sweep."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from rule_sets import *
@lru_cache(None)
def menu(n,dl,tail,analytic,electrical):
    jobs,H,ix,entry=local.context(n,dl,tail);two=len(n)==2
    count=single_class_counts(jobs,px.dur) if two else None
    forced=two and count[0,8:].max()==0
    op=rules['Drop98' if forced else 'U24'].active(len(n))
    window=min(int(jobs[-1,2]),H)-2-int(jobs[0,4])
    caps=op.levels
    if not op.e:caps=(10000,)
    if caps[-1]<10000:caps=caps+(10000,)
    if op.extended and window>10000:caps=(*caps,window)
    size=len(caps)
    impl=local.scan if two else scan4
    # scan4 uses a 5-slot array; unused upper slots never receive quotas.
    arr=np.array(caps if two else caps+(10000,)*(5-size))
    result=[]
    for g,d in local.PAIRS:
        box=x.deadline_box(jobs,g,d,px.dur)
        if box is None:continue
        if op.bounds:
            lo=np.maximum(box[0],np.asarray(n)-count[:,g]);hi=np.minimum(box[1],count[:,d])
            if np.any(lo>hi):continue
        else:lo,hi=np.asarray(box[0]),np.asarray(box[1])
        A,B,key,_,_=impl(np.asarray(n),g,d,lo,hi,px.dur,px.inc,arr,max(op.e,1),op.b if two else 1)
        pool={v[2]for v in local.rows(A[-1],B[-1],key[-1])[:op.b]} if op.b else set()
        if op.e:
            top=[]
            for i in range(len(op.levels)):
                top=sorted(top+local.rows(A[i],B[i],key[i]))[:op.e]
                pool.update(v[2]for v in top)
        if not pool:continue
        pool=sorted(pool)
        if forced:cases=recommended.phased(pool,n,g,d,lo,hi,caps[-1])
        else:cases=(local.recipe(q,n,g,d,p)for q in pool for p in local.PHASES)
        legal=[]
        for conf in cases:
            mode=recommended.assignment(jobs,ix,conf)
            if np.any(px.dur[jobs[:,1],mode]>box[2]):continue
            plan,ok=cm.replay(jobs,mode,H,entry)
            if ok:
                if op.keep:legal.append((round(x.ref_fast(jobs,plan,H,entry),10),conf,mode.tobytes()))
                else:result.append(conf)
        if op.keep:result.extend(local.retain(legal,op.unique,op.keep))
    return tuple(sorted(result))
from quota_clock_s import runners
def work(t):
    c=prev[t];z=[]
    for pos,a in enumerate(('G','Both')if t in bf else ('Both','G')):
        local.modes=recommended.assignment
        st.menu=tunedfn('Global') if a=='G' else menu
        v=(regular if a=='G' else lean)(c,'R8x4',True)
        z.append(dict(tag=t,k=2,deadline=c['deadline_ms'],rep=0,arm=a,order=pos,
              **{j:v.get(j)for j in 'cpu wall local checks raw tuned certs status menu winner'.split()},J=s.wl(v,'J'),
              **{'stage_'+j:v.get('stages',{}).get(j,0.)for j in 'menu candidate construct nomination certificate refine'.split()}))
    return z
def launch(n):
    global bf,regular,lean
    init(2);regular,lean=runners()
    tags=sorted(t for t,c in prev.items()if len(c['counts'][0])==2)
    rng=random.Random(863222);rng.shuffle(tags);bf=set(tags[:len(tags)//2]);rng.shuffle(tags)
    for t in ('L2_120_01','D2_19_17','V2_5_01'):work(t)
    fn=P/'bench'/'combined2.csv'
    if fn.exists():
        rr=rows(fn);done=set(r['tag'] for r in rr);assert len(rr)==2*len(done)
        tags=[t for t in tags if t not in done]
    print('start',len(tags),flush=True)
    with fn.open('a',newline='') as f,multiprocessing.get_context('fork').Pool(n)as pool:
        w=None
        for i,block in enumerate(pool.imap_unordered(work,tags),1):
            if w is None:
                w=csv.DictWriter(f,fieldnames=list(block[0]))
                if not f.tell():w.writeheader()
            w.writerows(block);f.flush()
            if i%25==0 or i==len(tags):print(i,len(tags),flush=True)
if __name__=='__main__':launch(int(sys.argv[1]))
