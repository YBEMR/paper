"""Replay a common electrical candidate pool, plus continuous and steady controls."""
from collections import defaultdict
from functools import lru_cache
from hashlib import sha256
from itertools import combinations, product
import sys

import numpy as np

from network import OUT, REG, MODE, Plant, catalog, physical, topology
from cross_validation import Replay, action, csv_rows, decode, model_data, phase_book, recipe_text, save, write
from screen import stock
from thermal import verify_schedule


@lru_cache(None)
def electrical():
    _, capacity, variants = model_data(REG["profile"], "uniform", MODE, "1")
    return variants["frozen"], capacity, phase_book(REG["profile"], MODE)


def plain_ledger(replay, schedule, left, right):
    a, b, q = replay.slice(schedule, left, right)
    switched = [(t, f) for t, _, resource, f in schedule.switches if resource == 1]
    times = np.array([-np.inf, *(round(t,11) for t, _ in switched)])
    idx = np.array([replay.model.gpus.index(schedule.initial[0]), *
                    (replay.model.gpus.index(f) for _, f in switched)], dtype=np.int64)
    return a, b, q, idx[np.searchsorted(times,a+5e-12,side="right")-1]


def chop(ledger, left, right):
    a,b,q,k = ledger
    use = (a < right-1e-12) & (b > left+1e-12)
    return np.maximum(a[use], left), np.minimum(b[use], right), q[use], k[use]


def attach(net, ledger):
    a,b,q,k = ledger
    return a,b,q @ net.inject.T,k


def ranked(grid, allowed, networks):
    q = grid.heat[allowed]
    watts = q.sum(1)
    quotas = grid.quota[allowed]
    measures = [watts, grid.utilization[allowed].max(1)]
    measures += [(q @ net.response[:3].T).max(axis=1) for net in networks]
    measures += [quotas[:,2]+quotas[:,3], -quotas[:,2]-quotas[:,3]]
    return [allowed[np.lexsort((allowed, watts, value))] for value in measures]


def freeze_pool(fixed_pair=None, output=None):
    platform, capacity, phases_by_flow = electrical()
    nets = topology()
    criteria = [nets[x] for x in ("nominal","matched_local_heat","local","p1_migration")]
    previous = stock()
    frozen = []
    fixed = REG["fixed_pair_MHz"] if fixed_pair is None else fixed_pair
    for flow in REG["flows"]:
        phases = phases_by_flow[flow]
        replay = Replay(platform,phases)
        for mode in (("fixed","free") if fixed_pair is None else ("fixed",)):
            recipes = defaultdict(set)
            if mode == "free":
                for recipe, roles in previous[REG["profile"], MODE, flow].items():
                    recipes[recipe].update("archive:"+role for role in roles if role)
            orders = []
            for a,b,_ in phases:
                grid = capacity.grid(a,b)
                permitted = grid.capacity.copy()
                if mode == "fixed":
                    permitted &= np.all(grid.quota[:,:2]==fixed,axis=1)
                ids = np.flatnonzero(permitted)
                if not len(ids):
                    orders.append([])
                    continue
                ranks = ranked(grid,ids,criteria)
                choices = list(dict.fromkeys(int(r[0]) for r in ranks))
                for i in range(1, REG["pool"]["ranks_per_phase"]):
                    choices.extend(int(r[min(i, len(r)-1)]) for r in ranks)
                orders.append([action(grid.quota[i]) for i in
                               list(dict.fromkeys(choices))[:REG["pool"]["ranks_per_phase"]]])
            if all(orders):
                picked = [tuple(o[i % len(o)] for o in orders) for i in range(max(map(len,orders)))]
                picked.extend(product(*(o[:3] for o in orders)))
                for acts in picked:
                    seq = tuple(x for x, (_, _, t) in zip(acts, phases) for _ in range(t))
                    recipes[recipe_text(seq)].add("ranked")
            if not recipes:
                frozen.append(dict(flow=flow,pool=mode,recipe="",candidate="",
                                   source="no_capacity",timing_legal=False))
            for recipe, labels in sorted(recipes.items()):
                plan = replay.make(decode(recipe))
                slack = float(verify_schedule(plan,deadline_relevant=False))
                frozen.append(dict(flow=flow, pool=mode, recipe=recipe,
                                   candidate=sha256(recipe.encode()).hexdigest()[:16],
                                   source="|".join(sorted(labels)), timing_legal=slack>=-1e-9,
                                   slack_s=slack))
    target = OUT/"candidate_pool.csv.gz" if output is None else output
    save(target, frozen)
    print("pool:", len(frozen), "sha256:", sha256(target.read_bytes()).hexdigest(), flush=True)
    return frozen


