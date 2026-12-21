"""Reproducible CPU fixtures, without speech models or external services."""
import argparse
import hashlib
import json
from pathlib import Path
import platform
import os
import resource
import subprocess
import sys
import tempfile
import time
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'speech'))


def audio(mode):
 import numpy as np
 from render_cache import pcm16_chunks
 seconds=180;rate=22050
 samples=np.linspace(-1,1,seconds*rate,dtype=np.float64)
 if mode=='float32':samples=samples.astype(np.float32)
 start=time.perf_counter();digest=hashlib.sha256()
 if mode=='chunks':
  for chunk in pcm16_chunks(samples):digest.update(chunk)
 else:digest.update(np.round(np.clip(samples,-.998,.998)*32767).astype('<i2').tobytes())
 elapsed=time.perf_counter()-start
 return {'seconds':seconds,'samples':len(samples),'elapsed':elapsed,'conversion_rtf':elapsed/seconds,
         'peak_rss_kib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,'pcm_sha256':digest.hexdigest()}


def main():
 parser=argparse.ArgumentParser();parser.add_argument('--child');parser.add_argument('--video-child');parser.add_argument('--file',type=Path);parser.add_argument('--output',type=Path,default=Path('docs/optimization/MEASUREMENTS.json'))
 args=parser.parse_args()
 if args.child:print(json.dumps(audio(args.child)));return
 if args.video_child:
  start=time.perf_counter()
  subprocess.run(['ffmpeg','-v','error','-y','-f','lavfi','-i','testsrc2=size=1920x1080:rate=10','-t','2',
   '-c:v','libx264','-preset',args.video_child,'-crf','22','-threads','2','-pix_fmt','yuv420p',str(args.file)],check=True)
  print(json.dumps({'elapsed':time.perf_counter()-start,'bytes':args.file.stat().st_size,'peak_rss_kib':resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss,'seconds':2,'fps':10}));return
 result={'platform':platform.platform(),'python':platform.python_version(),'cpu':next((line.split(':',1)[1].strip() for line in Path('/proc/cpuinfo').read_text().splitlines() if line.startswith('model name')),platform.processor()),'logical_cpus':os.cpu_count(),'audio':{},'video':{},'scope':'Synthetic PCM conversion and 2-second Full HD encode, not neural synthesis'}
 for mode in ('full','chunks','float32'):
  result['audio'][mode]=json.loads(subprocess.check_output([sys.executable,__file__,'--child',mode]))
 with tempfile.TemporaryDirectory() as temp:
  for preset in ('ultrafast','veryfast'):
   path=Path(temp)/(preset+'.mp4')
   result['video'][preset]=json.loads(subprocess.check_output([sys.executable,__file__,'--video-child',preset,'--file',str(path)]))
 args.output.parent.mkdir(parents=True,exist_ok=True)
 args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
 print(json.dumps(result,indent=2))


if __name__=='__main__':main()
