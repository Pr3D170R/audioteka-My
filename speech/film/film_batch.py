from voices import *
import hashlib,time,sys,gc,ctypes
from collections import defaultdict,Counter
ROOT=Path(os.environ.get('AUDIO_WORKSPACE','/workspace/work'))
DEST=ROOT/'film-output'
DEST.mkdir(exist_ok=True)
config=json.loads((ROOT/'film/voices.json').read_text())
profiles=config['voices']
names={
'E':'Е Сю','ye':'Е Сю','C':'Чень Го','chen':'Чень Го','T':'Танг Ро','tang':'Танг Ро',
'B':'Булочка','bun':'Булочка','S':'Су Мученг','H':'Хуан Шаотян',
'D':'Чунь Илао (Поздняя Весна)','A':'Лю Хао','F':'Лазурный Поток','G':'Цзян Ю','I':'Седьмое Поле','J':'Чунь Илао (Поздняя Весна)',
'K':'Сун Сян','L':'Спящий Месяц','M':'Менеджер клуба','O':'Ван Екси','P':'Цяо Ифань',
'Q':'Телекомментатор','R':'Цзян Ю — доклад капитану','U':'Юй Вэньчжоу','V':'Седьмое Поле',
'W':'Чжан Синьцзе','X':'Цзян Ю','Y':'Спящий Месяц','Z':'Хань Вэньцин',
'a':'Менеджер клуба','an':'Менеджер клуба','s':'reception','m':'reception',
'luo':'Скрытый Свет (Мэй Гуан)','w':'w'}
identities={
'Ли Хао':'Лю Хао','Лю Хао':'Лю Хао','Малыш Бэй':'Спящий Месяц',
'Сун Сян':'Сун Сян','Лазурный Поток':'Лазурный Поток','Лазурный Мост':'Лазурный Поток',
'Цяо Ифань':'Цяо Ифань','Ван Екси':'Ван Екси','Юй Вэньчжоу':'Юй Вэньчжоу',
'Цзян Ю':'Цзян Ю','Чжан Синьцзе':'Чжан Синьцзе','Хань Вэньцин':'Хань Вэньцин',
'Скрытый Свет':'Скрытый Свет (Мэй Гуан)','Мэй Гуан':'Скрытый Свет (Мэй Гуан)',
'Рубака Лоулань':'Телекомментатор','Ночной Прилив':'Седьмое Поле','Океан Впереди':'Цзян Ю',
'Холодная Ночь':'Чунь Илао (Поздняя Весна)','Счастливый Баран':'Цяо Ифань — призрачный клинок',
'Маленькие Холодные Ручки':'Менеджер клуба','Ань Вэньи':'Менеджер клуба'}
import re
chapter_defaults={}
def profile_for(rows,j):
 role=rows[j][1]
 name=chapter_defaults.get(role,names[role])
 if role in ['E','ye','C','chen','T','tang','B','bun','S','w']:return name
 paragraph=rows[j][0]
 aside=rows[j+1][2] if j+1<len(rows) and rows[j+1][0]==paragraph and rows[j+1][1]=='n' else ''
 aside=aside.replace('+','').replace('ё','е')
 for identity,target in identities.items():
  if identity.replace('ё','е') in aside:return target
 return name

