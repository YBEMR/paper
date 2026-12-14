"""Rebuild each archived effort record and recompute historical paired statistics."""
import sys,statistics,math
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from evidence import *
sys.path.insert(0,str(REF/"freeze"))
from budget import budget_rows
from statistics import mean,median


def equal(x,y):
    if x in ("",None):return y in (None,"")
    return y not in ("",None) and abs(float(x)-float(y))<1.e-9


def audit():
    tab={r["tag"]:r for r in rows(ROOT/"migration.csv")}
    inputs=data(ALG/"cases.json")
    tr={(r["tag"],r["arm"],r["rep"]):r for f in sorted(OUT.glob("trajectory_*.csv")) for r in rows(f)}
    budgets=budget_rows()
    old=rows(REF/"freeze/baseline_budget_audit.csv")
    assert len(old)==len(budgets)==669
    for new,origin in zip(budgets,old):
        assert {k:str(v) if v is not None else "" for k,v in new.items()}==origin
    registered={(r["case"],r["arm"]):r for r in rows(REF/"comprehensive/registered.csv")}
    flows={(r["case"],r["arm"]):r for r in rows(REF/"multiscene/flows.csv")}
    pairs=rows(REF/"freeze/baseline_pairs.csv")
    rng=rows(REF/"freeze/random_seeds.csv")
    audits=[];details=[]
    for r,b in zip([r for r in pairs if r["arm"]!="Random median"]+rng,old,strict=True):
        t=r["tag"];a=r["arm"]; k=r.get("rep",""); key=(t,a,k)
        s=r["source"];m=tab[t];cfg=keycase(inputs[t])
        assert key==(b["tag"],b["arm"],b["rep"])
        assert r["jobs_hash"]==b["jobs_hash"]==m["jobs_hash"]
        assert r["baseline_winner"]==b["winner"]
        assert m["status"]==r["status"] and m["core_hash"]==r["winner"]
        src=s; cert={}; win=r["baseline_winner"]
        if s.startswith("common_history:"):
            assert not win and m["status"]=="invalid_history"
            c=inputs[t]; j=m["jobs_hash"]; w=None
        elif s.startswith("comprehensive/runs.csv#"):
            loc=s.split("#")[1]+".json.gz"
            d=packet(REF/"comprehensive/evidence.json.gz")[loc]
            rg=next(v for v in rows(REF/"comprehensive/runs.csv") if v["run"]+".json.gz"==loc)
            c=dict(d["case"],limit_C=float(rg["limit_C"]),ambient_C=float(rg["ambient_C"]))
            assert c["limit_C"]==d.get("limit",80) and c["ambient_C"]==d.get("ambient",35)
            j=d["jobs_hash"]; w=d["winner"]; cert=d["certificate"] or {}
            src="comprehensive/evidence.json.gz#"+loc
        elif s.startswith("synthesis/"):
            d=packet(REF/"synthesis/evidence/heavy_8.json.gz")[s.split("/",1)[1]]
            c=d["config"];j=d["jobs_hash"];w=d["winner"];cert={"J":d["J"],"peak":d["peak_C"],"upper":d["upper_C"]}
            src="synthesis/evidence/heavy_8.json.gz#"+s.split("/",1)[1]
        else:
            if s.startswith("evidence/"):src="release/"+s
            elif s=="comprehensive/registered.csv":
                item=registered[t,a]
                src=item["source"]
                assert item["winner"]==win and item["jobs_hash"]==m["jobs_hash"]
            elif s=="multiscene/flows.csv":
                item=flows[t,a]
                assert item["winner"]==win and item["jobs_hash"]==m["jobs_hash"]
                src="multiscene/results/"+t+".json.gz"
            else:raise ValueError(s)
            d=packet(REF/src)
            c=d["case"];j=d["jobs_hash"];method=d["methods"][a]
            w=method["winner"];cert=method.get("certificate") or d.get("certificates",{}).get(w,{})
        assert keycase(c)==cfg,(key,c,cfg)
        assert j==m["jobs_hash"] and (w or "")==win,(key,s,w,win)
        if win:
            assert r["baseline_status"]=="safe" and equal(cert["J"],r["baseline_J"]) and equal(cert["peak"],r["baseline_peak_C"]),(key,cert,r)
            assert cert["upper"]<=cfg["limit_C"]+1.e-7
        old_saving=maybe(r["saving_pct"])
        saving=100*(1-float(m["core_J"])/float(r["baseline_J"])) if win and m["core_J"] else None
        assert equal(saving,old_saving)
        rec=tr.get(key,{})
        verdict=rec.get("verdict","no_delivery")
        if win:assert verdict in ("safe","no_plan")
        purpose={"CAuWS-based":"共同候选排序","Niknafs-based":"共同候选排序",
                 "CAuWS+joint":"共同候选加全流调频","Niknafs+joint":"共同候选加全流调频",
                 "Zhou-based":"逐请求适配","Li-based":"逐请求适配","Random":"固定种子随机搜索",
                 "Reference-rank":"参考能耗排序","Reference-objective":"参考目标调频"}[a]
        note={"safe":"同输入独立复积分并通过无穷范数认证","no_plan":"保留历史对照，统一复核需找回排程或原参数复跑这一行",
              "no_delivery":"保留原失败分类，不计入配对均值"}[verdict]
        audits.append(dict(**b,source_receipt=src,role=purpose,seed=r.get("seed",""),input_hash=m["full_input_hash"],
                    input_equal=True,budget_equal=True,baseline_status=r["baseline_status"],baseline_J=r["baseline_J"],
                    core_status=m["status"],core_J=m["core_J"],core_hash=m["core_hash"],historical_paired=saving is not None,
                    original_saving_pct=old_saving,delta_pct_point=saving-old_saving if saving is not None else None,
                    saving_pct=saving,old_upper_C=cert.get("upper"),event_C=rec.get("event_peak_C"),norm_upper_C=rec.get("norm_upper_C"),
                    replay=verdict,abs_error_J=rec.get("abs_error_J"),plan_source=rec.get("source"),historical_reuse=True,
                    search_certificate="入口拦截" if s.startswith("common_history:") else "旧认证路径，未改内部选择",
                    action=note))
    assert len(audits)==669
    write(ROOT/"baseline_review.csv",audits)
    write(OUT/"missing_baseline_plans.csv",[r for r in audits if r["replay"]=="no_plan"])
    grouped=collections.defaultdict(list)
    for r in pairs:
        t=r["tag"]; m=tab[t]
        assert m["full_input_hash"]==hashobj([keycase(inputs[t]),r["jobs_hash"]])
        if r["arm"]=="Random median":
            samples=[v for v in rng if v["tag"]==t]
            assert len(samples)==3
            for col in ("baseline_J","baseline_peak_C"):
                assert equal(median(float(v[col]) for v in samples),r[col])
        saving=100*(1-float(m["core_J"])/float(r["baseline_J"])) if m["core_J"] and r["baseline_J"] else None
        assert equal(saving,r["saving_pct"])
        dJ=float(m["core_J"])-float(r["baseline_J"]) if saving is not None else None
        line=dict(r,status=m["status"],J=m["core_J"],peak_C=m["sample_C"],event_C=m["event_peak_C"],
                  original_saving_pct=r["saving_pct"],core_minus_baseline_J=dJ,
                  same_schedule=(m["core_hash"]==r["baseline_winner"]) if r["baseline_winner"] and m["core_hash"] else None,
                  comparison_1e_7J=(None if dJ is None else "tie" if abs(dJ)<=1e-7 else "win" if dJ<0 else "loss"),
                  upper_C=m["core_upper_C"],winner=m["core_hash"],saving_pct=saving,core_source=m["core_source"])
        details.append(line)
        for family in {r["family"],"all"}:grouped[r["scope"],family,r["arm"]].append(line)
    write(OUT/"pairs.csv",details)
    result=[]
    for orig in rows(REF/"freeze/baseline_summary.csv"):
        g=grouped[orig["scope"],orig["family"],orig["arm"]]
        both=[r for r in g if r["saving_pct"] is not None]
        val=[r["saving_pct"] for r in both]
        new=dict(n=len(g),safe=sum(r["status"]=="safe" for r in g),baseline_safe=sum(r["baseline_status"]=="safe" for r in g),
            paired=len(both),mean_saving_pct=mean(val) if both else None,min_saving_pct=min(val,default=None),
            **{dest:mean(float(r[k]) for r in both) if both else None for dest,k in
             (("mean_J","J"),("baseline_mean_J","baseline_J"),("mean_peak_C","peak_C"),("baseline_mean_peak_C","baseline_peak_C"))})
        for k,num in new.items():assert equal(num,orig[k]),(orig,k,num)
        result.append(dict(orig,**new,median_saving_pct=median(val) if val else None,
                strict_wins=sum(v>0 for v in val),strict_ties=val.count(0),strict_losses=sum(v<0 for v in val),
                wins_over_1e_7J=sum(r["comparison_1e_7J"]=="win" for r in both),
                ties_within_1e_7J=sum(r["comparison_1e_7J"]=="tie" for r in both),
                losses_over_1e_7J=sum(r["comparison_1e_7J"]=="loss" for r in both),
                historical_mean_pct=orig["mean_saving_pct"],
                delta_mean_pct_point=mean(val)-float(orig["mean_saving_pct"]) if both else None,
                common_safe_tags="|".join(sorted(r["tag"] for r in both))))
    assert len(result)==96 and len(details)==631
    write(OUT/"baseline_summary.csv",result)
    print("verified",len(audits),"historical results",collections.Counter(r["replay"] for r in audits))
    print([(r["arm"],r["paired"],round(r["mean_saving_pct"],5),r["strict_losses"]) for r in result if r["scope"]=="formal" and r["family"]=="all"])


if __name__=="__main__":audit()
