"""Reuse the full first-pass measurement script on the second manifest."""
import os,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import follow
sys.modules['spec']=follow
s=(follow.root/'worker.py').read_text()
assert s.count('grid.json')==1
exec(compile(s.replace("import candidate as block", "sys.path.insert(0,os.environ[\'HU\'])\nimport candidate as block").replace('grid.json','follow.json'),'<D285 batch 2>','exec'))
