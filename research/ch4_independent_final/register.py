"""Outcome-blind selection from all branch histories, using the frozen request-only generator."""
import argparse,csv,gzip,hashlib,io,itertools,json,os,re,subprocess,sys,time
from collections import Counter,defaultdict
from pathlib import Path

HERE=Path(__file__).resolve().parent
REG=HERE/"registration"
def sha(b):return hashlib.sha256(b).hexdigest()
def dump(p,x):p.write_bytes((json.dumps(x,ensure_ascii=False,indent=1)+"\n").encode())
def table(rows):
    s=io.StringIO(newline="")
    w=csv.DictWriter(s,fieldnames=list(rows[0]),lineterminator="\n")
    w.writeheader();w.writerows(rows)
    return s.getvalue().encode()
def norm(rows):
    seq=[tuple(str(r[k]) for k in ("stream","kind","release_tick","deadline_tick")) for r in rows]
    return sha(json.dumps(seq,separators=(",",":")).encode())
WORDS=re.compile(rb"(?<![A-Za-z])([LH]{2,})(?![A-Za-z])")
LIST=re.compile(rb"""(?:(?:["'][LH]["'])\s*[,;]\s*){1,31}["'][LH]["']""")
HASH=re.compile(rb"(?<![a-fA-F0-9])[a-f0-9]{64}(?![a-fA-F0-9])")
def eligible(path):
    name=Path(path).name.lower();lower=path.lower()
    if lower.endswith((".py",".m",".md",".yaml",".yml",".toml",".csv",".csv.gz")):return True
    if not lower.endswith((".json",".json.gz",".txt",".json.z")):return False
    if re.search(r"/[0-9a-f]{64}/|/(?:site-packages|node_modules)/",lower):return False
    return bool(re.search(r"registr|histor|inputs?/|config|scenario|instances?|cases?|roster|protocol|freeze|frozen|traffic|workload|profiles|manifest|request[s_./]|plan_matrix|prereg",name) or
                re.search(r"/(?:registration|registered|config|inputs|validation_inputs|instances|cases|history|preregistration)/",lower))
