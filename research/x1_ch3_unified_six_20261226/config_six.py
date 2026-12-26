"""Own module name keeps the pinned upstream design.py import intact."""
import importlib.util
from pathlib import Path
p=Path(__file__).with_name('design.py')
spec=importlib.util.spec_from_file_location('matrix_design',p)
matrix=importlib.util.module_from_spec(spec);spec.loader.exec_module(matrix)
P,S,U,C,cases,main,src,layout=map(lambda k:getattr(matrix,k),'P S U C cases main src layout'.split())
def group(e):return {r['tag'] for r in layout if r['experiment']==e}
seq=group(3)|group(4)
heat=group(5)
def arms(t):
 a=[] if t in src else ['Unified']
 if t in seq:a.append('Sequential')
 if t in heat:a.append('Reference')
 if t in main:
  a+=['NoDP','NoReplay']
  if t not in src:a+=['NoPrefix']
 return a
