"""Process and publish chapters sequentially, with a durable checkpoint per chapter."""
from pathlib import Path
import os,json,subprocess,time,hashlib
root=Path('/workspace/work')
env=os.environ.copy()
env['PYTHONPATH']=str(root/'lib')+':'+str(root/'castref')
env['OPENBLAS_NUM_THREADS']='1'
env['OMP_NUM_THREADS']='1'
state_path=root/'film-output/job-state.json'
def state(**values):
 temporary=state_path.with_suffix('.tmp')
 temporary.write_text(json.dumps(values,ensure_ascii=False,indent=2))
 temporary.replace(state_path)
# The first chapter is already being rendered for verification.
while not (root/'film-output/500.json').exists():
 time.sleep(2)
for n in range(500,606):
 if (root/f'film-output/{n}.published').exists():continue
 for attempt in range(1,4):
  state(chapter=n,attempt=attempt,status='rendering',completed=len(list((root/'film-output').glob('*.published'))))
  with (root/f'film-output/{n}.log').open('a') as log:
   audio=root/f'film-output/{n}-film.mp3'
   audit=root/f'film-output/{n}.json'
   valid=False
   if audio.exists() and audit.exists():
    try:valid=json.loads(audit.read_text()).get('sha256')==hashlib.sha256(audio.read_bytes()).hexdigest()
    except json.JSONDecodeError:pass
   if not valid:
    result=subprocess.run(['python','-u','film_batch.py',str(n)],cwd=root/'castref',env=env,stdout=log,stderr=subprocess.STDOUT)
    if result.returncode:
     if attempt==3:raise RuntimeError(f'Rendering failed: {n}')
     continue
   state(chapter=n,attempt=attempt,status='publishing',completed=len(list((root/'film-output').glob('*.published'))))
   result=subprocess.run(['python','-u',str(Path(__file__).with_name('publish-film.py')),str(n)],cwd=root,env=env,stdout=log,stderr=subprocess.STDOUT)
  if result.returncode==0:break
  if attempt==3:raise RuntimeError(f'Publishing failed: {n}')
  time.sleep(5)
 print('COMPLETED',n,flush=True)
state(status='complete',completed=106)