def main(mirror,profiles,alternate):
    started=time.perf_counter();cpu=time.process_time()
    REG.mkdir(exist_ok=True);(REG/"inputs").mkdir(exist_ok=True)
    git=lambda *a:subprocess.check_output(["git","-C",str(mirror),*a])
    refs=git("for-each-ref","--format=%(objectname) %(refname:short)","refs/heads").decode().splitlines()
    assert len(refs)>100 and git("rev-parse","--is-shallow-repository").strip()==b"false"
    fresh=git("ls-remote","--heads","origin").decode().splitlines()
    assert {tuple(line.split()) for line in refs}=={(l.split()[0],l.split()[1].removeprefix("refs/heads/")) for l in fresh}
    (REG/"branches.csv").write_bytes(table([dict(commit=r.split()[0],branch=r.split()[1]) for r in refs]))
    history=git("log","--all","--format=","--raw","-r","--root","--no-abbrev","--no-renames","--diff-filter=AM","-z","--full-history","-m")
    parts=history.split(b"\0");objects={};words={};paths=set()
    for i,header in enumerate(parts[:-1]):
        if not header.lstrip().startswith(b":"):continue
        key=header.split()[-2].decode();path=parts[i+1].decode(errors="replace")
        paths.add(path)
        for w in WORDS.findall(parts[i+1]):words.setdefault(w.decode(),("path",path,key))
        if eligible(path):
            if key not in objects or path<objects[key]:objects[key]=path
    env=dict(os.environ,GIT_NO_LAZY_FETCH="1")
    if alternate:env["GIT_ALTERNATE_OBJECT_DIRECTORIES"]=str(Path(alternate).resolve())
    cmd=["git","-C",str(mirror)]
    keys=sorted(objects)
    query=("\n".join(keys)+"\n").encode()
    info=subprocess.check_output(cmd+["--no-lazy-fetch","cat-file","--batch-check=%(objectname) %(objecttype) %(objectsize)"],input=query,env=env)
    missing=[v.split()[0] for v in info.splitlines() if v.endswith(b" missing")]
    print("paths",len(paths),"selected blobs",len(keys),"missing",len(missing),flush=True)
    for i in range(0,len(missing),512):
        fetch_env={k:v for k,v in env.items() if k!="GIT_NO_LAZY_FETCH"}
        subprocess.run(cmd+["-c","fetch.negotiationAlgorithm=noop","fetch","--quiet","--no-tags","--no-write-fetch-head","--no-auto-maintenance","--filter=blob:none","origin","--stdin"],input=b"\n".join(missing[i:i+512])+b"\n",env=fetch_env,check=True)
    proc=subprocess.Popen(cmd+["--no-lazy-fetch","cat-file","--batch"],stdin=subprocess.PIPE,stdout=subprocess.PIPE,env=env)
    fingerprints=set();raw_inputs={};raw_records=[];sources=[];csv_count=0
    for key in keys:
        proc.stdin.write(key.encode()+b"\n");proc.stdin.flush()
        oid,kind,length=proc.stdout.readline().split()
        assert kind==b"blob" and oid.decode()==key
        data=proc.stdout.read(int(length));assert proc.stdout.read(1)==b"\n"
        path=objects[key];b=data
        if path.endswith(".gz"):b=gzip.decompress(b)
        if path.endswith(".json.z"):
            import zlib
            b=zlib.decompress(b)
        for word in set(WORDS.findall(b)):
            if len(word)<=64:words.setdefault(word.decode(),("literal",path,key))
        if path.endswith((".py",".m",".json",".yml",".yaml",".md")) and (b"'L'" in b or b'"L"' in b):
            for entry in LIST.finditer(b):
                w=b"".join(re.findall(rb"[LH]",entry.group())).decode()
                words.setdefault(w,("scene_list",path,key))
        # Hash metadata can include conservative extra exclusions. Only exact matches count.
        fingerprints.update(h.decode() for h in HASH.findall(b))
        if path.endswith((".csv",".csv.gz")):
            csv_count+=1
            header=set(b.split(b"\n",1)[0].strip().lower().split(b","))
            if {b"stream",b"kind",b"release_tick",b"deadline_tick"}<=header:
                rows=list(csv.DictReader(io.StringIO(b.decode("utf-8-sig"))))
                if rows:
                    # Original order, plus release-order canonicalization for reordered exports.
                    traffic=norm(rows);ordered=norm(sorted(rows,key=lambda r:(int(r["release_tick"]),r["stream"])))
                    raw_inputs[sha(b)]=path;fingerprints.update((traffic,ordered))
                    raw_records.append(dict(path=path,git_blob=key,requests=len(rows),csv_sha256=sha(b),traffic_sha256=traffic,release_sorted_sha256=ordered))
        sources.append(dict(path=path,git_blob=key,bytes=len(data)))
    proc.stdin.close();assert proc.wait()==0
    (REG/"exclusion_words.csv").write_bytes(table([dict(word=w,source=kind,path=p,git_blob=k) for w,(kind,p,k) in sorted(words.items())]))
    (REG/"historical_request_files.csv").write_bytes(table(raw_records))
    for name,rows in (("history_objects.csv.gz",sources),):
        (REG/name).write_bytes(gzip.compress(table(rows),mtime=0))
    assert raw_records and fingerprints
    # Check old representative inputs byte-for-byte before generating any new input.
    sys.path.insert(0,str(profiles))
    from profiles import requests,CFG
    def generate(label,word):
        CFG["instances"][label]=[list(word),1,35,1]
        rows=requests(label)
        assert len(rows)==60*word.count("L")+100*word.count("H") and all(r["deadline_ms"]-r["release_ms"]==300 for r in rows)
        return rows,table(rows)
    old=HERE.parent/"ch4_twelve_quota_confirm/results/inputs"
    for p in sorted(old.glob("*.json")):
        o=json.loads(p.read_bytes());rr,bb=generate(o["case"],o["word"])
        assert sha(bb)==o["input_sha256"] and norm(rr)==o["traffic_sha256"] and o["word"] in words
    chosen=[];decisions=[]
    for n in (8,10,12,16):
        minority=(n+1)//3
        for group,h in (("light",minority),("balanced",n//2),("heavy",n-minority)):
            combos=[]
            for ix in itertools.combinations(range(n),h):
                w="".join("H" if j in ix else "L" for j in range(n))
                combos.append((sha(("ch4-independent-final/v1/"+w).encode()),w))
            for rank,(digest,w) in enumerate(sorted(combos),1):
                code=f"N{len(chosen)+1:02d}";label=code+"_"+w+"_T35"
                rows,b=generate(label,w);th=norm(rows);bh=sha(b)
                reason="used_word" if w in words else "used_csv" if bh in fingerprints or bh in raw_inputs else "used_traffic" if th in fingerprints else "selected"
                decisions.append(dict(case=code,windows=n,group=group,rank=rank,word=w,sort_hash=digest,csv_sha256=bh,traffic_sha256=th,decision=reason))
                if reason!="selected":continue
                filename=label+".csv";(REG/"inputs"/filename).write_bytes(b)
                chosen.append(dict(index=len(chosen),case=label,id=code,word=w,ambient=35,input=filename,input_sha256=bh,traffic_sha256=th,
                    requests=len(rows),windows=n,horizon_ticks=n*10000+3010,group=group,light=n-h,heavy=h,over_1280=len(rows)>1280))
                words[w]=("new",filename,"");fingerprints.update((bh,th));break
            else:raise RuntimeError(("stratum exhausted",n,group))
    (REG/"selection.csv").write_bytes(table(decisions));dump(REG/"cases.json",{"cases":chosen})
    dump(REG/"audit.json",dict(remote_branches=len(refs),reachable_commits=int(git("rev-list","--count","--all")),historical_paths=len(paths),history_stream_sha256=sha(history),
        scanned_unique_blobs=len(keys),materialized_missing=len(missing),csv_or_gz_csv=csv_count,request_blobs=len(raw_records),historical_words=len(words)-len(chosen),
        fingerprint_metadata_count=len(fingerprints)-2*len(chosen),source_profile_sha256=sha((profiles/"profiles.py").read_bytes()),
        prep_wall_s=time.perf_counter()-started,python_cpu_s=time.process_time()-cpu))
    print([(o["id"],o["word"],o["requests"]) for o in chosen],flush=True)
if __name__=="__main__":
    ap=argparse.ArgumentParser();ap.add_argument("mirror",type=Path);ap.add_argument("profiles",type=Path);ap.add_argument("--alternate")
    opts=ap.parse_args();main(opts.mirror,opts.profiles.resolve(),opts.alternate)
