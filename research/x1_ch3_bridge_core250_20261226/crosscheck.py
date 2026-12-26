"""Independent, standard-library cross-check of raw records against the tables."""
from pathlib import Path
from statistics import mean,median
from collections import Counter
from math import isclose,ceil
import csv,json,lzma

ROOT=Path(__file__).resolve().parent
methods=['Bridge','Zhou','Li','CAuWS','Yao-GE']
def table(name):
    with (lzma.open if name.endswith('.xz') else open)(ROOT/'tables'/name,'rt',encoding='utf8',newline='') as f:
        return list(csv.DictReader(f))

def eq(x,y):
    if y is None:assert x=='',x
    else:assert isclose(float(x),float(y),rel_tol=1e-11,abs_tol=1e-10),(x,y)

def main():
    order={t:['Yao-GE'if n=='GE'else n for n in ns]for t,ns in json.loads((ROOT/'sequence.json').read_text())['orders'].items()}
    assert len(order)==250
    for g,c in Counter(t.rsplit('_',1)[0]for t in order).items():
        assert c==50
        for i in range(5):
            assert Counter(a[i]for t,a in order.items()if t.rsplit('_',1)[0]==g)=={n:10 for n in methods}
    calls=table('calls.csv.xz')
    lookup={(a['tag'],a['arm'],int(a['trial']),int(a['repeat'])):a for a in calls}
    assert len(lookup)==len(calls)==2750
    seen=set()
    for path in sorted((ROOT/'raw').glob('*.jsonl.xz')):
        with lzma.open(path,'rt')as stream:
            for line in stream:
                item=json.loads(line)
                t=item['tag']
                assert t not in seen
                seen.add(t)
                repeated=2 if int(t.split('_')[-1])<=10 else 0
                assert len(item['runs'])==9+5*repeated
                for i,(x,n)in enumerate(zip(item['runs'],order[t]+['Yao-GE']*4+order[t]*repeated,strict=True)):
                    r=i-4 if 4<i<9 else 0
                    p=(i-9)//5+1 if i>=9 else 0
                    z=lookup[t,n,r,p]
                    assert x['tag']==t and x['trial']==(p if n=='Bridge'else r) and x['arm']==('GE'if n=='Yao-GE'else n)
                    assert x['repeat']==p and int(z['main'])==(i<5) and int(z['position'])==1+i and int(z['logical_cpu'])==item['cpu']
                    a=x.get('row',x)
                    assert z['status']==a['status'] and z['winner']==(a['winner']or'')
                    assert bool(z['winner'])==(z['status']=='ok')
                    cert=x['cert'].get(a['winner'],{})
                    eq(z['J'],cert.get('J'))
                    assert (cert.get('safe') and cert['upper']<=80 and cert['J']>0) or not z['winner']
                    for k in ['cpu','wall']:
                        assert a[k]>0
                        eq(z[k+'_s'],a[k])
    assert seen==set(order)
    pairs=table('paired.csv')
    assert len(pairs)==250 and {a['tag']for a in pairs}==seen
    for row in pairs:
        t=row['tag']
        for n in methods:
            x=lookup[t,n,0,0]
            assert row[n]==x['status']
            for f in ('J','cpu_s','wall_s','upper_C'):assert row[n+'_'+f]==x[f]
            if n!='Bridge':
                saving=None
                if row['Bridge_J'] and x['J']:saving=100*(1-float(row['Bridge_J'])/float(x['J']))
                eq(row[n+'_saved_pct'],saving)
        assert int(row['all_five'])==all(row[n]=='ok' for n in methods)
        assert int(row['GE_successes_of_5'])==sum(lookup[t,'Yao-GE',r,0]['status']=='ok'for r in range(5))
    groups={'all':set(seen)}
    for a in pairs:
        for label in (a['series'],a['scenes']+'x'+a['classes']):
            groups.setdefault(label,set()).add(a['tag'])
    assert len(groups)==9
    shared={a['tag'] for a in pairs if int(a['all_five'])}
    for f in ['comparison.csv','intersection.csv','seeds.csv']:
        rows=table(f)
        assert len(rows)==45
        for row in rows:
            n=row['arm']
            r=int(row.get('trial',0))
            ts=sorted(groups[row['group']].intersection(shared if f=='intersection.csv' else seen))
            a=[lookup[t,n,r,0]for t in ts]
            b=[lookup[t,'Bridge',0,0]for t in ts]
            denom=len(ts)
            ok=sum(x['status']=='ok'for x in a)
            common=[(float(x['J']),float(y['J']))for x,y in zip(a,b)if x['J']and y['J']]
            eq(row['N'],denom)
            eq(row['solved'],ok)
            eq(row['rate_pct'],100*ok/denom if denom else None)
            eq(row['common'],len(common))
            savings=[100*(1-y/x)for x,y in common]
            eq(row['mean_saved_pct'],mean(savings)if common else None)
            eq(row['other_mean_J'],mean(x for x,y in common)if common else None)
            eq(row['Bridge_mean_J'],mean(y for x,y in common)if common else None)
            eq(row['lower'],sum(s>1e-6 for s in savings))
            eq(row['higher'],sum(s< -1e-6 for s in savings))
            eq(row['tie'],sum(abs(s)<=1e-6 for s in savings))
            if f=='intersection.csv':
                diff=[100*(1-float(lookup[t,n,0,0]['J'])/min(float(lookup[t,m,0,0]['J'])for m in methods if m!=n))for t in ts]
                eq(row['sole_lowest'],sum(s>1e-6 for s in diff))
                eq(row['joint_lowest'],sum(abs(s)<=1e-6 for s in diff))
            cpu=sorted(float(x['cpu_s'])for x in a)
            eq(row['cpu_mean_s'],mean(cpu)if cpu else None)
            eq(row['cpu_median_s'],median(cpu)if cpu else None)
            eq(row['cpu_p95_s'],cpu[ceil(denom*.95)-1]if cpu else None)
            eq(row['wall_mean_s'],mean(float(x['wall_s'])for x in a) if a else None)
    triplets=table('repeats.csv')
    assert len(triplets)==250
    for row in triplets:
        seq=[lookup[row['tag'],row['arm'],0,p]for p in range(3)]
        for k in ['cpu','wall']:eq(row[k+'_median_s'],median(float(a[k+'_s'])for a in seq))
        assert int(row['consistent_success'])==int(len({bool(a['winner'])for a in seq})==1)
        assert int(row['consistent_plan'])==int(len({a['winner']for a in seq})==1)
    expected={(row['group'],row['arm']):row for row in table('comparison.csv')}
    intersection={(row['group'],row['arm']):row for row in table('intersection.csv')}
    for z in table('intervals.csv'):
        g,n=z['group'],z['other']
        b=expected[g,'Bridge'];a=expected[g,n]
        est={'success_delta_pp':float(b['rate_pct'])-float(a['rate_pct']),
             'cpu_delta_s':float(b['cpu_mean_s'])-float(a['cpu_mean_s']),
             'five_saved_pct':intersection[g,n]['mean_saved_pct'],
             'pair_saved_pct':a['mean_saved_pct']}[z['metric']]
        if est!='':eq(z['estimate'],est)
        else:assert not z['estimate']
    print('PASS: 2,750 raw calls, 250 inputs, 9 groups, 135 summary rows. Five-way intersection',len(shared))
if __name__=='__main__':main()
