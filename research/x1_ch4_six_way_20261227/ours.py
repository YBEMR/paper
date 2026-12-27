"""Re-run the same two solver paths, dropping AS2. Save winner arrays after stopping the CPU clock."""
from pathlib import Path
import os,hashlib
old=Path(os.environ['HOLD'])/'runner.py'
s=old.read_bytes()
def digest(x):return hashlib.sha256(x).hexdigest()
assert digest(s)=='ea2a42bf35d6436e21e119579f351328ebf01f8c1b42bbcab67af0985ce03aa5'
assert digest(old.with_name('reduced.py').read_bytes())=='a1a5f07ed466a5c26709c8e6b0fdc4225f77f6525c8bea9ded6cd905f02f7020'
s=s.decode().replace("os.environ['OPENBLAS_CORETYPE']=='SkylakeX'", "os.environ['OPENBLAS_CORETYPE']=='Haswell'")
# Keep processor assignment identical for all methods on each input.
s=s.replace('tags=tags[lane::n][:limit or None]', '''cores=json.loads((Path(os.environ["OUT"])/"cores.json").read_bytes())
tags=[t for t in tags if cores.get(t)==core][:limit or None]''')
s=s.replace("arms=['F4','AS2','Freq2']","arms=['F4','Freq2']").replace("arms==m['arms']","arms==m['arms'][::2]")
s=s.replace("return dict(status='ok' if w", """return dict(plan=r['plans'][w].tolist() if w else None,core=core,inlet=r['history']['entry_peak'],
                status='ok' if w""")
s=s.replace("return dict(status='proof',","return dict(status='proof',core=core,")
s=s.replace("out=Path(os.environ['OUT']);","out=Path(os.environ['OUT'])/'own';")
s=s.replace("random.Random(271228+k)","random.Random(271229+k)").replace('Validation-Dec27:', 'Sixway-Dec27:')
exec(compile(s,str(old),'exec'),{'__name__':'__main__','__file__':str(old)})
