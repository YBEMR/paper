import sys,os,json,hashlib,lzma,importlib.util
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from modes import solve,warm,cm,u,archive,original
k=int(sys.argv[1]);warm(k)
manifest=json.load(open('manifest.json'));cases=manifest['cases']
tags=['C2_128_35_01','C2_160_35_01','L8_128_35_01'] if k==2 else ['C4_128_19_01']
for t in tags:
 v=solve(cases[t],'Unified');row=v['row']
 for key in ['cpu','wall']:row.pop(key)
 orig=next(json.loads(l)['outputs']['Unified']for p in sorted((archive.ROOT/'raw').glob('dev250*'+t[:-3]+'*.xz')) for l in lzma.open(p,'rt') if json.loads(l)['tag']==t)
 assert json.loads(json.dumps(v,default=cm.serial))==orig,t
 print(t,'match')
for t in sorted(t for t,c in cases.items() if t.endswith('_01')and len(c['counts'][0])==k):
 r=solve(cases[t],'Unified')['row']
 print(t,r['status'],r['checks'],round(r['inlet'],3),flush=True)
