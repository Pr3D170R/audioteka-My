"""Integrate this complete, verified batch into the existing player catalogue.

Cue boundaries use native phrase durations. Within a phrase, short screen lines are
estimated from word lengths, not forced word alignment. All display words are retained.
"""
import difflib,json,re,subprocess,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'speech/textprep'))
from performance import fingerprint,validate
from run import write,validate_legacy_cast

def screen_cues(prepared,manifest,timings):
 if [r['id'] for r in prepared['segments']]!=[r['id'] for r in manifest] or [r['id'] for r in timings]!=[r['id'] for r in manifest]:raise ValueError('Timing/source segment mismatch')
 cues=[]
 clean=lambda text:re.sub(r'[^а-яёa-z0-9]','',text.lower().replace('+',''))
 for row,time in zip(manifest,timings):
  take=next(t for t in row['takes'] if t['id']==row['selected_take'])
  words=row['display'].split();spoken=' '.join(x['text'] for x in take['parts']).split()
  mapping={}
  for _,a,b,c,d in difflib.SequenceMatcher(a=[clean(w) for w in words],b=[clean(w) for w in spoken],autojunk=False).get_opcodes():
   if d==c:mapping[c]=b
   else:
    for i in range(c,d+1):mapping[i]=a+round((b-a)*(i-c)/(d-c))
  mapping[0]=0;mapping[len(spoken)]=len(words)
  offset=0;elapsed=0;covered=[]
  for part in take['parts']:
   count=len(part['text'].split());start=mapping[offset];end=mapping[offset+count];display=words[start:end];offset+=count
   duration=part['bytes']/48000;weight=sum(max(1,len(clean(w))) for w in display);before=0;line=[];line_weight=0
   for j,word in enumerate(display):
    line.append(word);line_weight+=max(1,len(clean(word)))
    if len(line)>=7 or (len(line)>=4 and word.endswith(('.',',','!','?',':',';','…'))) or j==len(display)-1:
     cues.append([round(time['start']+elapsed+(before/weight*duration if weight else 0),3),' '.join(line)])
     covered+=line;before+=line_weight;line=[];line_weight=0
   elapsed+=duration+part['break_ms']/1000
  if covered!=words:raise ValueError('Display words dropped or duplicated: '+row['id'])
 if not cues or cues[0][0]!=0 or any(b[0]<a[0] for a,b in zip(cues,cues[1:])):raise ValueError('Invalid cue order')
 return cues

def main():
 batch=Path(__file__).parent;pending=[]
 for n in range(620,632):
  f=batch/str(n);prepared=json.loads((f/'prepared.json').read_text());performance=json.loads((f/'performance.json').read_text());validate(prepared,performance);validate_legacy_cast(performance)
  receipt=json.loads((f/'published.json').read_text());report=json.loads((f/'report.json').read_text());timings=json.loads((f/'timings.json').read_text());manifest=json.loads((f/'manifest.json').read_text())
  if receipt['prepared_sha256']!=fingerprint(prepared) or receipt['performance_sha256']!=fingerprint(performance) or report['audio_sha256']!=receipt['audio']['sha256']:raise ValueError('Stale render or receipt: '+str(n))
  if abs(timings[-1]['start']+timings[-1]['duration']+timings[-1]['pause_ms']/1000-report['duration'])>.001:raise ValueError('Incomplete duration')
  cues=screen_cues(prepared,manifest,timings)
  if cues[-1][0]>=report['duration']:raise ValueError('Cues outside audio')
  title=re.sub(r'^Глава\s+\d+\.\s*','',prepared['paragraphs'][0]['corrected'])
  pending.append((n,title,report['duration'],receipt['audio'],cues))
 # Validate everything before changing metadata; Git provides the reviewed transaction.
 assets=json.loads((ROOT/'release-assets.json').read_text());media=json.loads((ROOT/'media.json').read_text());extra=json.loads((ROOT/'extra.json').read_text())
 for n,title,duration,asset,cues in pending:
  assets[f'{n}.mp3']=asset;media[f'{n}.mp3']=asset['size'];index=n-401;item=[title,round(duration,3)]
  if index<len(extra):extra[index]=item
  elif index==len(extra):extra.append(item)
  else:raise ValueError('Catalogue gap at '+str(n))
  write(ROOT/f'public/cues/{n}.json',cues)
 write(ROOT/'release-assets.json',assets);write(ROOT/'media.json',media);write(ROOT/'extra.json',extra)
 subprocess.run([sys.executable,'build.py'],cwd=ROOT,check=True)
 print('Catalogue and versioned cues updated: 620–631')
if __name__=='__main__':main()
