"""Store and restore compact experimental receipts by case, including timings."""
from collections import defaultdict
import gzip
import json
from pathlib import Path
import re
import sys

HERE=Path(__file__).resolve().parent
BUNDLE=HERE/"evidence"


def encode(d):
    return gzip.compress(json.dumps(d,separators=(",",":"),allow_nan=False).encode(),mtime=0)


def main(action):
    if action=="pack":
        groups=defaultdict(dict)
        for folder in ("receipts","controls","samples"):
            for path in sorted((HERE/folder).glob("*.json.gz")):
                row=json.loads(gzip.decompress(path.read_bytes()))
                name=row["case"]["id"]
                groups[name][path.relative_to(HERE).as_posix()]=row
        # Small cases share a bundle; every record retains its own input and name.
        packs=[];current={}
        for name,group in sorted(groups.items()):
            if current and len(encode({**current,**group}))>75000:
                packs.append(current);current={}
            current.update(group)
        if current:packs.append(current)
        BUNDLE.mkdir(exist_ok=True)
        for i,group in enumerate(packs,1):
            (BUNDLE/f"batch_{i:02}.json.gz").write_bytes(encode(group))
        index={k:f"batch_{i:02}.json.gz" for i,group in enumerate(packs,1) for k in group}
        (BUNDLE/"index.json").write_bytes((json.dumps(index,indent=2)+"\n").encode())
        print(len(index),"receipts in",len(packs),"bundles")
    elif action=="unpack":
        index=json.loads((BUNDLE/"index.json").read_bytes())
        seen=set()
        for name in sorted(set(index.values())):
            assert re.fullmatch(r"batch_[0-9]+\.json\.gz",name)
            for key,row in json.loads(gzip.decompress((BUNDLE/name).read_bytes())).items():
                assert re.fullmatch(r"(controls|samples|receipts)/[A-Za-z0-9_.@-]+\.json\.gz",key)
                assert index[key]==name and key not in seen
                dest=HERE/key;dest.parent.mkdir(exist_ok=True)
                dest.write_bytes(encode(row));seen.add(key)
        assert seen==index.keys()
    else:raise ValueError(action)


if __name__=="__main__":main(sys.argv[1])
