"""Post-hoc, bounded repair of C, used only if the original local menu is empty.
Never changes the five locked results. One whole-flow attempt and at most one
compact refinement. No proof is inferred from a failure to construct.
"""
from pathlib import Path
import os,sys,time,lzma,json
R=Path(__file__).resolve().parent
sys.path.insert(0,str(R))
from probe import frontier,modes,st,formal,x,np
from io_check import C,check_files,rows


def triggered(c,z):
    s=z['search']
    return (len(c['counts'][0])==2 and z['history']['safe'] and not z['winner']
            and s.get('local_hash') is not None and s.get('screen_attempts')==0
            and len(s.get('layer_sizes',[]))<len(c['counts']) and not z['certs'])


def repair(c):
    x.cm.limit=c['limit_C']
    plant,cl,ini,h,j,H=formal.setup(c)
    assert h['safe']
    certs={};plans={}
    def certify(p):
        x.cm.validate(j,p,H,cl)
        L=x.cm.ledger(j,p,H,cl)
        v,tr=x.cm.evaluate(c['plant'],L,ini)
        key=x.schedule_hash(p)
        certs[key]=dict(v,switches=L[3])
        plans[key]=p
        return key,L,tr
    start=time.perf_counter()
    back,last,stats=frontier(j,cl,x.px.dur,True,cap=384)
    constructed=time.perf_counter()
    initial=tuned=None
    if last:
        p,ok=x.cm.replay(j,modes(back,0),H,cl)
        if ok:
            initial,L,tr=certify(p)
            y=st.compact(j,p,H,cl,L,tr*plant.beta)
            assert np.array_equal(y[:,0]>=8,p[:,0]>=8)
            tuned,_,_=certify(y)
    winner=min((a for a,v in certs.items() if v['safe']),key=lambda a:(certs[a]['J'],a),default=None)
    elapsed=time.perf_counter()-start
    return dict(tag=c['id'],winner=winner,initial=initial,tuned=tuned,plans=plans,certs=certs,
                jobs_hash=x.schedule_hash(j),replays=int(last>0),construct_s=constructed-start,
                additional_s=elapsed,**stats)


if __name__=='__main__':
    check_files()
    repair(C['D2_19_01'])
    records=[]
    partial='--partial' in sys.argv
    for grp in rows(partial=partial):
        c=C[grp['tag']]
        z=grp['runs']['C']
        if not triggered(c,z):continue
        r=repair(c)
        assert r['jobs_hash']==z['jobs_hash'] and r['additional_s']+z['wall_s']<600
        assert len(r['certs'])<=2 and r['replays']<=1
        records.append(r)
    dest=R/'rescue.jsonl.xz'
    if not partial:
        payload=b''.join((json.dumps(r,default=x.cm.serial,allow_nan=False,separators=(',',':'))+'\n').encode() for r in records)
        dest.write_bytes(lzma.compress(payload))
    print('triggered',len(records),'safe',sum(bool(r['winner']) for r in records))
    print('largest frontier',max(r['peak_states'] for r in records))
    print('initial/refined J',[(r['tag'],round(r['certs'][r['initial']]['J'],5),round(r['certs'][r['winner']]['J'],5)) for r in records if r['winner']][:12])
