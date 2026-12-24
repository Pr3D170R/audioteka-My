"""Resume first-candidate legacy renders; only generated temporary caches are recycled.
The reviewed template validation, text fingerprints and full MP3 decoding remain mandatory.
"""
import argparse,concurrent.futures,importlib.util,json,os,shutil,sys,time
from pathlib import Path
R=Path(__file__).resolve().parent
sys.path.insert(0,str(R.parent/'textprep'));sys.path.insert(0,str(R))
from pipeline import prepare
from performance import validate,fingerprint
from render import file_hash
from native_synth import NativeSynth
from studio import synthesize,assemble,player
from record_audio import record
ENGINE=None

def render(n,model,base):
 global ENGINE
 if ENGINE is None:ENGINE=NativeSynth(model)
 base=Path(base);f=R/str(n);out=base/'audio'/str(n);cache=base/'temporary-cache'/str(n)
 data=json.loads((f/'prepared.json').read_text());plan=json.loads((f/'performance.json').read_text());validate(data,plan)
 reproduced=prepare((f/'source.txt').read_text(),json.loads((f/'plan.json').read_text()),json.loads((f/'lexicon.json').read_text()))
 if reproduced!=data:raise ValueError('Prepared text no longer reproduces')
 if (out/'report.json').exists() and (out/'chapter.mp3').exists():
  old=json.loads((out/'report.json').read_text())
  if old.get('prepared_sha256')==fingerprint(data) and old.get('performance_sha256')==fingerprint(plan) and file_hash(out/'chapter.mp3')==old['audio_sha256']:return n,str(out)
 start=time.monotonic();rows,stats=synthesize(data,plan,model,cache,engine=ENGINE)
 report,timings,exports=assemble(rows,cache,out);report.update(stats,prepared_sha256=fingerprint(data),performance_sha256=fingerprint(plan),audio_sha256=file_hash(out/'chapter.mp3'),wall_seconds=time.monotonic()-start)
 for name,value in [('report',report),('timings',timings),('manifest',rows),('takes',exports)]: (out/(name+'.json')).write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n')
 player(out,timings,exports)
 return n,str(out)

if __name__=='__main__':
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('chapters',nargs='+',type=int);p.add_argument('--model-root',required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--workers',type=int,default=2);a=p.parse_args();a.output.mkdir(exist_ok=True,parents=True)
 if any(n<802 or n>900 for n in a.chapters):raise ValueError('Expected chapters 802–900')
 state={'state':'running','chapters':{str(n):{'state':'queued'} for n in a.chapters}}
 def save():
  p=a.output/'job.json';tmp=p.with_suffix('.tmp');tmp.write_text(json.dumps(state,ensure_ascii=False,indent=2));tmp.replace(p)
 save()
 with concurrent.futures.ProcessPoolExecutor(max_workers=a.workers) as pool:
  futures={pool.submit(render,n,a.model_root,str(a.output)):n for n in a.chapters}
  for future in concurrent.futures.as_completed(futures):
   n=futures[future]
   try:
    _,out=future.result();record(n,Path(out));state['chapters'][str(n)]={'state':'audio_candidate_generated','output':out,'listening_review':'pending'}
    # Unlike retained legacy caches, these new temporary intermediates are disposable.
    shutil.rmtree(a.output/'temporary-cache'/str(n),ignore_errors=True)
    routes=Path('/workspace/work/listen/legacy-routes.json')
    if routes.exists():
     d=json.loads(routes.read_text());d[f'/legacy{n}/']=str(Path(out)/'index.html');d[f'/legacy{n}/chapter.mp3']=str(Path(out)/'chapter.mp3');d[f'/download-{n}']=str(Path(out)/'chapter.mp3');routes.write_text(json.dumps(d,ensure_ascii=False))
    print(n,'complete',flush=True)
   except Exception as e:state['chapters'][str(n)]={'state':'failed','error':str(e)};print(n,'FAILED',e,flush=True)
   save()
 state['state']='finished' if all(x['state']=='audio_candidate_generated' for x in state['chapters'].values()) else 'completed_with_errors';save()
 if min(a.chapters)==811 and max(a.chapters)==900:
  batch=json.loads((R/'batch.json').read_text());summary={'chapters_requested':100,'audio_generated':sum(x['state'] in ['audio_generated','audio_candidate_generated'] for x in batch['chapters'].values()),'failed':{n:v for n,v in state['chapters'].items() if v['state']=='failed'},'editorial_review':'pending_for_candidates','listening_review':'pending','voice_family':'legacy','website_deployed':False}
  (R/'completion.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2)+'\n')
