from pathlib import Path
import json,sys,gzip,csv
from collections import Counter
P=Path(__file__).resolve().parent;R=P.parent;O=P/'outputs'
sys.path[:0]=[str(P),str(R/'f8'),str(R/'study'),str(R)]
from design import C,V,T,old,bench
def rd(f):return json.loads(gzip.decompress(f.read_bytes()))
def savecsv(f,rows):
    if not rows:return
    with open(f,'w',newline='') as file:
        w=csv.DictWriter(file,fieldnames=list(dict.fromkeys(k for r in rows for k in r)))
        w.writeheader();w.writerows(rows)
def rows(f):return list(csv.DictReader(open(f)))
N=json.load(open(R/'f8/new100.json'))
H={r['t']:rd(R/'f8'/'panel'/(r['t']+'.gz'))['case'] for r in rows(R/'f8/outputs/boundary_detail.csv')}
cases={**{t:C[t] for t in old},**V,**N,**T,**H}
def group(t):
    if t in H:return 'edge48'
    if t in T:return 'near3' if t[0]=='P' else 'grid96'
    if t in N:return 'prior100'
    if t in V or t in old:return 'base540'
    return 'validation'
def before(t):
    if t in N:return rd(R/'f8/held'/(t+'.gz'))
    if t in H:return rd(R/'f8/panel'/(t+'.gz'))['arms']
    if t in T:return rd(R/'study/stress'/(t+'.gz'))
    return rd(R/'study/quality'/(t+'.gz'))
# family, nomination, initial limit, maximum retimings
methods={'J':('G','table',20,4),'N':('G','score',20,4),'G8':('G8','table',20,4),
         'S':('R8','table',20,4),'E':('R8','energy',20,4),'SN':('R8','score',20,4),
         'U':('U8','score',20,4),'UA':('U8','always',20,4)}
for size in (8,12):
    for q in range(1,5):methods[f'R{size}x{q}']=(f'R{size}','always',q,q)
