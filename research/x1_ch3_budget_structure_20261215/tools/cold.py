"""Serial cold-process driver. No concurrent experiments during this phase."""
from pathlib import Path
import sys,statistics
sys.path.insert(0,str(Path(__file__).resolve().parent))
from batch import launch
from tables import *
def path(t,k,n):return ROOT/'evidence'/'cold'/(k+'_r'+str(n))/(t+'.json.gz')
def get(t,k,n):
    d=unbox(path(t,k,n))
    assert len(d['runs'])==1
    return d['runs'][k]
def extend(t,k):
    a=[get(t,k,j)['elapsed_s'] for j in [1,2,3]]
    m=statistics.median(a)
    return (max(a)-min(a)>.25*m or min(abs(x-m) for x in design['observation_s'])<=.5)
def drive(test=False):
    jobs=read(ROOT/'protocols/cold.json')
    rows=[];units=[];seq=0
    for i in range(1,6):
        for t,vv in jobs.items():
            off=(i-1)%len(vv)
            for c in vv[off:]+vv[:off]:
                k=c['name']
                if i>3 and not extend(t,k):continue
                seq+=1
                if not test:launch('cold/'+k+'_r'+str(i),t,[c])
                d=unbox(path(t,k,i))
                r=d['runs'][k]
                assert r['timing']=='serial_cold' and r['config']==c and r['new_dp']==len(r['picks']) and r['new_cert']==r['certs']
                ref=unbox(path(t,'C0',1))
                a=summarize(d,k,r,r)
                for stage in ['budget','links','nomination','unified','extra']:
                    p=ROOT/'evidence'/stage/(t+'.json.gz')
                    if not p.exists():continue
                    q=unbox(p)
                    if k not in q['runs']:continue
                    h=q['runs'][k]
                    assert all(r[s]==h[s] for s in ('config','trace','seeds','picks','out','winner','status'))
                    break
                else:raise ValueError((t,k))
                b=energy(ref,ref['runs']['C0']);J=energy(d,r)
                assert b and J
                a.update(round=i,order=seq,platform=d['platform'],baseline_status='safe',baseline_J=b,
                         delta_pct=100*(J/b-1),unchanged_hash=r['winner']==ref['runs']['C0']['winner'],
                         total_residual_s=r['elapsed_s']-sum(r['times'].values()))
                assert a['total_residual_s']>=-.001
                for g in design['observation_s']:a['over_'+str(g)]=a['elapsed_s']>g
                rows.append(a)
    assert len({tuple(r['platform'])for r in rows})==1
    write('timing.csv',rows)
    for t,vv in jobs.items():
        for c in vv:
            k=c['name']
            a=[r for r in rows if r['variant']==k and r['tag']==t]
            assert len(a) in (3,5) and len({r['winner']for r in a})==1
            u=dict(tag=t,variant=k,n=len(a),J=a[0]['J'],delta_pct=a[0]['delta_pct'],checks=a[0]['checks'],
                   seeds=a[0]['seeds'],dp=a[0]['dp'],certs=a[0]['certs'])
            for col in [x for x in a[0]if x.endswith('_s')]:
                data=[r[col]for r in a]
                u[col]=statistics.median(data)
                u['min_'+col]=min(data);u['max_'+col]=max(data)
            for g in design['observation_s']:
                col='over_'+str(g)
                u[col]=sum(q[col]for q in a)
            units.append(u)
    for r in units:
        other=[q for q in units if q['tag']==r['tag']]
        r['pareto_observed']=not any(q['J']<=r['J'] and q['elapsed_s']<=r['elapsed_s'] and
            (q['J']<r['J'] or q['elapsed_s']<r['elapsed_s']) for q in other)
        print(r['tag'],r['variant'],r['n'],round(r['elapsed_s'],3),round(r['J'],6),r['pareto_observed'])
    write('timing_summary.csv',units)
if __name__=='__main__':drive('--tables' in sys.argv)
