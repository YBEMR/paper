"""Second numerical environment. Keep one actual F4 and measure F2, AS2
also for all 150 cases at 40 C. No timing pooled with the native run."""
import os,sys
from pathlib import Path
assert os.environ['OPENBLAS_CORETYPE']=='SkylakeX'
s=Path(__file__).with_name('runner.py').read_text()
for old,new in [
    ('a=arms.copy()',"""a=['F4','F2','AS2'] if cases[t]['ambient_C']==40 else ['F4']"""),
    ('len(buf)==len(arms)','len(buf)==len(order(t))')]:
    assert s.count(old)==1
    s=s.replace(old,new)
exec(compile(s,'<numeric check>','exec'))
