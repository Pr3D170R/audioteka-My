"""Render reviewed chapters sequentially; upload verified parts without overwriting assets.

MP3 and lossless synthesis cache stay outside Git. Existing voice models are required.
Cache removal is allowed only after its archive has durable, digest-verified Release assets.
"""
import argparse,hashlib,importlib.metadata,json,os,re,shutil,subprocess,sys,tarfile,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'speech/textprep'))
from performance import fingerprint,validate
from render import file_hash
from native_synth_v1 import NativeSynth,SAMPLE_RATE
from studio import synthesize,assemble,player
REPO='Pr3D170R/audioteka-My';PART_SIZE=7_000_000

def write(path,value):
 path.parent.mkdir(parents=True,exist_ok=True);tmp=path.with_suffix('.tmp');tmp.write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n');tmp.replace(path)

def validate_legacy_cast(plan):
 expected={'n':['man10.pt',1.0],'E':['eugene',.965],'W':['man9.pt',.92],'w':['man9.pt',.92]}
 for role,voice in expected.items():
  if role in plan['voices'] and plan['voices'][role]!=voice:
   raise ValueError('Inconsistent legacy voice for '+role)


class ReviewedSynth(NativeSynth):
 def generate(self,xml,voice):
  # The book contains a silent reply «…». Preserve it as a pause, not an invented word.
  import xml.etree.ElementTree as ET
  text=''.join(ET.fromstring(xml).itertext())
  if not re.search('[А-Яа-яЁё]',text):return bytes(2*round(.54*SAMPLE_RATE))
  return super().generate(xml,voice)

