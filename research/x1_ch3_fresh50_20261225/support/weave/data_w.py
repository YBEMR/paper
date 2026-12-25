from pathlib import Path
import sys,math
D=Path(__file__).resolve().parent
R=D.parent
sys.path[:0]=[str(D),str(R/'quota')]
from reportdata import allcases,prev,dev,W,thermal,triples,fresh,last,Q,ROOT,OUT,rows,rd,savecsv,bench,focus,events,collections,stats,hashlib,json,csv,itertools,gzip
sys.path.insert(0,str(Q))
from bound import test
OUT=D/'tables'
seven=[r['tag']for r in rows(Q/'tables/diagnosis27.csv')if r['decision']=='interleaving']
assert len(seven)==7
def ref(t):
    folder='raw' if t in prev or t in thermal else 'new' if t in fresh else 'triple' if t in triples else 'final'
    name='TC' if len(allcases[t]['counts'][0])==2 else 'B'
    return rd(Q/folder/(t+'.gz'))[name]
ctx=dict(counts=[[36,84]],deadline_ms=19,scene_s=1)
tasks=list(events(ctx))
