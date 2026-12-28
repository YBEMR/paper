"""Consistency checks against paired results, independent replay and the historical baseline."""
import csv, math
from collections import Counter
from statistics import fmean
import records as b
def rows(name):
    with (b.TABLES/(name+'.csv')).open()as h:return list(csv.DictReader(h))
def near(u,v):assert math.isclose(float(u),float(v),rel_tol=1.e-10,abs_tol=1.e-10),(u,v)
def main():
    d=rows('paired')
    assert [r['tag'] for r in d]==b.TAGS
    for k in ('2','4'):
        counts=Counter(r['order'] for r in d if r['classes']==k)
        assert len(counts)==24 and max(counts.values())-min(counts.values())<=1
    valid=rows('verification')
    assert set(r['arm'] for r in valid)==set(b.ARMS)
    common=[r for r in d if all(r[a+'_status']=='ok' for a in b.ARMS)]
    assert len(rows('summary'))==4
    for s in rows('summary'):
        a=s['arm'];v=next(x for x in valid if x['arm']==a)
        assert int(s['n'])==len(d)
        assert int(v['checked'])==int(s['solved'])==sum(x[a+'_status']=='ok'for x in d)
        assert int(s['common'])==len(common)
        near(s['cpu_ms'],fmean(float(x[a+'_cpu_ms'])for x in d))
        near(s['dp_ms'],fmean(float(x[a+'_dp_ms'])for x in d))
        near(s['common_J'],fmean(float(x[a+'_J'])for x in common))
        assert float(v['upper'])<=80 and max(float(v[k]) for k in ('error_J','error_peak','error_upper'))<1e-6
    cs=[x for x in rows('comparisons') if x['panel']=='all']
    for z in cs:
        a=z['arm'];x=z['base']
        q=[r for r in d if r[a+'_J'] and r[x+'_J']]
        assert len(q)==int(z['matched'])
        near(z['energy_pct'],fmean(100*(float(r[a+'_J'])/float(r[x+'_J'])-1)for r in q))
        near(z['cpu_multiplier'],sum(float(r[a+'_cpu_ms'])for r in d)/sum(float(r[x+'_cpu_ms'])for r in d))
        if (x,a) in [('MP','A'),('B','C')]:
            assert all(int(z[k])==0 for k in ['lost','gained','status_changes','menu_changes','check_changes','seed_changes','tuned_changes','certificate_changes','plan_changes']),z
    assert all(r['A_B_same_winner']=='1' for r in d if r['classes']=='2')
    baseline=rows('baseline_check')
    assert [r['tag'] for r in baseline]==b.TAGS
    for r in baseline:
        assert all(r[k]=='1' for k in ['status_match','winner_match','num_maps_match']),r
        assert abs(float(r['delta_J'] or 0))<1e-6,r
    changed=rows('changes')
    assert [r['tag'] for r in changed]==[r['tag'] for r in d
        if r['A_B_same_winner']=='0' or r['A_status']!=r['B_status']]
    candidates=rows('changed_candidates')
    for r in changed:
        assert (r['base'],r['arm'])==('A','B')
        both=[x for x in candidates if x['tag']==r['tag']]
        for a,other,status,field in [('A','B','before','base_map_in_arm'),('B','A','after','arm_map_in_base')]:
            if r[status]!='ok':continue
            winners={x['mapping'] for x in both if x['arm']==a and x['winner']}
            other_maps={x['mapping'] for x in both if x['arm']==other}
            assert len(winners)==1 and int(bool(winners & other_maps))==int(r[field])
    print('PASS:',len(d),'inputs,',len(d)*4,'calls,',sum(int(x['checked'])for x in valid),'winner replays')
if __name__=='__main__':main()
