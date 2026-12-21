"""Optional short narrator benchmark with installed local weights, no book chapters."""
import argparse
import hashlib
import json
from pathlib import Path
import resource
import sys
import tempfile
import time
parser=argparse.ArgumentParser();parser.add_argument('model_root',type=Path);parser.add_argument('--output',type=Path,required=True)
args=parser.parse_args()
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'speech'))
from render_cache import file_hash,inputs_hash,load_segment,save_segment,pcm16_chunks
import torch
import numpy as np
torch.set_num_threads(2);torch.set_grad_enabled(False);torch.manual_seed(605)
start=time.perf_counter()
model=torch.package.PackageImporter(str(args.model_root/'ru.pt')).load_pickle('tts_models','model')
load_time=time.perf_counter()-start
fingerprint=inputs_hash({'model':file_hash(args.model_root/'ru.pt'),'voice':file_hash(args.model_root/'man10.pt'),'speaker':'random','sample_rate':24000,'torch':torch.__version__})
texts=['Это короткая проверка сохранённого голоса.','Неизменённую реплику повторно озвучивать не нужно.']
results=[];calls=0
with tempfile.TemporaryDirectory() as temp:
 for repeat in range(2):
  start=time.perf_counter();samples=0;digest=hashlib.sha256()
  for text in texts:
   key=inputs_hash([fingerprint,text]);path=Path(temp)/(key+'.pcm')
   data=load_segment(path,key)
   if data is None:
    calls+=1
    wave=model.apply_tts(text=text,speaker='random',voice_path=str(args.model_root/'man10.pt'),sample_rate=24000,put_accent=True,put_yo=True).numpy()
    data=b''.join(pcm16_chunks(wave));save_segment(path,key,data)
   samples+=len(data)//2;digest.update(data)
  elapsed=time.perf_counter()-start
  results.append({'elapsed':elapsed,'audio_seconds':samples/24000,'rtf':elapsed/(samples/24000),'pcm_sha256':digest.hexdigest(),'total_synth_calls':calls})
result={'model_load_seconds':load_time,'peak_rss_kib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,'torch':torch.__version__,'fixture':'Two original short sentences, old narrator profile, no book chapters','runs':results}
args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
print(json.dumps(result,ensure_ascii=False,indent=2))
