"""Compare serial no-reuse runs to the bulk sweep before reporting elapsed times."""
from io_check import *
from summarize import group_for
import statistics as st
import collections

def clock():
    locked={g['tag']:g for g in rows() if g['tag'] in TIMED}
    assert len(locked)==76
    runs={}
    for g in rows('time'):
        t=g['tag']
        assert set(g['runs'])==set(ARMS)
        for position,(a,z) in enumerate(g['runs'].items(),1):
            err=check_same(z,locked[t]['runs'][a])
            if z['winner']:assert g['plans'][z['winner']]==locked[t]['plans'][z['winner']]
            s=z['search']
            assert not s.get('timeout')
            runs[t,a]=dict(tag=t,arm=a,panel=group_for(t),position=position,status=z['status'],abs_error_J=err,
                same_search=1,wall_s=z['wall_s'],cpu_s=z['cpu_s'],**{k+'_s':v for k,v in s.get('stage_s',{}).items()})
    assert len(runs)==380
    data=[]
    groups=collections.defaultdict(list)
    for t in sorted(TIMED):
        g=group_for(t)
        groups['all'].append(t)
        groups[g].append(t)
        if g.endswith('primary'):groups['primary_K'+str(len(C[t]['counts'][0]))].append(t)
        if all(locked[t]['runs'][a]['winner'] for a in ARMS):groups['all_safe'].append(t)
    for panel,tags in groups.items():
        for unit in ['wall_s','cpu_s']:
            for a in ARMS:
                vals=[runs[t,a][unit] for t in tags]
                base=[runs[t,'Base'][unit] for t in tags]
                ratio=[u/v for u,v in zip(vals,base)]
                data.append(dict(panel=panel,n=len(tags),arm=a,timer=unit,total=sum(vals),median=st.median(vals),
                    p90=st.quantiles(vals,n=10,method='inclusive')[8],maximum=max(vals),median_ratio=st.median(ratio),
                    total_ratio=sum(vals)/sum(base),median_delta_ms=1000*st.median([u-v for u,v in zip(vals,base)])))
    save('timing',runs.values())
    save('time_summary',data)
    for d in data:
        if d['panel']=='all':print(d['arm'],d['timer'],*(round(d[k],5) for k in ['median','p90','median_ratio','total_ratio']))

if __name__=='__main__':
    check_files()
    clock()
