"""Independent, standard-library-only check of the paired analysis from raw logs."""
from pathlib import Path
from statistics import mean, median
from collections import defaultdict, Counter
import csv, json, lzma, math, hashlib, os, sys

root=Path(__file__).resolve().parent
arms=('Bridge','Retry','Slim')
sizes=dict(legacy450=450,dev250=250,hold250=250,grid2401=2401)
manifest=json.loads((root/'manifest.json').read_bytes())
def table(name):
    p=root/'tables'/name
    with (lzma.open(p,'rt') if p.suffix=='.xz' else p.open()) as f:
        return list(csv.DictReader(f))
def near(a,b):
    assert math.isclose(float(a),b,rel_tol=1e-12,abs_tol=1e-12),(a,b)
def check():
    flags={v['tag']:v for v in table('feasibility.csv')}
    tab={v['tag']:v for g in sizes for v in table(g+'.csv')}
    calls={(v['tag'],v['arm'],int(v['round'])):v for v in table('calls.csv.xz')}
    assert len(calls)==30159
    assert len(manifest)==3351 and tab.keys()==manifest.keys()==flags.keys()
    results={}
    groups=defaultdict(list)
    groupbyinput=defaultdict(list)
    for p in sorted((root/'raw').glob('*.jsonl.xz')):
        with lzma.open(p,'rt') as f:
            for line in f:
                x=json.loads(line)
                t=x['tag']
                assert t not in results and len(x['calls'])==9
                m=manifest[t]
                g=m['batch']
                r=results[t]={}
                for a in arms:
                    part=x['outputs'][a]
                    row=part['row']
                    w=row['winner']
                    assert bool(w)==(row['status']=='ok') and tab[t][a]==row['status']
                    assert row['checks']==int(tab[t][a+'_checks'])<=384
                    assert len(row['after'])==int(tab[t][a+'_paths'])<=4
                    safe=[(z['J'],k) for k,z in part['cert'].items() if z['safe']]
                    assert w==min(safe,default=(0,None))[1]
                    j=part['cert'][w]['J'] if w else None
                    if w:
                        near(tab[t][a+'_J'],j)
                        assert part['cert'][w]['upper']<=80
                    else:assert not tab[t][a+'_J']
                    trials=[b for b in x['calls'] if b['arm']==a]
                    assert [b['trial'] for b in trials]==[1,2,3]
                    for b in trials:
                        v=calls.pop((t,a,b['trial']))
                        pos=(m['order'].index(a)+1-b['trial'])%3+1
                        assert pos==b['position']==int(v['position']) and int(v['cpu_id'])==x['cpu']
                        assert v['winner']==(w or '') and v['status']==row['status']
                        for key in ('cpu','wall'):near(v[key+'_s'],b[key])
                    r[a]=dict(w=w,j=j)
                    for key in ('cpu','wall'):
                        r[a][key]=mean(b[key] for b in trials)
                        near(tab[t][a+'_'+key+'_s'],r[a][key])
                assert flags[t]['input_key']==m['input']
                assert flags[t]['solved_by']=='|'.join(a for a in arms if r[a]['w'])
                groups[g].append(r)
                groupbyinput[m['input']].append(t)
    assert not calls and results.keys()==manifest.keys()
    assert {g:len(val) for g,val in groups.items()}==sizes
    overlap={q['input_key']:{q['legacy450'],q['grid2401']} for q in table('overlap.csv')}
    assert len(overlap)==100 and len(groupbyinput)==3251
    for h,tags in groupbyinput.items():
        row={}
        if len(tags)>1:assert set(tags)==overlap.pop(h)
        for a in arms:
            w,j=results[tags[0]][a]['w'],results[tags[0]][a]['j']
            assert all((w,j)==(results[t][a]['w'],results[t][a]['j']) for t in tags)
            row[a]=dict(w=w,j=j)
            for key in ('cpu','wall'):row[a][key]=mean(results[t][a][key] for t in tags)
        groups['distinct3251'].append(row)
    assert not overlap
    if '--history' in sys.argv:
        old=Path(os.environ['FIVE'])/'tables/calls.csv.xz'
        assert hashlib.sha256(old.read_bytes()).hexdigest()=='d883b72e74fb57e63baf2ef1cadb59822561aac40050e6f655dc7abd86c1c8a1'
        with lzma.open(old,'rt') as f:
            previous=[v for v in csv.DictReader(f) if v['arm']=='Bridge']
        assert len(previous)==450 and {v['tag'] for v in previous}=={t for t in tab if manifest[t]['batch']=='legacy450'}
        for v in previous:
            t=v['tag']
            assert v['winner']==(results[t]['Bridge']['w'] or '') and v['status']==tab[t]['Bridge']
            assert v['jobs']==flags[t]['jobs'] and v['checks']==tab[t]['Bridge_checks']
            if v['winner']:near(v['J'],results[t]['Bridge']['j'])
        print('PASS additional five-way Bridge reference',len(previous))
    delta={t for t,r in results.items() if len({r[a]['w'] for a in arms})>1}
    lost={t for t in delta if not results[t]['Slim']['w']}
    assert delta=={z['tag'] for z in table('differences.csv')}
    assert lost=={z['tag'] for z in table('losses.csv')}=={z['tag'] for z in table('loss_trace.csv')}
    summary={z['batch']:z for z in table('summary.csv') if z['series']=='all'}
    timing={(z['batch'],z['arm']):z for z in table('timing.csv') if z['series']=='all'}
    pairs={(z['batch'],z['baseline']):z for z in table('paired.csv') if z['series']=='all'}
    for g,rows in groups.items():
        s=summary[g]
        common=[r for r in rows if all(r[a]['w'] for a in arms)]
        assert len(rows)==int(s['n']) and len(common)==int(s['all_common'])
        for a in arms:
            n=sum(bool(r[a]['w']) for r in rows)
            assert n==int(s[a+'_solved'])
            near(s[a+'_pct'],100*n/len(rows))
            near(s[a+'_common_J'],mean(r[a]['j'] for r in common))
            for key in ('cpu','wall'):
                clock=[r[a][key] for r in rows]
                near(s[a+'_'+key+'_s'],mean(clock))
                near(timing[g,a][key+'_median_s'],median(clock))
                near(timing[g,a][key+'_p95_s'],sorted(clock)[math.ceil(len(rows)*.95)-1])
            if a=='Slim':continue
            z=pairs[g,a]
            both=[r for r in rows if r[a]['w'] and r['Slim']['w']]
            assert len(both)==int(z['common'])
            assert sum(r[a]['w']!=r['Slim']['w'] for r in both)==int(z['changed_schedule'])
            assert sum(bool(r[a]['w']) and not r['Slim']['w'] for r in rows)==int(z['lost'])
            assert sum(not r[a]['w'] and bool(r['Slim']['w']) for r in rows)==int(z['gained'])
            near(z['mean_pair_delta_pct'],mean(100*(r['Slim']['j']-r[a]['j'])/r[a]['j'] for r in both))
            for key in ('cpu','wall'):
                near(z[key+'_delta_pct'],100*(mean(r['Slim'][key] for r in rows)/mean(r[a][key] for r in rows)-1))
    print('PASS from archives',len(results),'records,',len(groupbyinput),'unique,',len(delta),'differences, lost',sorted(lost))
if __name__=='__main__':check()
