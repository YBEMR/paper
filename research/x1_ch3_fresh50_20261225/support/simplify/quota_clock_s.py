import inspect
from policy_s import st,curves
def runners():
    regular=curves.prepare()
    fn=st.original;src=inspect.getsource(fn)
    a=src.index('            if len(ms)>2:')
    b=src.index('            prepared[analytic]=',a)
    # For R8x4 the downstream representative is already the first mode for each map.
    # Remove the redundant multi-scene loop. No replacement code in that block.
    ns={**fn.__globals__,'__source__':src[:a]+src[b:]}
    import linecache
    key='<no_second_filter>'
    linecache.cache[key]=(len(ns['__source__']),None,ns['__source__'].splitlines(True),key)
    exec(compile(ns['__source__'],key,'exec'),ns)
    st.original=ns['solve_case']
    try:lean=curves.prepare()
    finally:st.original=fn
    return regular,lean
