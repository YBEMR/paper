"""Validate the released inputs, common samples, counters, matched observations and timing totals."""
import csv,json,statistics,hashlib,pathlib,collections,sys,math
from generate import design
from monitor import D,load,late
P=D.parent;T=P/'tables'
def rows(name):return list(csv.DictReader(open(T/name,encoding='utf-8')))
def check():
    design()
    for ln in (P/'design.sha256').read_text().splitlines():
        key,file=ln.split('  ')
        assert hashlib.sha256((P/file).read_bytes()).hexdigest()==key,file
    records=rows('records.csv')
    rec={(r['tag'],r['arm']):r for r in records}
    assert len(records)==len(rec)==4922+len(rows('recheck.csv'))
    aud=rows('audit.csv')
    assert len(aud)==len(rec)
    certs=set();err=0
    for z in aud:
        r=rec[z['tag'],z['arm']]
        assert z['winner']==r['winner'] and z['status']==r['status']
        if r['jobs']:assert z['jobs']==r['jobs']
        if r['J']:
            assert z['result']=='verified'and float(z['upper_C'])<=float(z['limit_C'])
            certs.add((z['tag'],z['winner']))
            err=max(err,*(float(z[k]or 0)for k in z if k.startswith('err_')))
    assert err<1e-6
    exp={'Both':522,'Zhou':500,'Li':500,'cauws':500,'niknafs':500,'Global':500,'Exact':500,'Scale':350,'Ablation':150,'CAcheck':len(rows('recheck.csv'))}
    for a,n in exp.items():assert len(list((D/a).glob('*.gz')))==n
    f=rows('matched.csv');assert len(f)==500
    assert len(set(q['tag']for q in f))==500
    counts=collections.Counter((r['K'],r['rate'],r['deadline'])for r in f)
    assert len(counts)==10 and set(counts.values())=={50}
    for r in f:
        t=r['tag']
        assert r['common']==str(int(all(r[a]for a in ['Zhou','Li','cauws','niknafs','Both'])))
        for a in ['Both','Exact','Global','Li','Zhou','cauws','niknafs']:
            v=rec[t,a];assert v['J']==r[a]
            if a=='Both':assert int(v['tuned']or 0)<=4 and int(v['local']or 0)<=16 and int(v['checks']or 0)<=384
        assert r['CArepeat']==rec.get((t,'CAcheck'),rec[t,'cauws'])['J']
    for r,ca in [(r,c)for table,c in [('comparison.csv','cauws'),('sensitivity.csv','CArepeat'),('internal.csv','cauws')]for r in rows(table)]:
        g=r['group']
        src=f if g=='total'else [v for v in f if v['K']==g[1]]if g.startswith('K')else[v for v in f if v['tag'].startswith(g+'_')]
        ref=r['reference']
        if r['scope'].startswith('five'):
            src=[x for x in src if all(x[a] for a in ['Both','Zhou','Li',ca,'niknafs']) and (r['scope']!='five_no_advance' or rec[x['tag'],'Both']['early']=='0')]
        assert len(src)==int(r['n'])
        assert sum(bool(x['Both'])for x in src)==int(r['ok'])
        q=[100*(1-float(x['Both'])/float(x[ref]))for x in src if x['Both']and x[ref]]
        assert len(q)==int(r['paired'])
        if q:assert abs(statistics.mean(q)-float(r['mean']))<1e-8
    for r in rows('mechanisms.csv'):
        a,b=r['method'],r['reference']
        ts=[v['tag'] for v in rows('ablation_per_case.csv') if r['group']=='all'or v['tag'].startswith(r['group']+'_')]
        left=[(float(rec[t,a]['J']),float(rec[t,b]['J']))for t in ts if rec[t,a]['J']and rec[t,b]['J']]
        assert len(left)==int(r['paired'])
        if left:assert abs(statistics.mean(100*(1-x/y) for x,y in left)-float(r['mean']))<1e-8
    for v in rows('scaling.csv'):
        vals=[q for q in records if q['arm']=='Scale'and q['n']==v['scenes']]
        assert len(vals)==50 and abs(statistics.median(float(q['cpu'])for q in vals)-float(v['q50']))<1e-8
    print('PASS',len(f),'five-method inputs',len(rec),'audited rows',len(certs),'unique input/schedule pairs',err,'max reconstruction error')
if __name__=='__main__':check()
