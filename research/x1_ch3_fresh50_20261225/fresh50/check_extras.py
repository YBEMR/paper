"""Small release checks with no external dependencies. Independent physical rerun uses audit50, relax50, postread and diagnose8."""
from analysis50 import *
import cpu_merge
import functools
def check():
    p=read(T/'postcase.csv');assert len(p)==500
    rows={r['tag']:r for r in p};assert set(rows)==set(main)
    audited={(r['tag'],r['arm']):r for r in read(T/'postaudit.csv')}
    assert len(audited)==1000
    err=0
    for t in main:
        for a in ('Drop98','KeepNew'):
            z=audited[t,a]
            q=compute(t,a,load(D/a/(t+'.gz')))
            assert z['winner']==(q['winner']or '') and z['status']==q['status']
            if q['J']:
                assert z['result']=='verified'and float(z['upper_C'])<=float(z['limit_C'])
                err=max(err,*(float(z[k]or 0)for k in z if k.startswith('err_')))
                assert abs(float(rows[t][a])-q['J'])<1e-10
            else:assert not rows[t][a]
    assert err<1e-6
    for r in read(T/'poststats.csv'):
        g=r['group'];ts=groups.get(g,[v['tag']for v in p if v['change']==g])
        assert len(ts)==int(r['n'])
        a=r['method'];b=r['reference']
        vs=[100*(1-float(rows[t][a])/float(rows[t][b]))for t in ts if rows[t][a]and rows[t][b]]
        assert len(vs)==int(r['paired'])
        if vs:assert abs(avg(vs)-float(r['mean']))<1e-8
        assert int(r['better'])==sum(v>1e-6 for v in vs)and int(r['worse'])==sum(v< -1e-6 for v in vs)
    relaxed=read(T/'relaxed.csv');assert len(relaxed)==250 and set(r['tag']for r in relaxed)==set(groups['K2'])
    for r in relaxed:
        t=r['tag'];ok=int(r['relaxed_feasible'])
        assert ok==bool(rows[t]['Both'])
        if not ok:assert int(r['excess_ticks'])>0
    z=json.load(open(T/'witness8.json'));q=compute(z['tag'],z['arm'],z)
    assert q['winner']==z['review']['winner']and abs(q['J']-z['review']['J'])<1e-6
    assert q['winner'] and z['rank']==z['first_timing']==668>z['baseline_checked']==384
    failed=load(D/'Scale'/'Q8_02.gz')
    assert failed['jobs']==q['jobs']and failed['checks']==384 and not failed['winner']
    assert all(load(D/'Scale'/(f'Q{k}_02.gz'))['winner']for k in range(3,8))
    b=(T/'cpu_mechanism.csv').read_bytes()
    cpu_merge.merge()
    assert b==(T/'cpu_mechanism.csv').read_bytes()
    print('PASS 1000 post hoc records, 250 relaxed checks, Q8_02 wider witness, 1350 paired timing runs',err)
if __name__=='__main__':check()
