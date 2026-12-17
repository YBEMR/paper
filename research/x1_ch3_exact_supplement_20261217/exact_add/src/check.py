"""Validate original, controlled and cold records with independent thermal evaluation."""
import json,csv,sys,gzip,hashlib,collections,tempfile,statistics
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from run import D,P,L,PANEL,OUT,catalog
sys.path[:0]=[str(P),str(P.parent/'.pythonlibs')]
import review as rv
TABLE=D/'tables'
TABLE.mkdir(exist_ok=True)
def dump(name,rows):
    fields=list(dict.fromkeys(k for row in rows for k in row))
    with (TABLE/(name+'.csv')).open('w',newline='',encoding='utf-8-sig') as f:
        w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(rows)
def physical(c):
    record={k:c[k] for k in ('plant','history_period','counts','scene_s','deadline_ms','tail_ms','entry_clock','limit_C')}
    record.update(profile=c.get('profile'),ambient_C=float(c.get('ambient_C',35)),limit_C=float(c['limit_C']))
    return hashlib.sha256(json.dumps(record,sort_keys=True,separators=(',',':')).encode()).hexdigest()
def load(f):return json.loads(gzip.decompress(f.read_bytes()))
def main():
    cases=json.loads((P/'algorithm/cases.json').read_text())
    for name in ('extra','novel','probes'):cases.update(json.loads((L/(name+'.json')).read_text()))
    data=catalog()
    direct=list(csv.DictReader((L/'tables/direct.csv').open(encoding='utf-8-sig')))
    regs={r['full_input_hash']:r['tag'] for r in data if r['panel']!='controlled'}
    assert len(direct)==145 and len(data)==127 and len(regs)==107
    assert len({physical(cases[r['tag']]) for r in direct})==143
    assert len({physical(cases[r['tag']]) for r in data})==115
    cases_all=data+[dict(tag=r['tag'],panel=r['group']) for r in direct if r['group'] in ('probe','new','novel')]
    assert len(cases_all)==163 and len({physical(cases[x['tag']]) for x in cases_all})==151
    audit=[]; cache={}; all_rows=[];controls=[]
    for m in cases_all:
        tag=m['tag']; c=cases[tag]
        t=regs.get(m.get('full_input_hash'),tag) if m['panel']=='controlled' else tag
        assert physical(c)==physical(cases[t])
        path=(OUT if m['panel']=='controlled' and tag==t else L/'out')/f'Exact--{t}.json.gz'
        rec=load(path);s=rec['summary'];d=rec['delivery']
        assert s['arm']=='Exact' and s['tag']==t and s['jobs_hash']==m.get('jobs_hash',s['jobs_hash'])
        assert d['case']==cases[t] and s['status']==d['status']
        assert s['checks']<=384 and s['certs']==len(rec['certificates'])<=24
        info={'design':tag,'kind':'case','sha256':hashlib.sha256(path.read_bytes()).hexdigest()}
        rv.audit(path,cases,cache,info)
        audit.append(info)
        if tag.startswith('mix60_'):
            p=d['diagnosis']; assert p['scene']==0 and s['status']=='proven_infeasible'
            a,b=p['gpu_weight'],p['dla_weight']; dur=rv.physics((c['plant'],35,None))[4]
            req=sum(int(k)*c['scene_s']*min(a*int(l[:8].min()),b*int(l[8:].min())) for k,l in zip(c['counts'][0],dur))
            cap=(a+b)*(10000*c['scene_s']+10*c['deadline_ms'])
            assert req==p['weighted_tick_demand']>p['weighted_tick_capacity']==cap
            (TABLE/'capacity.json').write_text(json.dumps(p,indent=2)+'\n')
        cert=d['certificate'] or {}
        row=dict(tag=tag,group=m['panel'],source_tag=t,source='new_exact' if path.parent==OUT else 'archive_exact',
                 status=s['status'],J=s['J'],upper_C=s['upper_C'],peak_C=cert.get('peak'),reference_J=cert.get('reference_J'),
                 winner=s['winner'],checks=s['checks'],seeds=len(s['seeds']),picks=len(s['picks']),certs=s['certs'],
                 ambient_C=c.get('ambient_C',35),period=c['history_period'],limit_C=c['limit_C'],jobs_hash=s['jobs_hash'],
                 full_input_hash=m.get('full_input_hash'),normalized_hash=physical(c),audit=info['result'])
        all_rows.append(row)
        if m['panel']=='controlled':controls.append(row)
    assert len(controls)==18 and sum(x['source']=='new_exact' for x in controls)==8
    assert sum(x['status']=='safe' for x in controls)==17
    dump('controlled18',controls);dump('all163',all_rows);dump('paper127',all_rows[:127])
    summary=[]
    for name in list(dict.fromkeys(r['group'] for r in all_rows))+['paper127','additional36','all163']:
        g={'paper127':all_rows[:127],'additional36':all_rows[127:],'all163':all_rows}.get(name,[r for r in all_rows if r['group']==name])
        summary.append(dict(group=name,N=len(g),distinct=len({r['normalized_hash'] for r in g}),
            **{k:sum(r['status']==k for r in g) for k in ['safe','invalid_history','proven_infeasible','no_safe_schedule_found']}))
    dump('groups',summary)
    clocks=[]; timing=[]; env=[]
    for t in PANEL:
        orig=load(L/'out'/f'Exact--{t}.json.gz')['summary']
        for rep in (1,2,3):
            f=OUT/f'cold{rep}--{t}.json.gz';r=load(f);s=r['summary']; d=r['delivery']; search=d['search']
            assert s['rep']==rep and d['case']==cases[t] and not search['timeout']
            for k in ['status','winner','jobs_hash','seeds','picks','tuned','local_hash','checks','certs','J','upper_C']:
                assert orig[k]==s[k],(t,k)
            info={'design':t,'kind':f'cold{rep}','sha256':hashlib.sha256(f.read_bytes()).hexdigest()}
            with tempfile.TemporaryDirectory(dir=D) as temp:
                p=Path(temp)/f'Exact--{t}.json.gz'
                p.write_bytes(f.read_bytes());rv.audit(p,cases,{},info)
            audit.append(info);env.append(r['environment'])
            best=min(r['certificates'][k]['J'] for k in s['seeds'] if r['certificates'][k]['safe'])
            clocks.append(dict(tag=t,rep=rep,elapsed_s=s['elapsed_s'],checks=s['checks'],seeds=len(s['seeds']),
                picks=len(s['picks']),certs=s['certs'],seed_best_J=best,final_J=s['J'],saving_pct=100*(1-s['J']/best),
                winner=s['winner'],**search['stage_s']))
        subset=clocks[-3:]
        v=[r['elapsed_s'] for r in subset]
        timing.append(dict(tag=t,n=3,median_s=statistics.median(v),min_s=min(v),max_s=max(v),below20=sum(x<20 for x in v),
            **{'median_'+k:statistics.median(row[k] for row in subset) for k in search['stage_s']}))
    assert all(x==env[0] for x in env)
    (TABLE/'machine.json').write_text(json.dumps(env[0],indent=2)+'\n')
    dump('cold9',clocks);dump('cold',timing);dump('audit',audit)
    print(summary[-3:])
    print('audit',collections.Counter(r['result'] for r in audit),max(r.get('err_J',0) for r in audit))
if __name__=='__main__':main()
