"""Summarize completed native certificates with the original phase cutoffs."""

from collections import Counter, defaultdict, deque
import hashlib
import json


CUTS = (5,10,20,30,45,55,60)
COMPONENTS = ("base_J","activity_J","switch_J","temperature_J","external_J")


def events(path):
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_bytes().splitlines(keepends=True)
            if line.endswith(b"}\n")]


def summarize(directory, case, receipt, historical):
    deliveries = defaultdict(deque)
    for e in events(directory/"delivery.jsonl"):
        deliveries[e["stream"],e["plan"],e["logged_t"]].append(e["t"])
    certificates = []
    search = events(directory/"search.jsonl")
    for name, sequence in (("search",search),("refine",events(directory/"refine.jsonl"))):
        for e in sequence:
            if e["event"]!="certificate":
                continue
            p = e["point"]
            stamped = deliveries[name,p["plan"],e["t"]]
            delivered = stamped.popleft() if stamped else None
            if delivered is not None:
                assert delivered>=e["t"]>=0
            certificates.append(dict(**p,stream=name,t=delivered,logged_t=e["t"],
                                     stage=e.get("stage","search/physical"),
                                     outside=p["plan"] not in historical))
    assert all(not remaining for remaining in deliveries.values())
    end = min(receipt["bound"],receipt["wall"])
    assert receipt["bound"]==60
    cutoff = 55 if any(p["stream"]=="search" and p["status"]=="SAFE" and
                       p["t"] is not None and p["t"]<min(55,end) for p in certificates) else end
    delivered = sorted((p for p in certificates if p["t"] is not None and
                        p["t"]<=(min(end,cutoff) if p["stream"]=="search" else end)),key=lambda p:p["t"])
    safe = [p for p in delivered if p["status"]=="SAFE"]
    outside = [p for p in safe if p["outside"]]
    ladder = []
    for p in safe:
        if not ladder or p["bounds"][1]<ladder[-1]["bounds"][0]:
            ladder.append(p)
    last = ladder[-1] if ladder else None
    if last:
        root = "search/physical" if last["stream"]=="search" else last["stage"]
        witness = directory/root/"evidence"/case["case"]/last["plan"]
        assert hashlib.sha256((witness/"plan.json").read_bytes().strip()).hexdigest()==last["plan"]
        certified = json.loads((witness/"certificate.json").read_bytes())
        assert (witness/"trace.npz").stat().st_size and certified["metrics"]["status"]=="SAFE"
        assert certified["metrics"]["E_J"]==last["J"] and last["peak"]<=80 and last["slack"]>=0
    states = Counter(p["status"] for p in delivered)
    unique_search = Counter(
        p["status"] for p in {p["plan"]:p for p in delivered if p["stream"]=="search"}.values())
    outcome = ("SAFE" if safe else "fault" if receipt["reason"]=="fault" else
               "budget_without_safe" if receipt["reason"]=="wall" else "natural_without_safe")
    seq = events(directory/"optimization.jsonl")
    proposals = [e for e in seq if e["event"]=="end" and e["t"]<=end and e["point"] is not None]
    by_seed = {p["plan"]:p for p in delivered}
    applied = []
    for event in proposals:
        if event["seed"] in by_seed:
            seed = by_seed[event["seed"]]
            after = event["point"]
            applied.append(dict(seed=seed["plan"],new=after["plan"],seed_status=seed["status"],
                                new_status=after["status"],before_J=seed["J"],after_J=after["J"],
                                before_E35_J=seed["J"]-seed["energy"]["temperature_J"],
                                after_E35_J=after["e35"],
                                before_temperature_J=seed["energy"]["temperature_J"],
                                after_temperature_J=after["energy"]["temperature_J"]))
    row = dict(case=receipt["case"],method=receipt["arm"],repeat=receipt["rep"],order=receipt["order"],
               core=receipt["core"],wall_s=receipt["wall"],cpu_s=receipt["cpu_s"],stop=receipt["reason"],
               outcome=outcome,safe=int(bool(safe)),certified=len(delivered),hot=states["HOT"],
               out_of_model=states["OUT_OF_MODEL"],unresolved=states["UNRESOLVED"],
               unique_search_certified=sum(unique_search.values()),unique_search_hot=unique_search["HOT"],
               search_hot_ratio=unique_search["HOT"]/sum(unique_search.values()) if unique_search else None,
               unique_new_safe=len({p["plan"] for p in outside}),
               unique_new_search_safe=len({p["plan"] for p in outside if p["stream"]=="search"}),
               first_safe_s=safe[0]["t"] if safe else None, first_new_safe_s=outside[0]["t"] if outside else None,
               first_plan=safe[0]["plan"] if safe else None, best_plan=last["plan"] if last else None,
               best_energy_J=last["J"] if last else None, best_peak_C=last["peak"] if last else None,
               **{"safe_at_"+str(t):int(bool(safe) and safe[0]["t"]<=t) for t in CUTS})
    for k in COMPONENTS:
        row[k] = last["energy"][k] if last else None
    candidate_groups = events(directory/"candidate_groups.jsonl")
    row.update(search_groups=len(candidate_groups),
               search_legal=sum(group["valid"] for group in candidate_groups),
               dp_certified_proposals=len(applied),
               dp_hot_to_safe=sum(p["seed_status"]=="HOT" and p["new_status"]=="SAFE" for p in applied),
               dp_safe_to_hot=sum(p["seed_status"]=="SAFE" and p["new_status"]=="HOT" for p in applied))
    return row,dict(eligible=delivered,incumbents=ladder,optimization_pairs=applied,
                    all_certificates=len(certificates),installation=events(directory/"bindings.jsonl"),
                    last_search_event=search[-1] if search else None)


def beam_comparison(left,right):
    def by_window(path):
        result = defaultdict(list)
        for e in events(path/"beam.jsonl"):
            result[e["width"],e["window"]].append(e)
        return {(width,window,index):e for (width,window), rows in result.items()
                for index,e in enumerate(rows)}
    a,b = by_window(left),by_window(right)
    rows = []
    for width,window,index in sorted(a.keys() & b.keys()):
        key = (width,window,index)
        sa,sb = ({s["id"]:s for s in row[key]["states"]} for row in (a,b))
        common = sa.keys() & sb.keys()
        # The identity comparison concerns surviving native beam states.
        # A different parent history can also change the available candidates.
        rows.append(dict(width=width,window=window,visit=index,full_pool=a[key]["pool"],
                         other_pool=b[key]["pool"],full_kept=len(sa),other_kept=len(sb),
                         common_kept=len(common),jaccard=len(common)/len(sa.keys()|sb.keys()),
                         identical_order=int(list(sa)==list(sb))))
    return rows
