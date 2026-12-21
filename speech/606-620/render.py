import argparse,runpy,os,sys,json,subprocess as sp
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from render_cache import inputs_hash,file_hash,runtime_versions,valid_artifacts,write_manifest,load_segment,save_segment,atomic_bytes
parser=argparse.ArgumentParser(description='Озвучка глав 606–620 прежними голосами')
parser.add_argument('--model-root',type=Path,default=Path(__file__).resolve().parent.parent/'461-600')
parser.add_argument('--output',type=Path,default=Path(__file__).resolve().parent/'output')
parser.add_argument('--chapters',nargs='+',type=int,default=list(range(606,621)))
parser.add_argument('--check',action='store_true')
args=parser.parse_args()
args.output=args.output.resolve()
model_root=args.model_root.resolve();source_root=Path(__file__).resolve().parent
for n in args.chapters:
 if n not in range(606,621):parser.error('Глава должна быть в диапазоне 606–620')
 rows=json.loads((source_root/'scripts'/f'{n}.json').read_text())
 if len(rows)!=len(json.loads((source_root/'display'/f'{n}.json').read_text())):raise ValueError('Не совпадает текст и разметка')
for name in ['voices600.py','ru.pt','man10.pt','man9.pt','emb.pt','trial/bun.pt','redo']:
 if not (model_root/name).exists():raise FileNotFoundError(model_root/name)
if args.check:
 print(f'Проверено глав: {len(args.chapters)}. Модели: {model_root}');raise SystemExit(0)
os.chdir(model_root)
saved_argv=sys.argv;sys.argv=[str(model_root/'voices600.py')]
try:legacy=runpy.run_path(str(model_root/'voices600.py'))
finally:sys.argv=saved_argv
synth,chunks,voices=(legacy[k] for k in ['synth','chunks','voices'])
ROOT=source_root
OUT=args.output.resolve();OUT.mkdir(parents=True,exist_ok=True)
algorithm={'renderer':file_hash(__file__),'cache':file_hash(Path(__file__).resolve().parents[1]/'render_cache.py'),
 'synth':file_hash(model_root/'voices600.py'),'model':file_hash(model_root/'ru.pt'),
 'embedding':file_hash(model_root/'emb.pt'),'runtime':runtime_versions(['torch','numpy']),
 'ffmpeg':sp.check_output(['ffmpeg','-version'],text=True).splitlines()[0]}
for n in args.chapters:
 dest=OUT/f'{n}.mp3'
 rows=json.loads((ROOT/'scripts'/f'{n}.json').read_text())
 display=json.loads((ROOT/'display'/f'{n}.json').read_text())
 prosody=json.loads((ROOT/'scripts'/f'{n}.prosody.json').read_text())
 title=(ROOT/'source'/f'{n}.txt').read_text().splitlines()[0]
 role_inputs={}
 for role in sorted({row[1] for row in rows}):
  voice,speed=voices[role]
  role_inputs[role]={'voice':voice,'speed':speed,
   'sample':file_hash(model_root/voice) if voice.endswith('.pt') else None}
 fingerprint=inputs_hash({'algorithm':algorithm,'rows':rows,'display':display,'prosody':prosody,'title':title,'voices':role_inputs})
 artifacts={'mp3':dest,'times':OUT/f'{n}.times.json','cues':OUT/f'{n}.cues.json'}
 if valid_artifacts(OUT/f'{n}.json',fingerprint,artifacts):
  print('CACHED',n,flush=True)
  continue
 times=[];total=0;pcm=OUT/f'{n}.pcm'
 segment_root=OUT/'segments'/str(n)
 with pcm.open('wb') as stream:
  for j,(i,r,s) in enumerate(rows):
   rate=.95 if i==0 else .97 if prosody[j]['mood']=='quiet' else 1
   if r!='n' and prosody[j]['mood']!='quiet':
    if s.endswith('!'):rate=1.025
    if '...' in s or len(s)<8:rate=.975
   segment_key=inputs_hash({'algorithm':algorithm,'row':[i,r,s],'prosody':prosody[j],'rate':rate,'voice':role_inputs[r]})
   segment_path=segment_root/(segment_key+'.pcm')
   data=load_segment(segment_path,segment_key)
   if data is None or not data or len(data)%2:
    data=b''.join(synth(x,r,rate) for x in chunks(s))
    if not data or len(data)%2:raise ValueError(f'Некорректный PCM {n}/{j}')
    save_segment(segment_path,segment_key,data)
   else:print('CACHED SEGMENT',n,j,flush=True)
   assert len(data)>0,(n,j,r,s)
   pause=660 if i==0 else 300 if prosody[j]['mood']=='quiet' and (j+1==len(rows) or i!=rows[j+1][0]) else 230 if j+1==len(rows) or i!=rows[j+1][0] else 65
   times.append([total/48000,len(data)/48000])
   stream.write(data);stream.write(bytes(48*pause));total+=len(data)+48*pause
   print(f'{n} {j+1}/{len(rows)} {r}',flush=True)
 partial=OUT/f'{n}.partial.mp3'
 sp.run(['ffmpeg','-v','error','-y','-f','s16le','-ar','24000','-ac','1','-i',str(pcm),'-af','highpass=f=65,acompressor=threshold=0.25:ratio=2:attack=8:release=90,volume=1.25,alimiter=limit=0.87:level=false:latency=true','-b:a','96k','-metadata','title='+title,'-metadata','album=Аватар Короля','-metadata',f'track={n}',str(partial)],check=True)
 sp.run(['ffmpeg','-v','error','-xerror','-i',str(partial),'-f','null','-'],check=True)
 os.replace(partial,dest);pcm.unlink()
 atomic_bytes(OUT/f'{n}.times.json',json.dumps(times).encode())
 cues=[[round(t[0],3),s] for t,s in zip(times,display)]
 atomic_bytes(OUT/f'{n}.cues.json',json.dumps(cues,ensure_ascii=False).encode())
 manifest={'chapter':n,'title':title,'duration':total/48000,'segments':len(rows),'sha256':file_hash(dest),'bytes':dest.stat().st_size,'voices':{r:list(voices[r]) for r in sorted(set(x[1] for x in rows))}}
 write_manifest(OUT/f'{n}.json',fingerprint,artifacts,**manifest)
 print('DONE',n,manifest['duration'],flush=True)
