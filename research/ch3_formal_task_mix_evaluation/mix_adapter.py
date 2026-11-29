"""Bind a preregistered rational request table to both frozen Problem constructors."""
import csv
from contextlib import contextmanager
from fractions import Fraction
import hashlib
import inspect
import io
import textwrap

FIELDS = ("request","stream","scene","kind","release_ms","deadline_ms","release_tick","deadline_tick")


def expected_counts(word, pct):
    assert pct in (0,30,50,70) and set(word)<=set("LH")
    if pct == 0:  # unmodified native neutral regression only
        return [(40,20 if s=="L" else 60) for s in word]
    return [(n*pct//100,n-n*pct//100) for n in (60 if s=="L" else 100 for s in word)]


def parse_requests(body):
    rows = []
    source = csv.DictReader(io.StringIO(body.decode("utf8")))
    assert tuple(source.fieldnames)==FIELDS
    for row in source:
        rows.append({k:(int(v) if k in ("request","scene","release_tick","deadline_tick")
                        else Fraction(v) if k.endswith("_ms") else v) for k,v in row.items()})
    return rows


@contextmanager
def bound(tr, obj, registry):
    """Run in an isolated timed child or audit process. Never fall back for another case."""
    api, fourth, _, _ = tr.m.RUN
    assert api.e.p1.Problem is fourth.Problem and obj["ambient"] == 35
    path = registry/"inputs"/obj["input"]
    body = path.read_bytes()
    assert hashlib.sha256(body).hexdigest()==obj["input_sha256"]
    rows = parse_requests(body)
    assert len(rows)==obj["requests"] and tr.m.u2.table(rows)==body
    expected = expected_counts(obj["word"],obj["mix_pct"])
    native_init = api.Flow.__init__
    ctx = fourth.Problem.__init__.__globals__
    native_requests = ctx["requests"]
    def registered(case):
        if case != obj["case"]:
            raise ValueError(f"unexpected instance {case} in {obj['case']} solve")
        return [row.copy() for row in rows]
    def verify_groups(eng, word):
        assert word==obj["word"] and len(eng.groups)==len(expected)
        for j,(indices,(na,nb)) in enumerate(zip(eng.groups,expected,strict=True)):
            assert len(indices)==na+nb
            assert sum(eng.p.req[i]["kind"]=="A" for i in indices)==na
            assert all(eng.p.req[i]["scene"]==j and eng.p.req[i]["release_tick"]//10000==j for i in indices)
    source = textwrap.dedent(inspect.getsource(native_init))
    old = 'assert [len(group) for group in eng.groups]==[60 if x=="L" else 100 for x in word]'
    assert source.count(old)==1
    namespace = dict(native_init.__globals__, verify_groups=verify_groups)
    exec(compile(source.replace(old,"verify_groups(eng,word)"),"<registered window count check>","exec"),namespace)
    saved = tr.m.u2.REG,api.REG,tr.m.u2.CASES
    ctx["requests"] = registered
    api.Flow.__init__ = namespace["__init__"]
    tr.m.u2.REG = api.REG = registry
    tr.m.u2.CASES = [obj]
    try:
        yield rows
    finally:
        ctx["requests"] = native_requests
        api.Flow.__init__ = native_init
        tr.m.u2.REG,api.REG,tr.m.u2.CASES = saved
