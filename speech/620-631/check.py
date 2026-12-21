"""Check real batch coverage, derived text, timings, receipts and screen cues."""
import argparse,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT/'speech/textprep'))
from pipeline import prepare,digest
from performance import validate,fingerprint
from publish import screen_cues
from run import validate_legacy_cast

def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--published',action='store_true');a=p.parse_args();summary=[]
 for n in range(620,632):
  f=Path(__file__).parent/str(n);load=lambda name:json.loads((f/(name+'.json')).read_text())
  data=load('prepared');plan=load('plan');lexicon=load('lexicon');performance=load('performance');source=(f/'source.txt').read_text()
  if digest(source)!=plan['source_sha256']:raise ValueError('Changed source '+str(n))
  if prepare(source,plan,lexicon)!=data:raise ValueError('Stale prepared text '+str(n))
  validate(data,performance);validate_legacy_cast(performance)
  if performance['voices']['n']!=['man10.pt',1] or performance['voices'].get('E',['eugene',.965])!=['eugene',.965]:raise ValueError('Legacy narrator/Ye changed')
  row={'chapter':n,**data['stats'],'yo_checked':data['yo']['checked']}
  if a.published:
   receipt=load('published');report=load('report');timings=load('timings');manifest=load('manifest')
   if receipt['prepared_sha256']!=fingerprint(data) or receipt['performance_sha256']!=fingerprint(performance):raise ValueError('Stale upload '+str(n))
   asset=receipt['audio'];parts=asset.get('parts',[asset])
   if sum(x['size'] for x in parts)!=asset['size'] or len({x['id'] for x in parts})!=len(parts):raise ValueError('Incorrect split asset '+str(n))
   if asset['sha256']!=report['audio_sha256'] or asset['duration']!=report['duration']:raise ValueError('Audio report mismatch '+str(n))
   cues=screen_cues(data,manifest,timings)
   if cues[-1][0]>=report['duration'] or any(t['duration']<=0 for t in timings):raise ValueError('Invalid timing '+str(n))
   row.update(duration=report['duration'],bytes=asset['size'],sha256=asset['sha256'],cue_lines=len(cues),synth_calls=report['synth_calls'],cache_hits=report['cache_hits'])
  summary.append(row);print('CHECKED',n,flush=True)
 if a.published:
  (Path(__file__).parent/'verification.json').write_text(json.dumps({'chapters':summary,'audio_format':'MP3 mono 24000 Hz 128 kbit/s','checks':['source and regenerated preparation equality','reviewed performances and legacy narrator','complete segment-to-timing mapping','lossless phrase cache integrity','full FFmpeg decode during render','remote size/SHA-256 of every upload part','all display words retained in cues'],'limits':['No claim of full human listening or normative Chinese pronunciation','Within-phrase screen timestamps are estimated, not word alignment']},ensure_ascii=False,indent=2)+'\n')
 print('Checked chapters:',len(summary))
if __name__=='__main__':main()
