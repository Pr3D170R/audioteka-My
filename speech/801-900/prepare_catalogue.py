"""Connect uploaded legacy audio 801–900 to the shared catalogue; never deploy."""
import json,re,shutil,sys
from pathlib import Path
R=Path(__file__).resolve().parent;REPO=R.parents[1]
sys.path.insert(0,str(R.parent/'textprep'))
from performance import fingerprint
from pipeline import digest

def main():
 assets=json.loads((REPO/'release-assets.json').read_text());media=json.loads((REPO/'media.json').read_text());previous=json.loads((REPO/'additional-chapters.json').read_text());manifest=json.loads((R/'audio-manifest.json').read_text());by_number={x['chapter']:x for x in manifest['chapters']};new=[];cues={}
 for n in range(801,901):
  f=R/str(n);report=json.loads((f/'report.json').read_text());prepared=json.loads((f/'prepared.json').read_text());plan=json.loads((f/'performance.json').read_text());audio=assets[f'{n}.mp3'];expected=by_number[n]
  if audio['size']!=expected['bytes'] or audio['sha256']!=expected['sha256'] or report['audio_sha256']!=audio['sha256']:raise ValueError(f'{n}: audio identity differs')
  if digest((f/'source.txt').read_text())!=prepared['source_sha256']:raise ValueError(f'{n}: source changed')
  if report['prepared_sha256']!=fingerprint(prepared) or report['performance_sha256']!=fingerprint(plan):raise ValueError(f'{n}: stale render')
  rows=json.loads((f/'cues.json').read_text());segments=prepared['segments']
  if len(rows)!=len(segments) or [x[1] for x in rows]!=[x['display'] for x in segments]:raise ValueError(f'{n}: cue coverage differs')
  if any(not 0<=t<report['duration'] or i and t<rows[i-1][0] for i,(t,_) in enumerate(rows)):raise ValueError(f'{n}: invalid cue time')
  cues[n]=(f/'cues.json').read_bytes();media[f'{n}.mp3']=audio['size'];new.append({'number':n,'title':re.sub(r'^Глава\s+\d+\.\s*','',prepared['paragraphs'][0]['corrected']),'duration':report['duration']})
 result=sorted([x for x in previous if not 801<=x['number']<=900]+new,key=lambda x:x['number'])
 (REPO/'additional-chapters.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n');(REPO/'media.json').write_text(json.dumps(media,ensure_ascii=False,indent=2)+'\n')
 for n,data in cues.items():(REPO/'public/cues'/f'{n}.json').write_bytes(data)
 print('100 uploaded audio entries verified and connected to catalogue/cues')
if __name__=='__main__':main()
