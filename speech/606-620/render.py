import argparse,runpy,os,sys,json,subprocess as sp
from pathlib import Path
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
import hashlib
ROOT=source_root
OUT=args.output.resolve();OUT.mkdir(parents=True,exist_ok=True)
for n in args.chapters:
 dest=OUT/f'{n}.mp3'
 if dest.exists() and (OUT/f'{n}.times.json').exists():continue
 rows=json.loads((ROOT/'scripts'/f'{n}.json').read_text())
 display=json.loads((ROOT/'display'/f'{n}.json').read_text())
 prosody=json.loads((ROOT/'scripts'/f'{n}.prosody.json').read_text())
 times=[];total=0;pcm=OUT/f'{n}.pcm'
 with pcm.open('wb') as stream:
  for j,(i,r,s) in enumerate(rows):
   rate=.95 if i==0 else .97 if prosody[j]['mood']=='quiet' else 1
   if r!='n' and prosody[j]['mood']!='quiet':
    if s.endswith('!'):rate=1.025
    if '...' in s or len(s)<8:rate=.975
   data=b''.join(synth(x,r,rate) for x in chunks(s))
   assert len(data)>0,(n,j,r,s)
   pause=660 if i==0 else 300 if prosody[j]['mood']=='quiet' and (j+1==len(rows) or i!=rows[j+1][0]) else 230 if j+1==len(rows) or i!=rows[j+1][0] else 65
   times.append([total/48000,len(data)/48000])
   stream.write(data);stream.write(bytes(48*pause));total+=len(data)+48*pause
   print(f'{n} {j+1}/{len(rows)} {r}',flush=True)
 title=(ROOT/'source'/f'{n}.txt').read_text().splitlines()[0]
 partial=OUT/f'{n}.partial.mp3'
 sp.run(['ffmpeg','-v','error','-y','-f','s16le','-ar','24000','-ac','1','-i',str(pcm),'-af','highpass=f=65,acompressor=threshold=0.25:ratio=2:attack=8:release=90,volume=1.25,alimiter=limit=0.87:level=false:latency=true','-b:a','96k','-metadata','title='+title,'-metadata','album=Аватар Короля','-metadata',f'track={n}',str(partial)],check=True)
 sp.run(['ffmpeg','-v','error','-xerror','-i',str(partial),'-f','null','-'],check=True)
 os.replace(partial,dest);pcm.unlink()
 (OUT/f'{n}.times.json').write_text(json.dumps(times))
 cues=[[round(t[0],3),s] for t,s in zip(times,display)]
 (OUT/f'{n}.cues.json').write_text(json.dumps(cues,ensure_ascii=False))
 manifest={'chapter':n,'title':title,'duration':total/48000,'segments':len(rows),'sha256':hashlib.file_digest(dest.open('rb'),'sha256').hexdigest(),'bytes':dest.stat().st_size,'voices':{r:list(voices[r]) for r in sorted(set(x[1] for x in rows))}}
 (OUT/f'{n}.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2))
 print('DONE',n,manifest['duration'],flush=True)
