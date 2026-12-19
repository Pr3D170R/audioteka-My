import os,re,sys,json,time,subprocess as sp,contextlib,io
from pathlib import Path
import numpy as np,torch
torch.set_num_threads(1)
torch.backends.mkldnn.enabled=False
torch.set_grad_enabled(False)
torch._C._set_graph_executor_optimize(False)
m=torch.package.PackageImporter("ru.pt").load_pickle("tts_models","model")
# Mel, duration and pitch embeddings for the additional character voices
A,b,c=torch.load("emb.pt",weights_only=True)
torch.manual_seed(605)
for name,w,d,p in [('luo',.85,.94,.88),('bun',.14,.28,.32)]:
 def blend(v,t):return t*v[0]+(1-t)*v[4]
 torch.save(torch.stack([blend(A,w)+.055*torch.randn(128),torch.cat([blend(b,d),(.76*blend(c,p)+.24*c[2] if name=='luo' else blend(c,p))])]),'redo/'+name+'.pt')
voices={'n':('man10.pt',1),'ye':('eugene',.965),'chen':('xenia',1.015),'an':('aidar',1.035),'bun':('trial/bun.pt',1.09),'luo':('trial/luo.pt',1.045),'tang':('kseniya',.97)}
def chunks(s):
 for x in re.split(r'(?<=[.!?])\s+',s):
  while len(x)>275:
   k=max(x.rfind(ch,105,260) for ch in [', ','; ',': '])+1
   if k<105:k=x.rfind(' ',125,265)
   yield x[:k]
   x=x[k:].strip()
  if x:yield x
def synth(x,r,rate):
 v,speed=voices[r]
 opts=dict(speaker='random',voice_path=v) if v.endswith('.pt') else dict(speaker=v)
 x=re.sub('!{2,}','!',x)
 if not re.search('[а-яё]',x,re.I):return bytes(48*540)
 if x[-1] not in ',:;.!?':x+='.'
 with contextlib.redirect_stdout(io.StringIO()):
  a=m.apply_tts(text=x,sample_rate=24000,put_accent=True,put_yo=True,**opts).numpy()
 idx=np.flatnonzero(abs(a)>.004)
 assert len(idx)>100,(x,r)
 a=a[max(0,idx[0]-1300):idx[-1]+2200]
 if x.endswith('...'):rate*=.96
 if x.endswith('!') and r in ('chen','bun'):rate*=1.025
 if r!='n' and '?' in x[-2:]:
  # Raise the last accented group in yes/no questions. Wh-questions fall earlier.
  wh=re.match(r'^(что|как|где|когда|почему|зачем|кто|сколько|како|чем|кому|откуда)',x,re.I)
  span=min(len(a),15840)
  t=np.linspace(0,1,span)
  pitch=np.interp(t,[0,.36,.66,.85,1],[1,.99,1.055 if wh else 1.145,1.01,.965])
  positions=np.cumsum(pitch)-1
  end=np.interp(positions[positions<span],np.arange(span),a[-span:])
  a=np.concatenate((a[:-span],end))
 if speed*rate!=1:a=np.interp(np.arange(0,len(a),speed*rate),np.arange(len(a)),a)
 pause=335 if x.endswith('...') else 235 if x.endswith('?') else 130 if x.endswith(',') else 185
 return (a*min(30000/abs(a).max(),3850/max(.001,np.std(a)))).astype('<i2').tobytes()+bytes(48*pause)

voices.update(E=voices['ye'],C=voices['chen'],T=voices['tang'],B=voices['bun'],S=('baya',1.01),
 L=('aidar',.99),H=('redo/bun.pt',1.125),A=('man9.pt',1.025),X=('redo/luo.pt',1.02),W=('aidar',1.09),
 D=('eugene',1.08),M=('man9.pt',.935),P=('redo/luo.pt',1.075),Q=('aidar',.94),V=('redo/bun.pt',1.03))
for index,code in enumerate('FGIJKORUZ'):
 t=(index+1)/11
 mel=blend(A,t)+.065*torch.randn(128)
 pitch=.87*blend(c,1-t)+.13*c[2]
 path='redo/'+code+'.pt'
 torch.save(torch.stack([mel,torch.cat([blend(b,t),pitch])]),path)
 voices[code]=(path,[1.02,.92,1.08,.97,1.045,1.12,.96,1.02,1.055][index])
voices.update(Y=('redo/luo.pt',.955),a=voices['an'],w=('man9.pt',.92),s=('kseniya',1.06),m=('xenia',.947),v=('aidar',1.07))
for n in map(int,sys.argv[1:]):
 dest=Path(f'voices600/{n}.mp3')
 if dest.exists():continue
 while not Path(f'voices600/{n}.json').exists():time.sleep(3)
 rows=json.load(open(f'voices600/{n}.json'))
 parts=[]
 times=[]
 total=0
 for j,(i,r,s) in enumerate(rows):
  rate=.95 if i==0 else 1
  if r!='n':
   if s.endswith('!'):rate=1.025
   if '...' in s or len(s)<8:rate=.975
   if r=='H' and len(s)>100:rate=.97
  data=b''
  for x in chunks(s):
   try:wave=synth(x,r,rate)
   except Exception as error:
    print('retry',n,j,x,repr(error))
    wave=synth(x.replace('+','').rstrip('!?.,')+'...',r,rate)
   data+=wave
  pause=660 if i==0 else 230 if j+1==len(rows) or i!=rows[j+1][0] else 65
  times.append((total/48000,len(data)/48000))
  parts.extend([data,bytes(48*pause)])
  total+=len(data)+48*pause
  if j%40==0:print(n,j,len(rows))
 data=b''.join(parts)
 title=Path(str(n)).read_text().splitlines()[0]
 sp.run(['ffmpeg','-loglevel','error','-y','-f','s16le','-ar','24000','-i','-','-af','highpass=f=65,acompressor=threshold=0.25:ratio=2:attack=8:release=90,volume=1.25,alimiter=limit=0.87:level=false:latency=true','-b:a','96k','-metadata','title='+title,'-metadata','album=Аватар Короля','-metadata',f'track={n}',f'voices600/{n}.part.mp3'],input=data,check=True)
 Path(f'voices600/{n}.times').write_text(json.dumps(times))
 os.replace(f'voices600/{n}.part.mp3',dest)
 print('done',n,len(data)/48000)
