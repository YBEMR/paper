"""Trace recorded boundary attempts using an independent FIFO/CPU postprocessor simulator."""
import sys,csv,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from design_slim import P,ARMS,cases,write,batchof
from records import records
from certify_slim import base,rv

def trace(j,u,entry,dur):
    busy=[0,0]
    last=[None,None]
    clock=list(entry)
    occupied=set()
    p=[]
    for i,((r,k,due,_,ready),f) in enumerate(zip(j,u,strict=True)):
        dev=int(f>=8)
        switch=5*int(f!=clock[dev])
        start=max(ready,busy[dev]+switch)
        ready_end=start+dur[k][f]
        end=ready_end
        while end in occupied or end+1 in occupied:end+=1
        if end+2>due:
            return p,dict(request=i+1,scene=r//10000+1,within=i%(len(j)//2)+1,
                task='AB'[k],device='DLA' if dev else 'GPU',mode=f,prior=last[dev],
                ready_ms=ready/10,free_ms=busy[dev]/10,switch_ms=switch/10,
                post_delay_ms=(end-ready_end)/10,service_ms=dur[k][f]/10,
                earliest_end_ms=(end+2)/10,deadline_ms=due/10,lateness_ms=(end+2-due)/10)
        p.append([f,end-dur[k][f],end])
        occupied.update((end,end+1))
        busy[dev],clock[dev],last[dev]=end,f,i+1
    return p,{}

def detail(t,outputs,rows,screened):
    c,k,j,H,pk,up,inlet,cl,ini=base.data(t)
    dur=rv.physics(k)[4].tolist()
    j=j.tolist()
    src=outputs['Bridge']['row']['join']['source']
    cut=sum(c['counts'][0])
    last=max(i for i in range(cut)if src[i]<8)
    first=min(i for i in range(cut,len(j))if src[i]<8)
    base_modes=src.copy()
    base_modes[first]=max(src[first],src[last])
    sides={'left':[i for i in range(cut-1,-1,-1)if j[i][1]==1],
           'right':[i for i in range(cut,len(j))if j[i][1]==1]}
    for a in ARMS:
        out=outputs[a]
        r=out['row']
        bj=r['join']
        assert bj['source']==src
        attempts=[('top',src)]
        if a=='Slim' and t in screened:
            paths=screened[t]
            assert paths[0]==src and len(paths)==r['first_checks']
            attempts.extend((f'beam_{i}',v) for i,v in enumerate(paths[1:],2))
        prefix=len(attempts)
        for action in bj['tried']:
            v=base_modes.copy()
            if action!='clock':
                what,side=action.split('_')
                i=sides[side][0]
                assert src[i]>=8
                if what=='swap':
                    assert a!='Slim'
                    h=sides[side][1]
                    v[i],v[h]=v[h],v[i]
                else:
                    assert what=='move'
                    v[i]=base_modes[first]
            attempts.append((action,v))
        if 'retry' in r:
            log=r['retry']
            u=[11 if f>=8 else 7 for f in src]
            assert (u==src)==log['reused']
            if not log['reused']:attempts.append(('fast',u))
            if log['miss'] is not None:
                p,miss=trace(j,u,cl,dur)
                assert log['miss']==len(p) and miss
                v=u.copy()
                v[len(p)]=7 if v[len(p)]>=8 else 11
                attempts.append(('first_miss_move',v))
        assert r['checks']==r['first_checks']+len(attempts)-prefix
        for pos,(name,v) in enumerate(attempts):
            plan,why=trace(j,v,cl,dur)
            changes='|'.join(f'{i+1}={x}>{y}' for i,(x,y) in enumerate(zip(src,v)) if x!=y)
            if not why:
                assert pos==len(attempts)-1 and len(r['initial'])==1
                assert plan==out['plans'][r['initial'][0]]
            elif pos==len(attempts)-1:
                assert not r['initial']
            result=dict(tag=t,batch=batchof[t],arm=a,attempt=name,
                        check=(pos+1 if pos<prefix else r['first_checks']+pos+1-prefix),edits=changes,
                        timed=int(not why),passed_prefix=len(plan),retry_reused=int(r.get('retry',{}).get('reused',False)))
            for key in ('request','scene','within','task','device','mode','prior','ready_ms','free_ms',
                        'switch_ms','post_delay_ms','service_ms','earliest_end_ms','deadline_ms','lateness_ms'):
                result[key]=why.get(key)
            rows.append(result)

def main():
    rows=[]
    screened=json.loads((P/'raw/loss_inputs.json').read_bytes())
    for t,z in records():
        if 'join' in z['outputs']['Bridge']['row']:
            detail(t,z['outputs'],rows,screened)
    write('boundary_trace.csv',rows)
    with (P/'tables'/'losses.csv').open() as f:
        lost={z['tag'] for z in csv.DictReader(f)}
    assert set(screened)==lost
    assert lost.issubset({z['tag'] for z in rows})
    write('loss_trace.csv',[z for z in rows if z['tag'] in lost])
    print('PASS boundary attempts',len(rows),'cases',len({v['tag'] for v in rows}),'losses',sorted(lost))

if __name__=='__main__':main()
