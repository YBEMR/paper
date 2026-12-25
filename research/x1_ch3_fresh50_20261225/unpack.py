"""Restore an isolated working copy of the fresh50 experiment from the Git archive."""
import argparse
import csv
import gzip
import hashlib
import json
import lzma
from pathlib import Path

ROOT = Path(__file__).resolve().parent

def read_table(name):
    with (ROOT / 'raw' / name).open(encoding='utf-8', newline='') as handle:
        return list(csv.DictReader(handle))

def parse_manifest(data):
    entries = {}
    for line in data.decode().splitlines():
        expected, name = line.split('  ', 1)
        if len(expected) != 64 or name in entries or Path(name).is_absolute() or '..' in Path(name).parts:
            raise ValueError('Invalid manifest entry ' + name)
        entries[name] = expected
    return entries

def check(data, sha, name):
    if hashlib.sha256(data).hexdigest() != sha:
        raise ValueError('Digest mismatch for ' + name)

def restore(dest):
    archive = parse_manifest((ROOT/'SHA256SUMS').read_bytes())
    for name, sha in archive.items():
        check((ROOT/name).read_bytes(), sha, name)
    payload = parse_manifest(lzma.decompress((ROOT/'raw/payload.sha256.xz').read_bytes()))
    original = lzma.decompress((ROOT/'raw/original.sha256.xz').read_bytes())
    packed = parse_manifest(original)
    if payload.keys() != packed.keys():
        raise ValueError('Inconsistent file lists')
    dest.mkdir(parents=True, exist_ok=False)
    completed = set()
    repacked = []
    def emit(name, data, level=None):
        if name not in payload or name in completed:
            raise ValueError('Unexpected record ' + name)
        check(data, payload[name], name)
        if level is not None:
            data = gzip.compress(data, compresslevel=level, mtime=0)
            check(gzip.decompress(data), payload[name], name)
            if hashlib.sha256(data).hexdigest() != packed[name]:
                repacked.append(name)
        else:
            check(data, packed[name], name)
        path = dest/name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        completed.add(name)
    for row in read_table('index.csv'):
        source = row['file']
        if source not in archive or (ROOT/source).stat().st_size != int(row['bytes']):
            raise ValueError('Unexpected block ' + source)
        count = 0
        with lzma.open(ROOT/source,'rb') as records:
            for record in records:
                # Keep the original number formatting and key order.
                name, level, data = record[1:-2].split(b',',2)
                emit(json.loads(name), data, int(level))
                count += 1
        if count != int(row['records']):
            raise ValueError('Unexpected record count for ' + source)
    chunks = {}
    for row in read_table('tables.csv'):
        source = row['archive']
        if source not in archive:
            raise ValueError('Unexpected table part ' + source)
        chunks.setdefault(row['destination'],[]).append(lzma.decompress((ROOT/source).read_bytes()))
    for name, parts in chunks.items():
        emit(name, b''.join(parts))
    for name in sorted(payload.keys() - completed):
        src = 'REPRODUCE.md' if name == 'README.md' else name if name.startswith('fresh50/') else 'support/' + name
        if src not in archive:
            raise ValueError('Missing entry ' + src)
        emit(name,(ROOT/src).read_bytes())
    (dest/'SHA256SUMS').write_bytes(original)
    print('Verified',len(archive),'archive files and',len(completed),'payloads in',dest)
    if repacked:
        print('Original gzip bytes differ for',len(repacked),'files. Decoded payload digests all match.')
    else:
        print('All file bytes match the original experiment.')

if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('destination',type=Path,help='New directory outside this archive')
    args=parser.parse_args()
    restore(args.destination.resolve())
