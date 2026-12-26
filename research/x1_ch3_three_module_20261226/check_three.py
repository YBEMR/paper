"""Independent, standard-library-only check of the paired analysis from raw logs."""
from pathlib import Path
from statistics import mean, median
from collections import defaultdict
import csv, json, lzma, math

root=Path(__file__).resolve().parent
arms=('Exact','Slim','Three')
sizes=dict(legacy450=450,dev250=250,hold250=250,grid2401=2401)
manifest=json.loads((root/'inputs.json').read_bytes())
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
            if p.name=='diagnostics.jsonl.xz':continue
            for line in f:
                x=json.loads(line)
                t=x['tag']
                assert t not in results and len(x['calls'])==9
                m=manifest[t]
                g=m[0]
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
                    assert [b['round'] for b in trials]==[1,2,3]
                    for b in trials:
                        v=calls.pop((t,a,b['round']))
                        pos=(m[3].index(a)+1-b['round'])%3+1
                        assert pos==b['position']==int(v['position']) and int(v['cpu_id'])==x['cpu']
                        assert v['winner']==(w or '') and v['status']==row['status']
                        for key in ('cpu','wall'):near(v[key+'_s'],b[key])
                    r[a]=dict(w=w,j=j)
                    for key in ('cpu','wall'):
                        r[a][key]=mean(b[key] for b in trials)
                        near(tab[t][a+'_'+key+'_s'],r[a][key])
                assert flags[t]['input_key']==m[1]
                assert flags[t]['solved_by']=='|'.join(a for a in arms if r[a]['w'])
                groups[g].append(r)
                groupbyinput[m[1]].append(t)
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
    groups['nongrid950']=[r for g in sizes if g!='grid2401' for r in groups[g]]
    delta={t for t,r in results.items() if len({r[a]['w'] for a in arms})>1}
    lost={t for t in delta if not results[t]['Three']['w']}
    assert delta=={z['tag'] for z in table('differences.csv.xz')}
    assert lost=={z['tag'] for z in table('losses.csv')}=={z['tag'] for z in table('loss_detail.csv') if z['relative_loss']=='1'}
    gained={t for t in delta if results[t]['Three']['w'] and not all(results[t][a]['w'] for a in arms)}
    assert gained=={z['tag'] for z in table('gains.csv')}
    assert {t for t in flags if flags[t]['classification']=='feasible' and not results[t]['Three']['w']}=={
        r['tag'] for r in table('loss_detail.csv')}
    assert len({manifest[t][1] for t in lost})==207 and len(lost)==211
    for t,r in results.items():
        for a in arms[:2]:
            x,y=r[a]['w'],r['Three']['w']
            state=('same' if x==y else 'changed') if x and y else 'gained' if y else 'lost' if x else 'neither'
            assert tab[t]['vs_'+a]==state
            if x and y:near(tab[t]['delta_pct_vs_'+a],100*(r['Three']['j']/r[a]['j']-1))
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
            near(s[a+'_coverage_pct'],100*n/int(s['feasible']))
            near(s[a+'_common_cpu_s'],mean(r[a]['cpu'] for r in common))
            near(s[a+'_common_J'],mean(r[a]['j'] for r in common))
            for key in ('cpu','wall'):
                clock=[r[a][key] for r in rows]
                near(s[a+'_'+key+'_s'],mean(clock))
                near(timing[g,a][key+'_median_s'],median(clock))
                near(timing[g,a][key+'_p95_s'],sorted(clock)[math.ceil(len(rows)*.95)-1])
            if a=='Three':continue
            z=pairs[g,a]
            both=[r for r in rows if r[a]['w'] and r['Three']['w']]
            assert len(both)==int(z['common'])
            assert sum(r[a]['w']!=r['Three']['w'] for r in both)==int(z['changed_schedule'])
            assert sum(bool(r[a]['w']) and not r['Three']['w'] for r in rows)==int(z['lost'])
            assert sum(not r[a]['w'] and bool(r['Three']['w']) for r in rows)==int(z['gained'])
            near(z['mean_pair_delta_pct'],mean(100*(r['Three']['j']-r[a]['j'])/r[a]['j'] for r in both))
            for key in ('cpu','wall'):
                near(z[key+'_common_delta_pct'],100*(mean(r['Three'][key] for r in both)/mean(r[a][key] for r in both)-1))
                near(z[key+'_delta_pct'],100*(mean(r['Three'][key] for r in rows)/mean(r[a][key] for r in rows)-1))
    print('PASS from archives',len(results),'records,',len(groupbyinput),'unique,',len(delta),'differences, lost',len(lost))
if __name__=='__main__':check()
