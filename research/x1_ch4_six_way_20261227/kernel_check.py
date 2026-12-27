"""Diagnostic only. Compare two BLAS kernels on one AVX-512 machine; no rows enter the main benchmark."""
import os,sys,json,gzip,subprocess,csv
from pathlib import Path
import records as b
assert 'avx512f' in Path('/proc/cpuinfo').read_text()
old=b.oldrows()
new=dict(b.readall())
tags=[]
for k in [2,4]:
    pool=[t for t in b.tags if len(b.cases[t]['counts'][0])==k and new[t]['F4']['winner']]
    def diff(t):
        return max(abs(float(old[t][a+'_J'])-new[t][a]['cert'][new[t][a]['winner']][1]) for a in b.ours)
    by_delta=sorted(pool,key=diff)
    tags+=by_delta[:4]+by_delta[-4:]+by_delta[len(pool)//2:len(pool)//2+4]
assert len(set(tags))==24
(b.work/'cores.json').write_text(json.dumps({t:0 for t in tags}))
s=(b.root/'ours.py').read_text()
rows=[]
for kernel in ('Haswell','SkylakeX'):
    src=b.work/'probe.py'
    src.write_text(s.replace('Haswell',kernel))
    for k in (2,4):
        subprocess.run([sys.executable,'-I','-S','-B',str(src),str(k),'0','1','0','0'],check=True,
                       env=dict(os.environ,OPENBLAS_CORETYPE=kernel))
    for t in tags:
        d=b.gz(b.work/'own'/(t+'.gz'))
        for a,x in d.items():
            w=x['winner'];z=new[t][a]
            J=x['cert'][w][1]
            rows.append(dict(tag=t,arm=a,kernel=kernel,old_match=int(w==old[t][a+'_winner']),six_match=int(w==z['winner']),
                             old_delta_J=J-float(old[t][a+'_J']),six_delta_J=J-z['cert'][z['winner']][1]))
for k in ('Haswell','SkylakeX'):
    part=[r for r in rows if r['kernel']==k]
    print('MATCH',k,len(part),sum(r['old_match']for r in part),sum(r['six_match']for r in part),
              max(abs(r['old_delta_J'])for r in part),max(abs(r['six_delta_J'])for r in part))
print('PROBE BEGIN')
w=csv.DictWriter(sys.stdout,fieldnames=list(rows[0]),lineterminator='\n')
w.writeheader();w.writerows(rows)
print('PROBE END')
