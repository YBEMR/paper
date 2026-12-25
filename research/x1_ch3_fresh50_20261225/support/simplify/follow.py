"""Second comparisons fixed after reading partial D/L results, before testing new inputs."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import survey as qr
from survey import *
FOUR=(8500,9000,9500,10000)
T90=(8500,9000,10000)
T95=(8500,9500,10000)
U2=variant(keep=2,unique=1)
extra_rules={
 'U2':U2, 'U24':replace(U2,levels=FOUR),'U290':replace(U2,levels=T90),'U295':replace(U2,levels=T95),
 'U24E1':replace(U2,levels=FOUR,e=1), 'U24B1':replace(U2,levels=FOUR,b=1),
 'T90':variant(levels=T90),'Raw4':variant(levels=FOUR,keep=4,unique=0),
 'Flat':variant(levels=FOUR,e=1,b=1,keep=2,unique=1),
 'U34':variant(levels=FOUR,unique=1), 'K24':variant(levels=FOUR,keep=2)
}
rules.update(extra_rules)
if __name__=='__main__':
 k=int(sys.argv[1])
 a=['G']+(['U2','U24','U290','U295','U24E1','U24B1','T90','Raw4','Flat','U34','K24'] if k==2 else ['U24','U290','T90','Raw4'])
 go(k,int(sys.argv[2]),'follow',a,prev|thermal|edges)
