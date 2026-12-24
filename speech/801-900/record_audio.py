"""Validate a local render and record matching site-format cues; does not publish."""
import argparse,json,shutil,subprocess,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT.parent/'textprep'))
from performance import fingerprint,validate
from render import file_hash

def record(chapter,output):
 folder=ROOT/str(chapter);output=output.resolve()
 data=json.loads((folder/'prepared.json').read_text());plan=json.loads((folder/'performance.json').read_text());validate(data,plan)
 report=json.loads((output/'report.json').read_text());timings=json.loads((output/'timings.json').read_text())
 if report['prepared_sha256']!=fingerprint(data) or report['performance_sha256']!=fingerprint(plan):raise ValueError('Render belongs to an earlier text or performance plan')
 if file_hash(output/'chapter.mp3')!=report['audio_sha256']:raise ValueError('Audio SHA-256 differs')
 if len(timings)!=len(data['segments']):raise ValueError('Incomplete cue coverage')
 for index,(cue,segment) in enumerate(zip(timings,data['segments'])):
  if (cue['id'],cue['role'],cue['display'])!=(segment['id'],segment['role'],segment['display']):raise ValueError('Cue text or speaker differs')
  if not 0<=cue['start']<report['duration'] or index and cue['start']<timings[index-1]['start']:raise ValueError('Invalid cue timing')
 subprocess.run(['ffmpeg','-v','error','-i',str(output/'chapter.mp3'),'-f','null','-'],check=True)
 for name in ['report.json','timings.json']:shutil.copyfile(output/name,folder/name)
 (folder/'cues.json').write_text(json.dumps([[x['start'],x['display']] for x in timings],ensure_ascii=False,separators=(',',':'))+'\n')
 path=ROOT/'batch.json';batch=json.loads(path.read_text())
 row=batch['chapters'][str(chapter)]
 row.update(state='audio_generated',duration_seconds=report['duration'],audio_sha256=report['audio_sha256'],text_checked=True,full_decode_checked=True,listening_review='pending_user')
 if (folder/'candidate-audit.json').exists():row.update(state='audio_candidate_generated',text_checked=False,text_integrity_checked=True,editorial_review='pending',listening_review='pending')
 temporary=path.with_suffix('.tmp');temporary.write_text(json.dumps(batch,ensure_ascii=False,indent=2)+'\n');temporary.replace(path)
 print(chapter,'audio and complete cues verified')

if __name__=='__main__':
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('chapter',type=int);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
 if not 801<=a.chapter<=900:p.error('Expected chapter 801–900')
 record(a.chapter,a.output)
