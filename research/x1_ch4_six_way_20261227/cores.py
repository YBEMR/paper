"""Reuse the actual processor assignments of the literature pass."""
import records as r,json
assigned={}
for t in r.tags:
    if not (r.work/'lit'/('CAuWS_'+t+'.gz')).exists():continue
    z=r.gz(r.work/'lit'/('CAuWS_'+t+'.gz'))
    assert z['tag']==t and z['core']in range(9)
    assigned[t]=z['core']
(r.work/'cores.json').write_text(json.dumps(assigned))
for i in range(9):
    (r.work/'log'/('allocation-'+str(i))).write_text(''.join(t[:2]+' '+t+'\n'for t in assigned if assigned[t]==i))
