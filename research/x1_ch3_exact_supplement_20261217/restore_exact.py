"""Restore only the 145 pinned Exact receipts from the adjacent Chapter 3 archive."""
from pathlib import Path
import hashlib,sys,zipfile

root=Path(__file__).resolve().parent
archives=Path(sys.argv[1]) if len(sys.argv)>1 else root.parent/'x1_ch3_simplified_candidate_20261217'/'receipts'
def check(data,digest,name):
    if hashlib.sha256(data).hexdigest()!=digest:raise ValueError('checksum mismatch: '+name)

def main():
    pending={}
    for row in (root/'EXACT_SHA256SUMS').read_text(encoding='utf-8').splitlines():
        digest,name=row.split('  ',1)
        f=Path(name)
        if (f.parent!=Path('localstudy/out') or not f.name.startswith('Exact--')
            or not f.name.endswith('.json.gz') or name in pending or not (root/f).resolve().is_relative_to(root)):
            raise ValueError(name)
        pending[name]=digest
    if len(pending)!=145:raise ValueError('incomplete receipt manifest')
    (root/'localstudy/out').mkdir(exist_ok=True)
    for name in list(pending):
        dest=root/name
        if dest.exists():
            check(dest.read_bytes(),pending.pop(name),name)
    for file in sorted(archives.glob('records-*.zip')):
        if not pending:break
        with zipfile.ZipFile(file) as z:
            for name in z.namelist():
                if name not in pending:continue
                data=z.read(name)
                check(data,pending.pop(name),name)
                with (root/name).open('xb') as handle:handle.write(data)
    if pending:raise FileNotFoundError(f'{len(pending)} missing receipts. Check the archive directory {archives}')
    print('All 145 Exact receipts verified.')

if __name__=='__main__':main()
