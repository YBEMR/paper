"""Frozen calendars, identity checks, scheduling-independent experiment order."""
from pathlib import Path
import csv, hashlib, json, os, sys, subprocess
P = Path(__file__).resolve().parent
C = Path(os.environ['CORE250'])
def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

assert sha(C/'SHA256SUMS') == '399c8cf987ffdf2985260e6b5d395c8db23100952ef9920f0ead1f8662f7dc93'
for line in (C/'SHA256SUMS').read_text().splitlines():
    h, f = line.split('  ')
    if f.endswith(('.py', '.sh', '.json')) or f in (
            'tables/paired.csv', 'tables/feasibility.csv', 'tables/bridge.csv', 'tables/calls.csv.xz'):
        assert sha(C/f) == h, f
sys.path.insert(0, str(C))
import core
from core import d, W, cases, groups, number, kdim, work
assert len(cases) == 250
ARMS = ('Bridge', 'Retry')
REPS = range(4)

def order(t, r):
    return ARMS[::-1] if (number(t) + int(r in (1, 2))) % 2 else ARMS

def write(name, rows):
    rows = list(rows)
    assert rows
    target = P/'tables'/name
    target.parent.mkdir(exist_ok=True)
    with target.open('w', newline='') as out:
        dst = csv.DictWriter(out, list(rows[0]), lineterminator='\n')
        dst.writeheader()
        dst.writerows(rows)

def indexed(f):
    with (C/'tables'/f).open() as inp:
        out = {r['tag']: r for r in csv.DictReader(inp)}
    assert set(out) == set(cases)
    return out

if __name__ == '__main__':
    d.preflight()
    subprocess.run(['sha256sum', '--quiet', '-c', 'design.sha256'], cwd=P, check=True)
    z = subprocess.run(['diff', '-u', '--label', 'a/joiner.py', '--label', 'b/repair.py',
                        d.B/'joiner.py', P/'repair.py'], stdout=subprocess.PIPE)
    assert z.returncode == 1 and z.stdout == (P/'change.diff').read_bytes()
    print('Verified input and implementation hashes.')
