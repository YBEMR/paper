"""Split concatenated gzip members at recorded byte boundaries. Refuse divergent outputs."""
from pathlib import Path
import gzip, json, hashlib
from collections import Counter

root=Path(__file__).resolve().parent
folder=root/'receipts'
rows=json.loads((folder/'index.json').read_text(encoding='utf-8'))
offsets=Counter()
seen=set()
parts={}
for row in rows:
    path=Path(row['file'])
    if not (len(path.parts)==3 and path.parts[0]=='ch4study' and path.parts[1] in ('out','reserve')
            and path.name.endswith('.json.gz') and path not in seen and (root/path).resolve().is_relative_to(root)):
        raise ValueError(str(path))
    seen.add(path)
    number=row['part']
    if number not in parts:
        parts[number]=(folder/f'part-{number:02}.json.gz').read_bytes()
    i=offsets[number]
    j=i+row['size']
    data=parts[number][i:j]
    if hashlib.sha256(data).hexdigest()!=row['sha256']:raise ValueError(str(path))
    s=json.loads(gzip.decompress(data))['summary']
    if path.name!=f"{s['arm']}--{s['tag']}--{s['budget_ms']}--{s['rep']}.json.gz":raise ValueError(str(path))
    offsets[number]=j
    p=root/path
    p.parent.mkdir(exist_ok=True,parents=True)
    if p.exists():
        if p.read_bytes()!=data:raise FileExistsError(p)
    else:
        with p.open('xb') as f:f.write(data)
if len(seen)!=419 or any(offsets[n]!=len(b) for n,b in parts.items()):raise ValueError('Incomplete archive')
print('419 receipts restored and verified.')
