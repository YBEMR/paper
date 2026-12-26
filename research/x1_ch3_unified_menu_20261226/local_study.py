"""Post hoc explanation of the local width choice. No global solves."""
import sys,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from protocol_menu import cases
from archive_menu import write
from prefix_audit import reference
def main():
    rows=[]
    for a in range(36,85):
        c=cases[f'B_{a}_{a}']
        k=c['plant'],c['ambient_C'],c.get('profile')
        r=dict(A=a,B=120-a)
        for width,label in [(1,'one'),(2,'two'),(None,'uncapped')]:
            log,words=reference(tuple(c['counts'][0]),c['deadline_ms'],c['tail_ms'],k,width)
            r.update({label+'_depth':log['depth'],label+'_edges':log['edges'],
                      label+'_proposed':log['proposed'],label+'_accepted':len(words),
                      label+'_DLA_counts':json.dumps([v[2:4] for v in log['kept']],separators=(',',':'))})
        rows.append(r)
    write('local_study.csv',rows)
    print('Local accepted',*[sum(r[v+'_accepted']>0 for r in rows) for v in ('one','two','uncapped')])
if __name__=='__main__':main()
