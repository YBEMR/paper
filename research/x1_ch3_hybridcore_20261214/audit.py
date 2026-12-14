"""Independent search replay from captured inputs. Never invokes the scheduler."""
import csv
from collections import Counter
import heapq
from itertools import product, zip_longest, islice
import json
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from hybrid import digest, encoded, offline
offline()
import numpy as np

K = 384


def score(path):
    return ".".join(map(str, path))


def table(path, records):
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(records[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(records)


def rebuild_modes(source, case):
    """Independent calendar, integer phase and per-second position reconstruction."""
    modes = []
    for s, (counts, menu) in enumerate(zip(case["counts"], source["menus"])):
        n = len(counts)
        releases = sorted((((n*i+k)*10000+n*rate-1)//(n*rate), k)
                          for k,rate in enumerate(counts) for i in range(rate*case["scene_s"]))
        seen = Counter()
        positions, classes = [], []
        for tick,k in releases:
            key = tick//10000, k
            classes.append(k)
            positions.append(seen[key])
            seen[key] += 1
        ix, task = np.array(positions), np.array(classes)
        sequences = []
        for i, q in enumerate(menu):
            g,d = q[:2]
            assert q[2+2*n:] == counts
            quota, phase, total = np.asarray(q[2:]).reshape((3,n))[:,task]
            a = (ix * quota + phase)//total
            b = ((ix+1)*quota + phase)//total
            seq = np.where(a < b, d, g).astype("<i8")
            assert digest(seq.tobytes()) == source["local_modes"][s][i]
            sequences.append(seq.tobytes())
        modes.append(sequences)
    return modes


def thermal_data(src):
    z = np.asarray(src["initial"])
    blocks = [(np.asarray(m), ids) for m,ids in src["blocks"]]
    assert all(ids == list(range(len(m))) for m, ids in blocks)
    assert all(np.min(m) >= 0 for m,_ in blocks)
    return z, blocks


def propagate(z, blocks):
    for m,_ in blocks:
        z = (m @ z).min(axis=0)
    return float(z[9])


def thermal_rank(source, arm, actual):
    z, blocks = thermal_data(source)
    width = len(blocks)
    counts = [0]*width
    probes = [0]*width
    snapshots = []
    if arm == "CoreList":
        rank = [(0., (), z)]
        for i,(m,ids) in enumerate(blocks):
            cand = [(round(float(y[9]),10), p+(j,), y)
                    for _,p,x in rank for j,y in zip(ids,m@x)]
            counts[i] = len(cand)
            rank = sorted(cand, key=lambda item:item[:2])[:K]
        ordered = [(v,p) for v,p,_ in rank]
        snapshots = [counts.copy() for _ in ordered]
    else:
        if arm == "Base":
            floors = [z]
            for m,_ in blocks:
                floors.append((m @ floors[-1]).min(axis=0))
            slopes = [None]*width + [np.eye(10)[9]]
            values = [None]*width + [floors[-1][9]]
            for i in reversed(range(width)):
                m = blocks[i][0]
                slope = slopes[i+1]
                slopes[i] = (slope @ m).min(axis=0)
                values[i] = values[i+1]+((m @ floors[i]-floors[i+1]) @ slope).min()
        queue = [(0., (), z)]
        ordered = []
        while queue and len(ordered)<K:
            v, p, state = heapq.heappop(queue)
            i = len(p)
            if i == width:
                ordered.append((v,p))
                snapshots.append(counts.copy())
                continue
            m, ids = blocks[i]
            for j, child in zip(ids,m @ state):
                counts[i] += 1
                if i+1 == width:
                    key = round(float(child[9]),10)
                else:
                    if arm == "Base":
                        lo = values[i+1] + (child-floors[i+1]) @ slopes[i+1]
                    else:
                        lo = propagate(child, blocks[i+1:])
                        probes[i] += sum(len(y) for y,_ in blocks[i+1:])
                    key = round(float(lo)-1e-11*max(1.,abs(lo)),10)
                heapq.heappush(queue,(key, p+(j,), child))
    assert len(ordered) == K
    assert [(v,*p) for v,p in ordered[:len(actual)]] == [tuple(row) for row in actual]
    return ordered, snapshots[len(actual)-1], counts, probes


def independent_top(source, proposed):
    """Exhaust 12^3. For 12^8, partition the full tree with a global incumbent cutoff.

    This depth-first check does not use either priority queue or beam truncation.
    A candidate supplies only the initial upper cutoff on the Kth score.
    """
    z, blocks = thermal_data(source)
    sizes = [len(m) for m,_ in blocks]
    threshold = max(v for v,_ in proposed)
    evaluated, excluded, branches, rows = 0,0,0,[]
    def visit(prefix, state):
        nonlocal evaluated, excluded, branches
        i = len(prefix)
        if i == len(blocks):
            evaluated += 1
            rows.append((round(float(state[9]),10), prefix))
            return
        if len(blocks)>3 and i:
            # Componentwise optimistic suffix; keep near ties for full evaluation.
            lower = propagate(state,blocks[i:])
            if lower > threshold + max(1.,abs(threshold))*1e-9:
                excluded += math.prod(sizes[i:])
                branches += 1
                return
        m, ids = blocks[i]
        for j,child in zip(ids,m @ state):
            visit(prefix+(j,), child)
    visit((),z)
    assert evaluated+excluded == math.prod(sizes) and evaluated>=K
    result = sorted(rows)[:K]
    return result, dict(total=math.prod(sizes), leaves_scored=evaluated,
                        excluded=excluded, cut_subtrees=branches, cutoff_J=threshold,
                        min_entry=min(float(m.min()) for m,_ in blocks))


def additive_stream(groups, weights, layered, actual_count):
    """Generate coordinates, excluding the heap's pre-existing starting coordinate."""
    width = len(groups)
    def cost(path):
        return sum(w*g[i][0] for w,g,i in zip(weights, groups, path))
    if layered:
        rank = [(0.,())]
        counts = []
        for g in groups:
            paths = [p+(i,) for _,p in rank for i in range(len(g))]
            counts.append(len(paths))
            rank = sorted((cost(p),p) for p in paths)[:K]
        return rank, counts, counts
    first = (0,)*width
    q, seen, ranked = [(cost(first),first)], {first}, []
    counts = [0]*width
    before = [0]*width
    while q and len(ranked)<K:
        value, path = heapq.heappop(q)
        ranked.append((value,path))
        if len(ranked) == actual_count:
            before = counts.copy()
        if len(ranked)==K:
            break
        for i,g in enumerate(groups):
            if path[i]+1 >= len(g):
                continue
            nxt = path[:i]+(path[i]+1,)+path[i+1:]
            if nxt not in seen:
                seen.add(nxt)
                counts[i] += 1
                heapq.heappush(q,(cost(nxt),nxt))
    return ranked, before, counts


def additive(row, src, modes):
    """Check each source, zip-longest prefetch, linkage, duplicates and replay inputs."""
    free = src["groups"]
    labels, identities = [], {}
    for m, group, seq in zip(src["menus"],free,modes):
        sig = tuple((tuple(m[i]),(np.frombuffer(seq[i],'<i8')>=8).tobytes()) for _,i in group)
        labels.append(identities.setdefault(sig,len(identities)))
    assert len(identities)<len(labels)
    assert src["stream_layers"] == [list(range(len(labels))),
                                      [labels.index(i) for i in range(len(identities))]]
    assert src["weights"] == [[1]*len(labels),[labels.count(i) for i in range(len(identities))]]
    data = []
    ranked_sources = []
    for j,(indices,weights,actual) in enumerate(zip(src["stream_layers"],src["weights"],
                                                   row["trace"]["consumed"])):
        groups = [free[i] for i in indices]
        size = math.prod(len(g) for g in groups)
        layered = row["arm"] in ("CoreList","HybridCore")
        ranks, used, full = additive_stream(groups, weights, layered, len(actual))
        alt, _, _ = additive_stream(groups, weights, not layered, len(actual))
        assert len(ranks)==min(K,size)
        assert [p for _,p in ranks[:len(actual)]] == list(map(tuple,actual))
        matches = sum(a==b for a,b in zip(ranks,alt))
        if size<=K:
            all_items = sorted((sum(w*g[i][0] for w,g,i in zip(weights,groups,p)),p)
                               for p in product(*(range(len(g)) for g in groups)))
            assert all_items == ranks
        data.append(dict(source=["free","linked"][j],space=size,layers=[len(g) for g in groups],
                         method="layer" if layered else "heap",yielded=len(actual),
                         checked=len(ranks),same_positions=matches,actual_steps=used,prefix_steps=full))
        ranked_sources.append(ranks)
    trace, seen, checks = [], set(), []
    a,b = row["trace"]["consumed"]
    interleaved = ((source,p) for pair in zip_longest(a,b)
                   for source,p in enumerate(pair) if p is not None)
    for pos,(stream,p) in enumerate(islice(interleaved, row["stats"]["enumerated"]),1):
        path = tuple(p) if not stream else tuple(p[v] for v in labels)
        duplicate = path in seen
        seen.add(path)
        indices = tuple(g[i][1] for g,i in zip(free,path))
        if not duplicate:
            checks.append(indices)
        trace.append(dict(position=pos,source="linked" if stream else "free",
                          local_coordinate=score(p),expanded=score(path),
                          duplicate=int(duplicate),replay_index="" if duplicate else len(checks),
                          recipes=score(indices)))
    assert len(checks) == row["checks"] and len(trace) == row["stats"]["enumerated"]
    return checks, trace, data, ranked_sources, labels


def audit(row, source):
    route = source["route"]
    counts = row["case"]["counts"]
    distinct = len(set(map(tuple,counts)))
    expected = ("pair" if len(counts)==2 else
                "additive" if 1<distinct<len(counts) else "thermal")
    assert route == expected == row["route"]
    modes = rebuild_modes(source, row["case"])
    tag,arm = row["tag"],row["arm"]
    meta = dict(tag=tag,arm=arm,route=route)
    paths = []
    merge = []
    evidence = {}
    if route=="thermal":
        pref = row["trace"]["consumed"]
        actual = [p[1:] for p in pref]
        ordered, now, full, probe = thermal_rank(source,arm,pref)
        ref, proof = independent_top(source,ordered)
        matches = sum(a==b for a,b in zip(ordered,ref))
        evidence.update(check=proof,actual_by_stage=now,prefix_by_stage=full,
                        bound_matrix_vector_products_by_stage=probe)
        meta.update(generated=sum(now),prefix_generated=sum(full),
                    complete_examined=len(ordered),matches=matches,
                    terminal_records=len(pref),extra_bound_products=sum(probe))
        paths = [dict(source="thermal",position=i,proxy_J=v,path=score(p),
                      reference_J=u,reference_path=score(q),match=int((v,p)==(u,q)))
                 for i,((v,p),(u,q)) in enumerate(zip(ordered,ref),1)]
    elif route=="additive":
        actual,merge,streams,ranked,labels = additive(row,source,modes)
        evidence.update(streams=streams,labels=labels)
        meta.update(generated=sum(sum(t["actual_steps"]) for t in streams),
                    prefix_generated=sum(sum(t["prefix_steps"]) for t in streams),
                    complete_examined=sum(t["checked"] for t in streams),
                    matches=sum(t["same_positions"] for t in streams),
                    terminal_records=len(merge),extra_bound_products=0)
        for j,source_rows in enumerate(ranked):
            for i,(v,p) in enumerate(source_rows,1):
                paths.append(dict(source=["free","linked"][j],position=i,proxy_J=v,path=score(p)))
    else:
        a,b = map(len,source["menus"])
        assert a*b == source["count"] == row["stats"]["admissible_pairs"]
        actual = [p[1:] for p in row["trace"]["consumed"]]
        values = row["trace"]["consumed"]
        assert sorted(values) == values
        meta.update(generated=a+a*b,prefix_generated=a+a*b,complete_examined=len(actual),
                    matches="",terminal_records=len(actual),extra_bound_products=0)
        evidence.update(first_scene=a, second_scene=b,complete_pairs=a*b)
        paths = [dict(source="pair",position=i,proxy_J=p[0],path=score(p[1:]))
                 for i,p in enumerate(values,1)]
    assert len(actual)==row["checks"]
    replay = []
    seen = set()
    for p in actual:
        key = digest(b"".join(g[i] for g,i in zip(modes,p)))
        if route=="additive" or key not in seen:
            replay.append(key)
        seen.add(key)
    assert replay == [r[0] for r in row["trace"]["replay"]], (tag,arm,"replay order")
    assert sum(ok for _,ok in row["trace"]["replay"])==row["stats"]["screened"]
    meta.update(unique_replays=len(replay),legal=row["stats"]["screened"],
                replay_sha256=digest(encoded(row["trace"]["replay"])),
                path_sha256=digest(encoded(actual)))
    return meta,evidence,paths,merge


def main(target):
    # The audit is deliberately independent of timing and scheduler execution.
    output = target / "audit"
    output.mkdir(exist_ok=True)
    allmeta, detail, thermal, additive_rows, merges, pairs = [],{},[],[],[],[]
    records = [json.loads(f.read_bytes()) for f in sorted((target/"raw").glob("*.json"))]
    processed = {}
    for row in records:
        src_file = target / "inputs" / (row["source"]+".json")
        assert digest(src_file.read_bytes()) == row["source"]
        key = (row["tag"],row["arm"])
        if key in processed:
            first = processed[key]
            assert (row["source"],row["trace"],row["checks"]) == (first["source"],first["trace"],first["checks"])
            continue
        processed[key] = row
        meta, proof, paths, merge = audit(row,json.loads(src_file.read_bytes()))
        info = dict(tag=row["tag"],arm=row["arm"])
        allmeta.append(meta)
        detail["/".join(key)] = proof
        bucket = {"thermal":thermal,"additive":additive_rows,"pair":pairs}[row["route"]]
        bucket.extend(dict(**info,**r) for r in paths)
        merges.extend(dict(**info,**r) for r in merge)
        print(*key,meta["generated"],meta["matches"],meta["complete_examined"])
    for stem, rows in (("search",allmeta),("thermal_order",thermal),("mapping_order",additive_rows),
                       ("mapping_merge",merges),("pair_order",pairs)):
        if rows:
            table(output/(stem+".csv"),rows)
    (output/"details.json").write_text(json.dumps(detail,indent=2)+"\n",encoding="utf8")


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv)>1 else HERE/"results")
