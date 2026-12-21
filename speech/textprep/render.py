"""Render prepared speech with the unchanged legacy voices and a verified chunk cache."""
import argparse,hashlib,json,os,runpy,subprocess,sys,tempfile,time
from pathlib import Path

def file_hash(path):
 return hashlib.file_digest(Path(path).open('rb'),'sha256').hexdigest()

def cache_key(text,voice,rate,dependencies):
 payload=json.dumps([text,[voice[0],float(voice[1])],float(rate),dependencies],sort_keys=True,ensure_ascii=False).encode()
 return hashlib.sha256(payload).hexdigest()

def cached_wave(folder,key,make):
 folder=Path(folder);folder.mkdir(parents=True,exist_ok=True);data=folder/(key+'.pcm');meta=folder/(key+'.json')
 if data.exists() and meta.exists():
  raw=data.read_bytes();record=json.loads(meta.read_text())
  if len(raw)==record['bytes'] and hashlib.sha256(raw).hexdigest()==record['sha256']:return raw,True
  raise ValueError('Corrupt synthesis cache: '+key)
 raw=make()
 if not raw or len(raw)%2:raise ValueError('Invalid PCM from synthesizer')
 with tempfile.NamedTemporaryFile(dir=folder,delete=False) as f:f.write(raw);temporary=Path(f.name)
 temporary.replace(data);meta.write_text(json.dumps({'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()}))
 return raw,False

class ReviewedYoModel:
 def __init__(self,model):self.model=model
 def apply_tts(self,*args,**kwargs):
  # The chapter has already been checked; do not let an independent model undo е/ё decisions.
  kwargs['put_yo']=False
  return self.model.apply_tts(*args,**kwargs)
 def __getattr__(self,name):return getattr(self.model,name)

def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('prepared',type=Path);p.add_argument('--model-root',type=Path,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--cache',type=Path,required=True);a=p.parse_args()
 a.prepared=a.prepared.resolve();a.output=a.output.resolve();a.cache=a.cache.resolve();a.model_root=a.model_root.resolve()
 data=json.loads(a.prepared.read_text())
 if not data.get('ready',True):raise ValueError('Unresolved е/ё cases: review the draft before synthesis')
 a.output.mkdir(parents=True,exist_ok=True)
 start=time.perf_counter();engine=a.model_root/'voices600.py';model_hash=file_hash(a.model_root/'ru.pt');engine_hash=file_hash(engine)
 old_cwd=Path.cwd();saved=sys.argv;os.chdir(a.model_root);sys.argv=[str(engine)]
 try:legacy=runpy.run_path(str(engine))
 finally:sys.argv=saved
 voices=legacy['voices'];synth=legacy['synth'];chunks=legacy['chunks'];torch=legacy['torch'];model_sec=time.perf_counter()-start
 reviewed_yo=data.get('yo',{}).get('checked',False)
 if reviewed_yo:synth.__globals__['m']=ReviewedYoModel(legacy['m'])
 deps={};hits=misses=0;total=0;timings=[];synth_sec=0
 try:
  with (a.output/'chapter.pcm').open('wb') as stream:
   for index,row in enumerate(data['segments']):
    role=row['role'];voice=voices[role];rate=.95 if row['paragraph']==0 else row.get('rate',1.0)
    if row['paragraph']!=0 and rate==1 and role!='n':
     if row['tts'].endswith('!'):rate=1.025
     if '...' in row['tts'] or len(row['tts'])<8:rate=.975
    if role not in deps:deps[role]={'engine':engine_hash,'model':model_hash,'voice':file_hash(a.model_root/voice[0]) if voice[0].endswith('.pt') else voice[0],'torch':torch.__version__,'format':'pcm-s16le-24000-mono-v1','put_yo':not reviewed_yo,'adapter':'reviewed-yo-v1'}
    length=0
    for text in chunks(row['tts']):
     key=cache_key(text,voice,rate,deps[role]);beg=time.perf_counter()
     raw,hit=cached_wave(a.cache,key,lambda:synth(text,role,rate));synth_sec+=time.perf_counter()-beg
     hits+=int(hit);misses+=int(not hit);stream.write(raw);length+=len(raw)
    timings.append({'id':row['id'],'paragraph':row['paragraph'],'role':role,'display':row['display'],'tts':row['tts'],'start':total/48000,'duration':length/48000})
    pause=660 if row['paragraph']==0 else row.get('pause_ms',230) if index+1==len(data['segments']) or data['segments'][index+1]['paragraph']!=row['paragraph'] else 65
    stream.write(bytes(48*pause));total+=length+48*pause
    print(f'{index+1}/{len(data["segments"])} {role}',flush=True)
  subprocess.run(['ffmpeg','-v','error','-y','-f','s16le','-ar','24000','-ac','1','-i',str(a.output/'chapter.pcm'),'-af','highpass=f=65,acompressor=threshold=0.25:ratio=2:attack=8:release=90,volume=1.25,alimiter=limit=0.87:level=false:latency=true','-b:a','96k',str(a.output/'chapter.partial.mp3')],check=True)
  subprocess.run(['ffmpeg','-v','error','-xerror','-i',str(a.output/'chapter.partial.mp3'),'-f','null','-'],check=True)
  (a.output/'chapter.partial.mp3').replace(a.output/'chapter.mp3');(a.output/'chapter.pcm').unlink()
  report={'cache_hits':hits,'synth_calls':misses,'chunks':hits+misses,'duration':total/48000,'model_load_seconds':model_sec,'synthesis_cache_seconds':synth_sec,'wall_seconds':time.perf_counter()-start,'prepared_sha256':file_hash(a.prepared),'audio_sha256':file_hash(a.output/'chapter.mp3'),'voices':{r:list(voices[r]) for r in deps},'dependencies':deps}
  (a.output/'timings.json').write_text(json.dumps(timings,ensure_ascii=False,indent=2));(a.output/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2));print(json.dumps(report),flush=True)
 finally:os.chdir(old_cwd)
if __name__=='__main__':main()
