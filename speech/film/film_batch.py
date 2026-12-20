from voices import *
import hashlib,time,sys,gc,ctypes,io
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from render_cache import inputs_hash,file_hash,runtime_versions,valid_artifacts,write_manifest,load_segment,save_segment,FileHashes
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
 ref=ROOT/'film'/profiles[name]['reference']
 key=(name,resource_hash(ref))
 if key not in embeddings:
  samples=clean(trim(get(ref)))
  embeddings[key]=model.embed(samples)
 return embeddings[key]
def timings(n,rows):
 folder=ROOT/('voices600' if n<=600 else 'trial')
 if n<=600:return json.loads((folder/f'{n}.times').read_text())
 result=[];t=0
 for j,(paragraph,role,text) in enumerate(rows):
  duration=(folder/f'{n}-{j}.pcm').stat().st_size/48000
  result.append([t,duration])
  t+=duration+(.66 if paragraph==0 else .23 if j+1==len(rows) or paragraph!=rows[j+1][0] else .065)
 return result
resource_hash=FileHashes()
algorithm={'renderer':file_hash(__file__),'voices_code':file_hash(Path(__file__).with_name('voices.py')),
 'cache':file_hash(Path(__file__).resolve().parents[1]/'render_cache.py'),'converter':model_hash,
 'converter_config':file_hash('config.json'),
 'runtime':runtime_versions(['torch','numpy','scipy','praat-parselmouth','openvoice']),
 'ffmpeg':sp.check_output(['ffmpeg','-version'],text=True).splitlines()[0]}
for n in map(int,sys.argv[1:]):
 dest=DEST/f'{n}-film.mp3'
 audit=DEST/f'{n}.json'
 folder=ROOT/('voices600' if n<=600 else 'trial')
 rows=json.loads((folder/f'{n}.json').read_text())
 chapter_defaults={}
 counts=defaultdict(Counter)
 for j,row in enumerate(rows):
  if row[1]!='n':counts[row[1]][profile_for(rows,j)]+=1
 chapter_defaults={role:choices.most_common(1)[0][0] for role,choices in counts.items()}
 times=timings(n,rows)
 src=ROOT/f'shelf/public/{n}.mp3'
 source_hash=file_hash(src)
 prosody_path=folder/f'{n}.prosody.json'
 prosody=json.loads(prosody_path.read_text()) if prosody_path.exists() else None
 if prosody is not None and len(prosody)!=len(rows):raise ValueError('Не совпадает сценарий и интонационная разметка')
 segment_keys={}
 resolved=[]
 for j,row in enumerate(rows):
  if row[1]=='n':continue
  name=profile_for(rows,j)
  profile=profiles[name]
  reference=resource_hash(ROOT/'film'/profile['reference']) if profile.get('reference') else None
  tts_hash=resource_hash(ROOT/'ru.pt') if not reference else None
  detail={'algorithm':algorithm,'source':source_hash,'chapter':n,'index':j,'row':row,
   'timing':times[j],'prosody':prosody[j] if prosody is not None else None,
   'name':name,'profile':profile,'reference':reference,'tts':tts_hash}
  segment_keys[j]=inputs_hash(detail)
  resolved.append([j,name,segment_keys[j]])
 fingerprint=inputs_hash({'algorithm':algorithm,'source':source_hash,'rows':rows,'timings':times,
  'prosody':prosody,'config':config,'segments':resolved})
 if valid_artifacts(audit,fingerprint,{'mp3':dest}):
  print('CACHED',n,flush=True)
  continue
 x=np.frombuffer(sp.check_output(['ffmpeg','-v','error','-i',str(src),'-ar',str(s),'-ac','1','-f','f32le','-']),'<f4').copy()
 used=[]
 cache_root=DEST/'segments'/str(n)
 cache_root.mkdir(parents=True,exist_ok=True)
 start=time.time()
 for j,(paragraph,role,text) in enumerate(rows):
  if role=='n':continue
  name=profile_for(rows,j)
  used.append([j,role,name])
  t,d=times[j];a=round(t*s);b=min(len(x),round((t+d)*s))
  segment_key=segment_keys[j]
  segment_path=cache_root/(str(j)+'-'+segment_key+'.npy')
  data=load_segment(segment_path,segment_key)
  if data is not None:
   try:
    cached=np.load(io.BytesIO(data),allow_pickle=False)
    if cached.ndim==1 and len(cached)==b-a and np.isfinite(cached).all():
     x[a:b]=cached
     print(n,j,'CACHED',flush=True)
     continue
   except (ValueError,OSError,EOFError):pass
  if not profiles[name].get('reference'):
   result=synthetic_line(text,name,b-a)
  else:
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
  if len(result)!=b-a or not np.isfinite(result).all():raise ValueError(f'Некорректный сегмент {n}/{j}')
  x[a:b]=result
  buffer=io.BytesIO()
  np.save(buffer,result,allow_pickle=False)
  save_segment(segment_path,segment_key,buffer.getvalue())
  del result
  if profiles[name].get('reference'):del source,converted
  gc.collect()
  allocator.malloc_trim(0)
  print(n,j,len(rows),round(time.time()-start),flush=True)
 partial=dest.with_name(f'{n}-film.partial.mp3')
 pcm=np.round(np.clip(x,-.998,.998)*32767).astype('<i2').tobytes()
 sp.run(['ffmpeg','-v','error','-y','-f','s16le','-ar',str(s),'-ac','1','-i','-','-b:a','96k','-metadata',f'title=Глава {n} · film','-metadata','album=Аватар Короля','-metadata','comment=Синтетические голоса film; диктор из прежней озвучки',str(partial)],input=pcm,check=True)
 sp.run(['ffmpeg','-v','error','-xerror','-i',str(partial),'-f','null','-'],check=True)
 os.replace(partial,dest)
 write_manifest(audit,fingerprint,{'mp3':dest},chapter=n,narrator='original audio',roles=used,
  duration=len(x)/s,sha256=file_hash(dest))
 print('DONE',n,round(time.time()-start),dest.stat().st_size,flush=True)
