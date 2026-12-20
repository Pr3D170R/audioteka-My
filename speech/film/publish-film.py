"""Upload, verify and publish one completed film chapter."""
from pathlib import Path
import os,json,subprocess,hashlib,time,sys,shutil
ROOT=Path('/workspace/work')
project=ROOT/'release-project'
repo='Pr3D170R/audioteka-My'
branch='feature/film-500-605'
env=os.environ.copy()
env['GH_TOKEN']=env['AUDIO_GITHUB_TOKEN']
def command(args,input=None):
 result=subprocess.run(args,input=input,env=env,capture_output=True,text=True)
 if result.returncode:
  raise RuntimeError(result.stderr[:1000])
 return result.stdout
def api(path,payload=None,method=None):
 args=['gh','api',path]
 if payload is not None:args+=['--method',method or 'POST','--input','-']
 for attempt in range(3):
  try:return json.loads(command(args,json.dumps(payload) if payload is not None else None))
  except RuntimeError as error:
   transient=any(code in str(error) for code in ('HTTP 502','HTTP 503','HTTP 504'))
   if payload is not None or not transient or attempt==2:raise
   time.sleep(3*(attempt+1))
def assets_for(release):
 result={}
 for page in range(1,10):
  batch=api(f'repos/{repo}/releases/{release}/assets?per_page=100&page={page}')
  result.update({a['name']:a for a in batch})
  if len(batch)<100:return result
 raise RuntimeError('Too many release assets')
n=int(sys.argv[1])
audio=ROOT/f'film-output/{n}-film.mp3'
audit_path=ROOT/f'film-output/{n}.json'
audit=json.loads(audit_path.read_text())
assert hashlib.sha256(audio.read_bytes()).hexdigest()==audit['sha256']
release=api(f'repos/{repo}/releases/tags/audio-library-film')
assets=assets_for(release['id'])
files=[]
if audio.stat().st_size>8000000:
 with audio.open('rb') as stream:
  index=0
  while data:=stream.read(7000000):
   path=audio.with_name(audio.name+'.part'+str(index))
   path.write_bytes(data);files.append(path);index+=1
else:files=[audio]
uploaded=[]
for path in files:
 digest=hashlib.sha256(path.read_bytes()).hexdigest()
 if path.name not in assets:
  command(['gh','release','upload','audio-library-film',str(path),'--repo',repo])
  assets=assets_for(release['id'])
 asset=assets[path.name]
 if asset['size']!=path.stat().st_size or asset.get('digest')!='sha256:'+digest:
  raise RuntimeError('Release file differs: '+path.name)
 uploaded.append({'id':asset['id'],'size':asset['size'],'sha256':digest})
entry={'size':audio.stat().st_size,'sha256':audit['sha256'],'duration':audit['duration']}
if len(uploaded)==1 and files[0]==audio:entry['id']=uploaded[0]['id']
else:entry['parts']=uploaded
manifest_path=project/'film-assets.json'
manifest=json.loads(manifest_path.read_text())
manifest[str(n)]=entry
temporary=manifest_path.with_suffix('.tmp')
temporary.write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n')
temporary.replace(manifest_path)
# Commit the source and the verified manifest before deployment.
try:head=api(f'repos/{repo}/git/ref/heads/{branch}')['object']['sha']
except RuntimeError:
 head=api(f'repos/{repo}/git/ref/heads/main')['object']['sha']
 api(f'repos/{repo}/git/refs',{'ref':'refs/heads/'+branch,'sha':head})
base=api(f'repos/{repo}/git/commits/{head}')
paths=['worker.js','release-audio.js','release-assets.json','film-assets.json','build.py','voice_variants.py','public/index.html','public/sw.js']
tree=[{'path':p,'mode':'100644','type':'blob','content':(project/p).read_text()} for p in paths]
tree.append({'path':'speech/film/film_batch.py','mode':'100644','type':'blob','content':(ROOT/'castref/film_batch.py').read_text()})
tree.append({'path':f'speech/film/completed/{n}.json','mode':'100644','type':'blob','content':audit_path.read_text()})
tree.append({'path':'speech/film/voices.py','mode':'100644','type':'blob','content':(ROOT/'castref/voices.py').read_text()})
tree.append({'path':'speech/film/publish-film.py','mode':'100644','type':'blob','content':Path(__file__).read_text()})
tree.append({'path':'speech/film/run-film-job.py','mode':'100644','type':'blob','content':(ROOT/'run-film-job.py').read_text()})
created=api(f'repos/{repo}/git/trees',{'base_tree':base['tree']['sha'],'tree':tree})
commit=api(f'repos/{repo}/git/commits',{'message':f'Добавить главу {n} film, сохранить прежнего диктора','tree':created['sha'],'parents':[head]})
api(f'repos/{repo}/git/refs/heads/{branch}',{'sha':commit['sha'],'force':False},'PATCH')
env['XDG_CONFIG_HOME']=str(ROOT/'cfhome/.config')
env['WRANGLER_SEND_METRICS']='false'
print(command([str(ROOT/'shelf/node_modules/.bin/wrangler'),'deploy','--keep-vars','--config',str(project/'wrangler.jsonc')]),flush=True)
# Verify a range from the published chapter against the local output.
sys.path.insert(0,str(ROOT/'httpdeps'))
import requests
url='https://my-audio-shelf-f42350.audio-f42350.workers.dev'
session=requests.Session()
session.headers['Origin']=url
session.post(url+'/login',json={'key':(ROOT/'owner.key').read_text()},timeout=45).raise_for_status()
try:
 for start in [0,audio.stat().st_size//2,audio.stat().st_size-1000]:
  response=session.get(url+f'/film/{n}.mp3',headers={'Range':f'bytes={start}-{start+999}'},timeout=60)
  assert response.status_code==206,(n,response.status_code)
  with audio.open('rb') as stream:
   stream.seek(start);assert response.content==stream.read(1000)
 metadata=session.get(url+'/audio-variants',timeout=40).json()
 assert metadata[str(n)]['size']==entry['size']
finally:session.post(url+'/logout',json={},timeout=30)
print('PUBLISHED',n,commit['sha'],flush=True)
(ROOT/f'film-output/{n}.published').write_text(commit['sha'])
for path in files:
 if path!=audio:path.unlink()
if n!=500:audio.unlink()

shutil.rmtree(ROOT/f'film-output/segments/{n}',ignore_errors=True)
