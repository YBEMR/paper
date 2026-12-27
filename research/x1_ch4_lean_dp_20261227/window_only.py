"""A paired check: only change the time bounds in the original Init kernel.
This avoids the general-purpose grid and radius support in reduced.py."""
from pathlib import Path
import sys
driver=Path(__file__).with_name('runner.py').read_text()
exec(compile(driver[:driver.index("arms=['F4'")],'<AS2 setup>','exec'))
import compact
src=Path(compact.__file__).read_bytes()
assert hashlib.sha256(src).hexdigest()=='d1c3e4f4c66a90463347cb81d536830d59b43f813f1f1b522fde056164d861ff'
s=src.decode()
i=s.index('    first = ready')
j=s.index('    W = np.max(widths)',i)
s=s[:i]+"""    short = np.array([np.min(dur[k,lo:hi]) for k in kinds])
    first = ready + short
    last = np.minimum(dead, H) - 2
    for i in range(1,n):
        first[i] = max(first[i], first[i-1]+short[i])
    for i in range(n-2,-1,-1):
        last[i] = min(last[i], last[i+1]-short[i+1])
    widths = last-first+1
"""+s[j:]
ns=dict(vars(compact))
exec(compile(s,'<only change first and widths>','exec'),ns)
def window(*args):
    return ns['compact'](*args,rule='Init')
arms=['AS2','WindowLite']
def tap(*args,**kw):
    return extended(*args,**kw)
s=driver[driver.index('st.original=tap;'):driver.index("        ref=buf['F4']")]
s=s.replace("DP-Dec27:","Win-Dec27:").replace("    if arm in reduced.grid:","    if arm=='WindowLite':st.x.retime=window\n    if arm in reduced.grid:")
s+="""        ref=buf['AS2']
        for key in ['status','checks','winner','pairs','cert']:
            assert ref[key]==buf['WindowLite'][key],(t,key)
"""
s=s.replace("if arm=='F4':block.warm(c)","if arm=='AS2':block.warm(c)")
s+=driver[driver.index("        p=out/(t+'.gz')"):]
exec(compile(s,'<paired check>','exec'))
