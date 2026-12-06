"""Timing controls retain the native calendar and continuous certificate."""
from numba import njit


def retiming(arm, variant):
    import retime
    if arm.startswith("Grid"):
        stride=int(arm[4:])
        # Keep each incoming completion in the discretized domain, so the
        # incoming schedule remains feasible under each device update.
        dp=variant(retime.retime_dp.py_func,[
            ("forbidden,I):","forbidden,I,anchor):"),
            ("if forbidden[e]:continue",f"if forbidden[e] or (e % {stride} and e != anchor[i]):continue")])
        return variant(retime.retime,[
            ("forbidden,I[:,u].copy())","forbidden,I[:,u].copy(),q[ids,2].copy())")],retime_dp=njit(dp))

    frozen=variant(retime.retime,[
        ("entry,L,tr=None):","entry,L,tr=None,order=(0,1)):"),
        ("for u,(lo,hi) in enumerate([(0,8),(8,12)]):","for u in order:\n        lo,hi=((0,8),(8,12))[u]")])
    if arm=="NPUFirst":
        return lambda j,p,h,e,L,tr: frozen(j,p,h,e,L,tr,(1,0))
    if arm=="Alternate2":
        return lambda j,p,h,e,L,tr: frozen(j,p,h,e,L,tr,(0,1,0,1))
    raise ValueError(arm)
