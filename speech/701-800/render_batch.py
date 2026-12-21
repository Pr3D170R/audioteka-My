"""Render only explicitly reviewed chapters; never infer or approve missing roles."""
import argparse,json,subprocess,sys
from pathlib import Path
root=Path(__file__).resolve().parent
p=argparse.ArgumentParser(description=__doc__);p.add_argument('chapters',type=int,nargs='+');p.add_argument('--model-root',type=Path,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--cache',type=Path,required=True);a=p.parse_args()
if any(n<701 or n>800 for n in a.chapters) or len(a.chapters)!=len(set(a.chapters)):raise ValueError('Expected unique chapters 701–800')
# Review gates for the entire requested batch are checked before starting its synthesis.
for n in a.chapters:
    missing=[name for name in ['plan.json','lexicon.json','prepared.json','performance.json'] if not (root/str(n)/name).is_file()]
    if missing:raise ValueError(f'Chapter {n} has not been prepared and reviewed: {missing}')
subprocess.run([sys.executable,str(root/'verify.py'),*map(str,a.chapters)],check=True)
a.output.mkdir(parents=True,exist_ok=True);status_file=a.output/'job.json';state={'chapters':{str(n):{'state':'pending'} for n in a.chapters}}
def save():
 temporary=status_file.with_suffix('.partial.json');temporary.write_text(json.dumps(state,ensure_ascii=False,indent=2));temporary.replace(status_file)
for n in a.chapters:
 state['chapters'][str(n)]={'state':'running'};save();folder=root/str(n)
 result=subprocess.run([sys.executable,str(root.parent/'textprep/studio.py'),str(folder/'prepared.json'),'--performance',str(folder/'performance.json'),'--model-root',str(a.model_root.resolve()),'--output',str((a.output/str(n)).resolve()),'--cache',str(a.cache.resolve())])
 if result.returncode==0:
  result=subprocess.run([sys.executable,str(root/'record_audio.py'),str(n),'--output',str((a.output/str(n)).resolve())])
 state['chapters'][str(n)]={'state':'audio_generated' if result.returncode==0 else 'failed','returncode':result.returncode};save()
 if result.returncode:raise SystemExit(result.returncode)
