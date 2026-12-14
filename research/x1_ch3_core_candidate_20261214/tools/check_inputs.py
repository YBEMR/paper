"""Verify the frozen inputs, previous Core logs, and all control links before running."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from evidence import *


def main():
    archive=rows(REF/"freeze/conditions.csv")
    matrix={r["tag"]:r for r in rows(REF/"confirmation/check384_regression.csv")}
    reference={r["tag"]:r for r in archive if r["panel"]!="controlled"}
    lookup={r["tag"]:r for r in rows(REF/"freeze/controlled_five.csv")}
    controls={r["run"]:r for r in rows(REF/"synthesis/controlled.csv")}
    logs=cores()
    derived={r["tag"]:r for r in rows(PREV/"tables/quality.csv") if r["arm"]=="Core"}
    assert len(archive)==127 and len(logs)==109 and logs.keys()==reference.keys()==matrix.keys()==derived.keys()
    assert len(lookup)==18 and lookup.keys()==controls.keys()
    for r in rows(PREV/"reference_sha256.csv"):
        assert sha(REF/r["relative_path"])==r["sha256"]
    manifest=data(REF/"freeze/manifest.json")["files"]
    for key,digest in manifest.items():
        if key.startswith("research/"+REF.name+"/"):
            assert sha(REF/key.split("/",2)[2])==digest
    cases={}; links=collections.defaultdict(list); audit=[]
    for t,r in reference.items():
        a=receipt(matrix[t]["source"]); c=a["case"]; v=logs[t]; d=derived[t]
        assert r["source_receipt"]==matrix[t]["source"]
        assert keycase(c)==from_table(r), (t,keycase(c),from_table(r))
        assert v["input_hash"]==d["input_hash"]==r["jobs_hash"]==a["jobs_hash"]==matrix[t]["jobs_hash"]
        assert v["status"]==d["status"]==a["status"]==r["status"]==matrix[t]["status"]
        assert (v["winner"] or "")==d["winner"]==(a["winner"] or "")==r["winner"]==matrix[t]["winner"]
        assert v["J"]==maybe(d["J"])==maybe(r["J"])==a["J"]==maybe(matrix[t]["J"])
        assert v["picks"]==(a.get("picks") or []) and d["same_picks"]=="True"
        assert v["joint"]==d["joint_hash"] and hashobj(v["seeds"])==d["seeds_hash"]
        assert v["upper"]==maybe(d["upper_C"]) and v["peak"]==maybe(d["peak_C"])
        assert v["checks"]==int(d["checks"])<=384
        assert v["limit"]==r["limit_C"] or float(v["limit"])==float(r["limit_C"])
        if v["status"]=="safe":
            assert v["upper"]<=float(v["limit"])-1e-7 and v["used"]["norm_checks"]>0
        cases[t]=c
        key=hashobj([keycase(c),r["jobs_hash"]]);links[key].append(t)
        audit.append(dict(tag=t,full_input_hash=key,jobs_hash=r["jobs_hash"],orig=r["source_receipt"],core=v["source"],
                          status=v["status"],plan=v["winner"],J=v["J"],peak=v["peak"],upper=v["upper"],
                          checks=v["checks"],old_checks=r["screen_checks"],seeds=len(v["seeds"]),picks=len(v["picks"]),
                          picks_hash=hashobj(v["picks"]),picks_equal=True,plan_equal=True,J_equal=True))
    assert sum(v["status"]=="safe" for v in logs.values())==104
    stored=controlled(); joins=[]; extra=[]
    for r in archive:
        if r["panel"]!="controlled":continue
        t=r["tag"]; reg=controls[t]; seed=lookup[t]
        assert reg["jobs_hash"]==r["jobs_hash"]==seed["jobs_hash"]
        # Recreate the frozen controls.config transform with the original control table.
        template=reg["case"] if reg["case"] not in ("size2","size8","mix60","mix100") else "PHHI"
        if template not in cases:
            raise ValueError((t,template))
        c=dict(cases[template],id=reg["case"],counts=json.loads(reg["counts"]),scene_s=int(reg["scene_s"]),
               history_period=int(reg["history_period"]) if reg["history_period"] else None,
               limit_C=float(reg["limit_C"]),ambient_C=float(reg["ambient_C"]))
        assert keycase(c)==from_table(r),(t,c,from_table(r))
        key=hashobj([keycase(c),r["jobs_hash"]]);matches=links.get(key,[])
        s=seed["source"]; a=None
        if matches:
            assert s.startswith("check384_regression.csv#") and s.split("#")[1] in matches
            origin=s.split("#")[1];a=reference[origin]
            assert all(r[k]==a[k] for k in ["winner","J","status","upper_C","peak_C","jobs_hash"])
        else:
            assert s=="controlled_entry"
            a=stored[t]; backup=controls_archive(r)
            assert keycase(a["case"])==keycase(backup["case"])==keycase(c)
            assert a["jobs_hash"]==backup["jobs_hash"]==r["jobs_hash"]
            assert a["J"]==maybe(r["J"]) and a["status"]==r["status"] and (a["winner"] or "")==r["winner"]
            assert a["checks"]==int(r["screen_checks"])
            c=a["case"];origin="";extra.append(t)
        cases[t]=c
        joins.append(dict(tag=t,full_input_hash=key,matching_registered="|".join(matches),reuse_tag=origin,
                          jobs_hash=r["jobs_hash"],control_source=s,run_required=int(not matches),
                          physical_input=json.dumps(keycase(c),sort_keys=True,separators=(",",":"))))
    assert len(extra)==8 and set(extra)==set(stored)
    write(OUT/"prior_109.csv",audit)
    write(OUT/"control_links.csv",joins)
    dump(ALG/"cases.json",cases)
    dump(OUT/"scope.json",dict(independent=extra,acceptance=REPS))
    print("checked",len(logs),collections.Counter(x["status"] for x in logs.values()),
          "controls",len(joins)-len(extra),len(extra),"check differences",sum(int(r["old_checks"] or 0)!=r["checks"] for r in audit))


if __name__=="__main__":
    main()
