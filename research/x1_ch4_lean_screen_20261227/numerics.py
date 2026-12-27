"""Separate precision diagnostic, excluded from the 12-arm paired comparison.
Use python -I -S -B after setting the same paths as the experiment.
"""
from pathlib import Path
import sys,os
import json,subprocess
if len(sys.argv)==1:
    results=[]
    for mode in ['native','Haswell','SkylakeX','Sandybridge']:
        env=os.environ.copy()
        env.pop('OPENBLAS_CORETYPE',None)
        if mode!='native':env['OPENBLAS_CORETYPE']=mode
        output=subprocess.check_output([sys.executable,'-I','-S','-B',__file__,mode],env=env,text=True)
        results.extend(json.loads(output.splitlines()[-1]))
    print(json.dumps(results,indent=2))
else:
    mode=sys.argv[1]
    # Load the same F4 driver and measurement without the experiment loop.
    src=Path(__file__).with_name('runner.py').read_text()
    sys.argv=['runner.py','2','0','1','0','1']
    exec(compile(src[:src.index('out=Path(os.environ')],'<runner>','exec'))
    arm='F4'
    solve(warm)
    block.warm(warm)
    log=[]
    for tag in ['R2_112_35_22','H144_40_10','H144_40_43','H160_40_04']:
        c=cases[tag]
        z=solve(c);w=z['winner']
        _,_,ini,h=st.x.plant_entry(c)
        log.append(dict(mode=mode,tag=tag,entry_peak=h['entry_peak'],entry=ini.tolist(),
              jobs=z['jobs'],menu=z['menu'],initial=[i for i,j in z['pairs']],tuned=[j for i,j in z['pairs']],
              safe_tuned=[z['cert'][j][0] for i,j in z['pairs']],
              peaks_C=[z['cert'][j][2] for i,j in z['pairs']],
              certified_upper_C=[z['cert'][j][3] for i,j in z['pairs']],
              winner=w,mapping=z['cert'][w][-1] if w else None,energy_J=z['cert'][w][1] if w else None))
    print(json.dumps(log))
