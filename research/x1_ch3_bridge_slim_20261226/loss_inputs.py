"""Untimed post-run extraction of every screened assignment on the lost inputs."""
from pathlib import Path
import sys,csv,json
P=Path(__file__).resolve().parent
sys.path.insert(0,str(P))
from timed import warm,cases,slim,np,serial
from records import records

def extract(t,original):
    ctx={}
    def capture(frame,event,arg):
        if frame.f_code is slim.solve.__code__ and event=='return':
            ctx.update(frame.f_locals)
    sys.setprofile(capture)
    try:
        row,plans,cert=slim.solve(cases[t],'Guard')
    finally:
        sys.setprofile(None)
    for k in ('cpu','wall','extra_ns','retry_ns'):row.pop(k,None)
    assert json.loads(serial(dict(row=row,plans=plans,cert=cert)))==original
    assert row['status']=='timing' and not plans and not cert
    md,ms=ctx['md'],ctx['ms']
    paths=[np.concatenate([d[m[i]]for d,m,i in zip(md,ms,path)]).tolist()
           for _,path,*_ in ctx['beam'][:row['first_checks']]]
    assert paths[0]==original['row']['join']['source'] and len(paths)==row['first_checks']
    return paths

if __name__=='__main__':
    with (P/'tables/losses.csv').open() as f:
        lost={z['tag'] for z in csv.DictReader(f)}
    warm(2)
    paths={t:extract(t,z['outputs']['Slim']) for t,z in records() if t in lost}
    assert set(paths)==lost
    (P/'raw/loss_inputs.json').write_text(json.dumps(paths,sort_keys=True,separators=(',',':'))+'\n')
    print('Offline diagnostics only. Screened paths per loss', {t:len(p) for t,p in paths.items()})