def prepared(path=None):
    platform, _, phases_by_flow = electrical()
    rows = csv_rows(OUT/"candidate_pool.csv.gz" if path is None else path)
    plans = {}
    for row in rows:
        if row["timing_legal"]!="True":
            continue
        if row["candidate"] in plans:
            continue
        replay = Replay(platform,phases_by_flow[row["flow"]])
        schedule = replay.make(decode(row["recipe"]))
        horizon = replay.horizon+replay.tail
        ledger = plain_ledger(replay,schedule,0,horizon)
        allocation = tuple(int(x) for x in schedule.mapped)
        plans[row["candidate"]] = (replay, schedule, ledger, allocation)
    return rows, plans


def static(plant, capacity, phases_by_flow):
    rows = []
    unique = sorted(set((a,b) for flow in REG["flows"] for a,b,_ in phases_by_flow[flow]))
    for a,b in unique:
        grid = capacity.grid(a,b)
        for pool in ("fixed","free"):
            mask = grid.capacity.copy()
            if pool == "fixed":
                mask &= np.all(grid.quota[:,:2]==REG["fixed_pair_MHz"],axis=1)
            valid = np.flatnonzero(mask)
            context = dict(model=plant.setting.name,ambient_C=plant.ambient,pool=pool,A=a,B=b,
                           capacity_rows=len(valid))
            if not len(valid):
                rows.append(context|dict(power_legal=0,common_safe=0))
                continue
            q = grid.heat[valid]
            watts = q.sum(1)
            upper = grid.peak[valid].copy()
            theta = np.zeros((len(valid),len(plant.root)))
            for j, f in enumerate(plant.f):
                subset = grid.quota[valid,0]==f
                theta[subset] = plant.steady(q[subset],j)
                extra = plant.beta[j]*(theta[subset,1]-70.)
                watts[subset] += extra
                upper[subset] += extra
            hottest = theta[:,:3].max(1)
            p = np.flatnonzero(upper<=REG["power_limit_W"]+1e-6)
            okay = p[hottest[p]<=REG["compute_limit_C"]]
            tight = p[hottest[p]<=REG["tight_compute_limit_C"]]
            row = context|dict(power_legal=len(p),common_safe=len(okay),tight_safe=len(tight))
            if plant.setting.plate is not None:
                plate = theta @ plant.setting.plate
                row["native_safe"] = int(np.sum(plate[okay] <= REG["plate_limit_C"]))
            if len(p):
                low = p[np.lexsort((hottest[p],watts[p]))[0]]
                cool = p[np.lexsort((watts[p],hottest[p]))[0]]
                picked = [("lowest",low),("coolest",cool)]
                if len(okay):
                    picked.append(("safe",okay[np.argmin(watts[okay])]))
                for tag,i in picked:
                    row.update({f"{tag}_quota":action(grid.quota[valid[i]]).text,
                                f"{tag}_W":float(watts[i]),f"{tag}_peak_C":float(hottest[i]),
                                f"{tag}_gpu_C":float(theta[i,1]),f"{tag}_dla_C":float(theta[i,2])})
                row["gap_C"] = float(hottest[low]-hottest[cool])
            rows.append(row)
    return rows


def estimate(plant, initial, ledger):
    a,b,q,k = ledger
    dt = b-a
    length = dt.sum()
    alpha = (dt @ plant.beta[k])/length
    heat = dt @ q / length
    heat[1] += alpha*(plant.ambient-70)
    g = plant.g.copy()
    g[1,1] -= alpha
    eq = np.linalg.solve(g,heat)
    lam,v = np.linalg.eigh(-g/np.outer(plant.root,plant.root))
    return eq + (((initial-plant.ambient-eq)*plant.root@v)*np.exp(lam*length))@v.T/plant.root+plant.ambient


