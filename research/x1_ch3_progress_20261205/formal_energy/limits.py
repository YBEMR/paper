"""Continuous X1 certificate for a requested temperature limit, using the unchanged plant."""
from functools import wraps
import math


def evaluator(base, px, limit):
    if not math.isfinite(limit):
        raise ValueError("A finite temperature limit is required")
    if limit==80:
        return base

    @wraps(base)
    def evaluate(model,ledger,ini):
        cert,trace=base(model,ledger,ini)
        if cert["peak"]>limit+1e-8:
            return dict(cert,safe=False),trace
        if cert["safe"] and cert["upper"]<=limit-1e-7:
            return cert,trace
        times,power=ledger[:2]
        blocks=[(int(t1-t0),tuple(row[:8]),tuple(row[8:])) for t0,t1,row in zip(times,times[1:],power)]
        fine=px.eval_plan(model,blocks,ini,limit)
        assert abs(fine["J"]-cert["J"])<1e-7
        return dict(cert,safe=fine["safe"],peak=fine["peak_samples"],upper=fine["upper"],unc=fine["unc"]),trace
    return evaluate
