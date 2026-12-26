"""Frozen levels, input keys and references. Uses only archived task counts."""
import csv, json, sys, os, hashlib, collections
from pathlib import Path
P=Path(__file__).resolve().parent
S=Path(os.environ['S_WORK'])
U=Path(os.environ['SIX_U'])
C=Path(os.environ['CORE250'])
def load(p):return json.loads(p.read_bytes())
def canon(obj):return json.dumps(obj,sort_keys=True,separators=(',',':'),allow_nan=False)
def key(c):return hashlib.sha256(canon({k:v for k,v in c.items() if k!='id'}).encode()).hexdigest()
def write(p,rows):
 rows=list(rows)
 with open(p,'w',newline='') as f:
  w=csv.DictWriter(f,list(rows[0]),lineterminator='\n');w.writeheader();w.writerows(rows)
def read(p):
 with open(p) as f:return list(csv.DictReader(f))
src=load(C/'cases.json')
rates=[80,96,112,128,144,160];dls=[19,21,23,25,30,35]
def design():
 sys.path.insert(0,str(C))
 from core import project
 cases=src.copy(); lookup={key(c):t for t,c in src.items()}; rows=[];main=set()
 def add(E,kind,val,k,i,c,name):
  h=key(c);t=lookup.setdefault(h,name)
  assert t not in cases or key(cases[t])==h
  cases[t]=dict(c,id=t)
  rows.append(dict(experiment=E,axis=kind,level=val,classes=k,pair=i,tag=t,input_key=h))
  if E<=3:main.add(t)
  return t
 for i in range(1,51):
  ix=f'{i:02d}'
  long=src['L8_128_35_'+ix]
  for k in (2,4):
   base=src[f'C{k}_128_{35 if k==2 else 19}_'+ix]
   for r in rates:
    counts=[list(project(v,r))for v in base['counts']]
    c=dict(base,counts=counts,deadline_ms=35)
    add(1,'rate',r,k,i,c,f'R{k}_{r}_35_{ix}')
   for dl in dls:add(2,'deadline',dl,k,i,dict(base,deadline_ms=dl),f'D{k}_128_{dl}_{ix}')
  for s in range(2,9):
   add(3,'scenes',s,2,i,dict(long,counts=long['counts'][:s]),f'S{s}_128_35_{ix}')
  for r in (128,160):
   c=src[f'C2_{r}_35_{ix}']
   for dr,counts in [('AB',c['counts']),('BA',c['counts'][::-1])]:
    add(4,f'order{r}',dr,2,i,dict(c,counts=counts),f'BA_{r}_{ix}')
  c=src['C2_160_35_'+ix]
  for axis,field,levels in [('ambient','ambient_C',[25,30,35,40]),('period','history_period',[0,350,280,260,235]),('limit','limit_C',[76,78,80])]:
   for val in levels:
    cc=dict(c,**{field:val*10 if field=='history_period' else val})
    add(5,axis,val,2,i,cc,f'T_{axis}_{val}_{ix}')
 assert len(main)==1400 and set(src)<=main and len(rows)==2350
 assert all(t==c['id']and len(c['counts'][0])in(2,4)for t,c in cases.items())
 obj=dict(cases=cases,main=sorted(main),layout=rows)
 for fn,s in [('manifest.json',canon(obj)+'\n')]:
  p=P/fn
  if p.exists():assert p.read_text()==s
  else:p.write_text(s)
 print(len(cases),len(rows),len(main),len(main-set(src)))
if __name__=='__main__':design()
else:
 manifest=load(P/'manifest.json');cases=manifest['cases'];main=set(manifest['main']);layout=manifest['layout']