def predictor(plant, ledger, horizon, context):
    out = []
    for step in (.25,1.):
        y = plant.initial
        for t in np.arange(0,horizon,step):
            led = chop(ledger,t,t+step)
            end, read, _, peaks, _ = plant.calc(led,y)
            projected = estimate(plant,y,led)
            projected_peak = np.maximum(y,projected)
            out.append(context|dict(bin_s=step, t_s=float(t),
                      endpoint_abs_error_C=float(np.max(abs(end-projected))),
                      gpu_signed_end_error_C=float(projected[1]-end[1]),
                      gpu_peak_underestimate_C=float(peaks[1]-projected_peak[1]),
                      compute_peak_underestimate_C=float(read["hot_hi_c"]-max(projected_peak[:3])),
                      projected_peak_C=float(max(projected_peak[:3])),
                      actual_peak_C=read["hot_hi_c"]))
            y = end
    return out


def summarize(rows, allocations, context):
    pool = [x for x in rows if x["status"] not in ("power", "unresolved")]
    safe = [x for x in pool if x["status"]=="safe"]
    result = context|dict(candidate_ct=len(rows), power_legal=len(pool), common_safe=len(safe),
                         unresolved=sum(x["status"]=="unresolved" for x in rows),
                         tight_safe=sum(x["tight_status"]=="safe" for x in rows))
    if rows and rows[0]["native_status"] is not None:
        result["native_safe"] = sum(x["native_status"]=="safe" for x in rows)
        result["native_only_rejects"] = sum(x["status"]=="safe" and x["native_status"]=="hot" for x in rows)
    if pool:
        low = min(pool,key=lambda r:(r["energy_j"],r["hot_hi_c"],r["candidate"]))
        cool = min(pool,key=lambda r:(r["hot_hi_c"],r["energy_j"],r["candidate"]))
        result.update(gap_C=float(low["hot_hi_c"]-cool["hot_hi_c"]),lowest_status=low["status"])
        picks = [("lowest",low),("coolest",cool)]
        if safe:
            best = min(safe,key=lambda r:(r["energy_j"],r["hot_hi_c"],r["candidate"]))
            picks.append(("safe",best))
            result.update(mapping_changed=allocations[low["candidate"]]!=allocations[best["candidate"]],
                          safe_energy_penalty_J=best["energy_j"]-low["energy_j"])
        for n,r in picks:
            result.update({f"{n}_id":r["candidate"], f"{n}_J":r["energy_j"],f"{n}_C":r["hot_hi_c"],
                           f"{n}_GPU_count":r["gpu_count"]})
    return result


def comparison(fixed):
    groups = defaultdict(dict)
    for row in fixed:
        groups[row["model"],row["ambient_C"],row["flow"],row["pool"]][row["candidate"]] = row
    result=[]
    for (model,temp,flow,pool),after in groups.items():
        if next(iter(after.values()))["feedback"]=="zero":
            continue
        if model.startswith("joint_") or model.startswith("local_joint_"):
            zero=model.rsplit("_", 1)[0]+"_zero"
            if model.endswith("resnet_mean008"):
                zero=model.removesuffix("resnet_mean008")+"zero"
        else:
            zero="local" if model.startswith("local_") else "nominal"
        before=groups.get((zero,temp,flow,pool))
        if not before:
            continue
        assert before.keys()==after.keys()
        keys=sorted(after)
        flips=[]
        for a,b in combinations(keys,2):
            d=before[a]["energy_j"]-before[b]["energy_j"]
            e=after[a]["energy_j"]-after[b]["energy_j"]
            if d*e<0 and min(abs(d),abs(e))>1e-6:
                flips.append((abs(d-e),a,b,d,e))
        diff=sum(before[x]["status"]!=after[x]["status"] for x in keys)
        row=dict(model=model,baseline=zero,ambient_C=temp,flow=flow,pool=pool,
                 candidate_pairs=len(keys)*(len(keys)-1)//2,ranking_flips=len(flips),
                 status_changes=diff)
        if flips:
            _,a,b,d,e=max(flips)
            row.update(witness_a=a,witness_b=b,delta_before_J=d,delta_after_J=e)
        result.append(row)
    return result


