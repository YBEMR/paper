"""Independent stream diagnostic run after timed code. Never selects candidates."""
from search import *
def diagnose(o,cap=12000):
    layers,labels=groups(o,1)
    winners={}
    for k,r in o.runs.items():
        if not k.startswith('L') or not r['winner']:continue
        win=r['winner'];seed=win if win in r['seeds'] else r['picks'][r['out'].index(win)]
        a=next(x for x in o.traces[r['trace']] if x[-1]==seed)
        winners[k]=dict(seed=seed,source=a[0],coordinate=a[2],map=o.receipts[seed]['mapping'])
    pending={tuple(w['coordinate']) for w in winners.values()}
    found={};tested=0;prev=-math.inf;exp=[]
    for z in itertools.islice(maps.products(layers,[1]*len(layers)),cap):
        tested+=1
        i=tuple(l[j][1] for l,j in zip(layers,z))
        value=sum(l[j][0] for l,j in zip(layers,z))
        assert prev<=value+1e-10
        prev=value
        if i in pending:found[i]=tested;pending.remove(i)
        if tested<=384:exp.append([i,value])
        if not pending and tested>=384:break
    for w in winners.values():
        w['free_rank']=found.get(tuple(w['coordinate']))
        w['strict_lower_rank']=w['free_rank']-1 if w['free_rank'] else tested
    return dict(independent_checked=tested,cap=cap,winners=winners,free_head=exp,group_labels=labels,
                local_order=[[[i,s] for s,i,_ in layer] for layer in layers])
