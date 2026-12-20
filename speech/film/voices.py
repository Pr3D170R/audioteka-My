import os,json,torch,numpy as np,subprocess as sp
from scipy.io.wavfile import read,write
from scipy.signal import resample_poly, butter,sosfilt
from pathlib import Path
import parselmouth as pm
from parselmouth.praat import call
from openvoice.models import SynthesizerTrn
torch.set_num_threads(1)
torch.set_grad_enabled(False)
torch.manual_seed(601)
s=22050
def get(path):
 rate,a=read(path)
 if a.dtype==np.int16:a=a.astype(float)/32768
 if rate!=s:a=resample_poly(a,s,rate)
 return a.astype(float)
def save(p,x):
 write(p,s,np.round(np.clip(x,-.998,.998)*32767).astype('<i2'))
def clean(x):
 x=sosfilt(butter(3,68,'high',fs=s,output='sos'),x)
 return x*min(.83/np.max(abs(x)),.128/np.std(x))
def trim(x):
 k=np.nonzero(np.abs(x)>.012)[0]
 return x[max(0,k[0]-1260):k[-1]+2200]
def measure(x,role):
 lo,hi=(125,460) if role in ['su','chen'] else (68,320)
 f0=pm.Sound(x,s).to_pitch(time_step=.01,pitch_floor=lo,pitch_ceiling=hi).selected_array['frequency']
 if sum(f0>0)<3:return np.array([0]*3)
 return np.quantile(f0[f0>0],[.1,.5,.9])
def tune(x,role,goal=0,spread=1,speed=1):
 lo,hi=(118,490) if role in ['su','chen'] else (65,345)
 snd=pm.Sound(x,s)
 man=call(snd,"To Manipulation",.01,lo,hi)
 if goal:
  tier=call(man,"Extract pitch tier")
  f=measure(x,role)[1]
  if f:
   factor=np.clip(goal/f,.83,1.21)
   for j in range(1,call(tier,'Get number of points')+1):
    v=call(tier,'Get value at index',j)
    t=call(tier,'Get time from index',j); call(tier,'Remove point',j); call(tier,'Add point',t,float(np.clip(factor*f*(v/f)**spread,lo,hi)))
   call([tier,man],"Replace pitch tier")
 if speed!=1:
  dur=call(man,'Extract duration tier')
  call(dur,'Add point',.01,1/speed)
  call([dur,man],'Replace duration tier')
 return call(man,"Get resynthesis (overlap-add)").values[0]
class Converter:
 def __init__(self):
  self.m=SynthesizerTrn(0,513,n_speakers=0,**json.load(open('config.json'))['model'])
  self.m.load_state_dict(torch.load('converter.pth',map_location='cpu',weights_only=True)['model'])
  self.m.eval()
 def spec(self,x):
  y=torch.from_numpy(x.astype(np.float32))[None,:]
  y=torch.nn.functional.pad(y.unsqueeze(1),(384,384),mode='reflect').squeeze(1)
  return (torch.stft(y,1024,256,window=torch.hann_window(1024),center=False,return_complex=True).abs().square()+1e-6).sqrt()
 def embed(self,x):
  return self.m.ref_enc(self.spec(x).transpose(1,2)).unsqueeze(-1)
 def convert(self,x,src,tgt,tau=.28):
  spec=self.spec(x)
  return self.m.voice_conversion(spec,torch.LongTensor([spec.shape[-1]]),src,tgt,tau=tau)[0][0,0].numpy().astype(float)
if __name__=='__main__':
 role='ye'
 ref=[clean(get(f)) for f in sorted(Path('ref').glob(role+'*.wav'))]
 print([measure(v,role).round(1) for v in ref])
 x=clean(trim(resample_poly(np.fromfile('../trial/601-91.pcm','<i2')/32768.,s,24000)))
 print('source',measure(x,role))
 save('before.wav',x)
 m=Converter()
 tgt=torch.stack([m.embed(v) for v in ref]).mean(0)
 for k,raw in enumerate([x,tune(x,role,112,1.16,.94)]):
  src=m.embed(raw)
  out=clean(m.convert(raw,src,tgt))
  print('converted',k,measure(out,role),float(torch.cosine_similarity(tgt,m.embed(out),dim=1)))
  save(f'after{k}.wav',out)