class Releases:
 def __init__(self):
  self.env=os.environ.copy()
  token=next((k for k in ('AUDIO_GITHUB_UPLOAD_TOKEN','AUDIO_GITHUB_TOKEN') if self.env.get(k)),None)
  if not token:raise RuntimeError('Explicit AUDIO_GITHUB_UPLOAD_TOKEN or AUDIO_GITHUB_TOKEN required')
  self.env['GH_TOKEN']=self.env[token];self.known={}
 def call(self,args):
  for attempt in range(5):
   p=subprocess.run(['gh',*args],capture_output=True,text=True,env=self.env)
   if p.returncode==0:return p.stdout
   if attempt==4 or any(s in p.stderr for s in ('401','Bad credentials')):raise RuntimeError(p.stderr[:600])
   time.sleep(min(10*(attempt+1),40))
 def api(self,path,*args):return json.loads(self.call(['api',path,*args]))
 def release(self,tag,create=False):
  if create:
   exists=subprocess.run(['gh','release','view',tag,'--repo',REPO],env=self.env,capture_output=True).returncode==0
   if not exists:self.call(['release','create',tag,'--repo',REPO,'--prerelease','--title','Studio cache 620–631','--notes','Lossless native synthesis cache for reproducible chapter renders. Not part of the player catalogue.'])
  release=self.api(f'repos/{REPO}/releases/tags/{tag}');items={};page=1
  while True:
   rows=self.api(f'repos/{REPO}/releases/{release["id"]}/assets?per_page=100&page={page}')
   items.update({x['name']:x for x in rows})
   if len(rows)<100:break
   page+=1
  self.known[tag]=items;return release
 def upload(self,path,tag,prefix):
  if tag not in self.known:self.release(tag,create=tag.startswith('audio-studio-cache'))
  parts=[];whole=file_hash(path);size=path.stat().st_size
  with path.open('rb') as stream:
   for index in range((size+PART_SIZE-1)//PART_SIZE):
    raw=stream.read(PART_SIZE);sha=hashlib.sha256(raw).hexdigest();name=prefix+(f'.part{index:02d}' if size>PART_SIZE else '')
    partdir=path.parent/'.upload';partdir.mkdir(exist_ok=True);part=partdir/name;part.write_bytes(raw)
    try:
     asset=self.known[tag].get(name) or self.known[tag].get(name+'.upload')
     if asset is None:
      self.call(['release','upload',tag,str(part),'--repo',REPO])
      # Verify the immutable uploaded asset from a fresh API response.
      self.release(tag);asset=self.known[tag].get(part.name)
      if asset is None:raise RuntimeError('Uploaded asset not found: '+part.name)
     if asset['size']!=len(raw):raise RuntimeError('Remote size mismatch: '+name)
     digest=asset.get('digest')
     if digest!='sha256:'+sha:
      # Older GitHub may omit digest; download and compare without printing data.
      if digest:raise RuntimeError('Remote digest mismatch: '+name)
      check=subprocess.run(['gh','api',f'repos/{REPO}/releases/assets/{asset["id"]}','-H','Accept: application/octet-stream'],env=self.env,capture_output=True,check=True).stdout
      if hashlib.sha256(check).hexdigest()!=sha:raise RuntimeError('Downloaded digest mismatch: '+name)
     parts.append({'id':asset['id'],'size':len(raw),'sha256':sha,'name':asset['name']})
     print('VERIFIED',tag,asset['name'],asset['size'],flush=True)
    finally:part.unlink(missing_ok=True)
  result={'size':size,'sha256':whole}
  if len(parts)==1:result['id']=parts[0]['id']
  else:result['parts']=[{k:v for k,v in x.items() if k!='name'} for x in parts]
  return result,parts

def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--chapters',nargs='+',type=int,default=list(range(620,632)));p.add_argument('--work',type=Path,required=True);p.add_argument('--model-root',type=Path,required=True);p.add_argument('--upload',action='store_true');p.add_argument('--archive-cache',action='store_true');a=p.parse_args()
 if a.archive_cache and not a.upload:p.error('--archive-cache requires --upload')
 work=a.work.resolve();work.mkdir(parents=True,exist_ok=True);remote=Releases() if a.upload else None
 for n in a.chapters:
  if n not in range(620,632):p.error('Only chapters 620–631 belong to this reviewed batch')
  folder=Path(__file__).parent/str(n);data=json.loads((folder/'prepared.json').read_text());plan=json.loads((folder/'performance.json').read_text());validate(data,plan);validate_legacy_cast(plan)
  output=work/'audio'/str(n);reportpath=output/'report.json';cache=work/'cache'/str(n)
  receiptpath=folder/'published.json'
  if a.upload and receiptpath.exists():
   old=json.loads(receiptpath.read_text())
   if old.get('prepared_sha256')==fingerprint(data) and old.get('performance_sha256')==fingerprint(plan) and (not a.archive_cache or old.get('cache')):
    for item in old['assets']+old.get('cache',{}).get('assets',[]):
     asset=remote.api(f'repos/{REPO}/releases/assets/{item["id"]}')
     if asset['size']!=item['size'] or asset.get('digest')!='sha256:'+item['sha256']:raise RuntimeError('Previously uploaded asset failed revalidation')
    print('ALREADY VERIFIED',n,flush=True);continue
  # Adopt the initial 631 render's flat cache without copying PCM.
  if n==631 and (work/'cache').exists() and list((work/'cache').glob('*.pcm')):
   cache.mkdir(exist_ok=True)
   for f in (work/'cache').iterdir():
    if f.is_file():f.rename(cache/f.name)
  before=time.perf_counter();report=json.loads(reportpath.read_text()) if reportpath.exists() else {}
  done=report.get('prepared_sha256')==fingerprint(data) and report.get('performance_sha256')==fingerprint(plan) and (output/'chapter.mp3').exists() and report.get('audio_sha256')==file_hash(output/'chapter.mp3')
  if not done:
   print('RENDER',n,len(data['segments']),flush=True)
   deps={'model':file_hash(a.model_root/'ru.pt'),'adapter':file_hash(Path(__file__).with_name('native_synth_v1.py')),'torch':importlib.metadata.version('torch'),'numpy':importlib.metadata.version('numpy'),'sample_rate':SAMPLE_RATE,'put_yo':False,'seed':0,'silence_policy':'reviewed-punctuation-540ms-v1'}
   if n==631:deps.pop('silence_policy')
   rows,stats=synthesize(data,plan,a.model_root,cache,engine=ReviewedSynth(a.model_root),dependencies=deps)
   report,timings,exports=assemble(rows,cache,output);report.update(stats,prepared_sha256=fingerprint(data),performance_sha256=fingerprint(plan),audio_sha256=file_hash(output/'chapter.mp3'),wall_seconds=time.perf_counter()-before)
   for name,value in [('report',report),('timings',timings),('manifest',rows),('takes',exports)]:write(output/(name+'.json'),value)
   player(output,timings,exports)
  for name in ('report','timings','manifest'):shutil.copyfile(output/(name+'.json'),folder/(name+'.json'))
  if a.upload:
   entry,assets=remote.upload(output/'chapter.mp3','audio-library-old',f'{n}-studio-{report["audio_sha256"][:12]}.mp3');entry['duration']=report['duration']
   receipt={'chapter':n,'audio':entry,'assets':assets,'verification':'GitHub remote byte size and SHA-256','prepared_sha256':fingerprint(data),'performance_sha256':fingerprint(plan)}
   if a.archive_cache:
    archive=work/f'cache-{n}.tar.gz'
    with tarfile.open(archive,'w:gz',compresslevel=3) as tar:
     for f in sorted(cache.iterdir()):tar.add(f,arcname=f.name)
    record,parts=remote.upload(archive,'audio-studio-cache-620-631',f'cache-{n}-{file_hash(archive)[:12]}.tar.gz');receipt['cache']={**record,'assets':parts}
    write(folder/'published.json',receipt)
    # Only this task's own cache, after durable verified upload. Restore archive to reuse.
    if cache.parent!=work/'cache' or cache.name!=str(n):raise ValueError('Unsafe cache cleanup')
    shutil.rmtree(cache);archive.unlink()
   write(folder/'published.json',receipt)
   # Keep finished MP3 until deployment verification unless constrained disk requires cleanup.
  if a.archive_cache:(output/'chapter.mp3').unlink(missing_ok=True)
  print('DONE',n,round(report['duration'],2),flush=True)
if __name__=='__main__':main()