def run_screen(group):
    platform, capacity, phases_by_flow = electrical()
    nets, _ = catalog()
    records, prepared_data = prepared()
    groups = defaultdict(list)
    for row in records:
        groups[row["flow"],row["pool"]].append(row)
    allocations = {k:x[-1] for k,x in prepared_data.items()}
    fixed, summaries, steady, checks, pred = [],[],[],[],[]
    for net in nets.values():
        if (group=="topology") != (net.group=="topology"):
            continue
        for temp in REG["ambient_C"]:
            plant = Plant(platform,net,temp)
            steady.extend(static(plant,capacity,phases_by_flow))
            recalc={}
            for (flow,pool), members in groups.items():
                out=[]
                for row in members:
                    candidate=row["candidate"]
                    if row["timing_legal"]!="True":
                        continue
                    replay,schedule,raw,allocation = prepared_data[candidate]
                    ctx=dict(model=net.name,group=net.group,feedback=net.feedback,ambient_C=temp,
                             flow=flow,candidate=candidate,gpu_count=allocation.count(0))
                    if candidate not in recalc:
                        ledger=attach(net,raw)
                        end, got, _, _, _=plant.qualify(ledger)
                        nominal=float((raw[1]-raw[0]) @ raw[2].sum(axis=1))
                        if net.feedback=="zero":
                            np.testing.assert_allclose(got["energy_j"],nominal,atol=2e-7,rtol=0)
                        got.update(reference_J=nominal,feedback_J=got["energy_j"]-nominal)
                        if len(phases_by_flow[flow])>1:
                            seam=phases_by_flow[flow][0][-1]
                            carry=plant.calc(chop(ledger,0,seam))
                            reset=plant.calc(chop(ledger,seam,replay.horizon+replay.tail))
                            continued=plant.calc(chop(ledger,seam,replay.horizon+replay.tail),carry[0])
                            got.update(seam_gpu_C=float(carry[0][1]),
                                carry_second_peak_C=continued[1]["hot_hi_c"],
                                reset_second_peak_C=reset[1]["hot_hi_c"],
                                reset_peak_C=max(carry[1]["hot_hi_c"],reset[1]["hot_hi_c"]),
                                inherited_second_delta_C=continued[1]["hot_hi_c"]-reset[1]["hot_hi_c"])
                        if pool=="free" and not out and flow=="mix_forward" and temp==35 and net.group=="topology":
                            check=plant.independent(ledger)
                            err=abs(check["energy_j"]-got["energy_j"])
                            assert err<2e-6,(net.name,err)
                            checks.append(ctx|dict(primary_status=got["status"],independent_status=check["status"],
                                               native_primary=got["native_status"],native_independent=check["native_status"],
                                               energy_abs_error_J=err,
                                               peak_lower_abs_error_C=abs(check["hot_lo_c"]-got["hot_lo_c"])))
                        if pool=="free" and not out and flow=="mix_forward" and temp==50 and (
                            net.group in ("capacity","topology")):
                            pred.extend(predictor(plant,ledger,replay.horizon,ctx))
                        recalc[candidate]=got
                    out.append(ctx|dict(pool=pool)|recalc[candidate])
                fixed.extend(out)
                context = dict(model=net.name,group=net.group,feedback=net.feedback,ambient_C=temp,
                               flow=flow,pool=pool,received=len([m for m in members if m["candidate"]]),
                               deadline_pass=len(out))
                summaries.append(summarize(out,allocations,context))
        print("replayed",group,net.name,flush=True)
    for label, data in dict(fixed=fixed, screening=summaries, steady=steady,
                            independent=checks, predictor=pred).items():
        if data:
            save(OUT/f"{label}_{group}.csv.gz",data)
    if group=="parameters":
        rank_archive()


def rank_archive():
    rows=csv_rows(OUT/"fixed_topology.csv.gz")+csv_rows(OUT/"fixed_parameters.csv.gz")
    for row in rows:
        row.update(ambient_C=float(row["ambient_C"]),energy_j=float(row["energy_j"]))
    save(OUT/"rank_inversions.csv.gz",comparison(rows))


if __name__=="__main__":
    command=sys.argv[1]
    if command=="physics":
        physical(electrical()[0])
    elif command=="pool":
        freeze_pool()
    elif command=="ranking":
        rank_archive()
    else:
        run_screen(command)
