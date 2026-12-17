"""Restore committed raw receipt archives without replacing different existing files."""
import hashlib
from pathlib import Path
import zipfile
root = Path(__file__).resolve().parent
manifest = {}
for line in (root/'receipts/RECORDS_SHA256SUMS').read_text(encoding='utf-8').splitlines():
    sha, name = line.split('  ', 1)
    p = Path(name)
    assert len(p.parts) == 3 and p.parts[0] == 'localstudy' and p.parts[1] in ('out','standalone') and p.suffix == '.gz'
    assert not p.is_absolute() and '..' not in p.parts and name not in manifest
    manifest[name] = sha
found = set()
for archive in sorted((root/'receipts').glob('records-*.zip')):
    with zipfile.ZipFile(archive) as z:
        for name in z.namelist():
            assert name in manifest and name not in found, name
            data = z.read(name)
            assert hashlib.sha256(data).hexdigest() == manifest[name], name
            path = root/name
            assert path.resolve().is_relative_to(root), name
            path.parent.mkdir(parents=True,exist_ok=True)
            if path.exists():
                if path.read_bytes() != data:
                    raise FileExistsError(path)
            else:
                path.write_bytes(data)
            found.add(name)
assert found == set(manifest) and len(found)==1885
print(f'Restored and verified {len(found)} original receipts.')
