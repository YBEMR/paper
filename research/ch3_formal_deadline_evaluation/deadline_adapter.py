"""Pass a registered request clock and accounting horizon through the frozen solver."""
from contextlib import ExitStack, contextmanager
import csv
from fractions import Fraction
import hashlib
import inspect
import io
import math
import textwrap
from unittest.mock import patch


def source_variant(fn, changes, bindings, audit):
    source = textwrap.dedent(inspect.getsource(fn))
    revised = source
    for old, new, count in changes:
        if revised.count(old) != count:
            raise ValueError((fn.__qualname__,old,count))
        revised = revised.replace(old,new)
    namespace = dict(fn.__globals__, **bindings)
    label = f"<deadline configuration: {fn.__module__}.{fn.__qualname__}>"
    exec(compile(revised,label,"exec"),namespace)
    audit.append(dict(function=f"{fn.__module__}.{fn.__qualname__}",file=inspect.getsourcefile(fn),
                      original_sha256=hashlib.sha256(source.encode()).hexdigest(),
                      installed_sha256=hashlib.sha256(revised.encode()).hexdigest(),
                      replacements=[dict(before=a,after=b,occurrences=n) for a,b,n in changes]))
    return namespace[fn.__name__]


def parse(body, d):
    reader = csv.DictReader(io.StringIO(body.decode("utf8")))
    assert reader.fieldnames == ["request","stream","scene","kind","release_ms","deadline_ms","release_tick","deadline_tick"]
    rows = []
    for row in reader:
        for key in ("release_ms","deadline_ms"):
            row[key] = Fraction(row[key])
        for key in ("request","scene","release_tick","deadline_tick"):
            row[key] = int(row[key])
        assert row["deadline_ms"] == row["release_ms"]+d
        assert row["deadline_tick"] == math.floor(10*row["deadline_ms"])
        assert row["release_tick"] == math.ceil(10*row["release_ms"])
        rows.append(row)
    return rows


@contextmanager
def bound(tr,obj,registry):
    import simplified
    import sampler
    import interface
    api,fourth,_,_ = tr.m.RUN
    d,tail = obj["deadline_ms"],obj["tail_ms"]
    assert d in (200,300,400) and (tail==401 or (d,tail)==(300,301))
    assert api.e.p1.Problem is fourth.Problem and obj["ambient"]==35
    assert obj["horizon_ticks"]==len(obj["word"])*10000+10*tail
    body = (registry/"inputs"/obj["input"]).read_bytes()
    assert hashlib.sha256(body).hexdigest()==obj["input_sha256"]
    rows=parse(body,d)
    assert tr.m.u2.table(rows)==body and len(rows)==obj["requests"]
    def registered(case):
        if case!=obj["case"]:
            raise ValueError((case,obj["case"]))
        return [row.copy() for row in rows]
    info=[]
    problem=fourth.Problem
    clock=dict(deadline_ms=d, deadline_ticks=d*10, tail_ticks=tail*10, window_capacity_s=1+d/1000)
    ctor=source_variant(problem.__init__,[("seconds*10000+3010","seconds*10000+tail_ticks",1)],
                        dict(clock,requests=registered),info)
    flow=source_variant(api.Flow.__init__,[("self.windows+3010","self.windows+tail_ticks",1),
                        ('r["release_ms"]==300','r["release_ms"]==deadline_ms',1)],clock,info)
    build=source_variant(tr.m.build,[('r["release_ms"]==300','r["release_ms"]==deadline_ms',1),
                         ("in (2999,3000)","in (deadline_ticks-1,deadline_ticks)",1)],clock,info)
    native=sampler.synthesize
    assert simplified.synthesize is native and api.e.synthesize is native
    capacity=source_variant(native,[("1.3","window_capacity_s",3)],clock,info)
    interchange=source_variant(interface.problem,[('r["release_ms"] == 300','r["release_ms"] == deadline_ms',1)],
                               dict(clock,REG=registry),info)
    with ExitStack() as stack:
        for module,name,value in ((problem,"__init__",ctor),(api.Flow,"__init__",flow),
                                  (tr.m,"build",build),(sampler,"synthesize",capacity),
                                  (simplified,"synthesize",capacity),(api.e,"synthesize",capacity),
                                  (interface,"problem",interchange),
                                  (tr.m.u2,"REG",registry),(api,"REG",registry),(tr.m.u2,"CASES",[obj])):
            stack.enter_context(patch.object(module,name,value))
        yield rows,info
