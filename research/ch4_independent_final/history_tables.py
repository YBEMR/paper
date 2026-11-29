"""Cross-check explicit historical hash registries and inventory historical archive types."""
import csv,gzip,io,json,os,re,subprocess,sys
from collections import Counter
from pathlib import Path
from register import REG,table
def main(mirror,alt):
    with gzip.open(REG/"history_objects.csv.gz","rt",encoding="utf8",newline="") as f:objects=list(csv.DictReader(f))
    explicit=[]
    def visit(x,source):
        if isinstance(x,list):
            for obj in x:visit(obj,source)
        if isinstance(x,dict):
            if isinstance(x.get("word"),str) and (x.get("input_sha256") or x.get("traffic_sha256") or x.get("source_sha256")):
                explicit.append(dict(path=source["path"],git_blob=source["git_blob"],word=x["word"],input_sha256=x.get("input_sha256") or x.get("source_sha256") or "",traffic_sha256=x.get("traffic_sha256","")))
            for sub in x.values():
                if isinstance(sub,(list,dict)):visit(sub,source)
    env=dict(os.environ,GIT_ALTERNATE_OBJECT_DIRECTORIES=str(alt.resolve()))
    for source in objects:
        path=source["path"]
        if not re.search(r"/registration/(?:cases\.json|history\.(json|csv))$|/(?:inputs/[A-Z][0-9]{2}|registration)\.json(?:\.gz)?$",path):continue
        b=subprocess.check_output(["git","--no-lazy-fetch","-C",str(mirror),"cat-file","blob",source["git_blob"]],env=env)
        if path.endswith(".gz"):b=gzip.decompress(b)
        if path.endswith(".csv"):visit(list(csv.DictReader(io.StringIO(b.decode("utf8")))),source)
        else:visit(json.loads(b),source)
    assert explicit
    items=json.loads((REG/"cases.json").read_bytes())["cases"]
    for o in items:
        assert all(o["word"]!=v["word"] and o["input_sha256"]!=v["input_sha256"] and o["traffic_sha256"]!=v["traffic_sha256"] for v in explicit)
    (REG/"historical_fingerprints.csv").write_bytes(table(explicit))
    paths=subprocess.check_output(["git","-C",str(mirror),"log","--all","--format=","--name-only","--no-renames","-z"]).split(b"\0")
    groups=Counter()
    for member in set(p.strip(b"\n").decode(errors="replace") for p in paths):
        if re.search(r"\.(?:tar(?:\.gz|\.xz)?|zip|7z|tgz|part000)$",member):
            groups["/".join(member.split("/")[:2])]+=1
    (REG/"archive_inventory.csv").write_bytes(table([dict(project=k,archive_paths=n) for k,n in sorted(groups.items())]))
    print("independent historical roster check:",len(explicit),"entries;",sum(groups.values()),"archive paths classified by project.")
if __name__=="__main__":main(Path(sys.argv[1]),Path(sys.argv[2]))
