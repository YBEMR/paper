"""Offline sensitivity to the identified host maintenance interval; no reruns."""
import json
from statistics import median
from evaluate import OUT,read,write,key,ARMS,CASES
from verify import obj
def main():
    incident=json.loads((OUT/"host_overlap.json").read_bytes())
    origin=incident["epoch_minus_monotonic_s"]
    margin=incident["uncertainty_s"]
    lo=incident["start_epoch"]-origin-margin
    hi=incident["suspension_confirmed_by_epoch"]-origin+margin
    touched=set();rows=[]
    for r in read("cells"):
        c,a,i=key(r);rc=obj(OUT/"audit"/c/f"r{i}-{a}"/"receipt.json.gz")
        s=rc["start"];e=s+rc["wall"]
        overlap=max(0,min(e,hi)-max(s,lo))
        if overlap:touched.add((c,a,i))
        rows.append(dict(case=c,arm=a,rep=i,host_pack_possible_overlap_s=overlap))
    write("host_overlap_cells",rows)
    affected_reference={c for c,a,i in touched if a=="Ch3-60"}
    contrasts=[]
    for a in ARMS[1:]:
        paired=[r for r in read("paired") if r["other"]==a and (r["case"],"Ch4",int(r["rep"])) not in touched and (r["case"],a,int(r["rep"])) not in touched]
        for g in ("first","strict","tol01"):
            sample=[r for r in paired if g=="first" or r["case"] not in affected_reference]
            both=[float(r[g+"_saved_s"]) for r in sample if r[g+"_outcome"]=="both"]
            contrasts.append(dict(other=a,goal=g,remaining_pairs=len(sample),ch4_hit=sum(r[g+"_outcome"] in ("both","Ch4_only") for r in sample),other_hit=sum(r[g+"_outcome"] in ("both","other_only") for r in sample),both=len(both),paired_median_saved_s=median(both) if both else None))
    write("host_sensitivity",contrasts)
if __name__=="__main__":main()

