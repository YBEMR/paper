"""Diagnostic design. No solver imports."""
import os,json,hashlib,csv,itertools
from pathlib import Path
P=Path(__file__).resolve().parent; Z=Path(os.environ['SIX']);S=Path(os.environ['S_WORK'])
F=Path(os.environ['FRESH50']); U=Path(os.environ['SIX_U'])
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
assert sha(Z/'SHA256SUMS')=='989614ecb8502db4a0a9100ee9f9e4bc0d640d7a06f320e3211bb231ffe9ba0d'
assert sha(U/'unified.py')=='70a7ba8b900c42beba1b15134645cb32a2371781f61951efe10aaaf90ae691d7'
def read(p):
 with p.open() as f:return list(csv.DictReader(f))
def write(p,rows):
 rows=list(rows)
 with p.open('w',newline='')as f:
  w=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator='\n');w.writeheader();w.writerows(rows)
m=json.loads((Z/'manifest.json').read_bytes());orig=m['cases']
def project(v,r):
 # Same integer least squares as core.project, two types.
 return list(min(((x,r-x)for x in range((3*r+9)//10,7*r//10+1)),key=lambda z:(sum((128*a-r*b)**2 for a,b in zip(z,v)),z)))
cross={};tp={};wide={}
for z in m['layout']:
 if z['experiment']==3 and z['axis']=='scenes':
  cross[f"n{z['level']}_{z['pair']:02d}"]=orig[z['tag']]
 if z['experiment']==5:tp[z['tag']]=orig[z['tag']]
 if z['experiment']==1 and z['classes']==2 and z['level'] in (128,144,160):
  wide[f"w{z['level']}_{z['pair']:02d}"]=orig[z['tag']]
for i in range(1,51):
 base=cross[f'n8_{i:02d}'];cc=base['counts']
 alt=[project(v,144 if k%2==0 else 112)for k,v in enumerate(cc)]
 for label,counts,dl in [('dense',[project(v,144)for v in cc],35),('tight',cc,23),
                         ('swing',alt,35),('block',alt[::2]+alt[1::2],35)]:
  k=f'{label}_{i:02d}';cross[k]=dict(base,id=k,counts=counts,deadline_ms=dl)
 assert cross[f'dense_{i:02d}']['counts'][:2]==wide[f'w144_{i:02d}']['counts']
assert (len(cross),len(tp),len(wide))==(550,500,150)
cases={**cross,**tp,**wide}
profiles={k:(k,35,80) for k in ['P0-S-E0','P0-G2-E0','P0-D2-E0','P1-S-E0','P1-G2-E0','P1-D2-E0']}
profiles.update({'hot':('P0-S-E0',40,80),'cap76':('P0-S-E0',35,76),'cap78':('P0-S-E0',35,78)})
def jobs():return list(cross)+list(tp)+list(wide)
