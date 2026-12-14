"""Independent file hashes for code and inputs left outside this package."""
import csv,hashlib,sys,json
from pathlib import Path
src=Path(sys.argv[1]).resolve()
root=Path(__file__).resolve().parent
names=set()
for f in src.rglob('*'):
 if f.is_file() and (f.suffix in ('.py','.json') or f.name in ['conditions.csv','parameters.csv','variants.csv','check384_regression.csv'] or f.name.startswith('control_') and f.name.endswith('.json.gz')):
  names.add(f.relative_to(src).as_posix())
with (src/'confirmation/check384_regression.csv').open(encoding='utf-8-sig') as fh:
 for r in csv.DictReader(fh):
  s=r['source'].split(';')[0]
  idx,key=s.split('#') if '#' in s else ('confirmation/evidence/index.json',s)
  names.add((Path(idx).parent/json.loads((src/idx).read_bytes())[key]).as_posix())
values=[(rel,hashlib.sha256((src/rel).read_bytes()).hexdigest()) for rel in sorted(names)]
table=root/'reference_sha256.csv'
if table.exists():
 with table.open(encoding='utf-8-sig') as fh:recorded=dict(list(csv.reader(fh))[1:])
 for rel,expected in recorded.items():
  assert hashlib.sha256((src/rel).read_bytes()).hexdigest()==expected,rel
 print('Verified',len(recorded),'reference file checksums.')
else:
 with table.open('w',encoding='utf-8-sig',newline='') as fh:
  w=csv.writer(fh);w.writerow(('relative_path','sha256'));w.writerows(values)
 print('Recorded',len(values),'file digests.')