torch.backends.mkldnn.enabled=False
model=Converter()
model.m.requires_grad_(False)
torch.set_num_threads(2)
allocator=ctypes.CDLL(None)
def chunks_at_pauses(source):
 offset=0
 while offset<len(source):
  end=min(len(source),offset+3*s)
  if end<len(source):
   left=max(offset+1024,end-s//2)
   right=min(len(source),end+s//4)
   energy=np.convolve(abs(source[left:right]),np.ones(220)/220,mode='valid')
   end=left+int(energy.argmin())+110
  yield source[offset:end]
  offset=end

for layer in model.m.modules():
 if hasattr(layer,'weight_g'):torch.nn.utils.remove_weight_norm(layer)
embeddings={}
reference_hashes={}
with Path('converter.pth').open('rb') as model_stream:
 model_hash=hashlib.file_digest(model_stream,'sha256').hexdigest()
tts=None
def synthetic_line(text,name,length):
 global tts
 if tts is None:
  torch._C._set_graph_executor_optimize(False)
  tts=torch.package.PackageImporter(str(ROOT/'ru.pt')).load_pickle('tts_models','model')
 import textwrap
 pieces=[]
 for sentence in re.split(r'(?<=[.!?…])\s+',text):
  for part in textwrap.wrap(sentence,width=240,break_long_words=False,break_on_hyphens=False):
   try:
    wave=tts.apply_tts(text=part,speaker=profiles[name]['speaker'],sample_rate=24000,put_accent=True,put_yo=True).numpy()
   except Exception:
    wave=tts.apply_tts(text=part.replace('+',''),speaker=profiles[name]['speaker'],sample_rate=24000,put_accent=True,put_yo=True).numpy()
   pieces.extend([wave,np.zeros(4320,dtype=np.float32)])
 raw=np.concatenate(pieces).astype('<f4')
 factor=(len(raw)/24000)/(length/s)
 filters=[]
 while factor<.5:
  filters.append('atempo=0.5');factor/=.5
 while factor>2:
  filters.append('atempo=2');factor/=2
 filters.extend([f'atempo={factor}',f'apad',f'atrim=duration={length/s}'])
 encoded=sp.check_output(['ffmpeg','-v','error','-f','f32le','-ar','24000','-ac','1','-i','-','-af',','.join(filters),'-ar',str(s),'-f','f32le','-'],input=raw.tobytes())
 result=np.frombuffer(encoded,'<f4').copy()
 result=np.pad(result,(0,max(0,length-len(result))))[:length]
 return clean(result)
def target_for(name):
 if name not in embeddings:
  ref=ROOT/'film'/profiles[name]['reference']
  samples=clean(trim(get(ref)))
  embeddings[name]=model.embed(samples)
 return embeddings[name]
def timings(n,rows):
 folder=ROOT/('voices600' if n<=600 else 'trial')
 if n<=600:return json.loads((folder/f'{n}.times').read_text())
 result=[];t=0
 for j,(paragraph,role,text) in enumerate(rows):
  duration=(folder/f'{n}-{j}.pcm').stat().st_size/48000
  result.append([t,duration])
  t+=duration+(.66 if paragraph==0 else .23 if j+1==len(rows) or paragraph!=rows[j+1][0] else .065)
 return result
for n in map(int,sys.argv[1:]):
 dest=DEST/f'{n}-film.mp3'
 audit=DEST/f'{n}.json'
 if dest.exists() and audit.exists():
  try:previous=json.loads(audit.read_text())
  except json.JSONDecodeError:previous={}
  if previous.get('sha256')==hashlib.sha256(dest.read_bytes()).hexdigest():continue
 folder=ROOT/('voices600' if n<=600 else 'trial')
 rows=json.loads((folder/f'{n}.json').read_text())
 chapter_defaults={}
 counts=defaultdict(Counter)
 for j,row in enumerate(rows):
  if row[1]!='n':counts[row[1]][profile_for(rows,j)]+=1
 chapter_defaults={role:choices.most_common(1)[0][0] for role,choices in counts.items()}
 times=timings(n,rows)
 src=ROOT/f'shelf/public/{n}.mp3'
 x=np.frombuffer(sp.check_output(['ffmpeg','-v','error','-i',str(src),'-ar',str(s),'-ac','1','-f','f32le','-']),'<f4').copy()
 used=[]
 cache_root=DEST/'segments'/str(n)
 cache_root.mkdir(parents=True,exist_ok=True)
 source_hash=hashlib.sha256(src.read_bytes()).hexdigest()
 base_key=source_hash+model_hash+json.dumps(config,sort_keys=True,ensure_ascii=False)+'film-v1'
 start=time.time()
 for j,(paragraph,role,text) in enumerate(rows):
  if role=='n':continue
  name=profile_for(rows,j)
  used.append([j,role,name])
  t,d=times[j];a=round(t*s);b=min(len(x),round((t+d)*s))
  if not profiles[name].get('reference'):
   x[a:b]=synthetic_line(text,name,b-a)
   print(n,j,'SYNTHETIC',name,flush=True)
   gc.collect();allocator.malloc_trim(0)
   continue
  if name not in reference_hashes:
   reference_hashes[name]=hashlib.sha256((ROOT/'film'/profiles[name]['reference']).read_bytes()).hexdigest()
  segment_key=hashlib.sha256((base_key+str(j)+name+repr((t,d))+reference_hashes[name]).encode()).hexdigest()[:20]
  segment_path=cache_root/(str(j)+'-'+segment_key+'.npy')
  if segment_path.exists():
   cached=np.load(segment_path,allow_pickle=False)
   if len(cached)==b-a and np.isfinite(cached).all():
    x[a:b]=cached
    print(n,j,'CACHED',flush=True)
    continue
  source=x[a:b].copy()
  converted=[]
  for chunk_number,chunk in enumerate(chunks_at_pauses(source)):
   if len(chunk)<1024 or np.std(chunk)<.001:
    converted.append(chunk);continue
   chunk=clean(chunk)
   src_embedding=model.embed(chunk)
   target=.84*target_for(name)+.16*src_embedding
   torch.manual_seed(n*10000+j*100+chunk_number)
   wave=model.convert(chunk,src_embedding,target,.26)
   wave=np.interp(np.linspace(0,len(wave)-1,len(chunk)),np.arange(len(wave)),wave)
   wave=clean(wave)
   ramp=min(150,len(wave)//4)
   wave[:ramp]*=np.linspace(0,1,ramp)
   wave[-ramp:]*=np.linspace(1,0,ramp)
   converted.append(wave)
  result=np.concatenate(converted)
  assert len(result)==b-a
  x[a:b]=result
  temporary_segment=segment_path.with_suffix('.tmp')
  with temporary_segment.open('wb') as stream:
   np.save(stream,x[a:b],allow_pickle=False)
  temporary_segment.replace(segment_path)
  del source,converted,result
  gc.collect()
  allocator.malloc_trim(0)
  print(n,j,len(rows),round(time.time()-start),flush=True)
 pcm=np.round(np.clip(x,-.998,.998)*32767).astype('<i2').tobytes()
 sp.run(['ffmpeg','-v','error','-y','-f','s16le','-ar',str(s),'-ac','1','-i','-','-b:a','96k','-metadata',f'title=Глава {n} · film','-metadata','album=Аватар Короля','-metadata','comment=Синтетические голоса film; диктор из прежней озвучки',str(dest)],input=pcm,check=True)
 sp.run(['ffmpeg','-v','error','-xerror','-i',str(dest),'-f','null','-'],check=True)
 temporary_audit=audit.with_suffix('.tmp')
 temporary_audit.write_text(json.dumps({'chapter':n,'narrator':'original audio','roles':used,'duration':len(x)/s,'sha256':hashlib.sha256(dest.read_bytes()).hexdigest()},ensure_ascii=False,indent=2))
 temporary_audit.replace(audit)
 print('DONE',n,round(time.time()-start),dest.stat().st_size,flush=True)
