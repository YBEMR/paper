"""Candidate set for validation. Use the same rules across classes where possible."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from follow import *
def mapname(k,a):
    return {'Split4':('Drop98','U24'),'Split3':('Drop98','Small'),'Split':('G','Small'),
            'U24':('U24','U24'),'U2':('U2','K2'),'U295':('U295','Small'),'U290':('U290','U290'),
            'U24E1':('U24E1','U24'),'U24B1':('U24B1','U24'),'Flat':('Flat','U24'),'U34':('U34','Drop98'),'K24':('K24','U24'),
            'Keep42':('G','K2'),'U4only':('Drop98','Tri')}.get(a,(a,a))[k//2-1]
