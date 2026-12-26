"""Count selected passages, not pages. Requires the unchanged 03-mixedprefix.tex from the parent commit."""
import os,re,csv,hashlib,sys
from pathlib import Path
P=Path(__file__).resolve().parent
T=Path(os.getenv('SLIM_TABLES',P/'tables'));T.mkdir(parents=True,exist_ok=True)
v=Path(sys.argv[1]).read_bytes().replace(b'\r\n',b'\n')
assert hashlib.sha1(b'blob %d\0'%len(v)+v).hexdigest()=='d7de214134a83653e532492fdcf28dada0dfebdb'
lines=v.decode().splitlines()
text=(P/'excerpts.tex').read_text()
sections=dict(re.findall(r'% \[(\w+)\]\n(.*?)(?=% \[)',text,flags=re.S))
def measure(s):
    assert s.count('{')==s.count('}') and s.count('$')%2==0
    assert s.count(r'\begin{equation}')==s.count(r'\end{equation}')
    return len(re.findall(r'[\u4e00-\u9fff]',s)),s.count(r'\begin{equation}')
def row(key,k,ranges,names):
    a,b=measure('\n'.join('\n'.join(lines[i-1:j])for i,j in ranges))
    c,d=measure('\n'.join(sections[n]for n in names))
    return dict(segment=key,section=k,source=' + '.join(f'{i}–{j}' for i,j in ranges),excerpt=' + '.join(names),
        CJK_old=a,CJK_sample=c,CJK_change=c-a,equations_old=b,equations_sample=d,equations_change=d-b)
rows=[row('supplement','3.4.2',[],['supplement']),
 row('quota','3.4.2',[(545,547),(624,624)],['quota']),
 row('score','3.4.3',[(672,705)],['score']),
 row('energy','3.4.4',[(921,940)],['energy']),
 row('screen','3.4.3 + 3.4.4',[(726,726),(921,942)],['screen','tune']),
 row('post','3.4.3 + 3.4.4',[(726,726),(921,942)],['post']),
 row('inlet','3.4.4',[(830,843)],['inlet'])]
with (T/'length.csv').open('w',newline='')as f:
    w=csv.DictWriter(f,rows[0].keys(),lineterminator='\n');w.writeheader();w.writerows(rows)
print('3.4 source, CJK and numbered equations',measure('\n'.join(lines[387:988])))
